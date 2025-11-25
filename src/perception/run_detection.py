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

# We define our colors using supervision's own Color class.
ZONE_COLORS = {
    "Queue Zone": sv.Color(255, 215, 0),   # Gold
    "Staff Zone": sv.Color(0, 255, 0),     # Green
    "Tables Area": sv.Color(255, 0, 0),    # Red
}

# CONFIGURATION
CUSTOM_MODEL_PATH = 'src/perception/best.pt'
PERSON_MODEL_PATH = 'yolov8n.pt'     # CHANGED
RESIZE_WIDTH = 720
FRAME_SKIP = 3                       # CHANGED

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

# HELPER CLASS: FPS-Based Timer (unchanged)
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

    # --- Setup - ROI handling updated for new list-of-points data ---
    all_rois = db_handler.get_rois_for_preset(preset_name)
    resize_ratio = RESIZE_WIDTH / video_info.width
    resize_height = int(video_info.height * resize_ratio)

    # NEW: Convert fractional points to pixel coordinates and build PolygonZone
    zones = {}
    for roi in all_rois:
        fractional_points = np.array(roi["coords"])
        pixel_points = (fractional_points * np.array([RESIZE_WIDTH, resize_height])).astype(int)
        zones[roi["name"]] = sv.PolygonZone(polygon=pixel_points)

    # NEW: Improve tracking persistence
    byte_tracker = sv.ByteTrack(frame_rate=video_info.fps, lost_track_buffer=150)

    # Original variables (unchanged)
    service_session = {'active': False, 'start_time': None, 'customers_served_set': set()}
    hand_raise_candidates = {}
    fps_timer = FPSBasedTimer(fps=video_info.fps)
    alerted_tracker_ids = set()
    frame_count = 0

    # MAIN LOOP
    for frame in sv.get_video_frames_generator(video_path):
        frame_count += 1
        if frame_count % FRAME_SKIP != 0:
            continue

        annotated_frame = cv2.resize(frame, (RESIZE_WIDTH, resize_height))
        kpis = {"queue_count": 0, "occupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}

        # ------------------------------------------------------------------------------------
        # PEOPLE / QUEUE DETECTION  (kept identical except for ROI + tracker changes above)
        # ------------------------------------------------------------------------------------
        if detection_mode == 'people_actions':
            queue_zone = zones.get("Queue Zone")
            staff_zone = zones.get("Staff Zone")
            if not queue_zone:
                continue

            # Draw zones
            annotated_frame = sv.draw_polygon(annotated_frame, queue_zone.polygon, ZONE_COLORS["Queue Zone"])
            if staff_zone:
                annotated_frame = sv.draw_polygon(annotated_frame, staff_zone.polygon, ZONE_COLORS["Staff Zone"])

            # Detect persons
            person_class_id = list(yolo_person_model.model.names.keys())[list(yolo_person_model.model.names.values()).index('person')]
            results = yolo_person_model.predict(annotated_frame, classes=[person_class_id], verbose=False)[0]
            detections = sv.Detections.from_ultralytics(results)
            detections = detections[detections.confidence > 0.5]
            tracked = byte_tracker.update_with_detections(detections)

            # Count queue persons
            mask = queue_zone.trigger(detections=tracked)
            dz = tracked[mask]
            kpis["queue_count"] = len(dz)

            # Wait-time logic (unchanged)
            times = fps_timer.tick(dz)
            for i, tid in enumerate(dz.tracker_id):
                wait_time = times[i]
                if wait_time > 30 and not service_session['active'] and tid not in alerted_tracker_ids:
                    alert_payload = f"Customer (ID: {tid}) has waited > 30s!"
                    await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload, "type": "QUEUE_WAIT"}))
                    db_handler.log_alert(alert_type="LONG_WAIT", full_description=alert_payload)
                    alerted_tracker_ids.add(tid)

            # Service session logic (unchanged)
            staff_present = False
            if staff_zone:
                for box in tracked.xyxy:
                    cx, cy = int((box[0] + box[2]) / 2), int(box[3])
                    if Polygon(staff_zone.polygon).contains(Point(cx, cy)):
                        staff_present = True
                        break

            if staff_present and not service_session['active']:
                service_session['active'] = True
                service_session['start_time'] = datetime.now()
                service_session['customers_served_set'] = set()
                await manager.broadcast(json.dumps({"event": "CLEAR_QUEUE_ALERTS"}))
                alerted_tracker_ids.clear()

            if service_session['active'] and kpis["queue_count"] == 0:
                if len(service_session['customers_served_set']) > 0:
                    db_handler.log_service_time(
                        service_session['start_time'].strftime("%Y-%m-%d %H:%M:%S"),
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        len(service_session['customers_served_set'])
                    )
                service_session = {'active': False, 'start_time': None, 'customers_served_set': set()}
            elif service_session['active']:
                for tid in dz.tracker_id:
                    service_session['customers_served_set'].add(tid)

            # Annotations
            # 1. Draw wait times for people in the queue (unchanged)
            for i, tid in enumerate(dz.tracker_id):
                box = dz.xyxy[i]
                x1, y1, _, _ = map(int, box)
                cv2.putText(
                    annotated_frame,
                    f"{int(times[i])}s",
                    (x1, y1 - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 0, 255) if times[i] > 30 else (255, 255, 255),
                    2
                )

            # 2. Draw IDs or "Staff" label
            for box, tid in zip(tracked.xyxy, tracked.tracker_id):
                x1, y1, x2, y2 = map(int, box)
                
                # Calculate the center of the person to check if they are in the zone
                cx, cy = int((x1 + x2) / 2), int(y2) # using bottom center is usually more accurate for feet/location
                
                label = f"ID: {tid}"
                box_color = (255, 0, 255) # Default Magenta

                # Check if this specific person is inside the Staff Zone
                if staff_zone:
                    is_staff = Polygon(staff_zone.polygon).contains(Point(cx, cy))
                    if is_staff:
                        label = "Staff"
                        box_color = (0, 255, 0) # Green for staff

                cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), box_color, 2)
                cv2.putText(annotated_frame, label, (x1, y1 - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, box_color, 2)

        # ------------------------------------------------------------------------------------
        # TABLE DETECTION (Updated to apply zone filtering correctly)
        # ------------------------------------------------------------------------------------
        elif detection_mode == 'tables':
            tables_area_zone = zones.get('Tables Area')
            if not tables_area_zone: continue

            annotated_frame = sv.draw_polygon(annotated_frame, tables_area_zone.polygon, ZONE_COLORS['Tables Area'])

            # --- THE CORRECT FIX: Create a direct name-to-ID mapping ---
            names_to_ids = {v: k for k, v in custom_model.names.items()}
            
            # Use the mapping to get the true class IDs. .get() is safe if a class is missing.
            customer_class_id = names_to_ids.get('customer')
            hand_raise_class_id = names_to_ids.get('hand_raised')
            table_class_ids = [
                names_to_ids.get('occupied'),
                names_to_ids.get('unoccupied_clean'),
                names_to_ids.get('unoccupied_dirty')
            ]
            # Filter out any classes that might not be in the model
            table_class_ids = [id for id in table_class_ids if id is not None]

            # Step 1: Detect all relevant objects in the entire frame
            all_relevant_ids = table_class_ids + [customer_class_id, hand_raise_class_id]
            all_relevant_ids = [id for id in all_relevant_ids if id is not None]

            results = custom_model.predict(annotated_frame, classes=all_relevant_ids, verbose=False)[0]
            all_detections = sv.Detections.from_ultralytics(results)

            # Step 2: Filter detections to ONLY what is inside the "Tables Area"
            mask = tables_area_zone.trigger(detections=all_detections)
            detections_in_zone = all_detections[mask]

            # Step 3: Separate detections by their TRUE class ID
            table_mask = np.isin(detections_in_zone.class_id, table_class_ids)
            table_detections = detections_in_zone[table_mask]
            
            customer_mask = detections_in_zone.class_id == customer_class_id
            customer_detections = detections_in_zone[customer_mask]

            hand_raise_mask = detections_in_zone.class_id == hand_raise_class_id
            potential_hand_raises = detections_in_zone[hand_raise_mask]

            # Step 4: Validate hand-raises by checking for overlap with customers
            valid_hand_raise_detections = sv.Detections.empty()
            if len(potential_hand_raises) > 0 and len(customer_detections) > 0:
                iou_matrix = sv.box_iou_batch(potential_hand_raises.xyxy, customer_detections.xyxy)
                valid_hand_indices = np.any(iou_matrix > 0, axis=1)
                valid_hand_raise_detections = potential_hand_raises[valid_hand_indices]

            # Step 5: Track the tables to give them stable IDs
            tracked_tables = byte_tracker.update_with_detections(table_detections)

            # Step 6: Process and annotate each tracked table
            if tracked_tables.tracker_id is not None:
                for box, class_id, tracker_id in zip(tracked_tables.xyxy, tracked_tables.class_id, tracked_tables.tracker_id):
                    x1, y1, x2, y2 = map(int, box)
                    status = custom_model.names[int(class_id)]
                    if status == 'occupied': kpis['occupied_tables'] += 1
                    elif status == 'unoccupied_dirty': kpis['dirty_tables'] += 1
                    elif status == 'unoccupied_clean': kpis['clean_tables'] += 1
                    cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (0, 255, 255), 2)
                    cv2.putText(annotated_frame, f"Table #{tracker_id} ({status})", (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)

            # Step 7: Process only the VALID hand raises and associate them with the nearest table
            for hand_box in valid_hand_raise_detections.xyxy:
                hx1, hy1, hx2, hy2 = map(int, hand_box)
                hand_center = Point((hx1 + hx2) / 2, (hy1 + hy2) / 2)

                closest_table_id = None
                min_distance = float('inf')
                if tracked_tables.tracker_id is not None and len(tracked_tables.tracker_id) > 0:
                    for i in range(len(tracked_tables.tracker_id)):
                        table_box, table_id = tracked_tables.xyxy[i], tracked_tables.tracker_id[i]
                        table_center = Point((table_box[0] + table_box[2]) / 2, (table_box[1] + table_box[3]) / 2)
                        distance = hand_center.distance(table_center)
                        if distance < min_distance:
                            min_distance = distance
                            closest_table_id = table_id
                
                candidate_id = (hx1 // 20, hy1 // 20)
                if candidate_id not in hand_raise_candidates:
                    hand_raise_candidates[candidate_id] = {"start_time": datetime.now(), "alerted": False, "table_id": closest_table_id}
                
                duration = (datetime.now() - hand_raise_candidates[candidate_id]["start_time"]).total_seconds()
                if duration > 1 and not hand_raise_candidates[candidate_id]["alerted"]:
                    table_info = f"near Table #{closest_table_id}" if closest_table_id is not None else "in the table area"
                    alert_payload = f"Assistance Required: Hand raised {table_info}."
                    await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload, "type": "HAND_RAISE"}))
                    # db_handler.log_alert(alert_type="HAND_RAISE", full_description=alert_payload)
                    hand_raise_candidates[candidate_id]["alerted"] = True

                cv2.rectangle(annotated_frame, (hx1, hy1), (hx2, hy2), (0, 165, 255), 3)

            # Cleanup for hand-raise candidates that are no longer visible
            current_hand_raises_positions = {(int(box[0]) // 20, int(box[1]) // 20) for box in valid_hand_raise_detections.xyxy}
            for cid in list(hand_raise_candidates.keys()):
                if cid not in current_hand_raises_positions:
                    del hand_raise_candidates[cid]
        # ------------------------------------------------------------------------------------
        # FRAME ENCODING AND BROADCAST (unchanged)
        # ------------------------------------------------------------------------------------
        try:
            _, buffer = cv2.imencode('.jpg', annotated_frame)
            encoded = base64.b64encode(buffer).decode("utf-8")
            await manager.broadcast(json.dumps({"image": f"data:image/jpeg;base64,{encoded}", "kpis": kpis}))
        except Exception:
            break

    # Cleanup (unchanged)
    if os.path.exists(video_path):
        os.remove(video_path)
    try:
        await manager.broadcast(json.dumps({"status": "finished"}))
    except Exception:
        pass
