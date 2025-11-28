# src/perception/money_logic.py

import cv2
import json
import numpy as np
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
import sys
import os

# Adjust import path to find db_handler
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

# Color for Money Bounding Box (e.g., Bright Cyan)
MONEY_COLOR = sv.Color(0, 255, 255)
MODEL_PATH = 'src/perception/banknotes.pt'

class MoneyProcessor:
    def __init__(self):
        print(f"Loading Money Model: {MODEL_PATH}...")
        self.model = YOLO(MODEL_PATH)
        self.tracker = sv.ByteTrack() # Simple tracker to keep IDs for money
        
        # Cooldown management
        self.last_alert_time = None
        self.alert_cooldown_seconds = 10  # Only alert once every 10 seconds

    async def process_frame(self, frame, manager):
        """
        Detects money, draws boxes, and sends alerts.
        Returns the annotated frame.
        """
        try:
            # 1. Detect
            results = self.model.predict(frame, verbose=False, conf=0.5)[0]
            detections = sv.Detections.from_ultralytics(results)
            
            # If nothing detected, return original frame
            if len(detections) == 0:
                return frame

            # 2. Track (Optional, helps visual stability)
            detections = self.tracker.update_with_detections(detections)

            # 3. Draw Bounding Boxes
            # Using Supervision's BoxAnnotator or custom OpenCV
            for box, class_id, tracker_id in zip(detections.xyxy, detections.class_id, detections.tracker_id):
                x1, y1, x2, y2 = map(int, box)
                
                # Get label name (e.g., "RM50")
                label_name = self.model.names[class_id]
                
                # Draw Box
                cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 255, 0), 2)
                
                # Draw Label
                label_text = f"Found: {label_name}"
                cv2.putText(frame, label_text, (x1, y1 - 10), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 0), 2)

            # 4. Alert Logic (Throttle alerts)
            should_alert = False
            now = datetime.now()
            
            if self.last_alert_time is None:
                should_alert = True
            else:
                elapsed = (now - self.last_alert_time).total_seconds()
                if elapsed > self.alert_cooldown_seconds:
                    should_alert = True

            if should_alert:
                # Pick the first detected item for the alert text
                detected_names = [self.model.names[i] for i in detections.class_id]
                unique_names = list(set(detected_names))
                payload = f"Unattended Banknotes Detected: {', '.join(unique_names)}"
                
                # Broadcast WebSocket Alert
                await manager.broadcast(json.dumps({
                    "event": "NEW_ALERT",
                    "payload": payload,
                    "type": "MONEY_DETECTED"
                }))
                
                # Log to Database
                db_handler.log_alert(alert_type="UNATTENDED_MONEY", full_description=payload)
                
                self.last_alert_time = now

        except Exception as e:
            print(f"Money detection error: {e}")
        
        return frame