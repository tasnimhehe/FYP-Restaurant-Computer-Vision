import React, { useState, useEffect, useRef } from 'react';
import './App.css';

const API_URL = "http://127.0.0.1:8000";

// --- Main App Component ---
function App() {
  // --- State Hooks ---
  const [kpis, setKpis] = useState({ queue_count: 0, occupied_tables: 0, dirty_tables: 0, clean_tables: 0 });
  const [alerts, setAlerts] = useState([]); // This will now be a persistent list
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [currentDetectionMode, setCurrentDetectionMode] = useState(null);
  const [systemMessage, setSystemMessage] = useState("Upload a video to begin.");
  const [selectedFile, setSelectedFile] = useState(null);
  const [liveFrame, setLiveFrame] = useState(null);
  const [previewFrame, setPreviewFrame] = useState(null);
  
  const [rois, setRois] = useState([]);
  const [drawingMode, setDrawingMode] = useState(null);
  const [isDrawing, setIsDrawing] = useState(false);
  const [startPoint, setStartPoint] = useState(null);
  const [currentRect, setCurrentRect] = useState(null);
  
  const [presets, setPresets] = useState([]);
  const [selectedPreset, setSelectedPreset] = useState("");
  const [newPresetName, setNewPresetName] = useState("");

  // --- Refs ---
  const websocket = useRef(null);
  const canvasRef = useRef(null);
  const videoDisplayRef = useRef(null);
  const videoRef = useRef(null);
  const audioRef = useRef(new Audio('/alert.mp3')); // Ref for the alert sound

  // --- Data Fetching ---
  const fetchPresets = () => {
    fetch(`${API_URL}/presets`)
      .then(res => res.json())
      .then(data => { if (Array.isArray(data)) setPresets(data); })
      .catch(err => console.error("Error fetching presets:", err));
  };

  const fetchRoisForPreset = (presetName) => {
    if (!presetName) { setRois([]); return; }
    fetch(`${API_URL}/presets/${presetName}`)
      .then(res => res.json())
      .then(data => { if (Array.isArray(data)) setRois(data); })
      .catch(err => console.error("Error fetching ROIs:", err));
  };

  useEffect(() => { fetchPresets(); }, []);

  // --- Drawing Effect ---
  useEffect(() => {
    // This effect remains the same as the last correct version
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const displayEl = videoDisplayRef.current;
    if (!displayEl) return;
    const rect = displayEl.getBoundingClientRect();
    canvas.width = rect.width;
    canvas.height = rect.height;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    
    let roisToDisplay = rois;

    if (isAnalyzing && currentDetectionMode) {
      if (currentDetectionMode === 'people_actions') {
        roisToDisplay = rois.filter(r => r.name.toLowerCase().includes('queue') || r.name.toLowerCase().includes('staff'));
      } else if (currentDetectionMode === 'tables') {
        roisToDisplay = rois.filter(r => r.name.toLowerCase().includes('table'));
      }
    }

    roisToDisplay.forEach(roi => {
      const { x, y, width, height } = roi.coords;
      const drawX = x * canvas.width;
      const drawY = y * canvas.height;
      const drawWidth = width * canvas.width;
      const drawHeight = height * canvas.height;
      
      let color = '#FFFFFF';
      if (roi.name.toLowerCase().includes('queue')) color = '#FFD700';
      else if (roi.name.toLowerCase().includes('staff')) color = '#00FF00';
      else if (roi.name.toLowerCase().includes('table')) color = '#FF0000';
      
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.strokeRect(drawX, drawY, drawWidth, drawHeight);
      ctx.fillStyle = color;
      ctx.font = '14px Arial';
      ctx.fillText(roi.name, drawX + 5, drawY + 15);
    });

    if (isDrawing && currentRect) {
      ctx.strokeStyle = '#FFFFFF';
      ctx.lineWidth = 1;
      ctx.strokeRect(currentRect.x, currentRect.y, currentRect.width, currentRect.height);
    }
  }, [rois, isDrawing, currentRect, previewFrame, liveFrame, isAnalyzing, currentDetectionMode]);

  // --- Handlers ---
  const handleVideoUpload = (event) => {
    const file = event.target.files[0];
    if (!file) return;
    setSelectedFile(file);
    setLiveFrame(null);
    setPreviewFrame(null);
    setSystemMessage("Video selected. Use slider to find a frame, then draw ROIs.");
    const videoURL = URL.createObjectURL(file);
    if (videoRef.current) videoRef.current.src = videoURL;
  };

  const handleFrameScrub = (event) => {
    const time = event.target.value;
    if (videoRef.current) {
        videoRef.current.currentTime = time;
    }
  };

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

  const handlePresetSelect = (e) => {
    const name = e.target.value;
    setSelectedPreset(name);
    setNewPresetName(name);
    fetchRoisForPreset(name);
  };

  const handleSavePreset = async () => {
    // This function logic remains the same
    if (!newPresetName) { alert("Please enter a name for the preset."); return; }
    try {
      const payload = { preset_name: newPresetName, rois: rois };
      await fetch(`${API_URL}/presets`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      alert(`Preset '${newPresetName}' saved.`);
      fetchPresets();
      setSelectedPreset(newPresetName);
    } catch (error) { alert(error.message); }
  };
  
  const startDrawingMode = (name) => {
    if (!previewFrame) { alert("Please select a frame using the slider first."); return; }
    setDrawingMode(name);
    alert(`Draw mode active for: ${name}. Click and drag on the image.`);
  };

  // --- Drawing Handlers (Unchanged) ---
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
      x: Math.min(startPoint.x, endPoint.x), y: Math.min(startPoint.y, endPoint.y),
      width: Math.abs(startPoint.x - endPoint.x), height: Math.abs(startPoint.y - endPoint.y),
    });
  };
  const handleMouseUp = () => {
    if (!isDrawing || !currentRect || currentRect.width === 0) { setIsDrawing(false); return; }
    setIsDrawing(false);
    const canvas = canvasRef.current;
    const newRoiCoords = {
      x: currentRect.x / canvas.width, y: currentRect.y / canvas.height,
      width: currentRect.width / canvas.width, height: currentRect.height / canvas.height,
    };
    const otherRois = rois.filter(r => r.name !== drawingMode);
    setRois([...otherRois, { name: drawingMode, coords: newRoiCoords }]);
    setDrawingMode(null);
    setCurrentRect(null);
  };
  const getCanvasPos = (e) => {
    const rect = canvasRef.current.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  };

  // --- NEW: Handler to dismiss a single alert ---
  const dismissAlert = (index) => {
    setAlerts(currentAlerts => currentAlerts.filter((_, i) => i !== index));
  };
  
  // --- MAJOR UPDATE: Start Analysis and WebSocket Logic ---
  const handleStartAnalysis = (detectionMode) => {
    if (!selectedFile) { alert("Please upload a video file first."); return; }
    if (!selectedPreset) { alert("Please select a saved ROI preset before starting analysis."); return; }
    
    setIsAnalyzing(true);
    setCurrentDetectionMode(detectionMode);
    setSystemMessage("Connecting...");
    setLiveFrame(null);
    setPreviewFrame(null);
    setAlerts([]); // Clear old alerts when starting a new analysis

    const ws = new WebSocket("ws://127.0.0.1:8000/ws/video-stream");
    websocket.current = ws;

    ws.onopen = () => {
        const formData = new FormData();
        formData.append("video_file", selectedFile);
        formData.append("detection_mode", detectionMode);
        formData.append("preset_name", selectedPreset);
        fetch(`${API_URL}/upload-and-process`, { method: "POST", body: formData });
    };

    // This is the new, smarter message handler
    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);

      // Standard updates
      if (data.image) setLiveFrame(data.image);
      if (data.kpis) setKpis(data.kpis);

      // --- NEW: Event-based Alert Handling ---
      if (data.event === "NEW_ALERT") {
        const newAlert = { text: data.payload, id: Date.now() }; // Add unique id
        setAlerts(currentAlerts => [newAlert, ...currentAlerts]); // Add to the top of the list
        
        // Play sound
        audioRef.current.play().catch(error => console.log("Audio play failed:", error));
      }
      
      if (data.event === "CLEAR_ALERTS") {
        setAlerts([]); // Clear all alerts
      }

      if (data.status === 'finished') {
        setSystemMessage("Analysis complete.");
        setIsAnalyzing(false);
        setCurrentDetectionMode(null);
        ws.close();
      }
    };

    ws.onclose = () => { setIsAnalyzing(false); setCurrentDetectionMode(null); };
    ws.onerror = () => { setIsAnalyzing(false); setCurrentDetectionMode(null); };
  };
  
  // --- JSX Rendering ---
  return (
    <div className="App">
      <video ref={videoRef} style={{ display: 'none' }} onLoadedMetadata={captureFrame} onSeeked={captureFrame} />
      <div className="sidebar">
        {/* Sidebar content is the same, but the handlers are now updated */}
        <h2>Controls</h2>
        <input type="file" accept="video/mp4" onChange={handleVideoUpload} disabled={isAnalyzing} />
        {selectedFile && !isAnalyzing && (
            <div className="frame-scrubber">
                <p>Select Preview Frame</p>
                <input type="range" min="0" max="5" step="0.5" defaultValue="0" onChange={handleFrameScrub} />
            </div>
        )}
        <hr />
        <h3>ROI Presets</h3>
        <select onChange={handlePresetSelect} value={selectedPreset}>
          <option value="">-- Load a Preset --</option>
          {presets.map(name => <option key={name} value={name}>{name}</option>)}
        </select>
        <input type="text" placeholder="Enter new preset name..." value={newPresetName} onChange={e => setNewPresetName(e.target.value)} />
        <button onClick={handleSavePreset} disabled={!newPresetName || rois.length === 0}>Save/Update Preset</button>
        <hr />
        <h3>Draw Zones</h3>
        <button onClick={() => startDrawingMode('Queue Zone')} disabled={!previewFrame}>Draw Queue Zone</button>
        <button onClick={() => startDrawingMode('Staff Zone')} disabled={!previewFrame}>Draw Staff Zone</button>
        <button onClick={() => startDrawingMode('Tables Area')} disabled={!previewFrame}>Draw Tables Area</button>
        <hr />
        <h3>Start Analysis</h3>
        <button onClick={() => handleStartAnalysis('people_actions')} disabled={!selectedFile || !selectedPreset}>FOH Detection</button>
        <button onClick={() => handleStartAnalysis('tables')} disabled={!selectedFile || !selectedPreset}>Table Detection</button>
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
            <canvas ref={canvasRef} className="roi-canvas" onMouseDown={handleMouseDown} onMouseMove={handleMouseMove} onMouseUp={handleMouseUp} onMouseLeave={handleMouseUp} />
            {liveFrame ? <img src={liveFrame} alt="Live feed" /> : previewFrame ? <img src={previewFrame} alt="Video preview" /> : <div className="placeholder">{systemMessage}</div>}
          </div>
        </div>
        {/* --- NEW: The persistent alert box with dismiss buttons --- */}
        {alerts.length > 0 && (
          <div className="alerts-container">
            <h3>Live Alerts</h3>
            {alerts.map((alert, i) => (
              <div key={alert.id} className="alert-item">
                <p>{alert.text}</p>
                <button onClick={() => dismissAlert(i)} className="dismiss-btn">×</button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default App;