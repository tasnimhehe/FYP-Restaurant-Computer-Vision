// frontend/src/App.js

import React, { useState, useEffect, useRef } from 'react';
import './App.css';

const API_URL = "http://127.0.0.1:8000";
const WS_URL = "ws://127.0.0.1:8000/ws/video-stream";

function App() {
  const [kpis, setKpis] = useState({ occupied_tables: 0, unoccupied_tables: 0, dirty_tables: 0, clean_tables: 0 });
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [systemMessage, setSystemMessage] = useState("Upload a video to begin.");
  const [selectedFile, setSelectedFile] = useState(null);
  const [liveFrame, setLiveFrame] = useState(null);
  const websocket = useRef(null);

  useEffect(() => {
    return () => { if (websocket.current) websocket.current.close(); };
  }, []);

  const handleVideoUpload = (event) => {
    const file = event.target.files[0];
    if (file) {
      setSelectedFile(file);
      setLiveFrame(null);
      setSystemMessage("Video selected. Choose a detection mode.");
    }
  };

  const handleStartAnalysis = (detectionMode) => {
    if (!selectedFile) {
      alert("Please upload a video file first.");
      return;
    }
    if (websocket.current && websocket.current.readyState === WebSocket.OPEN) {
      websocket.current.close();
    }
    
    setIsAnalyzing(true);
    setSystemMessage("Connecting to backend...");
    setLiveFrame(null); // Clear previous stream

    websocket.current = new WebSocket(WS_URL);

    websocket.current.onopen = () => {
      console.log("WebSocket connected.");
      uploadVideo(detectionMode); // Pass the mode to the upload function
    };

    websocket.current.onmessage = (event) => {
      const data = JSON.parse(event.data);
      if (data.image) setLiveFrame(data.image);
      if (data.kpis) setKpis(data.kpis);
      if (data.status === 'finished') {
        setSystemMessage("Analysis complete. Upload a new video or start again.");
        setIsAnalyzing(false);
        websocket.current.close();
      }
    };

    websocket.current.onclose = () => { console.log("WebSocket disconnected."); setIsAnalyzing(false); };
    websocket.current.onerror = (error) => { console.error("WebSocket error:", error); alert("WebSocket connection failed."); setIsAnalyzing(false);};
  };

  const uploadVideo = async (detectionMode) => {
    const formData = new FormData();
    formData.append("video_file", selectedFile);
    formData.append("detection_mode", detectionMode); // Send the correct mode
    
    setSystemMessage(`Uploading and starting '${detectionMode}' analysis...`);

    try {
      const response = await fetch(`${API_URL}/upload-and-process`, { method: "POST", body: formData });
      const result = await response.json();
      if (!response.ok) throw new Error(result.message);
      setSystemMessage("Processing... Stream should start shortly.");
    } catch (error) {
      console.error("Error uploading video:", error);
      alert(`Error: ${error.message}`);
      setIsAnalyzing(false);
    }
  };

  return (
    <div className="App">
      <div className="main-container">
        <div className="sidebar">
          <h2>Controls</h2>
          <input type="file" accept="video/mp4" onChange={handleVideoUpload} disabled={isAnalyzing} />
          <p>Detection Mode:</p>
          <button onClick={() => handleStartAnalysis('people_actions')} disabled={isAnalyzing || !selectedFile}>
            Detect People & Actions
          </button>
          <button onClick={() => handleStartAnalysis('tables')} disabled={isAnalyzing || !selectedFile}>
            Detect Tables
          </button>
        </div>
        <div className="content">
          <header className="app-header"><h1>Restaurant FOH Monitoring System</h1></header>
          <div className="kpi-container">
            <div className="kpi-card"><h3>{kpis.occupied_tables}</h3><p>Occupied</p></div>
            <div className="kpi-card"><h3>{kpis.unoccupied_tables}</h3><p>Unoccupied</p></div>
            <div className="kpi-card"><h3>{kpis.dirty_tables}</h3><p>Dirty</p></div>
            <div className="kpi-card"><h3>{kpis.clean_tables}</h3><p>Clean</p></div>
          </div>
          <div className="video-display">
            {liveFrame ? ( <img src={liveFrame} alt="Live feed" width="100%" /> ) : ( <div className="placeholder">{systemMessage}</div> )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default App;