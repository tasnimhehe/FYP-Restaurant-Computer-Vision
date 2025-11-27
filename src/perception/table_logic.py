import cv2
import numpy as np
import json
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
# IMPORT box as shapely_box to handle rectangle overlap
from shapely.geometry import Point, Polygon, box as shapely_box 
from typing import Dict, Optional

import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler
# --- 1. IMPORT DEMOGRAPHICS ---
from src.perception.demographics import DemographicsAnalyzer

# --- CONFIG ---
ZONE_COLORS = {
    "occupied": sv.Color(255, 0, 0),          # Red
    "unoccupied_dirty": sv.Color(255, 255, 0),# Yellow
    "unoccupied_clean": sv.Color(0, 255, 0),  # Green
    "tables_area": sv.Color(255, 165, 0)      # Orange
}
CUSTOM_MODEL_PATH = 'src/perception/best.pt'
TABLE_STATUS_MODEL_PATH = 'src/perception/tablestatus.pt'
PERSON_MODEL_PATH = 'yolov8n.pt'

class TableProcessor:
    def __init__(self, video_fps, table_zones: Dict[str, sv.PolygonZone], tables_area_zone: Optional[sv.PolygonZone]):
        print("Loading Table Processor Models...")
        self.custom_model = YOLO(CUSTOM_MODEL_PATH)
        self.table_status_model = YOLO(TABLE_STATUS_MODEL_PATH)
        self.person_model = YOLO(PERSON_MODEL_PATH)
        
        self.tracker = sv.ByteTrack(frame_rate=video_fps)

        self.table_zones = table_zones
        self.tables_area_zone = tables_area_zone
        
        # --- 2. INITIALIZE DEMOGRAPHICS ---
        self.demographics = DemographicsAnalyzer()
        
        self.last_known_table_statuses = {name: "unoccupied_clean" for name in self.table_zones.keys()}
        self.hand_raise_candidates = {} 

    async def process_frame(self, annotated_frame, manager):
        kpis = {"occupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}

        # 1. VISUALIZATION - Draw Tables Area
        if self.tables_area_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.tables_area_zone.polygon, ZONE_COLORS["tables_area"], thickness=2)
            x_min = int(np.min(self.tables_area_zone.polygon[:, 0]))
            y_min = int(np.min(self.tables_area_zone.polygon[:, 1]))
            text_y = max(20, y_min - 10)
            cv2.putText(annotated_frame, "Tables Area", (x_min, text_y), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 165, 255), 2)

        # 2. RUN MODELS
        table_results = self.table_status_model.predict(annotated_frame, verbose=False)[0]
        table_surface_detections = sv.Detections.from_ultralytics(table_results)

        person_class_id = list(self.person_model.model.names.keys())[list(self.person_model.model.names.values()).index('person')]
        person_results = self.person_model.predict(annotated_frame, classes=[person_class_id], verbose=False)[0]
        person_detections = sv.Detections.from_ultralytics(person_results)
        person_detections = person_detections[person_detections.confidence > 0.5]
        
        tracked_persons = self.tracker.update_with_detections(person_detections)

        custom_names = {v: k for k, v in self.custom_model.names.items()}
        hand_id = custom_names.get('hand_raised')
        hand_detections = sv.Detections.empty()
        if hand_id is not None:
            res = self.custom_model.predict(annotated_frame, classes=[hand_id], verbose=False)[0]
            hand_detections = sv.Detections.from_ultralytics(res)

        # 3. PROCESS INDIVIDUAL TABLES
        current_statuses = {}
        for name, zone in self.table_zones.items():
            status = "unoccupied_clean"
            
            # Intersection Logic
            table_poly_shapely = Polygon(zone.polygon)
            is_occupied_by_person = False
            
            for box in tracked_persons.xyxy:
                x1, y1, x2, y2 = map(int, box)
                person_box_shapely = shapely_box(x1, y1, x2, y2)
                if table_poly_shapely.intersects(person_box_shapely):
                    is_occupied_by_person = True
                    break
            
            if is_occupied_by_person:
                status = "occupied"
            else:
                surfaces = table_surface_detections[zone.trigger(detections=table_surface_detections)]
                if len(surfaces) > 0:
                    top_idx = np.argmax(surfaces.confidence)
                    cls_id = surfaces.class_id[top_idx]
                    status = 'unoccupied_dirty' if self.table_status_model.names[int(cls_id)] == 'dirty_table' else 'unoccupied_clean'
                else:
                    status = self.last_known_table_statuses.get(name, 'unoccupied_clean')
            
            current_statuses[name] = status
            self.last_known_table_statuses[name] = status

        # 4. DRAW INDIVIDUAL TABLES
        for name, status in current_statuses.items():
            if status == 'occupied': kpis['occupied_tables'] += 1
            elif status == 'unoccupied_dirty': kpis['dirty_tables'] += 1
            elif status == 'unoccupied_clean': kpis['clean_tables'] += 1

            zone_obj = self.table_zones[name]
            color = ZONE_COLORS.get(status, sv.Color(255, 255, 255))
            
            annotated_frame = sv.draw_polygon(annotated_frame, zone_obj.polygon, color, thickness=2)
            
            x_min = int(np.min(zone_obj.polygon[:, 0]))
            y_min = int(np.min(zone_obj.polygon[:, 1]))
            
            line1 = ""
            line2 = ""
            
            if status == 'occupied':
                line1 = f"{name} occupied"
                text_y_line1 = y_min - 10
            elif status == 'unoccupied_clean':
                line1 = f"{name} unoccupied"
                line2 = "status: clean"
                text_y_line2 = y_min - 10
                text_y_line1 = y_min - 25
            elif status == 'unoccupied_dirty':
                line1 = f"{name} unoccupied"
                line2 = "status: dirty"
                text_y_line2 = y_min - 10
                text_y_line1 = y_min - 25
            else:
                line1 = f"{name} {status}"
                text_y_line1 = y_min - 10

            font_scale = 0.5
            thickness = 1
            text_color = (255, 255, 255) 

            if text_y_line1 < 15: 
                text_y_line1 = y_min + 20
                if line2: text_y_line2 = y_min + 35

            cv2.putText(annotated_frame, line1, (x_min, text_y_line1), cv2.FONT_HERSHEY_SIMPLEX, font_scale, text_color, thickness)
            if line2:
                cv2.putText(annotated_frame, line2, (x_min, text_y_line2), cv2.FONT_HERSHEY_SIMPLEX, font_scale, text_color, thickness)

        # 5. DRAW TRACKED PERSONS WITH IDs & DEMOGRAPHICS (UPDATED)
        if self.tables_area_zone:
            # Filter tracked persons inside the Table Area
            people_in_area = tracked_persons[self.tables_area_zone.trigger(detections=tracked_persons)]
            
            for box, tid in zip(people_in_area.xyxy, people_in_area.tracker_id):
                x1, y1, x2, y2 = map(int, box)
                
                # --- 3. RUN ANALYSIS & SAVE TO DB ---
                demo_data = self.demographics.analyze(annotated_frame, box, tid)
                
                # Check for new detections that need saving
                new_peeps = self.demographics.get_new_detections()
                for p in new_peeps:
                    db_handler.update_customer_demographics(p['id'], p['gender'], p['age_group'])

                # Format Label
                gender_short = demo_data['gender'][0].upper() if demo_data['gender'] != "Unknown" else "?"
                age_short = "?"
                if demo_data['age_group'] == "Child": age_short = "C"
                elif demo_data['age_group'] == "Adult": age_short = "A"
                elif demo_data['age_group'] == "Senior": age_short = "S"
                
                demo_label = f"{gender_short}/{age_short}"
                # ------------------------------------

                cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (255, 0, 255), 2)
                cv2.putText(annotated_frame, f"ID:{tid} {demo_label}", (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 255), 2)

        # 6. HAND RAISES
        for box in hand_detections.xyxy:
            hx1, hy1, hx2, hy2 = map(int, box)
            center = Point((hx1 + hx2)/2, (hy1 + hy2)/2)
            
            closest = None
            min_dist = float('inf')
            for name, status in current_statuses.items():
                if status == 'occupied':
                    t_center = Point(sv.get_polygon_center(self.table_zones[name].polygon))
                    dist = center.distance(t_center)
                    if dist < min_dist:
                        min_dist = dist
                        closest = name
            
            cid = (hx1//20, hy1//20)
            if cid not in self.hand_raise_candidates:
                self.hand_raise_candidates[cid] = {"start": datetime.now(), "alerted": False}
            
            dur = (datetime.now() - self.hand_raise_candidates[cid]["start"]).total_seconds()
            if dur > 1 and not self.hand_raise_candidates[cid]["alerted"]:
                loc = f"at {closest}" if closest else "in table area"
                payload = f"Assistance Required: Hand raised {loc}."
                await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": payload, "type": "HAND_RAISE"}))
                self.hand_raise_candidates[cid]["alerted"] = True

            cv2.rectangle(annotated_frame, (hx1, hy1), (hx2, hy2), (0, 165, 255), 3)

        return annotated_frame, kpis