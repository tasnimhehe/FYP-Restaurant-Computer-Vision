import sqlite3
import json
from datetime import datetime, timedelta

DB_PATH = 'restaurant_monitoring.db'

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

def _insert_master_alert(cursor, category, ref_id, description, timestamp):
    alert_id = f"{category}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    sql = "INSERT INTO AlertLog (alertID, alertCategory, referenceID, description, timestamp, isAcknowledged) VALUES (?, ?, ?, ?, ?, 0)"
    cursor.execute(sql, (alert_id, category, ref_id, description, timestamp))

def start_unattended_money_event(money_type_str, detected_items, snapshot_path):
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row_id = None
    try:
        cursor.execute("SELECT moneyTypeID FROM MoneyTypes WHERE typeName = ?", (money_type_str,))
        row = cursor.fetchone()
        money_type_id = row[0] if row else 1 
        cursor.execute("INSERT INTO UnattendedMoneyLog (moneyTypeID, detectedItems, snapshotPath, startTime) VALUES (?, ?, ?, ?)", 
                       (money_type_id, detected_items, snapshot_path, timestamp))
        row_id = cursor.lastrowid
        desc = f"Unattended {money_type_str}: {detected_items}"
        _insert_master_alert(cursor, "MONEY", row_id, desc, timestamp)
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error money start: {e}")
    finally: conn.close()
    return row_id

def end_unattended_money_event(row_id, snapshot_path):
    if row_id is None: return
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("UPDATE UnattendedMoneyLog SET endTime = ?, endSnapshotPath = ? WHERE moneyLogID = ?", 
                       (end_time, snapshot_path, row_id))
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error money end: {e}")
    finally: conn.close()

def start_table_status_event(table_name, status):
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row_id = None
    try:
        cursor.execute("INSERT INTO TableStatusLog (tableName, status, startTime) VALUES (?, ?, ?)", 
                       (table_name, status, timestamp))
        row_id = cursor.lastrowid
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

def start_queue_wait_event(customer_id):
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row_id = None
    try:
        cursor.execute("INSERT INTO QueueWaitLog (customerID, startTime) VALUES (?, ?)", (customer_id, timestamp))
        row_id = cursor.lastrowid
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error queue start: {e}")
    finally: conn.close()
    return row_id

def end_queue_wait_event(row_id):
    if row_id is None: return
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("UPDATE QueueWaitLog SET endTime = ? WHERE queueLogID = ?", (end_time, row_id))
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error queue end: {e}")
    finally: conn.close()

def log_queue_long_wait_alert(row_id, customer_id, seconds):
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        desc = f"Long Wait: Customer {customer_id} (>10s)"
        _insert_master_alert(cursor, "QUEUE", row_id, desc, timestamp)
        conn.commit()
    except sqlite3.Error as e: print(f"DB Error queue alert: {e}")
    finally: conn.close()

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

def reset_analytics_data():
    conn = sqlite3.connect(DB_PATH); cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Customer"); cursor.execute("DELETE FROM ServiceTimeLog")
        cursor.execute("DELETE FROM AlertLog"); cursor.execute("DELETE FROM UnattendedMoneyLog")
        cursor.execute("DELETE FROM TableStatusLog"); cursor.execute("DELETE FROM HandRaiseLog")
        cursor.execute("DELETE FROM QueueWaitLog")
        conn.commit()
    finally: conn.close()

def get_recent_alerts(limit=50):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    alerts = []
    
    # Get today's date string
    today_str = datetime.now().strftime("%Y-%m-%d")

    try:
        # UPDATED SQL: Added WHERE clause to filter for Today only
        sql = """
            SELECT 
                A.alertID, 
                A.alertCategory, 
                A.description, 
                A.timestamp,
                M.snapshotPath,
                M.endSnapshotPath,
                M.startTime as moneyStartTime,
                M.endTime as moneyEndTime
            FROM AlertLog AS A
            LEFT JOIN UnattendedMoneyLog AS M 
            ON A.referenceID = M.moneyLogID AND A.alertCategory = 'MONEY'
            WHERE date(A.timestamp) = ?
            ORDER BY A.timestamp DESC 
            LIMIT ?
        """
        cursor.execute(sql, (today_str, limit))
        rows = cursor.fetchall()
        for row in rows: 
            alerts.append(dict(row))
    finally: 
        conn.close()
    return alerts

def get_dashboard_stats(time_range="weekly"):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    stats = { "total_customers": 0, "avg_service_time": 0, "avg_table_occupancy": 0, "gender_data": [], "age_data": [], "peak_hour_data": [] }
    
    today_date_obj = datetime.now()
    today_str = today_date_obj.strftime("%Y-%m-%d")
    today_id_pattern = f"session_{today_date_obj.strftime('%Y%m%d')}%" 
    
    days_back = 30 if time_range == "monthly" else 7
    cutoff_date = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%d")
    
    try:
        # LIVE METRICS
        cursor.execute("SELECT COUNT(*) FROM Customer WHERE customerID LIKE ?", (today_id_pattern,))
        stats["total_customers"] = cursor.fetchone()[0]

        cursor.execute("SELECT SUM((julianday(endTime) - julianday(startTime)) * 86400), SUM(customersServed) FROM ServiceTimeLog WHERE endTime IS NOT NULL AND date(startTime) = ?", (today_str,))
        row = cursor.fetchone()
        stats["avg_service_time"] = round(row[0] / row[1]) if (row and row[0] and row[1]) else 0

        cursor.execute("SELECT AVG((julianday(endTime) - julianday(startTime)) * 1440) FROM TableStatusLog WHERE status = 'occupied' AND endTime IS NOT NULL AND date(startTime) = ?", (today_str,))
        avg_occ = cursor.fetchone()[0]
        stats["avg_table_occupancy"] = round(avg_occ, 1) if avg_occ else 0

        # CHARTS
        date_extract_sql = "substr(customerID, 9, 4) || '-' || substr(customerID, 13, 2) || '-' || substr(customerID, 15, 2)"

        cursor.execute(f"SELECT gender, COUNT(*) as count FROM Customer WHERE gender IS NOT NULL AND {date_extract_sql} >= ? GROUP BY gender", (cutoff_date,))
        for row in cursor.fetchall(): stats["gender_data"].append({"name": row["gender"], "value": row["count"]})

        cursor.execute(f"SELECT ageGroup, COUNT(*) as count FROM Customer WHERE ageGroup IS NOT NULL AND {date_extract_sql} >= ? GROUP BY ageGroup", (cutoff_date,))
        for row in cursor.fetchall(): stats["age_data"].append({"name": row["ageGroup"], "value": row["count"]})

        cursor.execute("SELECT strftime('%H', startTime) as hour, SUM(customersServed) as count FROM ServiceTimeLog WHERE date(startTime) >= ? GROUP BY hour ORDER BY hour", (cutoff_date,))
        rows = cursor.fetchall()
        hours_map = {f"{i:02d}": 0 for i in range(24)} 
        for row in rows: 
            if row['hour']: hours_map[row['hour']] = row['count']
        for hour, count in hours_map.items():
            h_int = int(hour)
            suffix = "AM" if h_int < 12 else "PM"
            disp_h = h_int if h_int <= 12 else h_int - 12
            if disp_h == 0: disp_h = 12
            stats["peak_hour_data"].append({ "name": f"{disp_h} {suffix}", "customers": count })

    except sqlite3.Error as e: print(f"DB Error in get_dashboard_stats: {e}")
    finally: conn.close()
    
    return stats