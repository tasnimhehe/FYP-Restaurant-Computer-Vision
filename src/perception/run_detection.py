import cv2
import sys
import os
import base64
import json
import numpy as np
import supervision as sv

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler
from src.perception.queue_logic import QueueProcessor
from src.perception.table_logic import TableProcessor

RESIZE_WIDTH = 720
FRAME_SKIP = 3

async def run_tracking_on_video(video_path: str, detection_mode: str, preset_name: str, manager):
    try:
        video_info = sv.VideoInfo.from_video_path(video_path)
    except Exception as e:
        await manager.broadcast(json.dumps({"error": f"Could not get video info: {e}"}))
        return

    # --- ROI PROCESSING & SORTING ---
    resize_ratio = RESIZE_WIDTH / video_info.width
    resize_height = int(video_info.height * resize_ratio)

    all_rois_data = db_handler.get_rois_for_preset(preset_name)
    
    # We create buckets to hold specific zones
    queue_zone_poly = None
    staff_zone_poly = None
    tables_area_poly = None
    individual_table_zones = {}

    for roi_data in all_rois_data:
        coords = np.array(roi_data["coords"])
        
        # Rectangle conversion
        if roi_data.get("type") == "rectangle" and len(coords) == 2:
            x1, y1 = coords[0]
            x2, y2 = coords[1]
            full_coords = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]])
        else:
            full_coords = coords

        pixel_points = (full_coords * np.array([RESIZE_WIDTH, resize_height])).astype(int)
        zone = sv.PolygonZone(polygon=pixel_points)
        name = roi_data["name"]

        # SORTING LOGIC (Simulating your old manual key lookup)
        if name == "Queue Zone":
            queue_zone_poly = zone
        elif name == "Staff Zone":
            staff_zone_poly = zone
        elif name == "Tables Area":
            tables_area_poly = zone
        elif name.startswith("Table"):
            # This catches "Table 1", "Table 2", etc.
            individual_table_zones[name] = zone

    # --- PROCESSOR SELECTION ---
    processor = None
    try:
        if detection_mode == 'people_actions':
            # FOH Mode: Pass ONLY Queue and Staff. 
            # It DOES NOT receive the tables, so it cannot draw them.
            processor = QueueProcessor(
                video_fps=video_info.fps, 
                queue_zone=queue_zone_poly, 
                staff_zone=staff_zone_poly
            )
        
        elif detection_mode == 'tables':
            # Table Mode: Pass ONLY Tables and Area.
            # It DOES NOT receive Queue/Staff, so it cannot draw them.
            processor = TableProcessor(
                table_zones=individual_table_zones, 
                tables_area_zone=tables_area_poly
            )
            
        else:
            await manager.broadcast(json.dumps({"error": "Unknown detection mode"}))
            return
            
    except Exception as e:
        await manager.broadcast(json.dumps({"error": f"Failed to initialize models: {e}"}))
        return

    # --- MAIN LOOP ---
    frame_count = 0
    for frame in sv.get_video_frames_generator(video_path):
        frame_count += 1
        if frame_count % FRAME_SKIP != 0:
            continue

        annotated_frame = cv2.resize(frame, (RESIZE_WIDTH, resize_height))

        try:
            annotated_frame, kpis = await processor.process_frame(annotated_frame, manager)
        except Exception as e:
            print(f"Error during processing: {e}")
            break

        try:
            _, buffer = cv2.imencode('.jpg', annotated_frame)
            encoded = base64.b64encode(buffer).decode("utf-8")
            await manager.broadcast(json.dumps({"image": f"data:image/jpeg;base64,{encoded}", "kpis": kpis}))
        except Exception:
            break

    if os.path.exists(video_path):
        os.remove(video_path)
    try:
        await manager.broadcast(json.dumps({"status": "finished"}))
    except Exception:
        pass