# src/perception/queue_logic.py

import cv2
import numpy as np
import json
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
from shapely.geometry import Polygon, Point
from typing import Optional
import sys, os

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler
from src.perception.demographics import DemographicsAnalyzer
from src.perception.money_logic import MoneyProcessor

ZONE_COLORS = { "Queue Zone": sv.Color(255, 215, 0), "Staff Zone": sv.Color(0, 255, 0) }
PERSON_MODEL_PATH = 'yolov8n.pt'

class QueueProcessor:
    def __init__(self, video_fps, queue_zone: Optional[sv.PolygonZone], staff_zone: Optional[sv.PolygonZone], session_id: str):
        print("Loading Queue Processor Models...")
        self.model = YOLO(PERSON_MODEL_PATH)
        self.tracker = sv.ByteTrack(frame_rate=video_fps)
        self.queue_zone = queue_zone
        self.staff_zone = staff_zone
        self.session_id = session_id 
        self.demographics = DemographicsAnalyzer() 
        self.money_processor = MoneyProcessor()
        
        # State: {tracker_id: db_row_id}
        self.active_waiters_db_ids = {} 
        self.alerted_tracker_ids = set() # For 30s alert
        
        self.service_session = { 'active': False, 'start_time': None, 'customers_served_set': set() }
        self.session_cooldown_start = None 

    async def process_frame(self, annotated_frame, manager):
        kpis = {"queue_count": 0}
        annotated_frame = await self.money_processor.process_frame(annotated_frame, manager)

        if self.queue_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.queue_zone.polygon, ZONE_COLORS["Queue Zone"], thickness=2)
        if self.staff_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.staff_zone.polygon, ZONE_COLORS["Staff Zone"], thickness=2)

        if not self.queue_zone: return annotated_frame, kpis

        # Detect & Track
        results = self.model.predict(annotated_frame, classes=[0], verbose=False)[0] # 0 is person
        detections = sv.Detections.from_ultralytics(results)
        detections = detections[detections.confidence > 0.5]
        tracked = self.tracker.update_with_detections(detections)

        # Filter Zone
        mask = self.queue_zone.trigger(detections=tracked)
        dz = tracked[mask]
        kpis["queue_count"] = len(dz)

        # --- LOGIC: ENTER QUEUE ---
        for tid in dz.tracker_id:
            if tid not in self.active_waiters_db_ids:
                # New person entered queue -> Log Start Time
                unique_cid = f"{self.session_id}_{tid}"
                row_id = db_handler.start_queue_wait_event(unique_cid)
                self.active_waiters_db_ids[tid] = {"row_id": row_id, "start_ts": datetime.now()}

            # --- ALERT: > 30s Wait ---
            start_ts = self.active_waiters_db_ids[tid]["start_ts"]
            wait_duration = (datetime.now() - start_ts).total_seconds()
            
            if wait_duration > 30 and not self.service_session['active'] and tid not in self.alerted_tracker_ids:
                alert_payload = f"Customer (ID: {tid}) has waited > 30s!"
                await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload, "type": "QUEUE_WAIT"}))
                
                # Log the alert linked to the existing queue log
                db_handler.log_queue_long_wait_alert(self.active_waiters_db_ids[tid]["row_id"], tid, wait_duration)
                self.alerted_tracker_ids.add(tid)
            
            # Visual
            box_idx = list(tracked.tracker_id).index(tid)
            box = tracked.xyxy[box_idx]
            cv2.putText(annotated_frame, f"{int(wait_duration)}s", (int(box[0]), int(box[1]) - 10), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255) if wait_duration > 30 else (255, 255, 255), 2)

        # --- LOGIC: STAFF ARRIVES (Session Start) ---
        staff_present = False
        if self.staff_zone:
            for box in tracked.xyxy:
                cx, cy = int((box[0] + box[2]) / 2), int(box[3])
                if Polygon(self.staff_zone.polygon).contains(Point(cx, cy)):
                    staff_present = True; break

        if staff_present and not self.service_session['active']:
            self.service_session['active'] = True
            self.service_session['start_time'] = datetime.now()
            self.service_session['customers_served_set'] = set()
            self.session_cooldown_start = None
            
            await manager.broadcast(json.dumps({"event": "CLEAR_QUEUE_ALERTS"}))
            self.alerted_tracker_ids.clear()
            
            # *** KEY LOGIC CHANGE *** 
            # Staff Arrived -> Close all active queue logs (Record End Time)
            for tid, data in self.active_waiters_db_ids.items():
                db_handler.end_queue_wait_event(data["row_id"])
            self.active_waiters_db_ids.clear() 

        # Session End Logic (Unchanged from previous, handles service time logging)
        if self.service_session['active']:
            for tid in dz.tracker_id: self.service_session['customers_served_set'].add(tid)
            if kpis["queue_count"] == 0:
                if self.session_cooldown_start is None: self.session_cooldown_start = datetime.now()
                elif (datetime.now() - self.session_cooldown_start).total_seconds() > 1:
                    if len(self.service_session['customers_served_set']) > 0:
                        db_handler.log_service_time(
                            self.service_session['start_time'].strftime("%Y-%m-%d %H:%M:%S"),
                            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            len(self.service_session['customers_served_set'])
                        )
                    self.service_session = {'active': False, 'start_time': None, 'customers_served_set': set()}
                    self.session_cooldown_start = None
            else: self.session_cooldown_start = None

        # Draw Demographics
        for box, tid in zip(tracked.xyxy, tracked.tracker_id):
            x1, y1, x2, y2 = map(int, box)
            demo = self.demographics.analyze(annotated_frame, box, tid)
            for p in self.demographics.get_new_detections():
                db_handler.update_customer_demographics(f"{self.session_id}_{p['id']}", p['gender'], p['age_group'])
            
            label = f"ID:{tid} {demo['gender']}/{demo['age_group']}"
            box_color = (255, 0, 255)
            if self.staff_zone and Polygon(self.staff_zone.polygon).contains(Point((x1+x2)/2, y2)):
                label = "Staff"; box_color = (0, 255, 0)
            
            cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), box_color, 2)
            cv2.putText(annotated_frame, label, (x1, y1 - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, box_color, 2)

        return annotated_frame, kpis