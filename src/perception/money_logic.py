# src/perception/money_logic.py

import cv2
import json
import numpy as np
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
import sys
import os

# --- IMPORT DATABASE HANDLER ---
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

MONEY_COLOR = sv.Color(0, 255, 255) # Cyan
# MODEL_PATH = 'src/perception/banknotes-new.pt' 
MODEL_PATH = 'src/perception/money_final.pt' 

# --- CONFIGURATION ---
MAX_BOX_RATIO = 0.4

# --- SCREENSHOT DIRECTORY SETUP ---
SCREENSHOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'screenshots', 'money'))

if not os.path.exists(SCREENSHOT_DIR):
    try:
        os.makedirs(SCREENSHOT_DIR, exist_ok=True)
        print(f"[MoneyLogic] Created screenshot directory: {SCREENSHOT_DIR}")
    except Exception as e:
        print(f"[MoneyLogic] Error creating directory: {e}")

# --- NEW LABEL MAP (GENERIC CURRENCY NAMES) ---
LABEL_MAP = {
    # Malaysian Ringgit
    'RM1': 'MYR', 'RM10': 'MYR', 'RM100': 'MYR', 'RM20': 'MYR', 'RM5': 'MYR', 'RM50': 'MYR',
    # US Dollars
    '100Dollar': '$', '10Dollar': '$', '1Dollar': '$', '20Dollar': '$', '2Dollar': '$', '50Dollar': '$', '5Dollar': '$',
    # Philippine Peso
    'P100': 'PHP', 'P1000': 'PHP', 'P20': 'PHP', 'P200': 'PHP', 'P50': 'PHP', 'P500': 'PHP',
    # Generic
    'bank_notes': 'MYR'
}

class MoneyProcessor:
    def __init__(self):
        print(f"Loading Money Model: {MODEL_PATH}...")
        print(f"[MoneyLogic] Snapshot Save Path: {SCREENSHOT_DIR}")
        
        try:
            self.model = YOLO(MODEL_PATH)
        except Exception as e:
            print(f"[MoneyLogic] Error loading Money Model: {e}")
            self.model = None
            
        self.tracker = sv.ByteTrack() 
        
        # State Tracking
        self.active_event_id = None  # DB Row ID
        self.frames_without_money = 0
        self.cooldown_frames = 10 

    def get_currency_category(self, label_list):
        """
        Input: List of detected labels (e.g., ['MYR', 'PHP'])
        Output: 'MYR', 'PHP', 'DOLLAR', or 'MIXED'
        """
        has_myr = False
        has_php = False
        has_dollar = False

        for label in label_list:
            l_str = str(label)
            if "MYR" in l_str: has_myr = True
            elif "$" in l_str or "Dollar" in l_str: has_dollar = True
            elif "PHP" in l_str: has_php = True
        
        currencies = []
        if has_myr: currencies.append("MYR")
        if has_php: currencies.append("PHP")
        if has_dollar: currencies.append("DOLLAR")
        
        if len(currencies) == 1: return currencies[0]
        elif len(currencies) > 1: return "MIXED"
        else: return "MONEY"

    def save_snapshot(self, frame, prefix):
        """Saves frame to disk and returns filename."""
        try:
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            filename = f"{prefix}_{timestamp_str}.jpg"
            filepath = os.path.join(SCREENSHOT_DIR, filename)
            
            # Save the image
            cv2.imwrite(filepath, frame)
            print(f"[MoneyLogic] Snapshot saved: {filepath}")
            return filename
        except Exception as e:
            print(f"[MoneyLogic] Failed to save snapshot: {e}")
            return ""

    async def process_frame(self, frame, manager):
        if self.model is None: return frame
        
        try:
            # Lower confidence slightly to catch money from far away CCTV
            results = self.model.predict(frame, verbose=False, conf=0.4)[0]
            detections = sv.Detections.from_ultralytics(results)

            # --- START SIZE FILTERING LOGIC ---
            # 1. Calculate Frame Area
            h, w, _ = frame.shape
            frame_area = w * h
            
            # 2. Calculate Box Areas
            # xyxy format: [x1, y1, x2, y2] -> Width: (x2 - x1), Height: (y2 - y1)
            widths = detections.xyxy[:, 2] - detections.xyxy[:, 0]
            heights = detections.xyxy[:, 3] - detections.xyxy[:, 1]
            box_areas = widths * heights
            
            # 3. Create Filter Mask (True = Keep, False = Discard)
            # Keep if box_area / frame_area < 0.05
            size_mask = (box_areas / frame_area) < MAX_BOX_RATIO
            
            # 4. Apply Mask
            detections = detections[size_mask]
            # --- END SIZE FILTERING LOGIC ---

            current_frame_labels = []
            
            # Draw and Label
            if len(detections) > 0:
                detections = self.tracker.update_with_detections(detections)
                for box, class_id in zip(detections.xyxy, detections.class_id):
                    x1, y1, x2, y2 = map(int, box)
                    
                    # 1. Get raw class name from model (e.g., 'RM50', '100Dollar')
                    raw_name = self.model.names[class_id]
                    
                    # 2. Convert to Generic Label using LABEL_MAP (e.g., 'MYR', '$')
                    display_name = LABEL_MAP.get(raw_name, raw_name)
                    current_frame_labels.append(display_name)
                    
                    # 3. Draw Box (Cyan)
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 255, 0), 2)
                    
                    # 4. Label with Generic Name
                    (w, h), _ = cv2.getTextSize(display_name, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
                    cv2.rectangle(frame, (x1, y1 - 20), (x1 + w, y1), (255, 255, 0), -1)
                    cv2.putText(frame, display_name, (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
                
                self.frames_without_money = 0
            else:
                self.frames_without_money += 1

            # --- START EVENT LOGIC (SNAPSHOT 1) ---
            if len(current_frame_labels) > 0 and self.active_event_id is None:
                # 1. Determine Category (MYR, PHP, DOLLAR, or MIXED)
                money_type = self.get_currency_category(current_frame_labels)
                
                # 2. Take Snapshot 1 (Detection)
                snapshot_name = self.save_snapshot(frame, f"detected_{money_type}")

                # 3. Log Start to DB
                # 'unique_items' will now look like ['MYR'] or ['MYR', '$']
                unique_items = list(set(current_frame_labels))
                payload = f"{money_type} Detected: {', '.join(unique_items)}"
                
                await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": payload, "type": "MONEY_DETECTED"}))
                
                self.active_event_id = db_handler.start_unattended_money_event(money_type, ", ".join(unique_items), snapshot_name)

            # --- END EVENT LOGIC (SNAPSHOT 2) ---
            # If money is gone for X frames, close the database event and take removal snapshot
            if self.active_event_id is not None and self.frames_without_money > self.cooldown_frames:
                # 1. Take Snapshot 2 (Removal/Clean Table)
                snapshot_name = self.save_snapshot(frame, "removed_money")
                
                # 2. Update DB
                db_handler.end_unattended_money_event(self.active_event_id, snapshot_name)
                self.active_event_id = None

        except Exception as e:
            print(f"Money detection error: {e}")
        
        return frame