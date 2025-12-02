# src/perception/hand_logic.py

import cv2
import json
import numpy as np
import supervision as sv
from ultralytics import YOLO
from shapely.geometry import box as shapely_box
from typing import Dict
import sys
import os

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

# CONFIG
MODEL_PATH = 'src/perception/handraised.pt' 
HAND_COLOR = sv.Color(0, 165, 255) 

class HandRaiseProcessor:
    def __init__(self):
        print(f"Loading Hand Raise Model: {MODEL_PATH}...")
        try:
            self.model = YOLO(MODEL_PATH)
        except Exception as e:
            print(f"CRITICAL ERROR LOADING HAND MODEL: {e}")
            self.model = None

        # ByteTrack for Hands (Prevents re-alerting if hand moves slightly)
        self.tracker = sv.ByteTrack()

        # State: { tracker_id: {'db_row_id': 123, 'missing_frames': 0} }
        self.active_hands = {} 

    async def process_frame(self, frame, tracked_persons: sv.Detections, person_table_map: Dict, manager):
        if self.model is None: return frame

        try:
            # 1. Detect
            results = self.model.predict(frame, verbose=False, conf=0.15, classes=[0])[0] 
            detections = sv.Detections.from_ultralytics(results)

            # 2. Track (Assign stable IDs to hands)
            # This stops the "Re-alerting" when the hand shakes or moves
            detections = self.tracker.update_with_detections(detections)

            current_hand_ids = set()

            # 3. Process Tracked Hands
            # We iterate through zip(box, id) provided by supervision
            for hand_box, hand_id in zip(detections.xyxy, detections.tracker_id):
                hx1, hy1, hx2, hy2 = map(int, hand_box)
                hand_shapely = shapely_box(hx1, hy1, hx2, hy2)
                
                current_hand_ids.add(hand_id)

                # --- CHAINED LOGIC START (Who owns this hand?) ---
                owner_id = None
                owner_box = None
                
                for p_box, p_id in zip(tracked_persons.xyxy, tracked_persons.tracker_id):
                    px1, py1, px2, py2 = map(int, p_box)
                    person_shapely = shapely_box(px1, py1, px2, py2)
                    
                    if person_shapely.intersects(hand_shapely):
                        owner_id = p_id
                        owner_box = (px1, py1, px2, py2)
                        break
                
                valid_raise = False
                target_location = None

                if owner_id is not None:
                    # Height Check: Hand must be in Top 40% of person
                    p_height = owner_box[3] - owner_box[1]
                    torso_line = owner_box[1] + (p_height * 0.40)
                    
                    if hy1 < torso_line:
                        valid_raise = True
                        # Table Lookup
                        if owner_id in person_table_map:
                            target_location = person_table_map[owner_id]
                        else:
                            target_location = "Tables Area"
                # --- END CHAINED LOGIC ---

                if valid_raise:
                    # Visuals
                    cv2.rectangle(frame, (hx1, hy1), (hx2, hy2), (0, 165, 255), 2)
                    # Changed label as requested
                    cv2.putText(frame, "Hand Raised", (hx1, hy1 - 10), 
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 165, 255), 2)

                    # Manage Alerts using Tracker ID (Robust)
                    if hand_id not in self.active_hands:
                        payload = f"Assistance Required at {target_location}."
                        await manager.broadcast(json.dumps({
                            "event": "NEW_ALERT", "payload": payload, "type": "HAND_RAISE"
                        }))
                        row_id = db_handler.start_hand_raise_event(target_location)
                        self.active_hands[hand_id] = {'db_row_id': row_id, 'missing_frames': 0}
                    else:
                        # Hand is still up, reset missing counter
                        self.active_hands[hand_id]['missing_frames'] = 0

            # 4. Cleanup Old Alerts
            keys_to_remove = []
            for h_id, data in self.active_hands.items():
                if h_id not in current_hand_ids:
                    data['missing_frames'] += 1
                    # Wait 30 frames (approx 1s) before closing
                    # ByteTrack handles minor flickers, so this is for true disappearance
                    if data['missing_frames'] > 30: 
                        db_handler.end_hand_raise_event(data['db_row_id'])
                        keys_to_remove.append(h_id)
            
            for k in keys_to_remove: 
                del self.active_hands[k]

        except Exception as e:
            print(f"Hand Logic Error: {e}")

        return frame