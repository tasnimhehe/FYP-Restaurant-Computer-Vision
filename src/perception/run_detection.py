# src/perception/run_detection.py

import cv2
from ultralytics import YOLO
import sys
import os
import base64
import json
import asyncio
import time 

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
        
    ## KPI FIX: Create a mapping from singular model class names to plural KPI keys.
    # IMPORTANT: Adjust the keys ('occupied_table', etc.) to EXACTLY match your Roboflow class names!
    kpi_map = {
        'occupied_table': 'occupied_tables',
        'unoccupied_table': 'unoccupied_tables',
        'dirty_table': 'dirty_tables',
        'clean_table': 'clean_tables'
    }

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

        # Initialize the KPI dictionary for this frame
        kpis = {"occupied_tables": 0, "unoccupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}
        
        current_time = time.time()
        
        if results[0].boxes.id is not None:
            track_ids = results[0].boxes.id.int().cpu().tolist()
            class_ids = results[0].boxes.cls.int().cpu().tolist()
            boxes = results[0].boxes.xyxy.cpu().tolist()

            for track_id, cls_id, box in zip(track_ids, class_ids, boxes):
                class_name = class_map[cls_id] # This will be singular, e.g., 'occupied_table'
                customer_id = f"C{track_id}"

                ## KPI FIX: Use the kpi_map to find the correct counter to increment.
                if detection_mode == 'tables' and class_name in kpi_map:
                    kpi_key_to_update = kpi_map[class_name] # e.g., get 'occupied_tables'
                    kpis[kpi_key_to_update] += 1           # Increment the correct counter
                
                # Loitering logic remains the same
                if detection_mode == 'people_actions' and cls_id in people_classes_ids:
                    x1, y1, x2, y2 = box
                    if track_id not in tracked_objects:
                        db_handler.add_customer_if_not_exists(customer_id)
                        tracked_objects[track_id] = {"start_time": current_time, "last_seen": current_time, "is_loitering": False}
                    else:
                        tracked_objects[track_id]["last_seen"] = current_time

                    duration = tracked_objects[track_id]["last_seen"] - tracked_objects[track_id]["start_time"]
                    if duration > LOITERING_TIME_THRESHOLD and not tracked_objects[track_id]["is_loitering"]:
                        print(f"Suspicious Activity Detected: {customer_id} is loitering.")
                        db_handler.log_behavior(customer_id, "loitering")
                        tracked_objects[track_id]["is_loitering"] = True
                        
                    if tracked_objects[track_id]["is_loitering"]:
                        cv2.putText(annotated_frame, "LOITERING", (int(x1), int(y1) - 10), 
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)


        # Prepare and broadcast data
        _, buffer = cv2.imencode('.jpg', annotated_frame)
        jpg_as_text = base64.b64encode(buffer).decode('utf-8')
        data_to_send = {"image": f"data:image/jpeg;base64,{jpg_as_text}", "kpis": kpis}

        await manager.broadcast(json.dumps(data_to_send))

    cap.release()
    print(f"Finished processing video: {video_path}")
    if os.path.exists(video_path):
        os.remove(video_path)

    await manager.broadcast(json.dumps({"status": "finished"}))