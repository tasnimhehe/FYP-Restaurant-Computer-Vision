# main.py

import sys
import os
import shutil
from typing import List, Dict, Any
from fastapi import FastAPI, UploadFile, File, BackgroundTasks, WebSocket, WebSocketDisconnect, Form, Body
from fastapi.middleware.cors import CORSMiddleware

sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))
from perception import run_detection
from database import handler as db_handler

class ConnectionManager:
    # ... (this class is the same as before)
    def __init__(self):
        self.active_connections: List[WebSocket] = []
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)
    async def broadcast(self, data: str):
        for connection in self.active_connections:
            await connection.send_text(data)

manager = ConnectionManager()
app = FastAPI(title="Restaurant Monitoring API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)

# --- API Endpoints ---
@app.get("/")
def get_status():
    return {"status": "API is running"}

# --- NEW ROI ENDPOINTS ---
@app.post("/rois")
async def create_rois(rois: List[Dict[str, Any]] = Body(...)):
    """ Receives ROI data from the frontend and saves it to the database. """
    try:
        db_handler.save_rois(rois)
        return {"status": "success", "message": "ROIs saved successfully."}
    except Exception as e:
        return {"status": "error", "message": str(e)}

@app.get("/rois")
async def read_rois():
    """ Retrieves all saved ROIs from the database. """
    try:
        rois = db_handler.get_rois()
        return rois
    except Exception as e:
        return {"status": "error", "message": str(e)}

@app.post("/upload-and-process")
async def upload_and_process_video(
    background_tasks: BackgroundTasks,
    detection_mode: str = Form(...),
    video_file: UploadFile = File(...)
):
    temp_video_path = f"temp_{video_file.filename}"
    try:
        with open(temp_video_path, "wb") as buffer:
            shutil.copyfileobj(video_file.file, buffer)
        background_tasks.add_task(
            run_detection.run_tracking_on_video, 
            video_path=temp_video_path, 
            detection_mode=detection_mode,
            manager=manager
        )
        return {"status": "success", "message": "Analysis starting."}
    except Exception as e:
        return {"status": "error", "message": str(e)}

@app.websocket("/ws/video-stream")
async def websocket_endpoint(websocket: WebSocket):
    # ... (this function is the same as before)
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
        print("A client disconnected.")