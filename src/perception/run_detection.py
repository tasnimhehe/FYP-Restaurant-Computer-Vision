# src/perception/run_detection.py

import cv2
from ultralytics import YOLO
import sys
import os
import base64
import json
import asyncio
import time # ## SUPERVISOR REQ: Import time for tracking duration

# Correctly add the project root to the Python path
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

# --- MODEL LOADING ---
MODEL_PATH = 'src/perception/best.pt'
try:
    model = YOLO(MODEL_PATH)
    print("Perception model loaded successfully.")
except Exception as e:
    model = None
    print(f"CRITICAL ERROR: Could not load model. {e}")

# --- CORE FUNCTION ---
async def run_tracking_on_video(video_path: str, detection_mode: str, manager):
    if model is None:
        await manager.broadcast(json.dumps({"error": "Model not loaded."}))
        return

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        await manager.broadcast(json.dumps({"error": f"Could not open video: {video_path}"}))
        return

    # --- Class Definitions ---
    classes_to_detect = []
    class_map = model.names
    people_classes_ids = [k for k, v in class_map.items() if 'male' in v or 'female' in v or 'customer' in v]
    table_classes_ids = [k for k, v in class_map.items() if 'table' in v]
    
    if detection_mode == 'people_actions':
        classes_to_detect = people_classes_ids
    elif detection_mode == 'tables':
        classes_to_detect = table_classes_ids
    
    ## SUPERVISOR REQ: Dictionary to track object states for behavior analysis
    tracked_objects = {}
    LOITERING_TIME_THRESHOLD = 10  # seconds
    
    frame_count = 0
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        frame_count += 1
        if frame_count % 3 != 0:
            continue

        results = model.track(frame, persist=True, classes=classes_to_detect)
        annotated_frame = results[0].plot()

        kpis = {"occupied_tables": 0, "unoccupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}
        
        current_time = time.time()
        
        if results[0].boxes.id is not None:
            track_ids = results[0].boxes.id.int().cpu().tolist()
            class_ids = results[0].boxes.cls.int().cpu().tolist()
            boxes = results[0].boxes.xyxy.cpu().tolist()

            for track_id, cls_id, box in zip(track_ids, class_ids, boxes):
                class_name = class_map[cls_id]
                customer_id = f"C{track_id}"

                # Update KPIs
                if 'table' in class_name and class_name in kpis:
                    kpis[class_name] += 1
                
                # ## SUPERVISOR REQ: Logic for Loitering Detection
                if cls_id in people_classes_ids:
                    # Get center point of the person's bounding box
                    x1, y1, x2, y2 = box
                    center_x = int((x1 + x2) / 2)
                    
                    if track_id not in tracked_objects:
                        # First time seeing this person
                        db_handler.add_customer_if_not_exists(customer_id)
                        tracked_objects[track_id] = {
                            "start_time": current_time,
                            "last_seen": current_time,
                            "is_loitering": False
                        }
                    else:
                        # Update last seen time
                        tracked_objects[track_id]["last_seen"] = current_time

                    # Check for loitering
                    duration = tracked_objects[track_id]["last_seen"] - tracked_objects[track_id]["start_time"]
                    if duration > LOITERING_TIME_THRESHOLD and not tracked_objects[track_id]["is_loitering"]:
                        print(f"Suspicious Activity Detected: {customer_id} is loitering.")
                        
                        # Save to database
                        db_handler.log_behavior(customer_id, "loitering")
                        
                        # Set flag to avoid repeated logging
                        tracked_objects[track_id]["is_loitering"] = True
                        
                    # If loitering, draw a warning on the frame
                    if tracked_objects[track_id]["is_loitering"]:
                        cv2.putText(annotated_frame, "LOITERING", (int(x1), int(y1) - 10), 
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)


        # --- Prepare Data for Frontend ---
        _, buffer = cv2.imencode('.jpg', annotated_frame)
        jpg_as_text = base64.b64encode(buffer).decode('utf-8')
        data_to_send = {"image": f"data:image/jpeg;base64,{jpg_as_text}", "kpis": kpis}

        await manager.broadcast(json.dumps(data_to_send))

    cap.release()
    print(f"Finished processing video: {video_path}")
    if os.path.exists(video_path):
        os.remove(video_path)
        print(f"Removed temporary video file: {video_path}")

    await manager.broadcast(json.dumps({"status": "finished"}))