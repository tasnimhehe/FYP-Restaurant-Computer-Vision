import cv2
import numpy as np
import json
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
from shapely.geometry import Polygon, Point
from typing import Optional

import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler
from src.perception.demographics import DemographicsAnalyzer

# --- CONFIG ---
ZONE_COLORS = {
    "Queue Zone": sv.Color(255, 215, 0),      # Gold
    "Staff Zone": sv.Color(0, 255, 0),        # Green
}
PERSON_MODEL_PATH = 'yolov8n.pt'
FRAME_SKIP = 3

class FPSBasedTimer:
    def __init__(self, fps: int):
        self.fps = max(1, fps)
        self.frame_id = 0
        self.tracker_id2start_frame = {}

    def tick(self, detections_in_zone: sv.Detections):
        self.frame_id += FRAME_SKIP
        times = []
        for tracker_id in detections_in_zone.tracker_id:
            if tracker_id not in self.tracker_id2start_frame:
                self.tracker_id2start_frame[tracker_id] = self.frame_id
        for tracker_id in detections_in_zone.tracker_id:
            start_frame = self.tracker_id2start_frame.get(tracker_id, self.frame_id)
            time_duration = (self.frame_id - start_frame) / self.fps
            times.append(time_duration)
        return np.array(times)

class QueueProcessor:
    def __init__(self, video_fps, queue_zone: Optional[sv.PolygonZone], staff_zone: Optional[sv.PolygonZone]):
        print("Loading Queue Processor Models...")
        self.model = YOLO(PERSON_MODEL_PATH)
        self.tracker = sv.ByteTrack(frame_rate=video_fps)
        self.fps_timer = FPSBasedTimer(fps=video_fps)
        self.queue_zone = queue_zone
        self.staff_zone = staff_zone
        self.demographics = DemographicsAnalyzer() 
        self.alerted_tracker_ids = set()
        
        # Session State
        self.service_session = {
            'active': False, 
            'start_time': None, 
            'customers_served_set': set()
        }
        # --- NEW: Cooldown to prevent double logging ---
        self.session_cooldown_start = None 

    async def process_frame(self, annotated_frame, manager):
        kpis = {"queue_count": 0}
        
        # 1. VISUALIZATION
        if self.queue_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.queue_zone.polygon, ZONE_COLORS["Queue Zone"], thickness=2)
            x_min = int(np.min(self.queue_zone.polygon[:, 0]))
            y_min = int(np.min(self.queue_zone.polygon[:, 1]))
            text_y = max(20, y_min - 10)
            cv2.putText(annotated_frame, "Queue Zone", (x_min, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 215, 0), 2)

        if self.staff_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.staff_zone.polygon, ZONE_COLORS["Staff Zone"], thickness=2)
            x_min = int(np.min(self.staff_zone.polygon[:, 0]))
            y_min = int(np.min(self.staff_zone.polygon[:, 1]))
            text_y = max(20, y_min - 10)
            cv2.putText(annotated_frame, "Staff Zone", (x_min, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        if not self.queue_zone:
            return annotated_frame, kpis

        # 2. DETECT
        person_class_id = list(self.model.model.names.keys())[list(self.model.model.names.values()).index('person')]
        results = self.model.predict(annotated_frame, classes=[person_class_id], verbose=False)[0]
        detections = sv.Detections.from_ultralytics(results)
        detections = detections[detections.confidence > 0.5]
        tracked = self.tracker.update_with_detections(detections)

        # 3. QUEUE LOGIC
        mask = self.queue_zone.trigger(detections=tracked)
        dz = tracked[mask]
        kpis["queue_count"] = len(dz)

        # 4. WAIT TIME LOGIC
        times = self.fps_timer.tick(dz)
        for i, tid in enumerate(dz.tracker_id):
            wait_time = times[i]
            if wait_time > 30 and not self.service_session['active'] and tid not in self.alerted_tracker_ids:
                alert_payload = f"Customer (ID: {tid}) has waited > 30s!"
                await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload, "type": "QUEUE_WAIT"}))
                db_handler.log_alert(alert_type="LONG_WAIT", full_description=alert_payload)
                self.alerted_tracker_ids.add(tid)
            
            box = dz.xyxy[i]
            x1, y1, _, _ = map(int, box)
            cv2.putText(annotated_frame, f"{int(wait_time)}s", (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255) if wait_time > 30 else (255, 255, 255), 2)

        # 5. STAFF LOGIC (SESSION MANAGEMENT)
        staff_present = False
        if self.staff_zone:
            for box in tracked.xyxy:
                cx, cy = int((box[0] + box[2]) / 2), int(box[3])
                if Polygon(self.staff_zone.polygon).contains(Point(cx, cy)):
                    staff_present = True
                    break

        # START SESSION
        if staff_present and not self.service_session['active']:
            self.service_session['active'] = True
            self.service_session['start_time'] = datetime.now()
            self.service_session['customers_served_set'] = set()
            self.session_cooldown_start = None # Reset cooldown
            await manager.broadcast(json.dumps({"event": "CLEAR_QUEUE_ALERTS"}))
            self.alerted_tracker_ids.clear()

        # DURING SESSION
        if self.service_session['active']:
            # Track customers who appeared during this session
            for tid in dz.tracker_id:
                self.service_session['customers_served_set'].add(tid)
                
            # END SESSION LOGIC (With Debounce)
            if kpis["queue_count"] == 0:
                # If queue is empty, start cooldown timer if not started
                if self.session_cooldown_start is None:
                    self.session_cooldown_start = datetime.now()
                else:
                    # Check if 3 seconds have passed since queue became empty
                    elapsed = (datetime.now() - self.session_cooldown_start).total_seconds()
                    if elapsed > 1:
                        # IT IS TRULY FINISHED. LOG IT.
                        if len(self.service_session['customers_served_set']) > 0:
                            db_handler.log_service_time(
                                self.service_session['start_time'].strftime("%Y-%m-%d %H:%M:%S"),
                                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                len(self.service_session['customers_served_set'])
                            )
                        # Reset
                        self.service_session = {'active': False, 'start_time': None, 'customers_served_set': set()}
                        self.session_cooldown_start = None
            else:
                # If queue count > 0, cancel any pending cooldown
                self.session_cooldown_start = None

        # 6. DRAW PERSONS
        for box, tid in zip(tracked.xyxy, tracked.tracker_id):
            x1, y1, x2, y2 = map(int, box)
            
            demo_data = self.demographics.analyze(annotated_frame, box, tid)
            new_peeps = self.demographics.get_new_detections()
            for p in new_peeps:
                db_handler.update_customer_demographics(p['id'], p['gender'], p['age_group'])
            
            gender_short = demo_data['gender'][0].upper() if demo_data['gender'] != "Unknown" else "?"
            age_short = "?"
            if demo_data['age_group'] == "Child": age_short = "C"
            elif demo_data['age_group'] == "Adult": age_short = "A"
            elif demo_data['age_group'] == "Senior": age_short = "S"
            
            demo_label = f"{gender_short}/{age_short}"
            cx, cy = int((x1 + x2) / 2), int(y2)
            label = f"ID:{tid} {demo_label}" 
            
            box_color = (255, 0, 255)
            if self.staff_zone and Polygon(self.staff_zone.polygon).contains(Point(cx, cy)):
                label = "Staff"
                box_color = (0, 255, 0)
            
            cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), box_color, 2)
            cv2.putText(annotated_frame, label, (x1, y1 - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, box_color, 2)

        return annotated_frame, kpis