import cv2
import numpy as np
import json
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
from shapely.geometry import Polygon, Point, box as shapely_box
from typing import Optional
import sys, os

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler
from src.perception.demographics import DemographicsAnalyzer
from src.perception.money_logic import MoneyProcessor

ZONE_COLORS = { "Queue Zone": sv.Color(255, 215, 0), "Staff Zone": sv.Color(0, 255, 0) }
PERSON_MODEL_PATH = 'yolov8n.pt'
FRAME_SKIP = 3

class QueueProcessor:
    def __init__(self, video_fps, queue_zone: Optional[sv.PolygonZone], staff_zone: Optional[sv.PolygonZone], session_id: str):
        print("Loading Queue Processor Models...")
        self.model = YOLO(PERSON_MODEL_PATH)
        self.tracker = sv.ByteTrack(frame_rate=video_fps)
        
        # --- TIMING SYNC ---
        self.video_fps = video_fps
        self.video_cursor = 0.0 
        
        self.queue_zone = queue_zone
        self.staff_zone = staff_zone
        self.session_id = session_id 
        self.demographics = DemographicsAnalyzer() 
        self.money_processor = MoneyProcessor()
        
        self.active_waiters_db_ids = {} 
        self.alerted_tracker_ids = set() 
        self.service_session = { 'active': False, 'start_time': None, 'customers_served_set': set() }
        self.session_cooldown_start = None 

    async def process_frame(self, annotated_frame, manager):
        self.video_cursor += (FRAME_SKIP / self.video_fps)

        kpis = {"queue_count": 0}
        annotated_frame = await self.money_processor.process_frame(annotated_frame, manager)

        if self.queue_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.queue_zone.polygon, ZONE_COLORS["Queue Zone"], thickness=2)
            cv2.putText(annotated_frame, "Queue Zone", (int(np.min(self.queue_zone.polygon[:, 0])), int(np.min(self.queue_zone.polygon[:, 1])) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 215, 0), 2)

        if self.staff_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.staff_zone.polygon, ZONE_COLORS["Staff Zone"], thickness=2)
            cv2.putText(annotated_frame, "Staff Zone", (int(np.min(self.staff_zone.polygon[:, 0])), int(np.min(self.staff_zone.polygon[:, 1])) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        if not self.queue_zone: return annotated_frame, kpis

        results = self.model.predict(annotated_frame, classes=[0], verbose=False)[0]
        detections = sv.Detections.from_ultralytics(results)
        detections = detections[detections.confidence > 0.5]
        tracked = self.tracker.update_with_detections(detections)

        queue_people_ids = []
        staff_present = False
        queue_poly = Polygon(self.queue_zone.polygon)
        staff_poly = Polygon(self.staff_zone.polygon) if self.staff_zone else None

        for box, tid in zip(tracked.xyxy, tracked.tracker_id):
            x1, y1, x2, y2 = map(int, box)
            person_box = shapely_box(x1, y1, x2, y2)
            person_area = person_box.area
            
            if person_area <= 0: continue

            if (queue_poly.intersection(person_box).area / person_area) > 0.20:
                queue_people_ids.append(tid)

            if staff_poly and (staff_poly.intersection(person_box).area / person_area) > 0.20:
                staff_present = True

        kpis["queue_count"] = len(queue_people_ids)

        # --- QUEUE TIMING ---
        for i, tid in enumerate(queue_people_ids):
            if tid not in self.active_waiters_db_ids:
                unique_cid = f"{self.session_id}_{tid}"
                row_id = db_handler.start_queue_wait_event(unique_cid)
                self.active_waiters_db_ids[tid] = { "row_id": row_id, "enter_time": self.video_cursor }

            enter_time = self.active_waiters_db_ids[tid]["enter_time"]
            wait_duration = self.video_cursor - enter_time
            
            if wait_duration > 10 and not self.service_session['active'] and tid not in self.alerted_tracker_ids:
                alert_payload = f"Customer (ID: {tid}) has waited > 10s!"
                await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload, "type": "QUEUE_WAIT"}))
                db_handler.log_queue_long_wait_alert(self.active_waiters_db_ids[tid]["row_id"], tid, wait_duration)
                self.alerted_tracker_ids.add(tid)
            
            color = (0, 0, 255) if (wait_duration > 10 and not self.service_session['active']) else (255, 255, 255)
            if self.service_session['active']: color = (0, 255, 0) 

            try:
                idx = list(tracked.tracker_id).index(tid)
                box = tracked.xyxy[idx]
                cv2.putText(annotated_frame, f"{int(wait_duration)}s", (int(box[0]), int(box[1]) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
            except ValueError: pass

        # --- CLEANUP ---
        ids_to_remove = []
        for tid, data in self.active_waiters_db_ids.items():
            if tid not in queue_people_ids:
                db_handler.end_queue_wait_event(data["row_id"])
                ids_to_remove.append(tid)
        for tid in ids_to_remove: del self.active_waiters_db_ids[tid]

        # --- SESSION ---
        if staff_present and not self.service_session['active']:
            self.service_session['active'] = True
            self.service_session['start_time'] = datetime.now()
            self.service_session['customers_served_set'] = set()
            self.session_cooldown_start = None
            await manager.broadcast(json.dumps({"event": "CLEAR_QUEUE_ALERTS"}))
            self.alerted_tracker_ids.clear()

        if self.service_session['active']:
            for tid in queue_people_ids: self.service_session['customers_served_set'].add(tid)
            if kpis["queue_count"] == 0:
                if self.session_cooldown_start is None: self.session_cooldown_start = datetime.now()
                elif (datetime.now() - self.session_cooldown_start).total_seconds() > 1:
                    if len(self.service_session['customers_served_set']) > 0:
                        db_handler.log_service_time(self.service_session['start_time'].strftime("%Y-%m-%d %H:%M:%S"), datetime.now().strftime("%Y-%m-%d %H:%M:%S"), len(self.service_session['customers_served_set']))
                    self.service_session = {'active': False, 'start_time': None, 'customers_served_set': set()}
                    self.session_cooldown_start = None
            else: self.session_cooldown_start = None

        # Draw Persons
        for box, tid in zip(tracked.xyxy, tracked.tracker_id):
            x1, y1, x2, y2 = map(int, box)
            demo = self.demographics.analyze(annotated_frame, box, tid)
            for p in self.demographics.get_new_detections():
                db_handler.update_customer_demographics(f"{self.session_id}_{p['id']}", p['gender'], p['age_group'])
            
            label = f"ID:{tid} {demo['gender']}/{demo['age_group']}"
            box_color = (255, 0, 255)
            person_box = shapely_box(x1, y1, x2, y2)
            if self.staff_zone:
                s_inter = Polygon(self.staff_zone.polygon).intersection(person_box).area
                if (s_inter / person_box.area) > 0.20:
                    label = "Staff"; box_color = (0, 255, 0)
            
            cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), box_color, 2)
            cv2.putText(annotated_frame, label, (x1, y1 - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, box_color, 2)

        return annotated_frame, kpis