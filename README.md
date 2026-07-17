# FYP Restaurant Computer Vision

A Final Year Project delivering a real-time computer vision system for customer service time tracking and behavior monitoring in restaurants. The system detects and tracks customers/staff on live camera feeds, measures wait/service durations, and surfaces the data through a web dashboard.

<!-- Badges (edit or remove as needed) -->
![Python](https://img.shields.io/badge/Python-3.10+-blue)
![YOLOv8](https://img.shields.io/badge/YOLOv8-Ultralytics-purple)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-teal)
![React](https://img.shields.io/badge/React-Frontend-61DAFB)
![License](https://img.shields.io/badge/License-MIT-green)

---

## Demo

<!--
OPTION A (recommended): Upload your video directly through a GitHub issue/PR draft,
then paste the resulting user-attachments URL on its own line below — GitHub renders
it as a playable inline video automatically.

Example:
https://github.com/user-attachments/assets/your-video-id-here

OPTION B: Short looping GIF for an instant preview, e.g.:
![demo](docs/demo.gif)
-->

📽️ *[Insert demo video link/embed here]*

A short walkthrough of the pipeline: camera feed → detection (YOLOv8) → tracking (DeepSORT) → duration logging → live dashboard.

---

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [System Architecture](#system-architecture)
- [Prerequisites](#prerequisites)
- [Installation & Setup](#installation--setup)
- [Running the Project](#running-the-project)
- [Project Structure](#project-structure)
- [Screenshots](#screenshots)
- [Known Issues / Limitations](#known-issues--limitations)
- [Future Work](#future-work)
- [Author](#author)
- [License](#license)

---

## Overview

Restaurants often lack an objective way to measure how long customers wait to be served, or how long staff spend at each table. This project uses computer vision to automate that tracking:

- Detects people in a video feed using **YOLOv8**.
- Assigns and maintains consistent IDs across frames using **DeepSORT**.
- Calculates dwell time / service duration per tracked individual.
- Stores events in a database and exposes them via a **FastAPI** backend.
- Visualizes live and historical data through a **React** dashboard.

> Note: This is a Final Year Project built for academic evaluation. It is a working prototype, not a production-hardened system — see [Limitations](#known-issues--limitations).

---

## Features

- 🎯 Real-time person detection and multi-object tracking
- ⏱️ Automatic service/wait time calculation per customer
- 📊 Live dashboard with tables, charts, and historical logs
- 🗄️ Persistent storage via a local SQLite database
- 🔌 REST API for querying tracking and timing data

---

## Tech Stack

| Layer | Technology |
|---|---|
| Object Detection | YOLOv8 (Ultralytics) |
| Object Tracking | DeepSORT |
| Backend / API | Python, FastAPI |
| Database | SQLite |
| Frontend | React |
| Language | Python 3.10+, JavaScript |

---

## System Architecture

<!--
If you have a diagram, add it here, e.g.:
![architecture](docs/architecture.png)
Otherwise a short text description works too.
-->

```
Camera / Video Feed
        │
        ▼
   YOLOv8 Detector ───▶ DeepSORT Tracker
        │
        ▼
  Duration & Event Logger
        │
        ▼
   FastAPI Backend  ───▶  SQLite Database
        │
        ▼
   React Dashboard (real-time view)
```

---

## Prerequisites

- Python 3.10+
- Node.js 16+ and npm
- A virtual environment tool (`venv`)
- (Optional) A webcam or sample video file for testing

---

## Installation & Setup

1. **Clone the repository**
   ```bash
   git clone https://github.com/<your-username>/FYP-Restaurant-Computer-Vision.git
   cd FYP-Restaurant-Computer-Vision
   ```

2. **Set up the Python virtual environment**
   ```bash
   python -m venv venv
   source venv/Scripts/activate   # Windows (Git Bash)
   # source venv/bin/activate     # macOS/Linux
   pip install -r requirements.txt
   ```

3. **Install frontend dependencies**
   ```bash
   cd frontend
   npm install
   cd ..
   ```

---

## Running the Project

You'll need **two terminals** running at the same time.

### Terminal 1 — Backend

```bash
source venv/Scripts/activate
```
Confirm `(venv)` appears in your prompt.

```bash
python src/database/setup_database.py
python src/database/seeder.py
```
This creates and seeds `restaurant_monitoring.db`. Confirm the file appears in your project directory.

```bash
uvicorn main:app --reload
```
The API will be available at `http://localhost:8000` (docs at `http://localhost:8000/docs`).

### Terminal 2 — Frontend

```bash
cd frontend
npm start
```
The dashboard will open at `http://localhost:3000`.

---

## Project Structure

<!-- Adjust this to match your actual folder layout -->
```
FYP-Restaurant-Computer-Vision/
├── src/
│   ├── database/
│   │   ├── setup_database.py
│   │   └── seeder.py
│   ├── detection/          # YOLOv8 inference logic
│   ├── tracking/           # DeepSORT tracking logic
│   └── ...
├── frontend/                # React dashboard
├── main.py                  # FastAPI entry point
├── requirements.txt
└── README.md
```

---

## Screenshots

<!-- Drag-and-drop images into a GitHub issue or place them in a /docs folder, then reference them like this: -->

| Detection & Tracking | Dashboard |
|---|---|
| ![detection](docs/screenshot-detection.png) | ![dashboard](docs/screenshot-dashboard.png) |

---

## Known Issues / Limitations

- [List any accuracy limitations, e.g. occlusion handling, lighting sensitivity]
- [Note if it's tested on recorded video only vs. live camera]
- [Any performance/FPS constraints]

---

## Future Work

- [ ] [e.g. Improve re-identification after occlusion]
- [ ] [e.g. Deploy as a Docker container]
- [ ] [e.g. Add staff-specific behavior analytics]

---

## Author

**[Your Name]**
Final Year Project — [Your Programme/University]
[LinkedIn / Email / Portfolio link]

---

## License

This project is licensed under the [MIT License](LICENSE) — adjust if your university requires different terms.
