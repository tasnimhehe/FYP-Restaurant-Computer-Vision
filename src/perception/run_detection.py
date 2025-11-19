import cv2
from ultralytics import YOLO
import sys
import os
import base64
import json
import asyncio
import numpy as np
from typing import Dict
from datetime import datetime
import supervision as sv
from shapely.geometry import Point, Polygon

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

# CONFIGURATION
CUSTOM_MODEL_PATH = 'src/perception/best.pt'
PERSON_MODEL_PATH = 'src/perception/yolov8n.pt'
RESIZE_WIDTH = 720
FRAME_SKIP = 5

# MODEL LOADING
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

# HELPER CLASS: FPS-Based Timer
class FPSBasedTimer:
    def __init__(self, fps: int):
        self.fps = max(1, fps)
        self.frame_id = 0
        self.tracker_id2start_frame: Dict[int, int] = {}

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

# CORE PROCESSING FUNCTION
async def run_tracking_on_video(video_path: str, detection_mode: str, preset_name: str, manager):
    if (detection_mode == 'people_actions' and yolo_person_model is None) or \
       (detection_mode == 'tables' and custom_model is None):
        await manager.broadcast(json.dumps({"error": "A required model is not loaded."}))
        return

    try:
        video_info = sv.VideoInfo.from_video_path(video_path)
    except Exception as e:
        await manager.broadcast(json.dumps({"error": f"Could not get video info: {e}"}))
        return

    # Setup
    all_rois = db_handler.get_rois_for_preset(preset_name)
    resize_ratio = RESIZE_WIDTH / video_info.width
    resize_height = int(video_info.height * resize_ratio)
    polygons = {}
    for roi in all_rois:
        coords_dict = roi['coords']
        px, py, pw, ph = coords_dict['x'], coords_dict['y'], coords_dict['width'], coords_dict['height']
        x1, y1 = int(px * RESIZE_WIDTH), int(py * resize_height)
        x2, y2 = int((px + pw) * RESIZE_WIDTH), int((py + ph) * resize_height)
        polygons[roi['name']] = {'polygon': Polygon([(x1, y1), (x2, y1), (x2, y2), (x1, y2)])}
    
    byte_tracker = sv.ByteTrack(frame_rate=video_info.fps)
    service_session = {'active': False, 'start_time': None, 'customers_served_set': set()}
    hand_raise_candidates = {}
    queue_zone_poly = polygons.get('Queue Zone', {}).get('polygon')
    queue_zone = sv.PolygonZone(polygon=np.array(queue_zone_poly.exterior.xy).T) if queue_zone_poly else None
    fps_timer = FPSBasedTimer(fps=video_info.fps)
    alerted_tracker_ids = set()
    frame_count = 0

    for frame in sv.get_video_frames_generator(video_path):
        frame_count += 1
        if frame_count % FRAME_SKIP != 0:
            continue

        annotated_frame = cv2.resize(frame, (RESIZE_WIDTH, resize_height))
        kpis = {"queue_count": 0, "occupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}

        if detection_mode == 'people_actions' and queue_zone:
            staff_zone_poly = polygons.get('Staff Zone', {}).get('polygon')
            cv2.polylines(annotated_frame, [np.array(queue_zone_poly.exterior.coords, np.int32)], True, (255, 215, 0), 2)
            if staff_zone_poly: cv2.polylines(annotated_frame, [np.array(staff_zone_poly.exterior.coords, np.int32)], True, (0, 255, 0), 2)
            
            person_class_id = list(yolo_person_model.model.names.keys())[list(yolo_person_model.model.names.values()).index('person')]
            results = yolo_person_model.predict(annotated_frame, classes=[person_class_id], verbose=False)[0]
            detections = sv.Detections.from_ultralytics(results)
            detections = detections[detections.confidence > 0.5]
            tracked_detections = byte_tracker.update_with_detections(detections)
            mask = queue_zone.trigger(detections=tracked_detections)
            detections_in_zone = tracked_detections[mask]
            kpis['queue_count'] = len(detections_in_zone)
            times_in_zone = fps_timer.tick(detections_in_zone)
            
            for i, tracker_id in enumerate(detections_in_zone.tracker_id):
                wait_time = times_in_zone[i]
                if wait_time > 30 and not service_session['active'] and tracker_id not in alerted_tracker_ids:
                    alert_payload = f"Customer (ID: {tracker_id}) has waited > 30s!"
                    await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload, "type": "QUEUE_WAIT"}))
                    # --- FIX --- Call the simplified log function
                    db_handler.log_alert(alert_type="LONG_WAIT", full_description=alert_payload)
                    alerted_tracker_ids.add(tracker_id)
            
            staff_present_in_zone = False
            if staff_zone_poly:
                for box in tracked_detections.xyxy:
                    if staff_zone_poly.contains(Point(int((box[0] + box[2]) / 2), box[3])):
                        staff_present_in_zone = True
                        break
            
            if staff_present_in_zone and not service_session['active']:
                service_session.update({'active': True, 'start_time': datetime.now(), 'customers_served_set': set()})
                await manager.broadcast(json.dumps({"event": "CLEAR_QUEUE_ALERTS"}))
                alerted_tracker_ids.clear()
            
            if service_session['active'] and kpis['queue_count'] == 0:
                if len(service_session['customers_served_set']) > 0:
                    db_handler.log_service_time(
                        service_session['start_time'].strftime("%Y-%m-%d %H:%M:%S"),
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        len(service_session['customers_served_set'])
                    )
                service_session = {'active': False, 'start_time': None, 'customers_served_set': set()}
            elif service_session['active']:
                for tid in detections_in_zone.tracker_id:
                    service_session['customers_served_set'].add(tid)
            
            for i, tracker_id in enumerate(detections_in_zone.tracker_id):
                box = detections_in_zone.xyxy[i]
                x1, y1, _, _ = map(int, box)
                cv2.putText(annotated_frame, f"{int(times_in_zone[i])}s", (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255) if times_in_zone[i] > 30 else (255, 255, 255), 2)
            for box, tracker_id in zip(tracked_detections.xyxy, tracked_detections.tracker_id):
                x1, y1, x2, y2 = map(int, box)
                cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (255, 0, 255), 2)
                cv2.putText(annotated_frame, f"ID: {tracker_id}", (x1, y1 - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255,0,255), 2)

        elif detection_mode == 'tables':
            tables_area_data = polygons.get('Tables Area')
            if tables_area_data:
                x1_area, y1_area, x2_area, y2_area = map(int, tables_area_data['polygon'].bounds)
                cv2.polylines(annotated_frame, [np.array(tables_area_data['polygon'].exterior.coords, np.int32)], True, (255, 0, 0), 3)
                table_crop = frame[int(y1_area/resize_ratio):int(y2_area/resize_ratio), int(x1_area/resize_ratio):int(x2_area/resize_ratio)]
                if table_crop.size > 0:
                    results = custom_model.predict(table_crop, classes=[k for k,v in custom_model.names.items() if v in ['occupied', 'unoccupied_clean', 'unoccupied_dirty', 'hand_raised']], verbose=False)[0]
                    current_hand_raises = set()
                    for box, cls_id in zip(results.boxes.xyxy, results.boxes.cls):
                        status = custom_model.names[int(cls_id)]
                        b_x1, b_y1, b_x2, b_y2 = map(int, box)
                        draw_x1, draw_y1 = int(b_x1*resize_ratio)+x1_area, int(b_y1*resize_ratio)+y1_area
                        draw_x2, draw_y2 = int(b_x2*resize_ratio)+x1_area, int(b_y2*resize_ratio)+y1_area
                        
                        if status == 'hand_raised':
                            candidate_id = (draw_x1 // 20, draw_y1 // 20)
                            current_hand_raises.add(candidate_id)
                            if candidate_id not in hand_raise_candidates:
                                hand_raise_candidates[candidate_id] = {"start_time": datetime.now(), "alerted": False}
                            else:
                                start_time = hand_raise_candidates[candidate_id]["start_time"]
                                duration = (datetime.now() - start_time).total_seconds()
                                if duration > 1 and not hand_raise_candidates[candidate_id]["alerted"]:
                                    alert_payload = "Assistance Required: Hand raised."
                                    await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload, "type": "HAND_RAISE"}))
                                    # --- FIX --- Call the simplified log function
                                    db_handler.log_alert(alert_type="HAND_RAISE", full_description=alert_payload)
                                    hand_raise_candidates[candidate_id]["alerted"] = True
                            cv2.rectangle(annotated_frame, (draw_x1, draw_y1), (draw_x2, draw_y2), (0, 165, 255), 3)
                            cv2.putText(annotated_frame, "Hand Raised", (draw_x1, draw_y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 165, 255), 2)
                        else:
                            if status == 'occupied': kpis['occupied_tables'] += 1
                            elif status == 'unoccupied_dirty': kpis['dirty_tables'] += 1
                            elif status == 'unoccupied_clean': kpis['clean_tables'] += 1
                            cv2.rectangle(annotated_frame, (draw_x1, draw_y1), (draw_x2, draw_y2), (0, 255, 255), 2)
                            cv2.putText(annotated_frame, status, (draw_x1, draw_y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
                    
                    for cid in list(hand_raise_candidates.keys()):
                        if cid not in current_hand_raises:
                            del hand_raise_candidates[cid]

        # Final Broadcasting
        try:
            _, buffer = cv2.imencode('.jpg', annotated_frame)
            jpg_as_text = base64.b64encode(buffer).decode('utf-8')
            data_to_send = {"image": f"data:image/jpeg;base64,{jpg_as_text}", "kpis": kpis}
            await manager.broadcast(json.dumps(data_to_send))
        except Exception:
            break

    # Cleanup
    if os.path.exists(video_path):
        os.remove(video_path)
    try:
        await manager.broadcast(json.dumps({"status": "finished"}))
    except Exception:
        pass
