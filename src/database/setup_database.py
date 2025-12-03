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
        print(f"Error executing SQL: {e}")

def main():
    conn = create_connection(DB_PATH)

    if conn is not None:
        print("--- Checking Database Schema ---")
        
        # --- CRITICAL FIX: COMMENTED OUT DROP COMMANDS ---
        # Only uncomment these if you WANT to wipe everything manually
        # execute_sql(conn, "DROP TABLE IF EXISTS EventLog")
        # execute_sql(conn, "DROP TABLE IF EXISTS AlertLog")
        # execute_sql(conn, "DROP TABLE IF EXISTS MoneyTypes")
        # execute_sql(conn, "DROP TABLE IF EXISTS UnattendedMoneyLog")
        # execute_sql(conn, "DROP TABLE IF EXISTS TableStatusLog")
        # execute_sql(conn, "DROP TABLE IF EXISTS HandRaiseLog")
        # execute_sql(conn, "DROP TABLE IF EXISTS QueueWaitLog")
        # ---------------------------------------------------

        print("--- Creating/Updating Tables ---")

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

        sql_create_customer_table = """
        CREATE TABLE IF NOT EXISTS Customer ( 
            customerID TEXT PRIMARY KEY, 
            ageGroup TEXT, 
            gender TEXT 
        );
        """

        sql_create_service_time_log = """
        CREATE TABLE IF NOT EXISTS ServiceTimeLog (
            logID INTEGER PRIMARY KEY AUTOINCREMENT,
            startTime TEXT NOT NULL,
            endTime TEXT NOT NULL,
            customersServed INTEGER NOT NULL
        );
        """

        sql_create_money_types = """
        CREATE TABLE IF NOT EXISTS MoneyTypes ( 
            moneyTypeID INTEGER PRIMARY KEY AUTOINCREMENT, 
            typeName TEXT NOT NULL UNIQUE 
        );
        """

        sql_create_money_log = """
        CREATE TABLE IF NOT EXISTS UnattendedMoneyLog (
            moneyLogID INTEGER PRIMARY KEY AUTOINCREMENT,
            moneyTypeID INTEGER,
            detectedItems TEXT,
            snapshotPath TEXT,
            endSnapshotPath TEXT,
            startTime TEXT NOT NULL,
            endTime TEXT,
            FOREIGN KEY (moneyTypeID) REFERENCES MoneyTypes (moneyTypeID)
        );
        """

        sql_create_table_log = """
        CREATE TABLE IF NOT EXISTS TableStatusLog (
            tableLogID INTEGER PRIMARY KEY AUTOINCREMENT,
            tableName TEXT NOT NULL,
            status TEXT NOT NULL,
            startTime TEXT NOT NULL,
            endTime TEXT
        );
        """

        sql_create_hand_log = """
        CREATE TABLE IF NOT EXISTS HandRaiseLog (
            handLogID INTEGER PRIMARY KEY AUTOINCREMENT,
            locationName TEXT NOT NULL,
            startTime TEXT NOT NULL,
            endTime TEXT
        );
        """

        sql_create_queue_log = """
        CREATE TABLE IF NOT EXISTS QueueWaitLog (
            queueLogID INTEGER PRIMARY KEY AUTOINCREMENT,
            customerID TEXT NOT NULL,
            startTime TEXT NOT NULL,
            endTime TEXT,
            FOREIGN KEY (customerID) REFERENCES Customer (customerID)
        );
        """

        sql_create_alert_log = """
        CREATE TABLE IF NOT EXISTS AlertLog ( 
            alertID TEXT PRIMARY KEY, 
            alertCategory TEXT NOT NULL, 
            referenceID INTEGER NOT NULL, 
            description TEXT, 
            timestamp TEXT NOT NULL, 
            isAcknowledged INTEGER NOT NULL DEFAULT 0
        );
        """

        execute_sql(conn, sql_create_presets_table)
        execute_sql(conn, sql_create_area_table)
        execute_sql(conn, sql_create_customer_table)
        execute_sql(conn, sql_create_service_time_log)
        execute_sql(conn, sql_create_money_types)
        execute_sql(conn, sql_create_money_log)
        execute_sql(conn, sql_create_table_log)
        execute_sql(conn, sql_create_hand_log)
        execute_sql(conn, sql_create_queue_log)
        execute_sql(conn, sql_create_alert_log)

        cursor = conn.cursor()
        currencies = [('MYR',), ('DOLLAR',), ('PESO',), ('MIXED',)]
        cursor.executemany("INSERT OR IGNORE INTO MoneyTypes (typeName) VALUES (?)", currencies)
        conn.commit()
        conn.close()
        print("Database check complete. No data was deleted.")
    else:
        print("Error! Cannot create the database connection.")

if __name__ == '__main__':
    main()