import React, { useState, useEffect, useRef } from 'react';
import './App.css';

const API_URL = "http://127.0.0.1:8000";
const WS_URL = "ws://127.0.0.1:8000/ws/video-stream";

function App() {
  // --- State Management ---
  const [kpis, setKpis] = useState({ queue_count: 0, occupied_tables: 0, dirty_tables: 0, clean_tables: 0 });
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [systemMessage, setSystemMessage] = useState("Upload a video to begin.");
  const [selectedFile, setSelectedFile] = useState(null);
  const [liveFrame, setLiveFrame] = useState(null);
  const [previewFrame, setPreviewFrame] = useState(null);

  // --- ROI State ---
  const [rois, setRois] = useState([]);
  const [drawingMode, setDrawingMode] = useState(null); // null, 'queue', or 'table'
  const [tableName, setTableName] = useState("Table 1");
  const [isDrawing, setIsDrawing] = useState(false);
  const [startPoint, setStartPoint] = useState(null);
  const [currentRect, setCurrentRect] = useState(null);

  // --- Refs ---
  const websocket = useRef(null);
  const canvasRef = useRef(null);
  const videoDisplayRef = useRef(null);
  const videoRef = useRef(null); // Ref for the hidden video element

  // --- Effects ---

  // Fetches ROIs from the backend
  const fetchRois = () => {
    fetch(`${API_URL}/rois`)
      .then(res => res.json())
      .then(data => {
        if (Array.isArray(data)) setRois(data);
      })
      .catch(err => console.error("Error fetching ROIs:", err));
  };

  // Load existing ROIs when the component mounts
  useEffect(() => {
    fetchRois();
  }, []);
  
  // Main drawing effect - runs whenever ROIs or drawing state changes
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const displayEl = videoDisplayRef.current;
    if (!displayEl) return;
  
    // Ensure canvas is the same size as the video display element
    const rect = displayEl.getBoundingClientRect();
    canvas.width = rect.width;
    canvas.height = rect.height;
  
    ctx.clearRect(0, 0, canvas.width, canvas.height);
  
    // Draw all saved ROIs from the state
    rois.forEach(roi => {
      // The coordinates are percentages, so convert them to pixels for drawing
      const drawX = roi.coords.x * canvas.width;
      const drawY = roi.coords.y * canvas.height;
      const drawWidth = roi.coords.width * canvas.width;
      const drawHeight = roi.coords.height * canvas.height;
  
      ctx.strokeStyle = roi.name.toLowerCase().includes('queue') ? '#FFD700' : '#00FFFF'; // Yellow for queue, Cyan for tables
      ctx.lineWidth = 2;
      ctx.strokeRect(drawX, drawY, drawWidth, drawHeight);
      ctx.fillStyle = 'white';
      ctx.font = '14px Arial';
      ctx.fillText(roi.name, drawX + 5, drawY + 15);
    });
  
    // Draw the rectangle while the user is actively dragging the mouse
    if (isDrawing && currentRect) {
      ctx.strokeStyle = '#FFFFFF';
      ctx.lineWidth = 1;
      ctx.strokeRect(currentRect.x, currentRect.y, currentRect.width, currentRect.height);
    }
  }, [rois, isDrawing, currentRect, previewFrame, liveFrame]); // Re-draw when display content changes

  // --- Handlers ---
  
  const handleVideoUpload = (event) => {
    const file = event.target.files[0];
    if (!file) return;

    setSelectedFile(file);
    setLiveFrame(null);
    setPreviewFrame(null);
    setSystemMessage("Video selected. Use the slider to find a clear frame for drawing ROIs.");

    const videoURL = URL.createObjectURL(file);
    if (videoRef.current) {
        videoRef.current.src = videoURL;
    }
  };

  const handleFrameScrub = (event) => {
    const time = event.target.value;
    if (videoRef.current) {
        videoRef.current.currentTime = time;
    }
  };

  // Captures a frame from the hidden video element to display on the canvas
  const captureFrame = () => {
    if (!videoRef.current) return;
    const video = videoRef.current;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    setPreviewFrame(canvas.toDataURL('image/jpeg'));
  };

  const startRoiMode = (mode) => {
    if (!previewFrame) {
        alert("Please select a frame using the slider first.");
        return;
    }
    setDrawingMode(mode);
    alert(`Draw mode active: ${mode}. Click and drag on the image to create a zone.`);
  };

  const handleMouseDown = (e) => {
    if (!drawingMode || isDrawing) return;
    setIsDrawing(true);
    const pos = getCanvasPos(e);
    setStartPoint(pos);
    setCurrentRect({ x: pos.x, y: pos.y, width: 0, height: 0 });
  };

  const handleMouseMove = (e) => {
    if (!isDrawing) return;
    const endPoint = getCanvasPos(e);
    setCurrentRect({
      x: Math.min(startPoint.x, endPoint.x),
      y: Math.min(startPoint.y, endPoint.y),
      width: Math.abs(startPoint.x - endPoint.x),
      height: Math.abs(startPoint.y - endPoint.y),
    });
  };

  const handleMouseUp = () => {
    if (!isDrawing || !currentRect || currentRect.width === 0 || currentRect.height === 0) {
      setIsDrawing(false); // Reset if it was a misclick
      return;
    }
    setIsDrawing(false);
    
    // Convert the final pixel coordinates to responsive percentages
    const canvas = canvasRef.current;
    const newRoiCoords = {
        x: currentRect.x / canvas.width,
        y: currentRect.y / canvas.height,
        width: currentRect.width / canvas.width,
        height: currentRect.height / canvas.height,
    };

    const roiName = drawingMode === 'queue' ? 'Queue Zone' : tableName;
    
    // Replace any existing ROI with the same name
    const otherRois = rois.filter(r => r.name !== roiName);
    setRois([...otherRois, { name: roiName, coords: newRoiCoords }]);
    
    // Auto-increment table name for next drawing
    if (drawingMode === 'table') {
        setTableName(`Table ${parseInt(tableName.split(' ')[1] || 0) + 1}`);
    }
    
    setDrawingMode(null);
    setCurrentRect(null);
  };
  
  // Helper to get mouse position relative to the canvas
  const getCanvasPos = (e) => {
    const rect = canvasRef.current.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  };

  const handleSaveRois = async () => {
    try {
        const response = await fetch(`${API_URL}/rois`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(rois)
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.message);
        alert(result.message);
    } catch (error) {
        alert(error.message);
    }
  };

  // Resets the drawn ROIs to the last saved version from the database
  const handleClearAndResetRois = () => {
    fetchRois();
    alert("Drawings have been reset to the last saved state.");
  };

  const handleStartAnalysis = (detectionMode) => {
    if (!selectedFile) { alert("Please upload a video file first."); return; }
    if (websocket.current && websocket.current.readyState === WebSocket.OPEN) websocket.current.close();
    
    setIsAnalyzing(true);
    setSystemMessage("Connecting...");
    setLiveFrame(null);
    setPreviewFrame(null); // Hide preview frame when analysis starts

    websocket.current = new WebSocket(WS_URL);
    websocket.current.onopen = () => uploadVideo(detectionMode);
    websocket.current.onmessage = (event) => {
      const data = JSON.parse(event.data);
      if (data.image) setLiveFrame(data.image);
      if (data.kpis) setKpis(data.kpis);
      if (data.status === 'finished') {
        setSystemMessage("Analysis complete. Upload a new video to start again.");
        setIsAnalyzing(false);
        websocket.current.close();
      }
    };
    websocket.current.onclose = () => setIsAnalyzing(false);
    websocket.current.onerror = () => { alert("WebSocket connection failed."); setIsAnalyzing(false); };
  };

  const uploadVideo = async (detectionMode) => {
    const formData = new FormData();
    formData.append("video_file", selectedFile);
    formData.append("detection_mode", detectionMode);
    setSystemMessage(`Uploading and starting analysis...`);
    try {
      await fetch(`${API_URL}/upload-and-process`, { method: "POST", body: formData });
      setSystemMessage("Processing...");
    } catch (error) {
      alert(`Error: ${error.message}`);
      setIsAnalyzing(false);
    }
  };
  
  return (
    <div className="App">
      {/* This video element is hidden but used for grabbing preview frames */}
      <video ref={videoRef} style={{ display: 'none' }} onLoadedMetadata={captureFrame} onSeeked={captureFrame} />
      
      <div className="sidebar">
        <h2>Controls</h2>
        <input type="file" accept="video/mp4" onChange={handleVideoUpload} disabled={isAnalyzing} />
        
        {selectedFile && !isAnalyzing && (
            <div className="frame-scrubber">
                <p>Select Preview Frame</p>
                <input type="range" min="0" max="5" step="0.5" defaultValue="0" onChange={handleFrameScrub} />
            </div>
        )}
        
        <hr />
        <h3>Regions of Interest (ROI)</h3>
        <button onClick={() => startRoiMode('queue')} disabled={isAnalyzing || !previewFrame}>Draw Queue Zone</button>
        <div className="table-drawer">
            <input type="text" value={tableName} onChange={(e) => setTableName(e.target.value)} disabled={isAnalyzing || !previewFrame} />
            <button onClick={() => startRoiMode('table')} disabled={isAnalyzing || !previewFrame}>Draw Table</button>
        </div>
        <button onClick={handleSaveRois} disabled={isAnalyzing || rois.length === 0}>Save ROIs (Overwrite)</button>
        <button onClick={handleClearAndResetRois} disabled={isAnalyzing}>Clear & Reset ROIs</button>
        <hr />
        <h3>Start Analysis</h3>
        <button onClick={() => handleStartAnalysis('people_actions')} disabled={isAnalyzing || !selectedFile}>Detect People & Actions</button>
        <button onClick={() => handleStartAnalysis('tables')} disabled={isAnalyzing || !selectedFile}>Detect Tables</button>
      </div>

      <div className="content">
        <header className="app-header"><h1>Restaurant FOH Monitoring System</h1></header>
        <div className="kpi-container">
            <div className="kpi-card"><h3>{kpis.queue_count}</h3><p>In Queue</p></div>
            <div className="kpi-card"><h3>{kpis.occupied_tables}</h3><p>Occupied</p></div>
            <div className="kpi-card"><h3>{kpis.dirty_tables}</h3><p>Dirty</p></div>
            <div className="kpi-card"><h3>{kpis.clean_tables}</h3><p>Clean</p></div>
        </div>
        <div className="video-display-container">
          <div className="video-display" ref={videoDisplayRef}>
            <canvas
              ref={canvasRef}
              className="roi-canvas"
              onMouseDown={handleMouseDown}
              onMouseMove={handleMouseMove}
              onMouseUp={handleMouseUp}
              onMouseLeave={handleMouseUp} // This ensures drawing stops if the mouse leaves the area
            />
            {liveFrame ? (
              <img src={liveFrame} alt="Live feed" />
            ) : previewFrame ? (
              <img src={previewFrame} alt="Video preview" />
            ) : (
              <div className="placeholder">{systemMessage}</div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default App;