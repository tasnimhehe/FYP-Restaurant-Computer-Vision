import React, { useState, useEffect, useRef } from 'react';
import './App.css';

const API_URL = "http://127.0.0.1:8000";

// --- Color Helper ---
const ZONE_COLORS = {
  'Queue Zone': '#FFD700',   // Gold
  'Staff Zone': '#00FF00',   // Green
  'Tables Area': '#FF0000',  // Red
  'default_table': '#00BFFF', // DeepSkyBlue
};

function App() {
  // --- State Management ---
  const [rois, setRois] = useState([]); // { name, type, coords }
  const [drawingMode, setDrawingMode] = useState(null); // e.g., { type: 'polygon', name: 'Queue Zone' } or { type: 'rectangle', baseName: 'Table' }
  const [currentPolygonPoints, setCurrentPolygonPoints] = useState([]);
  
  // New state for rectangle drawing
  const [isDragging, setIsDragging] = useState(false);
  const [currentRectangle, setCurrentRectangle] = useState(null); // { start: [x,y], end: [x,y] }

  // Other component state
  const [kpis, setKpis] = useState({ queue_count: 0, occupied_tables: 0, dirty_tables: 0, clean_tables: 0 });
  const [alerts, setAlerts] = useState([]);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [systemMessage, setSystemMessage] = useState("Upload a video to begin.");
  const [selectedFile, setSelectedFile] = useState(null);
  const [liveFrame, setLiveFrame] = useState(null);
  const [previewFrame, setPreviewFrame] = useState(null);
  const [presets, setPresets] = useState([]);
  const [selectedPreset, setSelectedPreset] = useState("");
  const [newPresetName, setNewPresetName] = useState("");

  const websocket = useRef(null);
  const canvasRef = useRef(null);
  const videoDisplayRef = useRef(null);
  const videoRef = useRef(null);
  const audioRef = useRef(new Audio('/alert.mp3'));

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

  // --- Keyboard Handling (for Polygon Drawing ONLY) ---
  useEffect(() => {
    const handleKey = (e) => {
      if (!drawingMode || drawingMode.type !== 'polygon') return;

      if (e.key === "Enter") {
        if (currentPolygonPoints.length < 3) {
          alert("A polygon needs at least 3 points.");
          return;
        }
        const newRoi = { name: drawingMode.name, type: 'polygon', coords: currentPolygonPoints };
        setRois(rois.filter(r => r.name !== drawingMode.name).concat(newRoi));
        setCurrentPolygonPoints([]);
        setDrawingMode(null);
      } else if (e.key === "Escape") {
        setCurrentPolygonPoints([]);
        setDrawingMode(null);
      }
    };

    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [drawingMode, currentPolygonPoints, rois]);

  // --- Main Canvas Drawing Logic ---
  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas.getContext("2d");
    const displayEl = videoDisplayRef.current;
    if (!displayEl) return;

    const rect = displayEl.getBoundingClientRect();
    canvas.width = rect.width;
    canvas.height = rect.height;

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // --- THE FIX IS HERE ---
    // If analysis is running, STOP drawing the blueprint overlays.
    // This allows the Python video (with correct filtered zones) to be seen clearly.
    if (isAnalyzing) return;
    // ----------------------

    // Draw all saved ROIs (polygons and rectangles)
    rois.forEach(roi => {
      const color = ZONE_COLORS[roi.name] || ZONE_COLORS.default_table;
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.font = "bold 14px Arial";
      ctx.fillStyle = color;

      if (roi.type === 'rectangle' && roi.coords.length === 2) {
        const [x1, y1] = roi.coords[0];
        const [x2, y2] = roi.coords[1];
        ctx.strokeRect(x1 * canvas.width, y1 * canvas.height, (x2 - x1) * canvas.width, (y2 - y1) * canvas.height);
        ctx.fillText(roi.name, x1 * canvas.width + 5, y1 * canvas.height + 15);
      } else if (roi.type === 'polygon' && roi.coords.length > 1) {
        ctx.beginPath();
        ctx.moveTo(roi.coords[0][0] * canvas.width, roi.coords[0][1] * canvas.height);
        roi.coords.forEach(([x, y]) => ctx.lineTo(x * canvas.width, y * canvas.height));
        ctx.closePath();
        ctx.stroke();
        ctx.fillText(roi.name, roi.coords[0][0] * canvas.width + 5, roi.coords[0][1] * canvas.height - 5);
      }
    });

    // Draw current polygon being created
    if (drawingMode?.type === 'polygon' && currentPolygonPoints.length > 0) {
      const color = ZONE_COLORS[drawingMode.name] || '#FFFFFF';
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(currentPolygonPoints[0][0] * canvas.width, currentPolygonPoints[0][1] * canvas.height);
      currentPolygonPoints.forEach(([x, y]) => ctx.lineTo(x * canvas.width, y * canvas.height));
      ctx.stroke();
    }

    // Draw current rectangle being dragged
    if (isDragging && currentRectangle) {
      ctx.strokeStyle = ZONE_COLORS.default_table;
      ctx.lineWidth = 1;
      const { start, end } = currentRectangle;
      ctx.strokeRect(start[0] * canvas.width, start[1] * canvas.height, (end[0] - start[0]) * canvas.width, (end[1] - start[1]) * canvas.height);
    }
    
    // dependency on isAnalyzing added here
  }, [rois, drawingMode, currentPolygonPoints, isDragging, currentRectangle, previewFrame, liveFrame, isAnalyzing]);

  // --- Event Handlers for Drawing ---
  const getNextTableName = () => {
    const tableNumbers = rois
      .filter(r => r.name.startsWith("Table "))
      .map(r => parseInt(r.name.replace("Table ", ""), 10))
      .filter(n => !isNaN(n));
    const nextNumber = tableNumbers.length > 0 ? Math.max(...tableNumbers) + 1 : 1;
    return `Table ${nextNumber}`;
  };

  const startPolygonMode = (name) => {
    if (!previewFrame) return alert("Select a preview frame first.");
    setDrawingMode({ type: 'polygon', name });
    setCurrentPolygonPoints([]);
    alert(`Drawing '${name}'.\n• Click to add points\n• Press ENTER to save\n• Press ESC to cancel`);
  };

  const startRectangleMode = (baseName) => {
    if (!previewFrame) return alert("Select a preview frame first.");
    setDrawingMode({ type: 'rectangle', baseName });
    alert(`Drawing '${baseName}'.\n• Click and drag to draw a rectangle.\n• Release to save.`);
  };

  const handleCanvasClick = (e) => {
    if (drawingMode?.type !== 'polygon') return;
    const canvas = canvasRef.current;
    const rect = canvas.getBoundingClientRect();
    const x = (e.clientX - rect.left) / canvas.width;
    const y = (e.clientY - rect.top) / canvas.height;
    setCurrentPolygonPoints(pts => [...pts, [x, y]]);
  };

  const handleMouseDown = (e) => {
    if (drawingMode?.type !== 'rectangle') return;
    const canvas = canvasRef.current;
    const rect = canvas.getBoundingClientRect();
    const x = (e.clientX - rect.left) / canvas.width;
    const y = (e.clientY - rect.top) / canvas.height;
    setCurrentRectangle({ start: [x, y], end: [x, y] });
    setIsDragging(true);
  };

  const handleMouseMove = (e) => {
    if (!isDragging || !currentRectangle) return;
    const canvas = canvasRef.current;
    const rect = canvas.getBoundingClientRect();
    const x = (e.clientX - rect.left) / canvas.width;
    const y = (e.clientY - rect.top) / canvas.height;
    setCurrentRectangle(r => ({ ...r, end: [x, y] }));
  };

  const handleMouseUp = () => {
    if (!isDragging || !currentRectangle) return;
    const { start, end } = currentRectangle;

    // Ensure start is top-left and end is bottom-right
    const topLeft = [Math.min(start[0], end[0]), Math.min(start[1], end[1])];
    const bottomRight = [Math.max(start[0], end[0]), Math.max(start[1], end[1])];
    
    const newRoi = {
      name: getNextTableName(),
      type: 'rectangle',
      coords: [topLeft, bottomRight]
    };

    setRois(currentRois => [...currentRois, newRoi]);
    setIsDragging(false);
    setCurrentRectangle(null);
    setDrawingMode(null);
  };
  
  // --- Preset and Video Handling ---
  const handleSavePreset = async () => {
    if (!newPresetName) return alert("Please enter a name for the preset.");
    try {
      const payload = { preset_name: newPresetName, rois: rois };
      await fetch(`${API_URL}/presets`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      alert(`Preset '${newPresetName}' saved.`);
      fetchPresets();
      setSelectedPreset(newPresetName);
    } catch (err) {
      alert(err.message);
    }
  };
  
  const handleVideoUpload = (event) => {
    const file = event.target.files[0];
    if (!file) return;
    setSelectedFile(file);
    setLiveFrame(null);
    setPreviewFrame(null);
    setSystemMessage("Video selected. Choose a frame.");
    const videoURL = URL.createObjectURL(file);
    if (videoRef.current) videoRef.current.src = videoURL;
  };

  const captureFrame = () => {
    if (!videoRef.current) return;
    const video = videoRef.current;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    setPreviewFrame(canvas.toDataURL("image/jpeg"));
  };
  
  const handlePresetSelect = (e) => {
    const name = e.target.value;
    setSelectedPreset(name);
    setNewPresetName(name);
    fetchRoisForPreset(name);
  };

  // --- Analysis and WebSocket Logic ---
  const handleStartAnalysis = (mode) => {
    if (!selectedFile) return alert("Upload a video first.");
    if (!selectedPreset) return alert("Select an ROI preset first.");
    setIsAnalyzing(true);
    setSystemMessage("Connecting...");
    setLiveFrame(null);
    // Note: We don't setPreviewFrame(null) here because we might want to keep the frame 
    // until the first video packet arrives, but setIsAnalyzing(true) will hide the canvas overlays immediately.
    setAlerts([]);

    const ws = new WebSocket(`ws://${API_URL.split('//')[1]}/ws/video-stream`);
    websocket.current = ws;

    ws.onopen = () => {
      const formData = new FormData();
      formData.append("video_file", selectedFile);
      formData.append("detection_mode", mode);
      formData.append("preset_name", selectedPreset);
      fetch(`${API_URL}/upload-and-process`, { method: "POST", body: formData });
    };

    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);
      if (data.image) setLiveFrame(data.image);
      if (data.kpis) setKpis(data.kpis);
      if (data.event === "NEW_ALERT") {
        setAlerts(a => [{ text: data.payload, id: Date.now(), type: data.type }, ...a]);
        audioRef.current.play().catch(() => {});
      }
      if (data.event === "CLEAR_QUEUE_ALERTS") {
        setAlerts(a => a.filter(x => x.type !== "QUEUE_WAIT"));
      }
      if (data.status === "finished") {
        setSystemMessage("Analysis complete.");
        setIsAnalyzing(false);
        ws.close();
      }
    };

    ws.onclose = () => { setIsAnalyzing(false); };
    ws.onerror = () => { setIsAnalyzing(false); };
  };

  return (
    <div className="App">
      <video ref={videoRef} style={{ display: "none" }} onLoadedMetadata={captureFrame} onSeeked={captureFrame} />
      
      <div className="sidebar">
        <h2>Controls</h2>
        <input type="file" accept="video/mp4" onChange={handleVideoUpload} disabled={isAnalyzing} />
        {selectedFile && !isAnalyzing && (
          <div className="frame-scrubber">
            <p>Select Preview Frame</p>
            <input type="range" min="0" max={videoRef.current?.duration || 10} step="0.5" defaultValue="0" onInput={(e) => videoRef.current.currentTime = e.target.value} />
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
        <button onClick={() => startPolygonMode("Queue Zone")} disabled={!previewFrame}>Draw Queue Zone</button>
        <button onClick={() => startPolygonMode("Staff Zone")} disabled={!previewFrame}>Draw Staff Zone</button>
        <button onClick={() => startPolygonMode("Tables Area")} disabled={!previewFrame}>Draw Tables Area</button>
        <button onClick={() => startRectangleMode("Table")} disabled={!previewFrame}>Add Table</button>
        <hr />
        <h3>Start Analysis</h3>
        <button onClick={() => handleStartAnalysis("people_actions")} disabled={!selectedFile || !selectedPreset}>FOH Detection</button>
        <button onClick={() => handleStartAnalysis("tables")} disabled={!selectedFile || !selectedPreset}>Table Detection</button>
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
              onClick={handleCanvasClick}
              onMouseDown={handleMouseDown}
              onMouseMove={handleMouseMove}
              onMouseUp={handleMouseUp}
              onMouseLeave={handleMouseUp} // Cancel drag if mouse leaves
            />
            {liveFrame ? <img src={liveFrame} alt="Live feed" /> : previewFrame ? <img src={previewFrame} alt="Preview frame" /> : <div className="placeholder">{systemMessage}</div>}
          </div>
        </div>
        {alerts.length > 0 && (
          <div className="alerts-container">
            <h3>Live Alerts</h3>
            {alerts.map(alert => (
              <div key={alert.id} className="alert-item">
                <p>{alert.text}</p>
                <button onClick={() => setAlerts(a => a.filter(al => al.id !== alert.id))} className="dismiss-btn">×</button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default App;