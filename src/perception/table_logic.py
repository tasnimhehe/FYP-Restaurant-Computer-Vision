# src/perception/table_logic.py

import cv2
import numpy as np
import json
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
from shapely.geometry import Point, Polygon, box as shapely_box 
from typing import Dict, Optional
import sys, os

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler
from src.perception.demographics import DemographicsAnalyzer
from src.perception.money_logic import MoneyProcessor

ZONE_COLORS = { "occupied": sv.Color(255, 0, 0), "unoccupied_dirty": sv.Color(255, 255, 0), "unoccupied_clean": sv.Color(0, 255, 0), "tables_area": sv.Color(255, 165, 0) }
CUSTOM_MODEL_PATH = 'src/perception/best.pt'
TABLE_STATUS_MODEL_PATH = 'src/perception/tablestatus.pt'
PERSON_MODEL_PATH = 'yolov8n.pt'

class TableProcessor:
    def __init__(self, video_fps, table_zones: Dict[str, sv.PolygonZone], tables_area_zone: Optional[sv.PolygonZone], session_id: str):
        print("Loading Table Processor Models...")
        self.custom_model = YOLO(CUSTOM_MODEL_PATH)
        self.table_status_model = YOLO(TABLE_STATUS_MODEL_PATH)
        self.person_model = YOLO(PERSON_MODEL_PATH)
        self.tracker = sv.ByteTrack(frame_rate=video_fps)
        self.table_zones = table_zones
        self.tables_area_zone = tables_area_zone
        self.session_id = session_id
        self.demographics = DemographicsAnalyzer()
        self.money_processor = MoneyProcessor()
        
        # State Tracking
        # { 'Table 1': {'status': 'unoccupied_clean', 'db_row_id': 123} }
        self.table_states = {name: {'status': 'unoccupied_clean', 'db_row_id': None} for name in self.table_zones.keys()}
        
        # { (grid_x, grid_y): {'db_row_id': 555, 'missing_frames': 0} }
        self.active_hands = {} 

    async def process_frame(self, annotated_frame, manager):
        kpis = {"occupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}
        annotated_frame = await self.money_processor.process_frame(annotated_frame, manager)

        if self.tables_area_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.tables_area_zone.polygon, ZONE_COLORS["tables_area"], thickness=2)

        # Predictions
        table_results = self.table_status_model.predict(annotated_frame, verbose=False)[0]
        table_surfaces = sv.Detections.from_ultralytics(table_results)

        person_cls = list(self.person_model.model.names.values()).index('person')
        person_results = self.person_model.predict(annotated_frame, classes=[person_cls], verbose=False)[0]
        persons = sv.Detections.from_ultralytics(person_results)
        persons = persons[persons.confidence > 0.5]
        tracked_persons = self.tracker.update_with_detections(persons)

        custom_names = {v: k for k, v in self.custom_model.names.items()}
        hand_id = custom_names.get('hand_raised')
        hand_detections = sv.Detections.empty()
        if hand_id is not None:
            res = self.custom_model.predict(annotated_frame, classes=[hand_id], verbose=False)[0]
            hand_detections = sv.Detections.from_ultralytics(res)

        # --- TABLE STATUS LOGIC ---
        for name, zone in self.table_zones.items():
            new_status = "unoccupied_clean"
            poly = Polygon(zone.polygon)
            occupied = any(poly.intersects(shapely_box(*map(int, box))) for box in tracked_persons.xyxy)
            
            if occupied: new_status = "occupied"
            else:
                surfaces = table_surfaces[zone.trigger(detections=table_surfaces)]
                if len(surfaces) > 0:
                    cls_id = surfaces.class_id[np.argmax(surfaces.confidence)]
                    new_status = 'unoccupied_dirty' if self.table_status_model.names[int(cls_id)] == 'dirty_table' else 'unoccupied_clean'
                else:
                    new_status = self.table_states[name]['status'] # Maintain previous if unsure

            # Change Detected?
            prev_state = self.table_states[name]
            if new_status != prev_state['status']:
                # 1. End previous event
                if prev_state['db_row_id']:
                    db_handler.end_table_status_event(prev_state['db_row_id'])
                
                # 2. Start new event
                new_row_id = db_handler.start_table_status_event(name, new_status)
                self.table_states[name] = {'status': new_status, 'db_row_id': new_row_id}
            
            # KPI & Draw
            if new_status == 'occupied': kpis['occupied_tables'] += 1
            elif new_status == 'unoccupied_dirty': kpis['dirty_tables'] += 1
            elif new_status == 'unoccupied_clean': kpis['clean_tables'] += 1
            
            color = ZONE_COLORS.get(new_status, sv.Color(255,255,255))
            annotated_frame = sv.draw_polygon(annotated_frame, zone.polygon, color, thickness=2)
            cv2.putText(annotated_frame, f"{name}", (int(np.min(zone.polygon[:,0])), int(np.min(zone.polygon[:,1]))-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)

        # --- HAND RAISE LOGIC ---
        current_hand_keys = set()
        for box in hand_detections.xyxy:
            hx1, hy1, hx2, hy2 = map(int, box)
            center = Point((hx1 + hx2)/2, (hy1 + hy2)/2)
            
            # Spatial ID to track individual hands roughly
            grid_key = (hx1//50, hy1//50) 
            current_hand_keys.add(grid_key)

            if grid_key not in self.active_hands:
                # Find location
                closest = "Tables Area"; min_dist = float('inf')
                for name, zone in self.table_zones.items():
                    dist = center.distance(Point(sv.get_polygon_center(zone.polygon)))
                    if dist < min_dist: min_dist = dist; closest = name
                
                # Start Event & Alert
                payload = f"Assistance Required at {closest}."
                await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": payload, "type": "HAND_RAISE"}))
                row_id = db_handler.start_hand_raise_event(closest)
                self.active_hands[grid_key] = {'db_row_id': row_id, 'missing_frames': 0}

            self.active_hands[grid_key]['missing_frames'] = 0 # Reset missing count
            cv2.rectangle(annotated_frame, (hx1, hy1), (hx2, hy2), (0, 165, 255), 3)

        # Cleanup lost hands
        keys_to_remove = []
        for key, data in self.active_hands.items():
            if key not in current_hand_keys:
                data['missing_frames'] += 1
                if data['missing_frames'] > 10: # Gone for ~0.3s
                    db_handler.end_hand_raise_event(data['db_row_id'])
                    keys_to_remove.append(key)
        
        for k in keys_to_remove: del self.active_hands[k]

        # Draw Persons
        if self.tables_area_zone:
            area_ppl = tracked_persons[self.tables_area_zone.trigger(detections=tracked_persons)]
            for box, tid in zip(area_ppl.xyxy, area_ppl.tracker_id):
                demo = self.demographics.analyze(annotated_frame, box, tid)
                for p in self.demographics.get_new_detections():
                    db_handler.update_customer_demographics(f"{self.session_id}_{p['id']}", p['gender'], p['age_group'])
                cv2.rectangle(annotated_frame, (int(box[0]), int(box[1])), (int(box[2]), int(box[3])), (255,0,255), 2)
                cv2.putText(annotated_frame, f"ID:{tid} {demo['gender']}/{demo['age_group']}", (int(box[0]), int(box[1])-10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,0,255), 2)

        return annotated_frame, kpis