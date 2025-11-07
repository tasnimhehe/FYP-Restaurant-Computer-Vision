# src/database/handler.py

import sqlite3
import json
from datetime import datetime

DB_PATH = 'restaurant_monitoring.db'

def add_customer_if_not_exists(customer_id):
    # This function remains unchanged
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        sql = "INSERT OR IGNORE INTO Customer (customerID) VALUES (?)"
        cursor.execute(sql, (customer_id,))
        conn.commit()
    except sqlite3.Error as e:
        print(f"Database error in add_customer_if_not_exists: {e}")
    finally:
        conn.close()

def log_event(event_id, customer_id, behaviour_name, screenshot_path, money_name=None):
    # This function remains unchanged
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT behaviourTypeID FROM BehaviourTypes WHERE behaviourName = ?", (behaviour_name,))
        result = cursor.fetchone()
        if result is None: return
        behaviour_type_id = result[0]
        money_type_id = None
        if money_name:
            cursor.execute("SELECT moneyTypeID FROM MoneyTypes WHERE moneyName = ?", (money_name,))
            result = cursor.fetchone()
            if result: money_type_id = result[0]
        start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
        sql = """
        INSERT INTO EventLog (eventID, customerID, behaviourTypeID, moneyTypeID, startTime, screenshot_path)
        VALUES (?, ?, ?, ?, ?, ?)
        """
        cursor.execute(sql, (event_id, customer_id, behaviour_type_id, money_type_id, start_time, screenshot_path))
        conn.commit()
        print(f"Successfully logged event: '{behaviour_name}' for {money_name or customer_id}")
    except sqlite3.Error as e:
        print(f"Database error in log_event: {e}")
    finally:
        conn.close()

# --- REVISED ROI FUNCTIONS ---
def save_rois(rois):
    """ Deletes all existing ROIs and saves a new set using the 'coords' object. """
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Area")
        rois_to_insert = []
        for roi in rois:
            # Convert the 'coords' object to a JSON string for storage
            coordinates_str = json.dumps(roi['coords'])
            rois_to_insert.append((roi['name'], coordinates_str))
        cursor.executemany("INSERT INTO Area (areaName, coordinates) VALUES (?, ?)", rois_to_insert)
        conn.commit()
        print(f"Successfully saved {len(rois)} ROIs to the database.")
    except sqlite3.Error as e:
        print(f"Database error in save_rois: {e}")
    finally:
        conn.close()

def get_rois():
    """ Retrieves all ROIs and formats them with a 'coords' object. """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    rois = []
    try:
        cursor.execute("SELECT areaName, coordinates FROM Area")
        rows = cursor.fetchall()
        for row in rows:
            # Convert the JSON string back into the 'coords' object
            rois.append({
                "name": row["areaName"],
                "coords": json.loads(row["coordinates"])
            })
        print(f"Successfully retrieved {len(rois)} ROIs from the database.")
    except sqlite3.Error as e:
        print(f"Database error in get_rois: {e}")
    finally:
        conn.close()
    return rois