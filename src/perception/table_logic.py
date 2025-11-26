import cv2
import numpy as np
import json
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
from shapely.geometry import Point
from typing import Dict, Optional

import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

# --- CONFIG ---
ZONE_COLORS = {
    "occupied": sv.Color(255, 0, 0),          
    "unoccupied_dirty": sv.Color(255, 255, 0),
    "unoccupied_clean": sv.Color(0, 255, 0),  
    "tables_area": sv.Color(255, 255, 255)    # White outline for area
}
CUSTOM_MODEL_PATH = 'src/perception/best.pt'
TABLE_STATUS_MODEL_PATH = 'src/perception/tablestatus.pt'
PERSON_MODEL_PATH = 'yolov8n.pt'

class TableProcessor:
    def __init__(self, table_zones: Dict[str, sv.PolygonZone], tables_area_zone: Optional[sv.PolygonZone]):
        print("Loading Table Processor Models...")
        self.custom_model = YOLO(CUSTOM_MODEL_PATH)
        self.table_status_model = YOLO(TABLE_STATUS_MODEL_PATH)
        self.person_model = YOLO(PERSON_MODEL_PATH)

        # WE STORE ONLY THE ZONES WE NEED FOR TABLES
        self.table_zones = table_zones      # Table 1, Table 2...
        self.tables_area_zone = tables_area_zone # The big area
        
        self.last_known_table_statuses = {name: "unoccupied_clean" for name in self.table_zones.keys()}
        self.hand_raise_candidates = {} 

    async def process_frame(self, annotated_frame, manager):
        kpis = {"occupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}

        # 1. VISUALIZATION - Draw Tables Area
        if self.tables_area_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.tables_area_zone.polygon, ZONE_COLORS["tables_area"])

        # 2. RUN MODELS
        table_results = self.table_status_model.predict(annotated_frame, verbose=False)[0]
        table_surface_detections = sv.Detections.from_ultralytics(table_results)

        person_class_id = list(self.person_model.model.names.keys())[list(self.person_model.model.names.values()).index('person')]
        person_results = self.person_model.predict(annotated_frame, classes=[person_class_id], verbose=False)[0]
        person_detections = sv.Detections.from_ultralytics(person_results)
        person_detections = person_detections[person_detections.confidence > 0.5]

        custom_names = {v: k for k, v in self.custom_model.names.items()}
        hand_id = custom_names.get('hand_raised')
        hand_detections = sv.Detections.empty()
        if hand_id is not None:
            res = self.custom_model.predict(annotated_frame, classes=[hand_id], verbose=False)[0]
            hand_detections = sv.Detections.from_ultralytics(res)

        # 3. PROCESS INDIVIDUAL TABLES (Table 1, Table 2...)
        current_statuses = {}
        for name, zone in self.table_zones.items():
            status = "unoccupied_clean"
            # Logic: People overlap OR Objects on table
            people_in = person_detections[zone.trigger(detections=person_detections)]
            if len(people_in) > 0:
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
            annotated_frame = sv.draw_polygon(annotated_frame, zone_obj.polygon, color)
            
            anchor = sv.get_polygon_center(polygon=zone_obj.polygon)
            annotated_frame = sv.draw_text(
                scene=annotated_frame, text=f"{name}: {status}", text_anchor=anchor,
                background_color=color, text_color=sv.Color(0, 0, 0)
            )

        # 5. DRAW PERSONS (Strictly inside Tables Area)
        if self.tables_area_zone:
            people_in_area = person_detections[self.tables_area_zone.trigger(detections=person_detections)]
            for box in people_in_area.xyxy:
                x1, y1, x2, y2 = map(int, box)
                cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (255, 0, 255), 2)
                cv2.putText(annotated_frame, "Customer", (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 255), 2)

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