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
from shapely.geometry import Point

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler

# --- CONFIGURATION ---

# Define colors for zones and statuses
ZONE_COLORS = {
    "Queue Zone": sv.Color(255, 215, 0),      # Gold
    "Staff Zone": sv.Color(0, 255, 0),        # Green
    "Tables Area": sv.Color(255, 0, 0),       # Red
    "occupied": sv.Color(255, 0, 0),          # Red
    "unoccupied_dirty": sv.Color(255, 255, 0),# Yellow
    "unoccupied_clean": sv.Color(0, 255, 0)   # Green
}

CUSTOM_MODEL_PATH = 'src/perception/best.pt'
TABLE_STATUS_MODEL_PATH = 'src/perception/tablestatus.pt'
PERSON_MODEL_PATH = 'yolov8n.pt'
RESIZE_WIDTH = 720
FRAME_SKIP = 3

# --- MODEL LOADING ---
try:
    custom_model = YOLO(CUSTOM_MODEL_PATH)
    print("Custom model (best.pt) for hand-raises loaded successfully.")
except Exception as e:
    custom_model = None
try:
    table_status_model = YOLO(TABLE_STATUS_MODEL_PATH)
    print("Table status model (tablestatus.pt) loaded successfully.")
except Exception as e:
    table_status_model = None
try:
    yolo_person_model = YOLO(PERSON_MODEL_PATH)
    print("Official person model (yolov8n.pt) loaded successfully.")
except Exception as e:
    yolo_person_model = None

# --- HELPER CLASSES (Unchanged) ---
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

# --- CORE PROCESSING FUNCTION ---
async def run_tracking_on_video(video_path: str, detection_mode: str, preset_name: str, manager):
    if (detection_mode == 'people_actions' and yolo_person_model is None) or \
       (detection_mode == 'tables' and (custom_model is None or table_status_model is None or yolo_person_model is None)):
        await manager.broadcast(json.dumps({"error": "A required model is not loaded."}))
        return

    try:
        video_info = sv.VideoInfo.from_video_path(video_path)
    except Exception as e:
        await manager.broadcast(json.dumps({"error": f"Could not get video info: {e}"}))
        return

    # --- SETUP: Load all ROIs and process them based on their type ---
    all_rois_data = db_handler.get_rois_for_preset(preset_name)
    resize_ratio = RESIZE_WIDTH / video_info.width
    resize_height = int(video_info.height * resize_ratio)

    table_zones = {}
    other_zones = {}
    for roi_data in all_rois_data:
        coords = np.array(roi_data["coords"])
        
        # If the ROI is a rectangle (2 points), convert it to a 4-point polygon
        if roi_data.get("type") == "rectangle" and len(coords) == 2:
            x1, y1 = coords[0]
            x2, y2 = coords[1]
            # Define the four corners of the rectangle
            full_coords = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]])
        else: # Otherwise, assume it's already a polygon
            full_coords = coords

        # Convert fractional coordinates to pixel coordinates
        pixel_points = (full_coords * np.array([RESIZE_WIDTH, resize_height])).astype(int)
        zone = sv.PolygonZone(polygon=pixel_points)

        # Categorize the zones
        if roi_data["name"].lower().startswith("table"):
            table_zones[roi_data["name"]] = zone
        else:
            other_zones[roi_data["name"]] = zone

    # ByteTrack is still needed for the 'people_actions' mode
    byte_tracker = sv.ByteTrack(frame_rate=video_info.fps)

    # --- Session variables ---
    hand_raise_candidates = {}
    fps_timer = FPSBasedTimer(fps=video_info.fps)
    frame_count = 0
    last_known_table_statuses = {name: "unoccupied_clean" for name in table_zones.keys()}

    # --- MAIN LOOP ---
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
            tables_area_zone = other_zones.get('Tables Area')

            # Step 1: Run all detections ONCE for the entire frame
            table_results = table_status_model.predict(annotated_frame, verbose=False)[0]
            table_surface_detections = sv.Detections.from_ultralytics(table_results)

            person_class_id = list(yolo_person_model.model.names.keys())[list(yolo_person_model.model.names.values()).index('person')]
            person_results = yolo_person_model.predict(annotated_frame, classes=[person_class_id], verbose=False)[0]
            person_detections = sv.Detections.from_ultralytics(person_results)
            person_detections = person_detections[person_detections.confidence > 0.5]

            custom_model_names = {v: k for k, v in custom_model.names.items()}
            hand_raise_class_id = custom_model_names.get('hand_raised')
            hand_raise_detections = sv.Detections.empty()
            if hand_raise_class_id is not None:
                hand_raise_results = custom_model.predict(annotated_frame, classes=[hand_raise_class_id], verbose=False)[0]
                hand_raise_detections = sv.Detections.from_ultralytics(hand_raise_results)
            
            # Step 2: Loop through each STATIC table zone to determine its status
            current_statuses = {}
            for name, zone in table_zones.items():
                status = "unoccupied_clean"
                people_in_zone = person_detections[zone.trigger(detections=person_detections)]
                if len(people_in_zone) > 0:
                    status = "occupied"
                else:
                    surfaces_in_zone = table_surface_detections[zone.trigger(detections=table_surface_detections)]
                    if len(surfaces_in_zone) > 0:
                        top_detection_idx = np.argmax(surfaces_in_zone.confidence)
                        surface_class_id = surfaces_in_zone.class_id[top_detection_idx]
                        base_status = table_status_model.names[int(surface_class_id)]
                        status = 'unoccupied_dirty' if base_status == 'dirty_table' else 'unoccupied_clean'
                    else:
                        status = last_known_table_statuses.get(name, 'unoccupied_clean')
                
                current_statuses[name] = status
                last_known_table_statuses[name] = status

            # Step 3: Update KPIs and Annotate based on determined statuses
            for name, status in current_statuses.items():
                if status == 'occupied': kpis['occupied_tables'] += 1
                elif status == 'unoccupied_dirty': kpis['dirty_tables'] += 1
                elif status == 'unoccupied_clean': kpis['clean_tables'] += 1

                zone_to_draw = table_zones[name]
                color = ZONE_COLORS.get(status, sv.Color(255, 255, 255))
                annotated_frame = sv.draw_polygon(annotated_frame, zone_to_draw.polygon, color)
                
                label_anchor = sv.get_polygon_center(polygon=zone_to_draw.polygon)
                annotated_frame = sv.draw_text(
                    scene=annotated_frame, text=f"{name}: {status}", text_anchor=label_anchor,
                    background_color=color, text_color=sv.Color(0, 0, 0)
                )

            # Step 4: ANNOTATE PEOPLE
            if tables_area_zone:
                people_in_main_area = person_detections[tables_area_zone.trigger(detections=person_detections)]
                for box in people_in_main_area.xyxy:
                    x1, y1, x2, y2 = map(int, box)
                    cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (255, 0, 255), 2)
                    cv2.putText(annotated_frame, "Customer", (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 255), 2)

            # Step 5: Process hand raises
            for hand_box in hand_raise_detections.xyxy:
                hx1, hy1, hx2, hy2 = map(int, hand_box)
                hand_center = Point((hx1 + hx2) / 2, (hy1 + hy2) / 2)
                closest_table_name = None
                min_distance = float('inf')
                for name, status in current_statuses.items():
                    if status == 'occupied':
                        table_center = Point(sv.get_polygon_center(table_zones[name].polygon))
                        distance = hand_center.distance(table_center)
                        if distance < min_distance:
                            min_distance = distance
                            closest_table_name = name
                
                candidate_id = (hx1 // 20, hy1 // 20)
                if candidate_id not in hand_raise_candidates:
                    hand_raise_candidates[candidate_id] = {"start_time": datetime.now(), "alerted": False, "table_id": closest_table_name}
                
                duration = (datetime.now() - hand_raise_candidates[candidate_id]["start_time"]).total_seconds()
                if duration > 1 and not hand_raise_candidates[candidate_id]["alerted"]:
                    table_info = f"at {closest_table_name}" if closest_table_name is not None else "in the table area"
                    alert_payload = f"Assistance Required: Hand raised {table_info}."
                    await manager.broadcast(json.dumps({"event": "NEW_ALERT", "payload": alert_payload, "type": "HAND_RAISE"}))
                    hand_raise_candidates[candidate_id]["alerted"] = True
                cv2.rectangle(annotated_frame, (hx1, hy1), (hx2, hy2), (0, 165, 255), 3)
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
