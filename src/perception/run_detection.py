# src/perception/run_detection.py

import cv2
from ultralytics import YOLO
from ultralytics.utils.plotting import Annotator
import sys
import os
import base64
import json
import asyncio
import numpy as np
from shapely.geometry import Point, Polygon

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

# --- CONFIGURATION & MODEL LOADING ---
MODEL_PATH = 'src/perception/best.pt'
try:
    model = YOLO(MODEL_PATH)
    print("Perception model loaded successfully.")
except Exception as e:
    model = None
    print(f"CRITICAL ERROR: Could not load model. {e}")

# --- CORE PROCESSING FUNCTION ---
async def run_tracking_on_video(video_path: str, detection_mode: str, manager):
    if model is None: await manager.broadcast(json.dumps({"error": "Model not loaded."})); return
    
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened(): await manager.broadcast(json.dumps({"error": f"Could not open video: {video_path}"})); return

    all_rois_from_db = db_handler.get_rois()
    
    rois_to_use = []
    if detection_mode == 'people_actions':
        rois_to_use = [roi for roi in all_rois_from_db if 'queue' in roi['name'].lower()]
    elif detection_mode == 'tables':
        rois_to_use = [roi for roi in all_rois_from_db if 'table' in roi['name'].lower()]

    frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    polygons = {}
    for roi in rois_to_use:
        px, py, pw, ph = roi['coords']['x'], roi['coords']['y'], roi['coords']['width'], roi['coords']['height']
        abs_x1, abs_y1 = int(px * frame_width), int(py * frame_height)
        abs_x2, abs_y2 = int((px + pw) * frame_width), int((py + ph) * frame_height)
        
        # THIS IS THE FIX: Use abs_x2 and abs_y2, not x2 and y2
        polygons[roi['name']] = {
            'polygon': Polygon([(abs_x1, abs_y1), (abs_x2, abs_y1), (abs_x2, abs_y2), (abs_x1, abs_y2)]),
            'coords': (abs_x1, abs_y1, abs_x2, abs_y2)
        }

    class_map = model.names

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret: break

        annotated_frame = frame.copy()
        kpis = {"queue_count": 0, "occupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}

        for name, data in polygons.items():
            pts = np.array(data['polygon'].exterior.coords, np.int32).reshape((-1, 1, 2))
            color = (255, 215, 0) if 'queue' in name.lower() else (0, 255, 255)
            cv2.polylines(annotated_frame, [pts], isClosed=True, color=color, thickness=2)
            # Adjust text position for better visibility
            cv2.putText(annotated_frame, name, (pts[0][0][0] + 5, pts[0][0][1] + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
        
        if detection_mode == 'tables':
            table_classes_ids = [k for k, v in class_map.items() if v in ['occupied', 'unoccupied_clean', 'unoccupied_dirty']]
            
            for name, data in polygons.items():
                x1, y1, x2, y2 = data['coords']
                table_crop = frame[y1:y2, x1:x2]
                
                if table_crop.size == 0: continue

                results = model.predict(table_crop, classes=table_classes_ids, verbose=False)
                
                status_text = "Status: Undetermined"
                if len(results[0].boxes) > 0:
                    top_prediction_cls = results[0].boxes.cls[0].item()
                    status = class_map[top_prediction_cls]
                    status_text = f"Status: {status}"

                    if status == 'occupied': kpis['occupied_tables'] += 1
                    elif status == 'unoccupied_dirty': kpis['dirty_tables'] += 1
                    elif status == 'unoccupied_clean': kpis['clean_tables'] += 1
                
                cv2.putText(annotated_frame, status_text, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

        elif detection_mode == 'people_actions':
            people_classes_ids = [k for k, v in class_map.items() if v in ['customer', 'baby']]
            results = model.track(frame, persist=True, classes=people_classes_ids, verbose=False)

            annotator = Annotator(annotated_frame, line_width=2)
            if results[0].boxes.id is not None:
                boxes = results[0].boxes.xyxy.cpu()
                track_ids = results[0].boxes.id.int().cpu().tolist()
                clss = results[0].boxes.cls.int().cpu().tolist()
                
                for box, track_id, cls in zip(boxes, track_ids, clss):
                    label = f"id:{track_id} {class_map[cls]}"
                    annotator.box_label(box, label, color=(255, 0, 255))
                    
                    person_point = Point(int((box[0] + box[2]) / 2), int(box[3]))
                    if 'Queue Zone' in polygons and polygons['Queue Zone']['polygon'].contains(person_point):
                        kpis['queue_count'] += 1
            
            annotated_frame = annotator.result()

        _, buffer = cv2.imencode('.jpg', annotated_frame)
        jpg_as_text = base64.b64encode(buffer).decode('utf-8')
        data_to_send = {"image": f"data:image/jpeg;base64,{jpg_as_text}", "kpis": kpis}
        
        try:
            await manager.broadcast(json.dumps(data_to_send))
        except Exception: pass

    cap.release()
    if os.path.exists(video_path): os.remove(video_path)
    try:
        await manager.broadcast(json.dumps({"status": "finished"}))
    except Exception: pass