import sqlite3

# --- CONFIGURATION ---
DB_PATH = 'restaurant_monitoring.db' # The database file will be created in the root of your project folder.

def create_connection(db_file):
    """ Create a database connection to the SQLite database specified by db_file """
    conn = None
    try:
        conn = sqlite3.connect(db_file)
        print(f"SQLite version: {sqlite3.version}")
        print(f"Successfully connected to database at '{db_file}'")
    except sqlite3.Error as e:
        print(e)
    return conn

def create_table(conn, create_table_sql):
    """ Create a table from the create_table_sql statement """
    try:
        cursor = conn.cursor()
        cursor.execute(create_table_sql)
    except sqlite3.Error as e:
        print(e)

def main():
    """ Main function to create the database and all tables """
    
    sql_create_customer_table = """
    CREATE TABLE IF NOT EXISTS Customer (
        customerID VARCHAR(5) PRIMARY KEY,
        ageGroup VARCHAR(7),
        gender VARCHAR(1)
    );
    """

    sql_create_behaviour_table = """
    CREATE TABLE IF NOT EXISTS Behaviour (
    behaviourID VARCHAR(4) PRIMARY KEY,
    customerID VARCHAR(5),
    behaviourName TEXT,
    confidenceScore DECIMAL,
    repeatMovement INT,
    startTime TEXT,
    endTime TEXT,
    durationInMinutes INT,
    suspicious INTEGER NOT NULL DEFAULT 0 CHECK(suspicious IN (0, 1)),
    FOREIGN KEY (customerID) REFERENCES Customer (customerID)
);
"""

    sql_create_area_table = """
    CREATE TABLE IF NOT EXISTS Area (
        areaID VARCHAR(5) PRIMARY KEY,
        areaName TEXT NOT NULL,
        description TEXT
    );
    """
    
    sql_create_money_table = """
    CREATE TABLE IF NOT EXISTS Money (
        moneyID VARCHAR(5) PRIMARY KEY,
        areaID VARCHAR(5),
        moneyType VARCHAR(10),
        FOREIGN KEY (areaID) REFERENCES Area (areaID)
    );
    """
    
    sql_create_crowd_density_log_table = """
    CREATE TABLE IF NOT EXISTS CrowdDensityLog (
        crowdDensityID VARCHAR(5) PRIMARY KEY,
        areaID VARCHAR(5),
        customerCount INT NOT NULL,
        timestamp TEXT NOT NULL,
        FOREIGN KEY (areaID) REFERENCES Area (areaID)
    );
    """

    sql_create_alert_table = """
    CREATE TABLE IF NOT EXISTS Alert (
        alertID VARCHAR(4) PRIMARY KEY,
        behaviourID VARCHAR(4),
        crowdDensityID VARCHAR(5),
        moneyID VARCHAR(5),
        description TEXT,
        alertType TEXT NOT NULL,
        FOREIGN KEY (behaviourID) REFERENCES Behaviour (behaviourID),
        FOREIGN KEY (crowdDensityID) REFERENCES CrowdDensityLog (crowdDensityID),
        FOREIGN KEY (moneyID) REFERENCES Money (moneyID)
    );
    """

    # Create a database connection
    conn = create_connection(DB_PATH)

    # Create tables
    if conn is not None:
        print("Creating tables...")
        create_table(conn, sql_create_customer_table)
        create_table(conn, sql_create_behaviour_table)
        create_table(conn, sql_create_area_table)
        create_table(conn, sql_create_money_table)
        create_table(conn, sql_create_crowd_density_log_table)
        create_table(conn, sql_create_alert_table)
        
        conn.close()
        print("Database tables created successfully and connection is closed.")
    else:
        print("Error! cannot create the database connection.")

# This part allows the script to be run directly from the command line
if __name__ == '__main__':
    main()