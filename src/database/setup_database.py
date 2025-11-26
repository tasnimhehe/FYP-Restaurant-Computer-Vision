# src/database/setup_database.py

import sqlite3

DB_PATH = 'restaurant_monitoring.db'

def create_connection(db_file):
    conn = None
    try:
        conn = sqlite3.connect(db_file)
        print(f"Successfully connected to database at '{db_file}'")
    except sqlite3.Error as e:
        print(e)
    return conn

def execute_sql(conn, sql_statement):
    try:
        cursor = conn.cursor()
        cursor.execute(sql_statement)
    except sqlite3.Error as e:
        print(e)

def main():
    # --- SQL Table Definitions ---
    sql_create_presets_table = """
    CREATE TABLE IF NOT EXISTS Presets (
        presetID INTEGER PRIMARY KEY AUTOINCREMENT,
        presetName TEXT NOT NULL UNIQUE
    );
    """

    sql_create_area_table = """
    CREATE TABLE IF NOT EXISTS Area (
        areaID INTEGER PRIMARY KEY AUTOINCREMENT,
        presetID INTEGER NOT NULL,
        areaName TEXT NOT NULL,
        areaType TEXT NOT NULL DEFAULT 'polygon',
        coordinates TEXT NOT NULL,
        FOREIGN KEY (presetID) REFERENCES Presets (presetID)
    );
    """

    sql_create_service_time_log_table = """
    CREATE TABLE IF NOT EXISTS ServiceTimeLog (
        logID INTEGER PRIMARY KEY AUTOINCREMENT,
        startTime TEXT NOT NULL,
        endTime TEXT NOT NULL,
        customersServed INTEGER NOT NULL
    );
    """
    
    # --- Other tables (mostly unchanged) ---
    sql_create_customer_table = """
    CREATE TABLE IF NOT EXISTS Customer ( 
        customerID TEXT PRIMARY KEY, 
        ageGroup TEXT, 
        gender TEXT 
    );
    """
    
    sql_create_behaviour_types_table = """
    CREATE TABLE IF NOT EXISTS BehaviourTypes ( 
        behaviourTypeID INTEGER PRIMARY KEY AUTOINCREMENT, 
        behaviourName TEXT NOT NULL UNIQUE, 
        isSuspicious INTEGER NOT NULL DEFAULT 0 
    );
    """

    sql_create_money_types_table = """
    CREATE TABLE IF NOT EXISTS MoneyTypes ( 
        moneyTypeID INTEGER PRIMARY KEY AUTOINCREMENT, 
        moneyName TEXT NOT NULL UNIQUE 
    );
    """
    
    sql_create_event_log_table = """
    CREATE TABLE IF NOT EXISTS EventLog ( 
        eventID TEXT PRIMARY KEY, 
        customerID TEXT, 
        behaviourTypeID INTEGER NOT NULL, 
        moneyTypeID INTEGER, 
        startTime TEXT NOT NULL, 
        endTime TEXT, 
        screenshot_path TEXT, 
        FOREIGN KEY (customerID) REFERENCES Customer (customerID), 
        FOREIGN KEY (behaviourTypeID) REFERENCES BehaviourTypes (behaviourTypeID), 
        FOREIGN KEY (moneyTypeID) REFERENCES MoneyTypes (moneyTypeID) 
    );
    """
    
    sql_create_alert_log_table = """
    CREATE TABLE IF NOT EXISTS AlertLog ( 
        alertID TEXT PRIMARY KEY, 
        eventID TEXT NOT NULL, 
        alertType TEXT NOT NULL, 
        timestamp TEXT NOT NULL, 
        isAcknowledged INTEGER NOT NULL DEFAULT 0,
        description TEXT 
    );
    """
    
    conn = create_connection(DB_PATH)

    if conn is not None:
        print("Creating tables...")
        execute_sql(conn, sql_create_presets_table)
        execute_sql(conn, sql_create_area_table)
        execute_sql(conn, sql_create_service_time_log_table)
        execute_sql(conn, sql_create_customer_table)
        execute_sql(conn, sql_create_behaviour_types_table)
        execute_sql(conn, sql_create_money_types_table)
        execute_sql(conn, sql_create_event_log_table)
        execute_sql(conn, sql_create_alert_log_table)
        
        # --- Pre-populate Lookup Tables ---
        cursor = conn.cursor()
        behaviours = [('long_wait', 1), ('unattended_item', 1), ('hand_raise', 0), ('queuing', 0)]
        cursor.executemany("INSERT OR IGNORE INTO BehaviourTypes (behaviourName, isSuspicious) VALUES (?, ?)", behaviours)
        money_notes = [('RM1',), ('RM5',), ('RM10',), ('RM20',), ('RM50',), ('RM100',)]
        cursor.executemany("INSERT OR IGNORE INTO MoneyTypes (moneyName) VALUES (?)", money_notes)
        
        conn.commit()
        conn.close()
        print("Database setup complete.")
    else:
        print("Error! Cannot create the database connection.")

if __name__ == '__main__':
    main()