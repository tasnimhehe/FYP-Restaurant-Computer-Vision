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
    presets = [row[0] for row in cursor.execute("SELECT presetName FROM Presets ORDER BY presetName")]
    conn.close()
    return presets

def get_rois_for_preset(preset_name):
    """Retrieves all ROIs (including their type) for a specific preset name."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row # This lets us access columns by name
    cursor = conn.cursor()
    rois = []
    try:
        # MODIFIED: Select the new areaType column
        cursor.execute("""
            SELECT T2.areaName, T2.areaType, T2.coordinates 
            FROM Presets AS T1 
            JOIN Area AS T2 ON T1.presetID = T2.presetID 
            WHERE T1.presetName = ?
        """, (preset_name,))
        rows = cursor.fetchall()
        for row in rows:
            rois.append({
                "name": row["areaName"],
                "type": row["areaType"], # Add the type to the output
                "coords": json.loads(row["coordinates"])
            })
    except sqlite3.Error as e:
        print(f"Database error in get_rois_for_preset: {e}")
    finally:
        conn.close()
    return rois

def save_preset(preset_name, rois):
    """Saves a new preset and its associated ROIs, including their type."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT OR IGNORE INTO Presets (presetName) VALUES (?)", (preset_name,))
        cursor.execute("SELECT presetID FROM Presets WHERE presetName = ?", (preset_name,))
        preset_id = cursor.fetchone()[0]

        cursor.execute("DELETE FROM Area WHERE presetID = ?", (preset_id,))

        rois_to_insert = []
        for roi in rois:
            # Get the type, default to 'polygon' if not provided for backward compatibility
            roi_type = roi.get('type', 'polygon') 
            coordinates_str = json.dumps(roi['coords'])
            rois_to_insert.append((preset_id, roi['name'], roi_type, coordinates_str))
        
        # MODIFIED: Insert into the new areaType column
        cursor.executemany(
            "INSERT INTO Area (presetID, areaName, areaType, coordinates) VALUES (?, ?, ?, ?)", 
            rois_to_insert
        )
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

def update_customer_demographics(customer_id, gender, age_group):
    """Updates the customer record with gender and age group."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        # Use INSERT OR REPLACE so we update if entry exists, or insert if new
        sql = """
        INSERT OR REPLACE INTO Customer (customerID, ageGroup, gender) 
        VALUES (?, ?, ?)
        """
        cursor.execute(sql, (str(customer_id), age_group, gender))
        conn.commit()
        # print(f"Updated Customer {customer_id}: {gender}, {age_group}") # Debug
    except sqlite3.Error as e:
        print(f"Database error in update_customer_demographics: {e}")
    finally:
        conn.close()

# ... existing imports ...

def get_dashboard_stats():
    """Aggregates data for the dashboard."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    stats = {
        "total_customers": 0,
        "avg_service_time": 0,
        "gender_data": [],
        "age_data": []
    }
    
    try:
        # 1. Total Unique Customers
        cursor.execute("SELECT COUNT(*) FROM Customer")
        stats["total_customers"] = cursor.fetchone()[0]

        # 2. Average Service Time (Seconds per Customer)
        # Logic: Sum of ALL durations / Sum of ALL customers served
        # 86400 is seconds in a day (Julianday is in days)
        cursor.execute("""
            SELECT 
                SUM((julianday(endTime) - julianday(startTime)) * 86400) as total_duration,
                SUM(customersServed) as total_served
            FROM ServiceTimeLog
        """)
        row = cursor.fetchone()
        if row and row['total_duration'] and row['total_served'] and row['total_served'] > 0:
            avg_seconds = row['total_duration'] / row['total_served']
            stats["avg_service_time"] = round(avg_seconds) # Return raw seconds
        else:
            stats["avg_service_time"] = 0

        # 3. Gender Demographics
        cursor.execute("SELECT gender, COUNT(*) as count FROM Customer WHERE gender IS NOT NULL GROUP BY gender")
        rows = cursor.fetchall()
        for row in rows:
            stats["gender_data"].append({"name": row["gender"], "value": row["count"]})

        # 4. Age Demographics
        cursor.execute("SELECT ageGroup, COUNT(*) as count FROM Customer WHERE ageGroup IS NOT NULL GROUP BY ageGroup")
        rows = cursor.fetchall()
        for row in rows:
            stats["age_data"].append({"name": row["ageGroup"], "value": row["count"]})

    except sqlite3.Error as e:
        print(f"DB Error in get_dashboard_stats: {e}")
    finally:
        conn.close()
    
    return stats


def reset_analytics_data():
    """Wipes all analytics data from the database."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        # Delete data but keep tables
        cursor.execute("DELETE FROM Customer")
        cursor.execute("DELETE FROM ServiceTimeLog")
        cursor.execute("DELETE FROM AlertLog")
        cursor.execute("DELETE FROM EventLog")
        conn.commit()
        print("Database analytics flushed.")
    except sqlite3.Error as e:
        print(f"Error resetting database: {e}")
    finally:
        conn.close()