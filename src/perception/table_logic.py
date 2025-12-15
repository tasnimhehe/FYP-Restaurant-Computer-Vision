import cv2
import numpy as np
import json
import supervision as sv
from ultralytics import YOLO
from datetime import datetime
from shapely.geometry import Point, Polygon, box as shapely_box 
from typing import Dict, Optional
import sys, os

sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
from src.database import handler as db_handler
from src.perception.demographics import DemographicsAnalyzer
from src.perception.hand_logic import HandRaiseProcessor

# --- CONFIG ---
ZONE_COLORS = {
    "occupied": sv.Color(255, 0, 0),          
    "unoccupied_dirty": sv.Color(255, 255, 0),
    "unoccupied_clean": sv.Color(0, 255, 0),  
    "tables_area": sv.Color(255, 165, 0)      
}

TABLE_STATUS_MODEL_PATH = 'src/perception/tablestatus2.pt'
PERSON_MODEL_PATH = 'yolov8n.pt'
FRAME_SKIP = 5 

class TableProcessor:
    def __init__(self, video_fps, table_zones: Dict[str, sv.PolygonZone], tables_area_zone: Optional[sv.PolygonZone], session_id: str):
        print("Loading Table Processor Models...")
        self.table_status_model = YOLO(TABLE_STATUS_MODEL_PATH)
        self.person_model = YOLO(PERSON_MODEL_PATH)
        self.tracker = sv.ByteTrack(frame_rate=video_fps)
        
        self.table_zones = table_zones
        self.tables_area_zone = tables_area_zone
        self.session_id = session_id
        
        self.demographics = DemographicsAnalyzer()
        self.hand_processor = HandRaiseProcessor()
        
        self.video_fps = video_fps
        self.video_cursor = 0.0

        # State Tracking per Table
        self.table_states = {
            name: {
                'status': 'unoccupied_clean', 
                'db_row_id': None,
                'overlap_duration': 0.0,
                'leave_duration': 0.0,
                'was_occupied': False,
                'occupancy_start_time': None,
                'status_before_occupancy': 'unoccupied_clean' # Restored for Cleaner Logic
            } 
            for name in self.table_zones.keys()
        }

    async def process_frame(self, annotated_frame, manager):
        self.video_cursor += (FRAME_SKIP / self.video_fps)
        kpis = {"occupied_tables": 0, "dirty_tables": 0, "clean_tables": 0}

        if self.tables_area_zone:
            annotated_frame = sv.draw_polygon(annotated_frame, self.tables_area_zone.polygon, ZONE_COLORS["tables_area"], thickness=2)
            cv2.putText(annotated_frame, "Tables Area", (int(np.min(self.tables_area_zone.polygon[:, 0])), int(np.min(self.tables_area_zone.polygon[:, 1])) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 165, 255), 2)

        # 2. RUN MODELS
        table_results = self.table_status_model.predict(annotated_frame, verbose=False, conf=0.15)[0]
        table_surfaces = sv.Detections.from_ultralytics(table_results)

        person_cls = list(self.person_model.model.names.values()).index('person')
        person_results = self.person_model.predict(annotated_frame, classes=[person_cls], verbose=False)[0]
        persons = sv.Detections.from_ultralytics(person_results)
        persons = persons[persons.confidence > 0.5]
        tracked_persons = self.tracker.update_with_detections(persons)

        person_id_to_table = {} 

        # 3. PROCESS INDIVIDUAL TABLES
        for name, zone in self.table_zones.items():
            state_data = self.table_states[name]
            current_status = state_data['status']
            
            # --- 1. RUN AI CHECK FIRST (We need this for exit logic) ---
            surfaces_in_zone = table_surfaces[zone.trigger(detections=table_surfaces)]
            ai_sees_clean = False
            ai_sees_dirty = False
            
            if len(surfaces_in_zone) > 0:
                for cls_id in surfaces_in_zone.class_id:
                    class_name = self.table_status_model.names[int(cls_id)] 
                    if class_name in ['1', 'dirty', 'dirty_table']: ai_sees_dirty = True
                    elif class_name in ['0', 'clean', 'clean_table']: ai_sees_clean = True

            # --- 2. CHECK PHYSICAL PRESENCE ---
            table_poly = Polygon(zone.polygon)
            is_physically_present = False
            
            overlap_threshold = 0.01 if current_status == 'occupied' else 0.15

            for box, tid in zip(tracked_persons.xyxy, tracked_persons.tracker_id):
                x1, y1, x2, y2 = map(int, box)
                person_box = shapely_box(x1, y1, x2, y2)
                person_area = person_box.area
                if person_area > 0 and (table_poly.intersection(person_box).area / person_area) > overlap_threshold:
                    is_physically_present = True
                    person_id_to_table[tid] = name
            
            # --- 3. TIMERS ---
            if is_physically_present:
                state_data['overlap_duration'] += (FRAME_SKIP / self.video_fps)
                state_data['leave_duration'] = 0.0 
            else:
                state_data['overlap_duration'] = 0.0
                if current_status == 'occupied':
                    state_data['leave_duration'] += (FRAME_SKIP / self.video_fps)

            # --- 4. STATE MACHINE ---
            next_status = current_status

            # CASE 1: Occupied
            if current_status == 'occupied':
                if not is_physically_present:
                    # CHECK LEAVE BUFFER (2.0 Seconds)
                    if state_data['leave_duration'] > 2.0:
                        
                        # === CLEANER LOGIC START ===
                        # If it was dirty BEFORE they sat down, they might be a cleaner.
                        if state_data['status_before_occupancy'] == 'unoccupied_dirty':
                            # Check AI: Did they actually clean it?
                            if ai_sees_dirty:
                                next_status = 'unoccupied_dirty' # Failed to clean / Still dirty
                            else:
                                # AI sees clean (or nothing), so assume cleaned.
                                next_status = 'unoccupied_clean'
                                state_data['was_occupied'] = False # Reset occupancy flag (don't alert)
                        else:
                            # It was Clean/Unknown before -> Real Customer -> Force Dirty
                            next_status = 'unoccupied_dirty'
                        # === CLEANER LOGIC END ===
                        
                    else:
                        next_status = 'occupied' # Buffer not expired
                else:
                    next_status = 'occupied'
                    state_data['was_occupied'] = True 

            # CASE 2: Unoccupied
            else:
                if state_data['overlap_duration'] > 3.0:
                    # Capture status BEFORE they sit down
                    state_data['status_before_occupancy'] = current_status
                    next_status = 'occupied'
                else:
                    # Normal Empty Table Logic
                    if current_status == 'unoccupied_clean':
                        if ai_sees_dirty: next_status = 'unoccupied_dirty'
                        
                    elif current_status == 'unoccupied_dirty':
                        # Auto-Clean check if nobody is sitting
                        if ai_sees_clean and not ai_sees_dirty: 
                            next_status = 'unoccupied_clean'
                            state_data['was_occupied'] = False 

            # --- 5. APPLY CHANGES ---
            if next_status != current_status:
                if state_data['db_row_id']:
                    db_handler.end_table_status_event(state_data['db_row_id'])
                
                new_row_id = db_handler.start_table_status_event(name, next_status)
                self.table_states[name]['status'] = next_status
                self.table_states[name]['db_row_id'] = new_row_id

                # Alert Logic
                if next_status == 'unoccupied_dirty' and state_data['was_occupied']:
                     # Double check: Don't alert if we just transitioned from a failed cleaning attempt? 
                     # No, if it's still dirty, alert.
                    payload = f"Cleanup Required: {name} is Dirty."
                    await manager.broadcast(json.dumps({
                        "event": "NEW_ALERT",
                        "payload": payload,
                        "type": "TABLE_DIRTY"
                    }))
                
                # Timer Logic
                if next_status == 'occupied':
                    state_data['occupancy_start_time'] = datetime.now()
                elif current_status == 'occupied':
                    state_data['occupancy_start_time'] = None

            # KPIs & Drawing
            final_status = self.table_states[name]['status']
            if final_status == 'occupied': kpis['occupied_tables'] += 1
            elif final_status == 'unoccupied_dirty': kpis['dirty_tables'] += 1
            elif final_status == 'unoccupied_clean': kpis['clean_tables'] += 1
            
            color = ZONE_COLORS.get(final_status, sv.Color(255,255,255))
            annotated_frame = sv.draw_polygon(annotated_frame, zone.polygon, color, thickness=2)
            
            x_min = int(np.min(zone.polygon[:, 0]))
            y_min = int(np.min(zone.polygon[:, 1]))
            line1, line2 = "", ""
            
            if final_status == 'occupied':
                line1 = f"{name} occupied"
                start_t = state_data['occupancy_start_time']
                if start_t:
                    elapsed = (datetime.now() - start_t).total_seconds()
                    m = int(elapsed // 60)
                    s = int(elapsed % 60)
                    line2 = f"Time: {m}m {s}s"
                    text_y1 = y_min - 25; text_y2 = y_min - 10
                else:
                    text_y1 = y_min - 10

            elif final_status == 'unoccupied_clean':
                line1 = f"{name} unoccupied"; line2 = "status: clean"
                text_y1 = y_min - 25; text_y2 = y_min - 10
            elif final_status == 'unoccupied_dirty':
                line1 = f"{name} unoccupied"; line2 = "status: dirty"
                text_y1 = y_min - 25; text_y2 = y_min - 10
            else:
                line1 = f"{name} {final_status}"; text_y1 = y_min - 10

            if text_y1 < 15: text_y1 = y_min + 20; text_y2 = y_min + 35
            
            cv2.putText(annotated_frame, line1, (x_min, text_y1), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
            if line2: cv2.putText(annotated_frame, line2, (x_min, text_y2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)

        # 4. HANDS
        annotated_frame = await self.hand_processor.process_frame(annotated_frame, tracked_persons, person_id_to_table, manager)

        # 5. PERSONS
        if self.tables_area_zone:
            area_ppl = tracked_persons[self.tables_area_zone.trigger(detections=tracked_persons)]
            for box, tid in zip(area_ppl.xyxy, area_ppl.tracker_id):
                demo = self.demographics.analyze(annotated_frame, box, tid)
                for p in self.demographics.get_new_detections():
                    db_handler.update_customer_demographics(f"{self.session_id}_{p['id']}", p['gender'], p['age_group'])
                
                label = f"ID:{tid} {demo['gender']}/{demo['age_group']}"
                cv2.rectangle(annotated_frame, (int(box[0]), int(box[1])), (int(box[2]), int(box[3])), (255,0,255), 2)
                cv2.putText(annotated_frame, label, (int(box[0]), int(box[1])-10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,0,255), 2)

        return annotated_frame, kpis