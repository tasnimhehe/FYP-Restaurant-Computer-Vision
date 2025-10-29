# main.py

import sys
import os
import shutil
import asyncio
from typing import List
# FIX: Import Form from fastapi
from fastapi import FastAPI, UploadFile, File, BackgroundTasks, WebSocket, WebSocketDisconnect, Form
from fastapi.middleware.cors import CORSMiddleware

# Add the 'src' directory to the Python path
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

# Import your custom modules
from perception import run_detection

# --- WebSocket Connection Manager ---
class ConnectionManager:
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


# --- FastAPI Application Setup ---
app = FastAPI(title="Restaurant Monitoring API")

# CORS Middleware Setup
origins = ["http://localhost:3000"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)


# --- API Endpoints ---

@app.get("/")
def get_status():
    return {"status": "API is running"}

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
        
        print(f"Video saved. Mode: '{detection_mode}'")
        
        background_tasks.add_task(
            run_detection.run_tracking_on_video, 
            video_path=temp_video_path, 
            detection_mode=detection_mode,
            manager=manager
        ) # <-- FIX: Added the missing closing parenthesis here
        
        return {"status": "success", "message": "Analysis starting."}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.websocket("/ws/video-stream")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
        print("A client disconnected.")