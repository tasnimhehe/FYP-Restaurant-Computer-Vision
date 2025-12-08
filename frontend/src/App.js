import React, { useState, useEffect, useRef, useCallback } from 'react';
import { 
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, 
  PieChart, Pie, Cell, LineChart, Line 
} from 'recharts';
import { 
  LayoutDashboard, Video, Users, Clock, UserCircle, 
  Sun, Moon, Eye, EyeOff, ZoomIn, ZoomOut, RotateCcw, Trash2, Coffee, Printer, Camera, X, Eraser 
} from 'lucide-react';
import './App.css';

const API_URL = "http://127.0.0.1:8000";

const ZONE_COLORS = {
  'Queue Zone': '#FFD700',   // Gold
  'Staff Zone': '#00FF00',   // Green
  'Tables Area': '#FFA500',  // Orange
  'default_table': '#00BFFF', // DeepSkyBlue
};

const CHART_COLORS = ['#0088FE', '#00C49F', '#FFBB28', '#FF8042', '#8884d8'];

// Helper for formatting short date string
const formatDateShort = (dateString) => {
  if (!dateString) return "";
  const d = new Date(dateString);
  if (isNaN(d.getTime())) return dateString.split(' ')[1]; 
  return `${d.getMonth()+1}/${d.getDate()} ${d.getHours().toString().padStart(2, '0')}:${d.getMinutes().toString().padStart(2, '0')}:${d.getSeconds().toString().padStart(2, '0')}`;
};

function App() {
  // --- UX/Accessibility State ---
  const [darkMode, setDarkMode] = useState(false);
  const [highContrast, setHighContrast] = useState(false); 
  const [textZoom, setTextZoom] = useState(100); 

  // --- View State ---
  const [currentView, setCurrentView] = useState('monitoring'); 

  // --- Dashboard State ---
  const [dashboardStats, setDashboardStats] = useState(null);
  const [alertLogs, setAlertLogs] = useState([]);
  const [selectedImage, setSelectedImage] = useState(null);
  const [timeRange, setTimeRange] = useState('weekly'); 

  // --- Monitoring State ---
  const [rois, setRois] = useState([]);
  const [drawingMode, setDrawingMode] = useState(null);
  const [currentPolygonPoints, setCurrentPolygonPoints] = useState([]);
  const [isDragging, setIsDragging] = useState(false);
  const [currentRectangle, setCurrentRectangle] = useState(null); 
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

  // --- Data Fetching (Wrapped in useCallback) ---
  const fetchPresets = useCallback(() => {
    fetch(`${API_URL}/presets`)
      .then(res => res.json())
      .then(data => { if (Array.isArray(data)) setPresets(data); })
      .catch(err => console.error("Error fetching presets:", err));
  }, []);

  const fetchRoisForPreset = useCallback((presetName) => {
    if (!presetName) { setRois([]); return; }
    fetch(`${API_URL}/presets/${presetName}`)
      .then(res => res.json())
      .then(data => { if (Array.isArray(data)) setRois(data); })
      .catch(err => console.error("Error fetching ROIs:", err));
  }, []);

  const fetchDashboardStats = useCallback(() => {
    const t = Date.now();
    fetch(`${API_URL}/dashboard-stats?t=${t}&time_range=${timeRange}`)
      .then(res => res.json())
      .then(data => setDashboardStats(data))
      .catch(err => console.error("Error fetching stats:", err));
    
    fetch(`${API_URL}/alerts-log?t=${t}`)
      .then(res => res.json())
      .then(data => setAlertLogs(data))
      .catch(err => console.error("Error fetching alerts:", err));
  }, [timeRange]);

  // --- Initial Load ---
  useEffect(() => { 
    fetchPresets();
    fetchDashboardStats();
  }, [fetchPresets, fetchDashboardStats]);

  // Refetch when view or timeRange changes
  useEffect(() => {
    if (currentView === 'dashboard') {
      fetchDashboardStats();
    }
  }, [currentView, timeRange, fetchDashboardStats]);

  // --- Handlers ---
  const handlePrint = (section = 'full') => {
    window.scrollTo(0, 0);
    if (section !== 'full') {
        document.body.classList.add(`print-section-${section}`);
    }
    window.dispatchEvent(new Event('resize'));
    setTimeout(() => {
      window.print();
      if (section !== 'full') {
        document.body.classList.remove(`print-section-${section}`);
      }
    }, 500);
  };
  
  const handleResetData = async () => {
    if (!window.confirm("Are you sure? This will delete ALL customer history and stats.")) return;
    try {
      await fetch(`${API_URL}/reset-data`, { method: "POST" });
      alert("Database Reset.");
      fetchDashboardStats(); 
    } catch (err) {
      alert("Error resetting data.");
    }
  };

  const handleDeletePreset = async () => {
    if (!selectedPreset) return;
    if (!window.confirm(`Are you sure you want to delete "${selectedPreset}"? This cannot be undone.`)) return;

    try {
      const res = await fetch(`${API_URL}/presets/${selectedPreset}`, { method: 'DELETE' });
      const data = await res.json();
      if (data.status === 'success') {
        alert("Deleted successfully.");
        setSelectedPreset(""); 
        setRois([]); 
        fetchPresets(); 
      } else {
        alert("Error: " + data.message);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const handleClearZones = () => {
    if (rois.length === 0) return;
    if (window.confirm("Clear all drawn zones? This cannot be undone.")) {
      setRois([]);
      setDrawingMode(null);
      setCurrentPolygonPoints([]);
      setCurrentRectangle(null);
    }
  };

  // --- Keyboard Handling ---
  useEffect(() => {
    const handleKey = (e) => {
      if (e.key === "Escape") {
        if (drawingMode || currentPolygonPoints.length > 0 || currentRectangle) {
          setCurrentPolygonPoints([]);
          setCurrentRectangle(null);
          setIsDragging(false);
          setDrawingMode(null);
        }
      }
      
      if (e.key === "Enter" && drawingMode?.type === 'polygon') {
        if (currentPolygonPoints.length < 3) {
          alert("A polygon needs at least 3 points.");
          return;
        }
        const newRoi = { name: drawingMode.name, type: 'polygon', coords: currentPolygonPoints };
        setRois(rois.filter(r => r.name !== drawingMode.name).concat(newRoi));
        setCurrentPolygonPoints([]);
        setDrawingMode(null);
      } 
    };

    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [drawingMode, currentPolygonPoints, rois, currentRectangle]);

  // --- Canvas Drawing Logic ---
  useEffect(() => {
    if (currentView !== 'monitoring') return;

    const canvas = canvasRef.current;
    if (!canvas) return; 
    
    const ctx = canvas.getContext("2d");
    const displayEl = videoDisplayRef.current;
    if (!displayEl) return;

    const rect = displayEl.getBoundingClientRect();
    canvas.width = rect.width;
    canvas.height = rect.height;

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    if (isAnalyzing) return; 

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

    if (drawingMode?.type === 'polygon' && currentPolygonPoints.length > 0) {
      const color = ZONE_COLORS[drawingMode.name] || '#FFFFFF';
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(currentPolygonPoints[0][0] * canvas.width, currentPolygonPoints[0][1] * canvas.height);
      currentPolygonPoints.forEach(([x, y]) => ctx.lineTo(x * canvas.width, y * canvas.height));
      ctx.stroke();
    }

    if (isDragging && currentRectangle) {
      ctx.strokeStyle = ZONE_COLORS.default_table;
      ctx.lineWidth = 1;
      const { start, end } = currentRectangle;
      ctx.strokeRect(start[0] * canvas.width, start[1] * canvas.height, (end[0] - start[0]) * canvas.width, (end[1] - start[1]) * canvas.height);
    }
    
  }, [rois, drawingMode, currentPolygonPoints, isDragging, currentRectangle, previewFrame, liveFrame, isAnalyzing, currentView]);

  // --- Drawing Handlers ---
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
    alert(`Drawing '${baseName}'.\n• Click and drag to draw a rectangle.\n• Release to save.\n• Press ESC to cancel.`);
  };

  const handleAutoDefineTableArea = () => {
    const tables = rois.filter(r => r.name.startsWith("Table ") && r.type === 'rectangle');
    if (tables.length === 0) {
      alert("Please draw at least one individual 'Table' first.");
      return;
    }

    let minX = 1, minY = 1, maxX = 0, maxY = 0;
    tables.forEach(t => {
      const [p1, p2] = t.coords;
      const tMinX = Math.min(p1[0], p2[0]);
      const tMaxX = Math.max(p1[0], p2[0]);
      const tMinY = Math.min(p1[1], p2[1]);
      const tMaxY = Math.max(p1[1], p2[1]);

      if (tMinX < minX) minX = tMinX;
      if (tMinY < minY) minY = tMinY;
      if (tMaxX > maxX) maxX = tMaxX;
      if (tMaxY > maxY) maxY = tMaxY;
    });

    const padding = 0.05; 
    minX = Math.max(0, minX - padding);
    minY = Math.max(0, minY - padding);
    maxX = Math.min(1, maxX + padding);
    maxY = Math.min(1, maxY + padding);

    const polyCoords = [
      [minX, minY],
      [maxX, minY],
      [maxX, maxY],
      [minX, maxY]
    ];

    const otherZones = rois.filter(r => r.name !== "Tables Area");
    setRois([...otherZones, { name: "Tables Area", type: 'polygon', coords: polyCoords }]);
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
    
    const width = Math.abs(end[0] - start[0]);
    const height = Math.abs(end[1] - start[1]);

    if (width < 0.02 || height < 0.02) {
      setIsDragging(false);
      setCurrentRectangle(null);
      return; 
    }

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
    const targetWidth = 1280;
    const aspectRatio = video.videoHeight / video.videoWidth;
    const targetHeight = targetWidth * aspectRatio;

    const canvas = document.createElement("canvas");
    canvas.width = targetWidth;
    canvas.height = targetHeight;
    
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

  const handleStartAnalysis = (mode) => {
    if (!selectedFile) return alert("Upload a video first.");
    if (!selectedPreset) return alert("Select an ROI preset first.");
    setIsAnalyzing(true);
    setSystemMessage("Connecting...");
    setLiveFrame(null);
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
        fetchDashboardStats();
      }
    };

    ws.onclose = () => { setIsAnalyzing(false); };
    ws.onerror = () => { setIsAnalyzing(false); };
  };

  const formatSeconds = (totalSeconds) => {
    if (!totalSeconds) return "0s";
    const m = Math.floor(totalSeconds / 60);
    const s = Math.floor(totalSeconds % 60);
    return m > 0 ? `${m}m ${s}s` : `${s}s`;
  };

  // --- RENDER ---
  return (
    <div 
      className={`App ${darkMode ? 'dark-mode' : ''}`} 
      style={{ 
        filter: highContrast ? 'grayscale(100%) contrast(120%)' : 'none',
        fontSize: `${textZoom}%` 
      }}
    >
      <video ref={videoRef} style={{ display: "none" }} onLoadedMetadata={captureFrame} onSeeked={captureFrame} />
      
      <div className="sidebar no-print">
        <h2>Menu</h2>
        <button 
          className={`nav-btn ${currentView === 'monitoring' ? 'active' : ''}`} 
          onClick={() => setCurrentView('monitoring')}
          disabled={isAnalyzing}
        >
          <Video size={18} /> Monitoring
        </button>
        <button 
          className={`nav-btn ${currentView === 'dashboard' ? 'active' : ''}`} 
          onClick={() => { setCurrentView('dashboard'); fetchDashboardStats(); }}
          disabled={isAnalyzing}
        >
          <LayoutDashboard size={18} /> Dashboard
        </button>

        <hr />
        
        {/* --- UX CONTROLS --- */}
        <h3>Accessibility</h3>
        <div className="ux-controls">
          <button onClick={() => setDarkMode(!darkMode)} title="Toggle Dark Mode">
            {darkMode ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <button onClick={() => setHighContrast(!highContrast)} title="B&W Mode">
            {highContrast ? <Eye size={18} /> : <EyeOff size={18} />}
          </button>
          
          <button onClick={() => setTextZoom(120)} title="Large Text">
            <ZoomIn size={18} />
          </button>
          
          <button onClick={() => setTextZoom(85)} title="Small Text">
            <ZoomOut size={18} />
          </button>
          
          <button onClick={() => setTextZoom(100)} title="Reset Text">
            <RotateCcw size={18} />
          </button>

          {/* Reset Data Button */}
          <button onClick={handleResetData} title="Reset All Data" style={{color: '#ff4d4f', borderColor: '#ff4d4f'}}>
            <Trash2 size={18} />
          </button>
        </div>
        <hr />

        {/* MONITORING CONTROLS */}
        {currentView === 'monitoring' && (
          <>
            <h3>Controls</h3>
            <input type="file" accept="video/mp4" onChange={handleVideoUpload} disabled={isAnalyzing} />
            {selectedFile && !isAnalyzing && (
              <div className="frame-scrubber">
                <p>Select Preview</p>
                <input style={{width: '100%'}} type="range" min="0" max={videoRef.current?.duration || 10} step="0.5" defaultValue="0" onInput={(e) => videoRef.current.currentTime = e.target.value} />
              </div>
            )}
            <hr />
            
            {/* Preset Management */}
            <div style={{display: 'flex', gap: '5px', marginBottom: '5px'}}>
              <select 
                onChange={handlePresetSelect} 
                value={selectedPreset} 
                style={{flexGrow: 1}}
              >
                <option value="">-- Load a Preset --</option>
                {presets.map(name => <option key={name} value={name}>{name}</option>)}
              </select>
              
              <button 
                onClick={handleDeletePreset} 
                disabled={!selectedPreset}
                title="Delete this preset"
                style={{width: 'auto', backgroundColor: '#ff4d4f', padding: '0 10px'}}
              >
                <X size={16} color="white" />
              </button>
            </div>

            <input type="text" placeholder="New preset name..." value={newPresetName} onChange={e => setNewPresetName(e.target.value)} />
            <button onClick={handleSavePreset} disabled={!newPresetName || rois.length === 0}>Save Preset</button>
            <button onClick={handleClearZones} disabled={rois.length === 0} style={{marginTop: '5px', backgroundColor: '#ff4d4f'}}>
              <Eraser size={16} style={{marginRight: '5px'}}/> Clear Drawings
            </button>
            <hr />
            <h3>Draw Zones</h3>
            <div style={{display:'grid', gap:'5px', gridTemplateColumns:'1fr 1fr'}}>
              <button onClick={() => startPolygonMode("Queue Zone")} disabled={!previewFrame}>Queue</button>
              <button onClick={() => startPolygonMode("Staff Zone")} disabled={!previewFrame}>Staff</button>
              
              <button onClick={() => startPolygonMode("Tables Area")} disabled={!previewFrame}>Table Area</button>
              
              <button onClick={() => startRectangleMode("Table")} disabled={!previewFrame}>+Table</button>

              <button 
                onClick={handleAutoDefineTableArea} 
                disabled={!previewFrame}
                title="Auto-draw area around existing tables"
                style={{backgroundColor: '#fa8c16', color: 'white', gridColumn: 'span 2'}}
              >
                Auto Area
              </button>
            </div>
            <hr />
            <h3>Analysis</h3>
            <button onClick={() => handleStartAnalysis("people_actions")} disabled={!selectedFile || !selectedPreset}>FOH Detection</button>
            <button onClick={() => handleStartAnalysis("tables")} disabled={!selectedFile || !selectedPreset}>Table Detection</button>
          </>
        )}
      </div>

      <div className="content">
        <header className="app-header">
          <h1>Restaurant FOH Monitoring System</h1>
          
          {currentView === 'dashboard' && (
            <div className="print-info">
              <span className="print-only">Report Generated: {new Date().toLocaleString()}</span>
              <button className="nav-btn no-print print-btn-floating" onClick={() => handlePrint('full')} title="Print Full Report">
                <Printer size={20} /> Print Full Report
              </button>
            </div>
          )}
        </header>
        
        {/* VIEW: MONITORING */}
        {currentView === 'monitoring' && (
          <>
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
                  onMouseLeave={handleMouseUp} 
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
          </>
        )}

        {/* VIEW: DASHBOARD */}
        {currentView === 'dashboard' && dashboardStats && (
          <div className="dashboard-container fade-in">
            
            {/* SECTION 1: METRICS */}
            <div className="section-header" style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'10px'}}>
              <h3>Key Metrics (Today)</h3>
              <button className="nav-btn no-print" onClick={() => handlePrint('stats')} title="Print Metrics Only">
                <Printer size={16} />
              </button>
            </div>

            <div className="stats-grid" style={{gridTemplateColumns: 'repeat(3, 1fr)'}}>
              <div className="stat-card">
                <div className="icon-wrapper blue"><Clock size={24} /></div>
                <div>
                  <h4>Avg Queue Wait</h4>
                  <h2>{formatSeconds(dashboardStats.avg_service_time)}</h2>
                </div>
              </div>
              <div className="stat-card">
                <div className="icon-wrapper green"><Users size={24} /></div>
                <div>
                  <h4>Total Customers</h4>
                  <h2>{dashboardStats.total_customers}</h2>
                </div>
              </div>
              <div className="stat-card">
                <div className="icon-wrapper blue" style={{backgroundColor:'#fff7e6', color:'#fa8c16'}}><Coffee size={24} /></div>
                <div>
                  <h4>Avg Table Occupancy</h4>
                  <h2>{dashboardStats.avg_table_occupancy} <span className="unit">min</span></h2>
                </div>
              </div>
            </div>

            <hr className="no-print" style={{margin:'20px 0'}}/>

            {/* SECTION 2: CHARTS */}
            <div className="section-header" style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'10px'}}>
              <div style={{display:'flex', alignItems:'center', gap:'15px'}}>
                <h3>Demographics & Trends</h3>
                <select 
                  className="no-print"
                  value={timeRange}
                  onChange={(e) => setTimeRange(e.target.value)}
                  style={{padding: '5px', borderRadius: '6px', border: '1px solid #ccc', fontSize: '14px'}}
                >
                  <option value="weekly">Last 7 Days</option>
                  <option value="monthly">Last 30 Days</option>
                </select>
              </div>
              <button className="nav-btn no-print" onClick={() => handlePrint('charts')} title="Print All Charts">
                <Printer size={16} /> 
              </button>
            </div>

            <div className="charts-grid">
              {/* Gender Chart */}
              <div className="chart-card print-target-gender">
                <div style={{display:'flex', justifyContent:'space-between', alignItems:'flex-start', marginBottom:'10px'}}>
                  <h3 style={{margin:0}}><UserCircle size={20} style={{marginRight:'10px'}}/> Gender Demographics</h3>
                </div>
                <ResponsiveContainer width="100%" height={300}>
                  <PieChart>
                    <Pie
                      data={dashboardStats.gender_data}
                      cx="50%" cy="50%"
                      innerRadius={60} outerRadius={80}
                      fill="#8884d8"
                      paddingAngle={5}
                      dataKey="value"
                      label
                      isAnimationActive={false}
                    >
                      {dashboardStats.gender_data.map((entry, index) => (
                        <Cell key={`cell-${index}`} fill={CHART_COLORS[index % CHART_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend />
                  </PieChart>
                </ResponsiveContainer>
              </div>

              {/* Age Chart */}
              <div className="chart-card print-target-age">
                <div style={{display:'flex', justifyContent:'space-between', alignItems:'flex-start', marginBottom:'10px'}}>
                  <h3 style={{margin:0}}><Users size={20} style={{marginRight:'10px'}}/> Age Distribution</h3>
                </div>
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={dashboardStats.age_data}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="name" />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Bar dataKey="value" fill="#8884d8" isAnimationActive={false}>
                      {dashboardStats.age_data.map((entry, index) => (
                        <Cell key={`cell-${index}`} fill={CHART_COLORS[index % CHART_COLORS.length]} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Peak Hours Chart */}
            <div className="chart-card print-target-peak" style={{marginTop: '20px'}}>
                <div style={{display:'flex', justifyContent:'space-between', alignItems:'flex-start', marginBottom:'10px'}}>
                  <h3 style={{margin:0}}><Clock size={20} style={{marginRight:'10px'}}/> Peak Queue Traffic ({timeRange})</h3>
                </div>
                <ResponsiveContainer width="100%" height={300}>
                  <LineChart data={dashboardStats.peak_hour_data}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="name" />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Legend />
                    <Line type="monotone" dataKey="customers" stroke="#8884d8" strokeWidth={3} activeDot={{ r: 8 }} isAnimationActive={false}/>
                  </LineChart>
                </ResponsiveContainer>
            </div>

            <hr className="no-print" style={{margin:'20px 0'}}/>

            {/* SECTION 3: LOGS */}
            <div className="log-section-container">
                <div className="section-header" style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'10px'}}>
                  <h3>Recent Activity Log</h3>
                  <button className="nav-btn no-print" onClick={() => handlePrint('logs')} title="Print Logs Only">
                    <Printer size={16} />
                  </button>
                </div>
                
                <div className="chart-card">
                    <div style={{maxHeight: '300px', overflowY: 'auto'}}>
                        <table className="log-table">
                            <thead>
                                <tr>
                                    <th>Time</th>
                                    <th>Category</th>
                                    <th>Description</th>
                                    <th>Snapshot</th>
                                </tr>
                            </thead>
                            <tbody>
                                {alertLogs.map(log => (
                                    <tr key={log.alertID}>
                                        <td className="time-cell">{log.timestamp.split(' ')[1]}</td>
                                        <td><span style={{
                                            padding: '2px 8px', borderRadius: '4px', fontSize: '12px', fontWeight: 'bold',
                                            backgroundColor: log.alertCategory === 'MONEY' ? '#fff1f0' : (log.alertCategory === 'HAND' ? '#e6f7ff' : '#f6ffed'),
                                            color: log.alertCategory === 'MONEY' ? '#f5222d' : (log.alertCategory === 'HAND' ? '#1890ff' : '#52c41a')
                                        }}>{log.alertCategory}</span></td>
                                        <td>{log.description}</td>
                                        <td>
                                          {log.alertCategory === 'MONEY' ? (
                                            <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
                                              {/* Start Snapshot (Detection) */}
                                              {log.snapshotPath ? (
                                                <div style={{display: 'flex', alignItems: 'center', gap: '5px'}}>
                                                  <button 
                                                    className="nav-btn" 
                                                    style={{padding:'4px', width:'auto', color: 'var(--accent-blue)', border: '1px solid var(--border-color)'}} 
                                                    title={`Detected: ${log.moneyStartTime}`}
                                                    onClick={() => setSelectedImage(`${API_URL}/screenshots/money/${log.snapshotPath}`)}
                                                  >
                                                    <Camera size={14} />
                                                  </button>
                                                  <span style={{fontSize: '11px', color: '#666'}}>
                                                    {formatDateShort(log.moneyStartTime || log.timestamp)}
                                                  </span>
                                                </div>
                                              ) : <span style={{fontSize: '10px', color: '#ccc'}}>No Det.</span>}
                                              
                                              {/* End Snapshot (Removal) */}
                                              {log.endSnapshotPath ? (
                                                <div style={{display: 'flex', alignItems: 'center', gap: '5px'}}>
                                                  <button 
                                                    className="nav-btn" 
                                                    style={{padding:'4px', width:'auto', color: '#52c41a', border: '1px solid var(--border-color)'}} 
                                                    title={`Removed: ${log.moneyEndTime}`}
                                                    onClick={() => setSelectedImage(`${API_URL}/screenshots/money/${log.endSnapshotPath}`)}
                                                  >
                                                    <Eraser size={14} />
                                                  </button>
                                                  <span style={{fontSize: '11px', color: '#666'}}>
                                                    {formatDateShort(log.moneyEndTime)}
                                                  </span>
                                                </div>
                                              ) : (log.snapshotPath && <span style={{fontSize: '10px', color: '#fa8c16'}}>Pending...</span>)}
                                            </div>
                                          ) : '-'}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>
            
            {/* PRINT FOOTER */}
            <footer className="print-footer">
              <hr/>
              <p>Report Generated: {new Date().toLocaleString()}</p>
            </footer>
          </div>
        )}
      </div>

      {/* SNAPSHOT MODAL */}
      {selectedImage && (
        <div className="modal-overlay" onClick={() => setSelectedImage(null)}>
          <div className="modal-content" onClick={e => e.stopPropagation()}>
            <button className="close-btn" onClick={() => setSelectedImage(null)}><X size={24}/></button>
            <img src={selectedImage} alt="Alert Snapshot" style={{maxWidth:'100%', maxHeight:'80vh', borderRadius: '8px'}} />
          </div>
        </div>
      )}
    </div>
  );
}

export default App;