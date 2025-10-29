import os
# We must run the setup script first
print("--- Running Database Setup ---")
os.system("python src/database/setup_database.py")

# Now, import the handler and test it
from src.database import handler as db_handler

print("\n--- Testing Database Handler ---")
print("Adding dummy customers C0001 and C0002...")
db_handler.add_customer_if_not_exists('C0001', 'Adult', 'M')
db_handler.add_customer_if_not_exists('C0002', 'Child', 'F')

print("Logging dummy behavior for customer C0001...")
db_handler.log_behavior('C0001', 'Queuing')

print("\nTest complete. Use the 'SQLite' VS Code extension to inspect 'restaurant_monitoring.db'.")