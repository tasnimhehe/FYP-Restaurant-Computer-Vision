import cv2
import json
import numpy as np
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
import sys
import os

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

MONEY_COLOR = sv.Color(0, 255, 255) # Cyan
MODEL_PATH = 'src/perception/banknotes2.pt' # NEW MODEL

# Map raw model class names to nice display strings
LABEL_MAP = {
    # US Dollars
    '100Dollar': '$100', '10Dollar': '$10', '1Dollar': '$1', 
    '20Dollar': '$20', '2Dollar': '$2', '50Dollar': '$50', '5Dollar': '$5',
    
    # Philippine Pesos
    'P100': 'PHP 100', 'P1000': 'PHP 1000', 'P20': 'PHP 20', 
    'P200': 'PHP 200', 'P50': 'PHP 50', 'P500': 'PHP 500', 
    
    # Malaysian Ringgit (NEW)
    'RM1': 'MYR 1', 'RM10': 'MYR 10', 'RM100': 'MYR 100', 
    'RM20': 'MYR 20', 'RM5': 'MYR 5', 'RM50': 'MYR 50',
    
    # Generic
    'bank_notes': 'Money'
}

class MoneyProcessor:
    def __init__(self):
        print(f"Loading Money Model: {MODEL_PATH}...")
        self.model = YOLO(MODEL_PATH)
        self.tracker = sv.ByteTrack() 
        
        # State Tracking
        self.active_event_id = None  # DB Row ID
        self.frames_without_money = 0
        self.cooldown_frames = 10 # Buffer to prevent flickering

    async def process_frame(self, frame, manager):
        try:
            # Lower confidence slightly to catch money from far away CCTV
            results = self.model.predict(frame, verbose=False, conf=0.4)[0]
            detections = sv.Detections.from_ultralytics(results)

            current_frame_labels = []
            
            # Draw and Label
            if len(detections) > 0:
                detections = self.tracker.update_with_detections(detections)
                for box, class_id in zip(detections.xyxy, detections.class_id):
                    x1, y1, x2, y2 = map(int, box)
                    
                    raw_name = self.model.names[class_id]
                    display_name = LABEL_MAP.get(raw_name, raw_name)
                    current_frame_labels.append(display_name)
                    
                    # Draw Box (Cyan)
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 255, 0), 2)
                    # Draw Label (Black text on Cyan bg for readability)
                    (w, h), _ = cv2.getTextSize(display_name, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
                    cv2.rectangle(frame, (x1, y1 - 20), (x1 + w, y1), (255, 255, 0), -1)
                    cv2.putText(frame, display_name, (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
                
                self.frames_without_money = 0
            else:
                self.frames_without_money += 1

            # --- START EVENT LOGIC ---
            if len(current_frame_labels) > 0 and self.active_event_id is None:
                # 1. Determine Type for Database
                detected_str = " ".join(current_frame_labels)
                money_type = "MIXED"
                
                # Check for currency symbols in the mapped labels
                if "MYR" in detected_str: money_type = "MYR"
                elif "$" in detected_str and "PHP" not in detected_str: money_type = "DOLLAR"
                elif "PHP" in detected_str and "$" not in detected_str: money_type = "PESO"

                # 2. Log Start to DB (Returns ID) and Alert
                unique_items = list(set(current_frame_labels))
                payload = f"Money Detected: {', '.join(unique_items)}"
                
                await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": payload, "type": "MONEY_DETECTED"}))
                
                self.active_event_id = db_handler.start_unattended_money_event(money_type, ", ".join(unique_items))

            # --- END EVENT LOGIC ---
            # If money is gone for X frames, close the database event
            if self.active_event_id is not None and self.frames_without_money > self.cooldown_frames:
                db_handler.end_unattended_money_event(self.active_event_id)
                self.active_event_id = None

        except Exception as e:
            print(f"Money detection error: {e}")
        
        return frame