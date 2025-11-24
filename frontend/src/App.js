import React, { useState, useEffect, useRef } from 'react';
import './App.css';

const API_URL = "http://127.0.0.1:8000";

// --- New Color Helper ---
const ZONE_COLORS = {
  'Queue Zone': '#FFD700', // Gold
  'Staff Zone': '#00FF00', // Green
  'Tables Area': '#FF0000', // Red
};

function App() {
  // --- ROI polygon-based storage ---
  const [rois, setRois] = useState([]); // { name: "Queue Zone", coords: [[x,y], [x,y] ...] }
  const [drawingMode, setDrawingMode] = useState(null);
  const [currentPolygonPoints, setCurrentPolygonPoints] = useState([]);

  // --- Other state from original App.js (unchanged) ---
  const [kpis, setKpis] = useState({ queue_count: 0, occupied_tables: 0, dirty_tables: 0, clean_tables: 0 });
  const [alerts, setAlerts] = useState([]);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [currentDetectionMode, setCurrentDetectionMode] = useState(null);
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

  // --- Fetching Presets (unchanged) ---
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

  // --- Keyboard Handling for Polygon Drawing ---
  useEffect(() => {
    const handleKey = (e) => {
      if (!drawingMode) return;

      if (e.key === "Enter") {
        if (currentPolygonPoints.length < 3) {
          alert("A polygon needs at least 3 points.");
          return;
        }

        // Save polygon ROI
        const filtered = rois.filter(r => r.name !== drawingMode);
        setRois([...filtered, { name: drawingMode, coords: currentPolygonPoints }]);

        setCurrentPolygonPoints([]);
        setDrawingMode(null);
        alert(`Zone '${drawingMode}' created. Use Save Preset to store.`);
      }

      if (e.key === "Escape") {
        setCurrentPolygonPoints([]);
        setDrawingMode(null);
        alert("Drawing cancelled.");
      }
    };

    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [drawingMode, currentPolygonPoints, rois]);


  // --- Draw Polygons on Canvas ---
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");

    const displayEl = videoDisplayRef.current;
    if (!displayEl) return;

    const rect = displayEl.getBoundingClientRect();
    canvas.width = rect.width;
    canvas.height = rect.height;

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // Draw saved polygons
    rois.forEach(roi => {
      if (!roi.coords || roi.coords.length < 2) return;

      const color = ZONE_COLORS[roi.name] || ZONE_COLORS.default;

      ctx.strokeStyle = color;
      ctx.lineWidth = 2;

      ctx.beginPath();
      ctx.moveTo(roi.coords[0][0] * canvas.width, roi.coords[0][1] * canvas.height);

      roi.coords.forEach(([x, y]) => {
        ctx.lineTo(x * canvas.width, y * canvas.height);
      });

      ctx.closePath();
      ctx.stroke();

      ctx.fillStyle = color;
      ctx.font = "14px Arial";
      ctx.fillText(roi.name, roi.coords[0][0] * canvas.width + 5, roi.coords[0][1] * canvas.height - 5);
    });

    // Draw polygon being created
    if (drawingMode && currentPolygonPoints.length > 0) {
      const color = ZONE_COLORS[drawingMode] || ZONE_COLORS.default;
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;

      ctx.beginPath();
      ctx.moveTo(currentPolygonPoints[0][0] * canvas.width, currentPolygonPoints[0][1] * canvas.height);
      currentPolygonPoints.forEach(([x, y]) => {
        ctx.lineTo(x * canvas.width, y * canvas.height);
      });
      ctx.stroke();
    }

  }, [rois, drawingMode, currentPolygonPoints, previewFrame, liveFrame]);


  // --- Video Upload (unchanged) ---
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

  const handleFrameScrub = (e) => {
    const time = e.target.value;
    if (videoRef.current) videoRef.current.currentTime = time;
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

  // --- Save Preset (polygon-compatible) ---
  const handleSavePreset = async () => {
    if (!newPresetName) {
      alert("Please enter a name for the preset.");
      return;
    }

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

  const startDrawingMode = (zoneName) => {
    if (!previewFrame) {
      alert("Use the frame slider to pick a preview first.");
      return;
    }
    setDrawingMode(zoneName);
    setCurrentPolygonPoints([]);
    alert(
      `Drawing mode for '${zoneName}'.\n• Click to add points\n• Press ENTER to save\n• Press ESC to cancel`
    );
  };

  // --- Add polygon vertices ---
  const handleCanvasClick = (e) => {
    if (!drawingMode) return;

    const canvas = canvasRef.current;
    const rect = canvas.getBoundingClientRect();

    const x = (e.clientX - rect.left) / canvas.width;
    const y = (e.clientY - rect.top) / canvas.height;

    setCurrentPolygonPoints(pts => [...pts, [x, y]]);
  };


  // --- Alerts, Analysis WebSocket — unchanged ---
  const dismissAlert = (id) => setAlerts(a => a.filter(alert => alert.id !== id));

  const handleStartAnalysis = (mode) => {
    if (!selectedFile) return alert("Upload a video first.");
    if (!selectedPreset) return alert("Select an ROI preset first.");

    setIsAnalyzing(true);
    setCurrentDetectionMode(mode);
    setSystemMessage("Connecting...");
    setLiveFrame(null);
    setPreviewFrame(null);
    setAlerts([]);

    const ws = new WebSocket("ws://127.0.0.1:8000/ws/video-stream");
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
        const newAlert = { text: data.payload, id: Date.now(), type: data.type };
        setAlerts(a => [newAlert, ...a]);
        audioRef.current.play().catch(() => {});
      }

      if (data.event === "CLEAR_QUEUE_ALERTS") {
        setAlerts(a => a.filter(x => x.type !== "QUEUE_WAIT"));
      }

      if (data.status === "finished") {
        setSystemMessage("Analysis complete.");
        setIsAnalyzing(false);
        setCurrentDetectionMode(null);
        ws.close();
      }
    };

    ws.onclose = () => { setIsAnalyzing(false); setCurrentDetectionMode(null); };
    ws.onerror = () => { setIsAnalyzing(false); setCurrentDetectionMode(null); };
  };


  return (
    <div className="App">

      <video
        ref={videoRef}
        style={{ display: "none" }}
        onLoadedMetadata={captureFrame}
        onSeeked={captureFrame}
      />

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

        <h3>ROI Presets</h3>
        <select onChange={handlePresetSelect} value={selectedPreset}>
          <option value="">-- Load a Preset --</option>
          {presets.map(name => (
            <option key={name} value={name}>{name}</option>
          ))}
        </select>

        <input type="text" placeholder="Enter new preset name..." value={newPresetName}
          onChange={e => setNewPresetName(e.target.value)} />

        <button onClick={handleSavePreset} disabled={!newPresetName || rois.length === 0}>
          Save/Update Preset (S)
        </button>

        <hr />

        <h3>Draw Zones</h3>
        <button onClick={() => startDrawingMode("Queue Zone")} disabled={!previewFrame}>Draw Queue Zone</button>
        <button onClick={() => startDrawingMode("Staff Zone")} disabled={!previewFrame}>Draw Staff Zone</button>
        <button onClick={() => startDrawingMode("Tables Area")} disabled={!previewFrame}>Draw Tables Area</button>

        <hr />

        <h3>Start Analysis</h3>
        <button onClick={() => handleStartAnalysis("people_actions")} disabled={!selectedFile || !selectedPreset}>
          FOH Detection
        </button>
        <button onClick={() => handleStartAnalysis("tables")} disabled={!selectedFile || !selectedPreset}>
          Table Detection
        </button>
      </div>

      <div className="content">

        <header className="app-header">
          <h1>Restaurant FOH Monitoring System</h1>
        </header>

        <div className="kpi-container">
          <div className="kpi-card"><h3>{kpis.queue_count}</h3><p>In Queue</p></div>
          <div className="kpi-card"><h3>{kpis.occupied_tables}</h3><p>Occupied</p></div>
          <div className="kpi-card"><h3>{kpis.dirty_tables}</h3><p>Dirty</p></div>
          <div className="kpi-card"><h3>{kpis.clean_tables}</h3><p>Clean</p></div>
        </div>

        <div className="video-display-container">
          <div className="video-display" ref={videoDisplayRef}>
            <canvas ref={canvasRef} className="roi-canvas" onClick={handleCanvasClick} />

            {liveFrame ? (
              <img src={liveFrame} alt="Live feed" />
            ) : previewFrame ? (
              <img src={previewFrame} alt="Preview frame" />
            ) : (
              <div className="placeholder">{systemMessage}</div>
            )}
          </div>
        </div>

        {alerts.length > 0 && (
          <div className="alerts-container">
            <h3>Live Alerts</h3>
            {alerts.map(alert => (
              <div key={alert.id} className="alert-item">
                <p>{alert.text}</p>
                <button onClick={() => dismissAlert(alert.id)} className="dismiss-btn">×</button>
              </div>
            ))}
          </div>
        )}

      </div>
    </div>
  );
}

export default App;
