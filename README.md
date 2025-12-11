# FYP-Restaurant-Computer-Vision
A Final Year Project of computer vision system for real-time customer service time tracking and behavior monitoring in restaurants. Built with Python, YOLOv8, DeepSORT, FastAPI, and React.

1. to run, open two bash terminal

bash terminal 1:

**source venv/Scripts/activate**

make sure (venv) in there

**python src/database/setup_database.py**

**python src/database/seeder.py**

make sure database popped out, restaurant_monitoring.db

**uvicorn main:app --reload**


bash terminal 2:

**cd frontend**

**npm start**
