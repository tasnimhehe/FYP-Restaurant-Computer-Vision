# src/database/handler.py

import sqlite3
import json
from datetime import datetime

DB_PATH = 'restaurant_monitoring.db'

# --- Preset Management ---

def get_all_presets():
    """Retrieves a list of all preset names."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    presets = []
    try:
        cursor.execute("SELECT presetName FROM Presets ORDER BY presetName")
        rows = cursor.fetchall()
        presets = [row[0] for row in rows]
    except sqlite3.Error as e:
        print(f"Database error in get_all_presets: {e}")
    finally:
        conn.close()
    return presets

def get_rois_for_preset(preset_name):
    """Retrieves all ROIs associated with a specific preset name."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    rois = []
    try:
        cursor.execute("""
            SELECT T2.areaName, T2.coordinates 
            FROM Presets AS T1 
            JOIN Area AS T2 ON T1.presetID = T2.presetID 
            WHERE T1.presetName = ?
        """, (preset_name,))
        rows = cursor.fetchall()
        for row in rows:
            rois.append({
                "name": row["areaName"],
                "coords": json.loads(row["coordinates"])
            })
    except sqlite3.Error as e:
        print(f"Database error in get_rois_for_preset: {e}")
    finally:
        conn.close()
    return rois

def save_preset(preset_name, rois):
    """Saves a new preset and its associated ROIs."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        # Step 1: Insert the preset name and get its ID
        cursor.execute("INSERT OR IGNORE INTO Presets (presetName) VALUES (?)", (preset_name,))
        cursor.execute("SELECT presetID FROM Presets WHERE presetName = ?", (preset_name,))
        preset_id_result = cursor.fetchone()
        if not preset_id_result:
            raise Exception("Failed to create or find preset ID.")
        preset_id = preset_id_result[0]

        # Step 2: Delete any old ROIs for this preset to ensure a clean save
        cursor.execute("DELETE FROM Area WHERE presetID = ?", (preset_id,))

        # Step 3: Insert the new ROIs
        rois_to_insert = []
        for roi in rois:
            coordinates_str = json.dumps(roi['coords'])
            rois_to_insert.append((preset_id, roi['name'], coordinates_str))
        
        cursor.executemany("INSERT INTO Area (presetID, areaName, coordinates) VALUES (?, ?, ?)", rois_to_insert)
        conn.commit()
        print(f"Successfully saved preset '{preset_name}' with {len(rois)} ROIs.")
    except sqlite3.Error as e:
        print(f"Database error in save_preset: {e}")
        conn.rollback()
    finally:
        conn.close()

# --- Logging Functions ---

def log_service_time(start_time, end_time, customers_served):
    """Logs a completed service session to the database."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        sql = "INSERT INTO ServiceTimeLog (startTime, endTime, customersServed) VALUES (?, ?, ?)"
        cursor.execute(sql, (start_time, end_time, customers_served))
        conn.commit()
        print(f"Logged service session: {customers_served} customers.")
    except sqlite3.Error as e:
        print(f"Database error in log_service_time: {e}")
    finally:
        conn.close()

# Other logging functions (add_customer_if_not_exists, log_event) remain the same
def add_customer_if_not_exists(customer_id):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT OR IGNORE INTO Customer (customerID) VALUES (?)", (customer_id,))
        conn.commit()
    finally:
        conn.close()


def log_alert(alert_type, full_description):
    """Logs a triggered alert to the AlertLog table."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        alert_id = f"{alert_type}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        event_id_placeholder = "EVT_PLACEHOLDER"

        # You may need to add the 'description' column to your database if it is missing.
        # If you get an error like "no such column: description", run the database setup again
        # or manually add it.
        sql = """INSERT INTO AlertLog (alertID, eventID, alertType, timestamp, description) 
                 VALUES (?, ?, ?, ?, ?)"""
        cursor.execute(sql, (alert_id, event_id_placeholder, alert_type, timestamp, full_description))
        conn.commit()
        print(f"Logged Alert: {alert_type}")
    except sqlite3.Error as e:
        print(f"Database error in log_alert: {e}")
    finally:
        conn.close()