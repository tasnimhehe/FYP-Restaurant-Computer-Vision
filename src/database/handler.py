import sqlite3
import uuid # To generate unique IDs
import datetime

DB_PATH = 'restaurant_monitoring.db' # The DB file will be in the project's root folder

def add_customer_if_not_exists(customer_id, age_group="Adult", gender="Unknown"):
    """Adds a new customer. Does nothing if the customer ID already exists."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO Customer (customerID, ageGroup, gender) VALUES (?, ?, ?)",
                       (customer_id, age_group, gender))
        conn.commit()
    finally:
        if conn:
            conn.close()

def log_behavior(customer_id, behavior_name):
    """Logs a new behavior event for a customer."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        behavior_id = str(uuid.uuid4())[:4] # Create a random 4-char ID like 'B001'
        start_time = datetime.datetime.now().isoformat()
        cursor.execute("INSERT INTO Behaviour (behaviourID, customerID, behaviourName, startTime) VALUES (?, ?, ?, ?)",
                       (behavior_id, customer_id, behavior_name, start_time))
        conn.commit()
        print(f"Logged behavior '{behavior_name}' for customer '{customer_id}'.")
    finally:
        if conn:
            conn.close()