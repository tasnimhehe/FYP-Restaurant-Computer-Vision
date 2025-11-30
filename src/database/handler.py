# src/database/handler.py

import sqlite3
import json
from datetime import datetime

DB_PATH = 'restaurant_monitoring.db'

# --- PRESETS (Unchanged) ---
def get_all_presets():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    presets = [row[0] for row in cursor.execute("SELECT presetName FROM Presets ORDER BY presetName")]
    conn.close()
    return presets

def get_rois_for_preset(preset_name):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row 
    cursor = conn.cursor()
    rois = []
    try:
        cursor.execute("""
            SELECT T2.areaName, T2.areaType, T2.coordinates 
            FROM Presets AS T1 
            JOIN Area AS T2 ON T1.presetID = T2.presetID 
            WHERE T1.presetName = ?
        """, (preset_name,))
        rows = cursor.fetchall()
        for row in rows:
            rois.append({ "name": row["areaName"], "type": row["areaType"], "coords": json.loads(row["coordinates"]) })
    except sqlite3.Error as e: print(f"DB Error: {e}")
    finally: conn.close()
    return rois

def save_preset(preset_name, rois):
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        cursor.execute("INSERT OR IGNORE INTO Presets (presetName) VALUES (?)", (preset_name,))
        cursor.execute("SELECT presetID FROM Presets WHERE presetName = ?", (preset_name,))
        preset_id = cursor.fetchone()[0]
        cursor.execute("DELETE FROM Area WHERE presetID = ?", (preset_id,))
        rois_to_insert = []
        for roi in rois:
            rois_to_insert.append((preset_id, roi['name'], roi.get('type', 'polygon'), json.dumps(roi['coords'])))
        cursor.executemany("INSERT INTO Area (presetID, areaName, areaType, coordinates) VALUES (?, ?, ?, ?)", rois_to_insert)
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error: {e}"); conn.rollback()
    finally: conn.close()

# --- ALERT HELPER ---
def _insert_master_alert(cursor, category, ref_id, description, timestamp):
    alert_id = f"{category}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    sql = "INSERT INTO AlertLog (alertID, alertCategory, referenceID, description, timestamp, isAcknowledged) VALUES (?, ?, ?, ?, ?, 0)"
    cursor.execute(sql, (alert_id, category, ref_id, description, timestamp))

# --- 1. UNATTENDED MONEY ---
def start_unattended_money_event(money_type_str, detected_items):
    """Inserts start record, logs alert, returns row ID."""
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row_id = None
    try:
        cursor.execute("SELECT moneyTypeID FROM MoneyTypes WHERE typeName = ?", (money_type_str,))
        row = cursor.fetchone()
        money_type_id = row[0] if row else 1 # Default

        # Insert Detail (End Time NULL)
        cursor.execute("INSERT INTO UnattendedMoneyLog (moneyTypeID, detectedItems, snapshotPath, startTime) VALUES (?, ?, '', ?)", 
                       (money_type_id, detected_items, timestamp))
        row_id = cursor.lastrowid
        
        # Log Alert
        desc = f"Unattended {money_type_str}: {detected_items}"
        _insert_master_alert(cursor, "MONEY", row_id, desc, timestamp)
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error money start: {e}")
    finally: conn.close()
    return row_id

def end_unattended_money_event(row_id):
    """Updates the record with endTime."""
    if row_id is None: return
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("UPDATE UnattendedMoneyLog SET endTime = ? WHERE moneyLogID = ?", (end_time, row_id))
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error money end: {e}")
    finally: conn.close()

# --- 2. TABLE STATUS ---
def start_table_status_event(table_name, status):
    """Logs start of a status (e.g. Dirty), Alert, returns ID."""
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row_id = None
    try:
        cursor.execute("INSERT INTO TableStatusLog (tableName, status, startTime) VALUES (?, ?, ?)", 
                       (table_name, status, timestamp))
        row_id = cursor.lastrowid
        
        # We only alert on specific statuses to avoid spam, or alert all changes.
        # User requirement implies tracking 'how long table has been dirty'.
        if status in ['unoccupied_dirty']: 
            desc = f"{table_name} is now {status}"
            _insert_master_alert(cursor, "TABLE", row_id, desc, timestamp)
        
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error table start: {e}")
    finally: conn.close()
    return row_id

def end_table_status_event(row_id):
    if row_id is None: return
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("UPDATE TableStatusLog SET endTime = ? WHERE tableLogID = ?", (end_time, row_id))
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error table end: {e}")
    finally: conn.close()

# --- 3. HAND RAISE ---
def start_hand_raise_event(location_name):
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row_id = None
    try:
        cursor.execute("INSERT INTO HandRaiseLog (locationName, startTime) VALUES (?, ?)", (location_name, timestamp))
        row_id = cursor.lastrowid
        desc = f"Assistance Required at {location_name}"
        _insert_master_alert(cursor, "HAND", row_id, desc, timestamp)
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error hand start: {e}")
    finally: conn.close()
    return row_id

def end_hand_raise_event(row_id):
    if row_id is None: return
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("UPDATE HandRaiseLog SET endTime = ? WHERE handLogID = ?", (end_time, row_id))
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error hand end: {e}")
    finally: conn.close()

# --- 4. QUEUE WAIT ---
def start_queue_wait_event(customer_id):
    """Logs when a customer enters queue logic."""
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row_id = None
    try:
        cursor.execute("INSERT INTO QueueWaitLog (customerID, startTime) VALUES (?, ?)", (customer_id, timestamp))
        row_id = cursor.lastrowid
        # Note: We usually don't alert IMMEDIATELY on queue entry, only if long wait.
        # But for database integrity we record entry time.
        # The logic file will trigger a separate 'Long Wait' alert via websocket if needed, 
        # or we can insert an AlertLog entry here if you want 'Customer Entered' alert.
        # Adhering to prompt: "record how long... waited until staff came".
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error queue start: {e}")
    finally: conn.close()
    return row_id

def end_queue_wait_event(row_id):
    """Logs when staff arrives (Service started)."""
    if row_id is None: return
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("UPDATE QueueWaitLog SET endTime = ? WHERE queueLogID = ?", (end_time, row_id))
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error queue end: {e}")
    finally: conn.close()

def log_queue_long_wait_alert(row_id, customer_id, seconds):
    """Helper to just insert an alert for an EXISTING queue log."""
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        desc = f"Long Wait: Customer {customer_id} (>30s)"
        _insert_master_alert(cursor, "QUEUE", row_id, desc, timestamp)
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error queue alert: {e}")
    finally: conn.close()


# --- GENERAL ---
def log_service_time(start_time, end_time, customers_served):
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO ServiceTimeLog (startTime, endTime, customersServed) VALUES (?, ?, ?)", (start_time, end_time, customers_served))
        conn.commit()
    finally: conn.close()

def update_customer_demographics(customer_id, gender, age_group):
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        cursor.execute("INSERT OR REPLACE INTO Customer (customerID, ageGroup, gender) VALUES (?, ?, ?)", (str(customer_id), age_group, gender))
        conn.commit()
    finally: conn.close()

def get_dashboard_stats():
    conn = sqlite3.connect(DB_PATH); conn.row_factory = sqlite3.Row; cursor = conn.cursor()
    stats = { "total_customers": 0, "avg_service_time": 0, "gender_data": [], "age_data": [] }
    try:
        cursor.execute("SELECT COUNT(*) FROM Customer")
        stats["total_customers"] = cursor.fetchone()[0]
        cursor.execute("SELECT SUM((julianday(endTime) - julianday(startTime)) * 86400) as total_duration, SUM(customersServed) as total_served FROM ServiceTimeLog")
        row = cursor.fetchone()
        if row and row['total_duration'] and row['total_served'] and row['total_served'] > 0:
            stats["avg_service_time"] = round(row['total_duration'] / row['total_served'])
        cursor.execute("SELECT gender, COUNT(*) as count FROM Customer WHERE gender IS NOT NULL GROUP BY gender")
        for row in cursor.fetchall(): stats["gender_data"].append({"name": row["gender"], "value": row["count"]})
        cursor.execute("SELECT ageGroup, COUNT(*) as count FROM Customer WHERE ageGroup IS NOT NULL GROUP BY ageGroup")
        for row in cursor.fetchall(): stats["age_data"].append({"name": row["ageGroup"], "value": row["count"]})
    finally: conn.close()
    return stats

def reset_analytics_data():
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Customer"); cursor.execute("DELETE FROM ServiceTimeLog")
        cursor.execute("DELETE FROM AlertLog"); cursor.execute("DELETE FROM UnattendedMoneyLog")
        cursor.execute("DELETE FROM TableStatusLog"); cursor.execute("DELETE FROM HandRaiseLog")
        cursor.execute("DELETE FROM QueueWaitLog")
        conn.commit()
    finally: conn.close()