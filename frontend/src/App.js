import React, { useState } from 'react';
import './App.css';

function App() {
  // These are "state" variables to hold our data.
  // The warnings you saw are because we aren't using the 'set' functions yet. That's okay!
  const [occupiedTables, setOccupiedTables] = useState(0);
  const [unoccupiedTables, setUnoccupiedTables] = useState(0);
  const [dirtyTables, setDirtyTables] = useState(0);
  const [cleanTables, setCleanTables] = useState(0);
  const [videoSrc, setVideoSrc] = useState(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);

  // This function is called when a user selects a video file.
  const handleVideoUpload = (event) => {
    const file = event.target.files[0];
    if (file) {
      const url = URL.createObjectURL(file);
      setVideoSrc(url);
    }
  };

  // --- NEW FUNCTIONALITY FOR BUTTONS ---

  // Placeholder function for starting the analysis
  const handleStartAnalysis = () => {
    if (!videoSrc) {
      alert("Please upload a video first.");
      return;
    }
    console.log("Starting analysis...");
    setIsAnalyzing(true);
    // In the future, this will call the backend API.
  };

  // Placeholder function for stopping the analysis
  const handleStopAnalysis = () => {
    console.log("Stopping analysis...");
    setIsAnalyzing(false);
    // In the future, this will tell the backend to stop processing.
  };


  return (
    <div className="App">
      {/* Main container for the whole application */}
      <div className="main-container">

        {/* Sidebar for controls */}
        <div className="sidebar">
          <h2>Controls</h2>
          <input type="file" accept="video/mp4" onChange={handleVideoUpload} />
          {/* We disable the buttons when analysis is running/stopped to prevent errors */}
          <button onClick={handleStartAnalysis} disabled={isAnalyzing}>Start Analysis</button>
          <button onClick={handleStopAnalysis} disabled={!isAnalyzing}>Stop Analysis</button>
        </div>

        {/* Main content area */}
        <div className="content">
          {/* --- MODIFIED HEADER SECTION --- */}
          <header className="app-header">
            <h1>Restaurant FOH Monitoring System</h1>
          </header>

          {/* KPI Cards at the top */}
          <div className="kpi-container">
            <div className="kpi-card"><h3>{occupiedTables}</h3><p>Occupied Tables</p></div>
            <div className="kpi-card"><h3>{unoccupiedTables}</h3><p>Unoccupied Tables</p></div>
            <div className="kpi-card"><h3>{dirtyTables}</h3><p>Dirty Tables</p></div>
            <div className="kpi-card"><h3>{cleanTables}</h3><p>Clean Tables</p></div>
          </div>

          {/* Video Display Area */}
          <div className="video-display">
            {videoSrc ? (
              <video src={videoSrc} controls autoPlay muted loop width="100%"></video>
            ) : (
              <div className="placeholder">Upload a video to begin monitoring</div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default App;