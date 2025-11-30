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
# --- 1. IMPORT HAND PROCESSOR ---
from src.perception.hand_logic import HandRaiseProcessor

# --- CONFIG ---
ZONE_COLORS = {
    "occupied": sv.Color(255, 0, 0),          # Red
    "unoccupied_dirty": sv.Color(255, 255, 0),# Yellow
    "unoccupied_clean": sv.Color(0, 255, 0),  # Green
    "tables_area": sv.Color(255, 165, 0)      # Orange
}

# Only load Table Status and Person models here
TABLE_STATUS_MODEL_PATH = 'src/perception/tablestatus.pt'
PERSON_MODEL_PATH = 'yolov8n.pt'

class TableProcessor:
    def __init__(self, video_fps, table_zones: Dict[str, sv.PolygonZone], tables_area_zone: Optional[sv.PolygonZone], session_id: str):
        print("Loading Table Processor Models...")
        self.table_status_model = YOLO(TABLE_STATUS_MODEL_PATH)
        self.person_model = YOLO(PERSON_MODEL_PATH)
        self.tracker = sv.ByteTrack(frame_rate=video_fps)
        
        self.table_zones = table_zones
        self.tables_area_zone = tables_area_zone
        self.session_id = session_id
        
        # Helpers
        self.demographics = DemographicsAnalyzer()
        self.money_processor = MoneyProcessor()
        # --- 2. INIT HAND PROCESSOR ---
        self.hand_processor = HandRaiseProcessor()
        
        self.last_known_table_statuses = {name: "unoccupied_clean" for name in self.table_zones.keys()}
        self.table_states = {name: {'status': 'unoccupied_clean', 'db_row_id': None} for name in self.table_zones.keys()}

    async def process_frame(self, annotated_frame, manager):
        kpis = {"occupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}

        # 1. RUN MONEY DETECTION
        annotated_frame = await self.money_processor.process_frame(annotated_frame, manager)

        # 2. RUN HAND RAISE DETECTION
        annotated_frame = await self.hand_processor.process_frame(annotated_frame, self.table_zones, manager)

        # 3. VISUALIZATION (Tables Area)
        if self.tables_area_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.tables_area_zone.polygon, ZONE_COLORS["tables_area"], thickness=2)
            x_min = int(np.min(self.tables_area_zone.polygon[:, 0]))
            y_min = int(np.min(self.tables_area_zone.polygon[:, 1]))
            text_y = max(20, y_min - 10)
            cv2.putText(annotated_frame, "Tables Area", (x_min, text_y), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 165, 255), 2)

        # 4. RUN TABLE/PERSON MODELS
        table_results = self.table_status_model.predict(annotated_frame, verbose=False)[0]
        table_surfaces = sv.Detections.from_ultralytics(table_results)

        person_cls = list(self.person_model.model.names.values()).index('person')
        person_results = self.person_model.predict(annotated_frame, classes=[person_cls], verbose=False)[0]
        persons = sv.Detections.from_ultralytics(person_results)
        persons = persons[persons.confidence > 0.5]
        tracked_persons = self.tracker.update_with_detections(persons)

        # 5. PROCESS INDIVIDUAL TABLES (Status)
        for name, zone in self.table_zones.items():
            new_status = "unoccupied_clean"
            poly = Polygon(zone.polygon)
            
            # Intersection Logic (Body Overlap)
            occupied = any(poly.intersects(shapely_box(*map(int, box))) for box in tracked_persons.xyxy)
            
            if occupied: 
                new_status = "occupied"
            else:
                surfaces = table_surfaces[zone.trigger(detections=table_surfaces)]
                if len(surfaces) > 0:
                    cls_id = surfaces.class_id[np.argmax(surfaces.confidence)]
                    new_status = 'unoccupied_dirty' if self.table_status_model.names[int(cls_id)] == 'dirty_table' else 'unoccupied_clean'
                else:
                    new_status = self.table_states[name]['status']

            # Change Detected? DB Logging & Alerts
            prev_state = self.table_states[name]
            if new_status != prev_state['status']:
                # 1. End previous event
                if prev_state['db_row_id']:
                    db_handler.end_table_status_event(prev_state['db_row_id'])
                
                # 2. Start new event
                new_row_id = db_handler.start_table_status_event(name, new_status)
                self.table_states[name] = {'status': new_status, 'db_row_id': new_row_id}

                # 3. TRIGGER DIRTY ALERT
                if new_status == 'unoccupied_dirty':
                    payload = f"Cleanup Required: {name} is Dirty."
                    await manager.broadcast(json.dumps({
                        "event": "NEW_ALERT",
                        "payload": payload,
                        "type": "TABLE_DIRTY"
                    }))
            
            # KPI
            if new_status == 'occupied': kpis['occupied_tables'] += 1
            elif new_status == 'unoccupied_dirty': kpis['dirty_tables'] += 1
            elif new_status == 'unoccupied_clean': kpis['clean_tables'] += 1
            
            # Draw Table
            color = ZONE_COLORS.get(new_status, sv.Color(255,255,255))
            annotated_frame = sv.draw_polygon(annotated_frame, zone.polygon, color, thickness=2)
            
            # Table Text Stacking
            x_min = int(np.min(zone.polygon[:, 0]))
            y_min = int(np.min(zone.polygon[:, 1]))
            line1, line2 = "", ""
            
            if new_status == 'occupied':
                line1 = f"{name} occupied"
                text_y1 = y_min - 10
            elif new_status == 'unoccupied_clean':
                line1 = f"{name} unoccupied"; line2 = "status: clean"
                text_y1 = y_min - 25; text_y2 = y_min - 10
            elif new_status == 'unoccupied_dirty':
                line1 = f"{name} unoccupied"; line2 = "status: dirty"
                text_y1 = y_min - 25; text_y2 = y_min - 10
            else:
                line1 = f"{name} {new_status}"; text_y1 = y_min - 10

            if text_y1 < 15: text_y1 = y_min + 20; text_y2 = y_min + 35

            cv2.putText(annotated_frame, line1, (x_min, text_y1), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
            if line2: cv2.putText(annotated_frame, line2, (x_min, text_y2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)

        # 6. DRAW PERSONS (Demographics)
        if self.tables_area_zone:
            area_ppl = tracked_persons[self.tables_area_zone.trigger(detections=tracked_persons)]
            for box, tid in zip(area_ppl.xyxy, area_ppl.tracker_id):
                demo = self.demographics.analyze(annotated_frame, box, tid)
                for p in self.demographics.get_new_detections():
                    db_handler.update_customer_demographics(f"{self.session_id}_{p['id']}", p['gender'], p['age_group'])
                
                label = f"ID:{tid} {demo['gender']}/{demo['age_group']}"
                cv2.rectangle(annotated_frame, (int(box[0]), int(box[1])), (int(box[2]), int(box[3])), (255,0,255), 2)
                cv2.putText(annotated_frame, label, (int(box[0]), int(box[1])-10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,0,255), 2)

        return annotated_frame, kpis