import cv2
from ultralytics import YOLO
import sys
import os
import base64
import json
import asyncio
import numpy as np
from datetime import datetime
import supervision as sv
from shapely.geometry import Point, Polygon

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

# --- CONFIGURATION ---
CUSTOM_MODEL_PATH = 'src/perception/best.pt'
PERSON_MODEL_PATH = 'yolov8n.pt'
FRAME_SKIP = 1
RESIZE_WIDTH = 720

# --- MODEL LOADING ---
try:
    custom_model = YOLO(CUSTOM_MODEL_PATH)
    print("Custom model (best.pt) loaded successfully.")
except Exception as e:
    custom_model = None

try:
    yolo_person_model = YOLO(PERSON_MODEL_PATH)
    print("Official person model (yolov8n.pt) loaded successfully.")
except Exception as e:
    yolo_person_model = None

# --- CORE PROCESSING FUNCTION ---
async def run_tracking_on_video(video_path: str, detection_mode: str, preset_name: str, manager):
    if (detection_mode == 'people_actions' and yolo_person_model is None) or \
       (detection_mode == 'tables' and custom_model is None):
        await manager.broadcast(json.dumps({"error": "A required model is not loaded."}))
        return

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        await manager.broadcast(json.dumps({"error": f"Could not open video: {video_path}"}))
        return

    # --- Setup ---
    all_rois = db_handler.get_rois_for_preset(preset_name)
    orig_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    orig_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    resize_ratio = RESIZE_WIDTH / orig_width
    resize_height = int(orig_height * resize_ratio)

    polygons = {}
    for roi in all_rois:
        px, py, pw, ph = roi['coords']['x'], roi['coords']['y'], roi['coords']['width'], roi['coords']['height']
        x1, y1 = int(px * RESIZE_WIDTH), int(py * resize_height)
        x2, y2 = int((px + pw) * RESIZE_WIDTH), int((py + ph) * resize_height)
        polygons[roi['name']] = {'polygon': Polygon([(x1, y1), (x2, y1), (x2, y2), (x1, y2)]), 'coords': (x1, y1, x2, y2)}

    byte_tracker = sv.ByteTrack()
    tracked_customers = {}
    service_session = {'active': False, 'start_time': None, 'customers_served_set': set()}
    hand_raise_candidates = {}
    frame_count = 0

    # --- Main Loop ---
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret: break

        frame_count += 1
        if frame_count % FRAME_SKIP != 0: continue

        annotated_frame = cv2.resize(frame, (RESIZE_WIDTH, resize_height))
        kpis = {"queue_count": 0, "occupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}
        current_time = datetime.now()

        # --- FOH Detection Module (Unchanged) ---
        if detection_mode == 'people_actions':
            # This logic remains the same
            # ...
            queue_zone_poly = polygons.get('Queue Zone', {}).get('polygon')
            staff_zone_poly = polygons.get('Staff Zone', {}).get('polygon')
            if queue_zone_poly: cv2.polylines(annotated_frame, [np.array(queue_zone_poly.exterior.coords, np.int32)], True, (255, 215, 0), 2)
            if staff_zone_poly: cv2.polylines(annotated_frame, [np.array(staff_zone_poly.exterior.coords, np.int32)], True, (0, 255, 0), 2)
            person_class_id = list(yolo_person_model.model.names.keys())[list(yolo_person_model.model.names.values()).index('person')]
            results = yolo_person_model.predict(annotated_frame, classes=[person_class_id], verbose=False)[0]
            detections = sv.Detections.from_ultralytics(results)
            detections = detections[detections.confidence > 0.5]
            tracked_detections = byte_tracker.update_with_detections(detections)
            staff_present_in_zone = False
            current_tracked_ids = set()
            if tracked_detections.tracker_id is not None:
                for i in range(len(tracked_detections.tracker_id)):
                    box, tracker_id = tracked_detections.xyxy[i], tracked_detections.tracker_id[i]
                    current_tracked_ids.add(tracker_id)
                    x1, y1, x2, y2 = map(int, box)
                    if tracker_id not in tracked_customers: tracked_customers[tracker_id] = {'queue_entry_time': None, 'alerted': False}
                    center_point = Point(int((x1 + x2) / 2), y2)
                    is_in_queue = queue_zone_poly and queue_zone_poly.contains(center_point)
                    if is_in_queue:
                        kpis['queue_count'] += 1
                        if tracked_customers[tracker_id]['queue_entry_time'] is None: tracked_customers[tracker_id]['queue_entry_time'] = current_time
                        wait_time = (current_time - tracked_customers[tracker_id]['queue_entry_time']).total_seconds()
                        timer_text = f"{int(wait_time)}s"
                        text_color = (0, 0, 255) if wait_time > 30 else (255, 255, 255)
                        cv2.putText(annotated_frame, timer_text, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, text_color, 2)
                        if wait_time > 30 and not tracked_customers[tracker_id]['alerted'] and not service_session['active']:
                            alert_payload = f"Customer (ID: {tracker_id}) has been waiting for over 30 seconds!"
                            await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload}))
                            tracked_customers[tracker_id]['alerted'] = True
                    if staff_zone_poly and staff_zone_poly.contains(center_point): staff_present_in_zone = True
                    cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (255, 0, 255), 2)
                    cv2.putText(annotated_frame, f"ID: {tracker_id}", (x1, y1 - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255,0,255), 2)
            for tracker_id in list(tracked_customers.keys()):
                if tracker_id not in current_tracked_ids: del tracked_customers[tracker_id]
            if staff_present_in_zone and not service_session['active']:
                service_session.update({'active': True, 'start_time': current_time, 'customers_served_set': set()})
                await manager.broadcast(json.dumps({"event": "CLEAR_ALERTS"}))
            if service_session['active']:
                for tid in current_tracked_ids:
                    if tracked_customers.get(tid, {}).get('queue_entry_time') is not None: service_session['customers_served_set'].add(tid)
            if not staff_present_in_zone and kpis['queue_count'] == 0 and service_session['active']:
                db_handler.log_service_time(service_session['start_time'].strftime("%Y-%m-%d %H:%M:%S"), current_time.strftime("%Y-%m-%d %H:%M:%S"), len(service_session['customers_served_set']))
                service_session = {'active': False, 'start_time': None, 'customers_served_set': set()}

        # --- Table Detection Module (REVISED LOGIC) ---
        elif detection_mode == 'tables':
            tables_area_data = polygons.get('Tables Area')
            if tables_area_data:
                tables_area_poly = tables_area_data['polygon']
                x1_area, y1_area, x2_area, y2_area = map(int, tables_area_poly.bounds)
                cv2.polylines(annotated_frame, [np.array(tables_area_poly.exterior.coords, np.int32)], True, (255, 0, 0), 3)

                table_crop = frame[int(y1_area/resize_ratio):int(y2_area/resize_ratio), int(x1_area/resize_ratio):int(x2_area/resize_ratio)]
                
                if table_crop.size > 0:
                    # --- THE CHANGE: ONE PREDICTION FOR ALL RELEVANT CLASSES ---
                    relevant_classes = ['occupied', 'unoccupied_clean', 'unoccupied_dirty', 'hand_raised']
                    class_ids_to_detect = [k for k,v in custom_model.names.items() if v in relevant_classes]
                    
                    results = custom_model.predict(table_crop, classes=class_ids_to_detect, verbose=False)[0]
                    
                    current_hand_raises_in_frame = set()

                    for box, cls_id in zip(results.boxes.xyxy, results.boxes.cls):
                        status = custom_model.names[int(cls_id)]
                        b_x1, b_y1, b_x2, b_y2 = map(int, box)

                        # Map the coordinates from the crop back to the full annotated frame
                        draw_x1 = int(b_x1 * resize_ratio) + x1_area
                        draw_y1 = int(b_y1 * resize_ratio) + y1_area
                        draw_x2 = int(b_x2 * resize_ratio) + x1_area
                        draw_y2 = int(b_y2 * resize_ratio) + y1_area

                        if status in ['occupied', 'unoccupied_clean', 'unoccupied_dirty']:
                            # Handle table statuses
                            if status == 'occupied': kpis['occupied_tables'] += 1
                            elif status == 'unoccupied_dirty': kpis['dirty_tables'] += 1
                            elif status == 'unoccupied_clean': kpis['clean_tables'] += 1
                            cv2.rectangle(annotated_frame, (draw_x1, draw_y1), (draw_x2, draw_y2), (0, 255, 255), 2)
                            cv2.putText(annotated_frame, status, (draw_x1, draw_y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
                        
                        elif status == 'hand_raised':
                            # Handle hand-raise logic with persistence check
                            candidate_id = (draw_x1 // 20, draw_y1 // 20)
                            current_hand_raises_in_frame.add(candidate_id)

                            if candidate_id not in hand_raise_candidates:
                                hand_raise_candidates[candidate_id] = {"start_time": current_time, "alerted": False}
                            else:
                                duration = (current_time - hand_raise_candidates[candidate_id]["start_time"]).total_seconds()
                                if duration > 3 and not hand_raise_candidates[candidate_id]["alerted"]:
                                    alert_payload = "Assistance Required: Hand raised detected."
                                    await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload}))
                                    hand_raise_candidates[candidate_id]["alerted"] = True

                            cv2.rectangle(annotated_frame, (draw_x1, draw_y1), (draw_x2, draw_y2), (0, 165, 255), 3)
                            cv2.putText(annotated_frame, "Hand Raised", (draw_x1, draw_y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 165, 255), 2)
                    
                    # Clean up candidates that are no longer visible
                    for cid in list(hand_raise_candidates.keys()):
                        if cid not in current_hand_raises_in_frame:
                            del hand_raise_candidates[cid]

        # --- Final Broadcasting ---
        _, buffer = cv2.imencode('.jpg', annotated_frame)
        jpg_as_text = base64.b64encode(buffer).decode('utf-8')
        data_to_send = {"image": f"data:image/jpeg;base64,{jpg_as_text}", "kpis": kpis}
        
        try:
            await manager.broadcast(json.dumps(data_to_send))
        except Exception:
            break

    # --- Cleanup ---
    cap.release()
    if os.path.exists(video_path): os.remove(video_path)
    try:
        await manager.broadcast(json.dumps({"status": "finished"}))
    except Exception:
        pass