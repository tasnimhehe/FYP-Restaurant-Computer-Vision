# FYP Restaurant Computer Vision

A Final Year Project delivering a real-time computer vision system for customer service time tracking and behavior monitoring in restaurants. The system detects and tracks customers/staff on live camera feeds, measures wait/service durations, and surfaces the data through a web dashboard.

<!-- Badges (edit or remove as needed) -->
![Python](https://img.shields.io/badge/Python-3.10+-blue)
![YOLOv8](https://img.shields.io/badge/YOLOv8-Ultralytics-purple)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-teal)
![React](https://img.shields.io/badge/React-Frontend-61DAFB)

---

📽️ *[Insert demo video link/embed here]*

A short walkthrough of the pipeline: camera feed → detection (YOLOv8) → tracking (DeepSORT) → duration logging → live dashboard.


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


## Screenshots

<!-- Drag-and-drop images into a GitHub issue or place them in a /docs folder, then reference them like this: -->

| Detection & Tracking | Dashboard |
|---|---|
| ![detection](docs/screenshot-detection.png) | ![dashboard](docs/screenshot-dashboard.png) |

---


## Author


| Name | Programme | University |
|---|---|---|
| Alia Tasnim binti Baco | Bachelor in Data Science (Honours) | Tunku Abdul Rahman University of Management and Technology (TARUMT)|
| Cason Soh Kai Sheng | Bachelor in Data Science (Honours) | Tunku Abdul Rahman University of Management and Technology (TARUMT)|
