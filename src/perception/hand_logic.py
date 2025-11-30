# src/perception/hand_logic.py

import cv2
import json
import numpy as np
import supervision as sv
from ultralytics import YOLO
from shapely.geometry import Point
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

        # State: { (grid_x, grid_y): {'db_row_id': 123, 'missing_frames': 0} }
        self.active_hands = {} 

    async def process_frame(self, frame, table_zones: Dict, manager):
        if self.model is None: return frame

        try:
            # 1. Detect (Class 0 is hand_raised)
            results = self.model.predict(frame, verbose=False, conf=0.15, classes=[0])[0] 
            detections = sv.Detections.from_ultralytics(results)

            current_hand_keys = set()

            # 2. Process Detections
            for box in detections.xyxy:
                hx1, hy1, hx2, hy2 = map(int, box)
                # Hand Center
                hand_center_shapely = Point((hx1 + hx2)/2, (hy1 + hy2)/2)
                
                # Grid Key for tracking
                grid_key = (hx1 // 100, hy1 // 100)
                current_hand_keys.add(grid_key)

                # Draw raw detection immediately (Visual Confirmation)
                cv2.rectangle(frame, (hx1, hy1), (hx2, hy2), (0, 165, 255), 2)

                # New Hand Logic
                if grid_key not in self.active_hands:
                    closest_loc = None
                    # Threshold: 300px radius
                    min_dist = 300.0 
                    
                    for name, zone in table_zones.items():
                        # Get Supervision Point
                        sv_center = sv.get_polygon_center(zone.polygon)
                        # Convert to Shapely Point manually using .x and .y
                        table_center_shapely = Point(sv_center.x, sv_center.y)
                        
                        # Calculate distance
                        dist = hand_center_shapely.distance(table_center_shapely)
                        
                        if dist < min_dist:
                            min_dist = dist
                            closest_loc = name
                    
                    # Alert if close enough
                    if closest_loc:
                        payload = f"Assistance Required at {closest_loc}."
                        
                        await manager.broadcast(json.dumps({
                            "event": "NEW_ALERT", 
                            "payload": payload, 
                            "type": "HAND_RAISE"
                        }))
                        
                        row_id = db_handler.start_hand_raise_event(closest_loc)
                        self.active_hands[grid_key] = {'db_row_id': row_id, 'missing_frames': 0, 'loc': closest_loc}
                    else:
                        cv2.putText(frame, "Hand (Far)", (hx1, hy1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 165, 255), 2)

                # Update existing hand
                else:
                    self.active_hands[grid_key]['missing_frames'] = 0 
                    loc = self.active_hands[grid_key].get('loc', 'Unknown')
                    cv2.putText(frame, f"Assistance: {loc}", (hx1, hy1 - 10), 
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 165, 255), 2)

            # 4. Cleanup
            keys_to_remove = []
            for key, data in self.active_hands.items():
                if key not in current_hand_keys:
                    data['missing_frames'] += 1
                    if data['missing_frames'] > 30: 
                        db_handler.end_hand_raise_event(data['db_row_id'])
                        keys_to_remove.append(key)
            
            for k in keys_to_remove: 
                del self.active_hands[k]

        except Exception as e:
            print(f"Hand Raise Error: {e}")

        return frame