from fastapi import FastAPI
from pydantic import BaseModel
import sys

# This line is crucial for allowing main.py to find your handler module
sys.path.append('src/database')
import handler as db_handler

# Create the FastAPI application
app = FastAPI(title="Restaurant Monitoring API")

# Define a Pydantic model to validate the incoming data
class BehaviorLog(BaseModel):
    customer_id: str
    behavior_name: str

@app.get("/")
def get_status():
    """Endpoint to check if the API is online."""
    return {"status": "API is running"}

@app.post("/log-behavior")
def log_behavior_endpoint(behavior_data: BehaviorLog):
    """Endpoint to receive behavior data and log it to the database."""
    try:
        # First, make sure the customer exists in the DB (or add them)
        db_handler.add_customer_if_not_exists(behavior_data.customer_id)
        
        # Now, log the specific behavior
        db_handler.log_behavior(behavior_data.customer_id, behavior_data.behavior_name)
        
        return {"status": "success", "message": "Behavior logged."}
    except Exception as e:
        return {"status": "error", "message": str(e)}