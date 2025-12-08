import sqlite3
import random
from datetime import datetime, timedelta

DB_PATH = 'restaurant_monitoring.db'

def seed_data():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    print("--- Seeding Fake Historical Data (Last 60 Days) ---")
    
    # 1. Clear existing analytics
    cursor.execute("DELETE FROM ServiceTimeLog")
    cursor.execute("DELETE FROM Customer")
    cursor.execute("DELETE FROM TableStatusLog")
    cursor.execute("DELETE FROM AlertLog")
    cursor.execute("DELETE FROM UnattendedMoneyLog")
    cursor.execute("DELETE FROM HandRaiseLog")
    cursor.execute("DELETE FROM QueueWaitLog")
    
    # 2. Generate Data up to YESTERDAY (So Today is empty/real)
    end_date = datetime.now() - timedelta(days=1)
    start_date = end_date - timedelta(days=60)
    
    current_day = start_date
    customer_counter = 1
    
    while current_day <= end_date:
        day_str = current_day.strftime("%Y-%m-%d")
        # Format for ID: YYYYMMDD
        date_id_str = current_day.strftime("%Y%m%d")
        
        is_weekend = current_day.weekday() >= 4 
        num_customers = random.randint(30, 60) if is_weekend else random.randint(10, 30)
        
        if current_day.day % 10 == 0:
            print(f"Generating data for {day_str}...")
        
        for _ in range(num_customers):
            # Random time
            hour = random.randint(10, 21)
            minute = random.randint(0, 59)
            time_str = f"{hour:02d}{minute:02d}00" # HHMMSS
            
            s_time = current_day.replace(hour=hour, minute=minute, second=0)
            s_time_formatted = s_time.strftime("%Y-%m-%d %H:%M:%S")
            
            # Duration
            duration_mins = random.randint(2, 15)
            e_time = s_time + timedelta(minutes=duration_mins)
            e_time_formatted = e_time.strftime("%Y-%m-%d %H:%M:%S")
            
            # --- 1. Service Log ---
            cursor.execute(
                "INSERT INTO ServiceTimeLog (startTime, endTime, customersServed) VALUES (?, ?, ?)",
                (s_time_formatted, e_time_formatted, 1) 
            )
            
            # --- 2. Customer (FIXED ID FORMAT) ---
            # Format: session_YYYYMMDD_HHMMSS_ID
            c_id = f"session_{date_id_str}_{time_str}_{customer_counter}"
            
            gender = random.choice(['Male', 'Female'])
            age = random.choice(['Adult', 'Adult', 'Adult', 'Child', 'Senior'])
            cursor.execute(
                "INSERT INTO Customer (customerID, ageGroup, gender) VALUES (?, ?, ?)",
                (c_id, age, gender)
            )
            customer_counter += 1

            # --- 3. Table Status ---
            if random.random() > 0.3: 
                t_duration = random.randint(20, 60) 
                t_e_time = s_time + timedelta(minutes=t_duration)
                table_num = f"Table {random.randint(1, 5)}"
                cursor.execute(
                    "INSERT INTO TableStatusLog (tableName, status, startTime, endTime) VALUES (?, ?, ?, ?)",
                    (table_num, "occupied", s_time_formatted, t_e_time.strftime("%Y-%m-%d %H:%M:%S"))
                )

        current_day += timedelta(days=1)

    conn.commit()
    conn.close()
    print("--- Seeding Complete! ---")

if __name__ == '__main__':
    seed_data()