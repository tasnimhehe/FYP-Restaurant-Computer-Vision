# main.py

import sys
import os
import shutil
from typing import List, Dict, Any
from fastapi import FastAPI, UploadFile, File, BackgroundTasks, WebSocket, WebSocketDisconnect, Form, Body, Query

sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))
from perception import run_detection
from database import handler as db_handler
from fastapi.middleware.cors import CORSMiddleware

# --- Connection Manager (unchanged) ---
class ConnectionManager:
    def __init__(self): self.active_connections: List[WebSocket] = []
    async def connect(self, websocket: WebSocket): await websocket.accept(); self.active_connections.append(websocket)
    def disconnect(self, websocket: WebSocket): self.active_connections.remove(websocket)
    async def broadcast(self, data: str):
        for connection in self.active_connections: await connection.send_text(data)

manager = ConnectionManager()
app = FastAPI(title="Restaurant Monitoring API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

# --- API Endpoints ---
@app.get("/")
def get_status(): return {"status": "API is running"}

# --- NEW PRESET ENDPOINTS ---
@app.get("/presets")
async def get_presets_list():
    """Returns a list of all saved preset names."""
    return db_handler.get_all_presets()

@app.get("/presets/{preset_name}")
async def get_preset_rois(preset_name: str):
    """Returns the ROI data for a specific preset."""
    return db_handler.get_rois_for_preset(preset_name)

@app.post("/presets")
async def save_rois_as_preset(preset_name: str = Body(...), rois: List[Dict[str, Any]] = Body(...)):
    """Saves a set of ROIs as a named preset."""
    try:
        db_handler.save_preset(preset_name, rois)
        return {"status": "success", "message": f"Preset '{preset_name}' saved."}
    except Exception as e:
        return {"status": "error", "message": str(e)}

@app.post("/upload-and-process")
async def upload_and_process_video(
    background_tasks: BackgroundTasks,
    detection_mode: str = Form(...),
    preset_name: str = Form(...), # Preset name is now required to start analysis
    video_file: UploadFile = File(...)
):
    temp_video_path = f"temp_{video_file.filename}"
    with open(temp_video_path, "wb") as buffer:
        shutil.copyfileobj(video_file.file, buffer)
    
    background_tasks.add_task(
        run_detection.run_tracking_on_video, 
        video_path=temp_video_path, 
        detection_mode=detection_mode,
        preset_name=preset_name, # Pass the preset name to the CV engine
        manager=manager
    )
    return {"status": "success", "message": "Analysis starting."}

@app.websocket("/ws/video-stream")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True: await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)