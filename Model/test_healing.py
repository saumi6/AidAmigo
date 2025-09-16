import sys
import os
import mysql.connector
from datetime import datetime, timedelta
import random

def setup_test_data(wound_id, user_id, num_points=4, wound_type="burns"):
    """
    Set up test data in the wound_analysis table for a specific wound ID.
    This will first check if the table exists and create it if needed.
    """
    try:
        # Connect to database
        conn = mysql.connector.connect(
            host='localhost',
            user='root',
            password='password',  # Update this to match your password
            database='aidamigo'
        )
        cursor = conn.cursor()
        
        # Check if wound_analysis table exists
        cursor.execute("""
            SELECT COUNT(*)
            FROM information_schema.tables
            WHERE table_schema = 'aidamigo' AND table_name = 'wound_analysis'
        """)
        
        if cursor.fetchone()[0] == 0:
            print("Creating wound_analysis table...")
            cursor.execute("""
                CREATE TABLE wound_analysis (
                    wound_id INT,
                    user_id INT NOT NULL,
                    pwat INT NOT NULL,
                    timestamp DATETIME NOT NULL
                )
            """)
            print("Table created successfully")
        
        # First, check if data already exists for this wound_id
        cursor.execute("SELECT COUNT(*) FROM wound_analysis WHERE wound_id = %s", (wound_id,))
        if cursor.fetchone()[0] > 0:
            # Ask if we should clear existing data
            user_input = input(f"Data already exists for wound ID {wound_id}. Clear it? (y/n): ")
            if user_input.lower() == 'y':
                cursor.execute("DELETE FROM wound_analysis WHERE wound_id = %s", (wound_id,))
                print(f"Cleared existing data for wound ID {wound_id}")
            else:
                print("Using existing data")
                conn.close()
                return
        
        # Generate test data points
        # Start with a high PWAT score that decreases over time
        initial_pwat = 20 + random.randint(0, 5)  # Random starting point between 20-25
        current_time = datetime.now()
        
        # Starting timestamp (going back in time)
        start_time = current_time - timedelta(days=30)
        
        data_points = []
        for i in range(num_points):
            # Calculate timestamp and PWAT for this point
            point_time = start_time + timedelta(days=(30 * i // (num_points - 1)))
            
            # PWAT decreases over time (with some randomness)
            decrease_factor = i / (num_points - 1)  # 0 to 1
            pwat = initial_pwat - int(decrease_factor * (initial_pwat - 5) + random.randint(-2, 2))
            # Ensure PWAT doesn't go below 1
            pwat = max(1, pwat)
            
            data_points.append((wound_id, user_id, pwat, point_time))
        
        # Insert the data points
        cursor.executemany(
            "INSERT INTO wound_analysis (wound_id, user_id, pwat, timestamp) VALUES (%s, %s, %s, %s)",
            data_points
        )
        conn.commit()
        
        print(f"Inserted {num_points} data points for wound ID {wound_id}")
        
        # Create or update a wound type record if it doesn't exist
        cursor.execute("SELECT COUNT(*) FROM wounds WHERE wound_id = %s", (wound_id,))
        if cursor.fetchone()[0] == 0:
            # Try to create a minimal wound record
            try:
                cursor.execute("""
                    INSERT INTO wounds (wound_id, user_id, wound_type, pwat, tth) 
                    VALUES (%s, %s, %s, %s, %s)
                """, (wound_id, user_id, wound_type, initial_pwat, 14))
                conn.commit()
                print(f"Created wound record for wound ID {wound_id} with type '{wound_type}'")
            except Exception as e:
                print(f"Note: Could not create wounds record: {e}")
                print("This is okay if you're only testing healing.py directly")
        
        conn.close()
        
    except mysql.connector.Error as err:
        print(f"Database error: {err}")
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}")
        sys.exit(1)

def run_healing_test(wound_id):
    """Run the healing.py script directly with the provided wound ID"""
    # Set up the output path
    output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_output")
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, f"wound_{wound_id}_graph.png")
    
    print(f"Running healing.py for wound ID {wound_id}...")
    print(f"Output will be saved to: {output_path}")
    
    # Run the healing.py script
    cmd = f"python healing.py {wound_id} {output_path}"
    print(f"Running command: {cmd}")
    os.system(cmd)
    
    if os.path.exists(output_path):
        print(f"Healing test complete. Graph saved to: {output_path}")
        print("Open this file to view the generated graph.")
    else:
        print("Warning: Graph file was not created!")

if __name__ == "__main__":
    # Default wound ID and user ID
    wound_id = 999  # Using a high number to avoid conflicts
    user_id = 1     # Assuming user ID 1 exists
    
    # Parse command line arguments
    if len(sys.argv) > 1:
        try:
            wound_id = int(sys.argv[1])
        except ValueError:
            print(f"Invalid wound ID: {sys.argv[1]}. Using default: {wound_id}")
    
    if len(sys.argv) > 2:
        try:
            user_id = int(sys.argv[2])
        except ValueError:
            print(f"Invalid user ID: {sys.argv[2]}. Using default: {user_id}")
    
    # Ask which action to perform
    print("\nHealing.py Test Tool")
    print("------------------")
    print("1. Set up test data in database")
    print("2. Run healing.py with existing data")
    print("3. Do both (set up data and run test)")
    
    choice = input("\nEnter your choice (1-3): ")
    
    if choice == '1' or choice == '3':
        wound_types = ["burns", "cuts", "abrasions", "bruises", "diabetic wounds"]
        print("\nAvailable wound types:")
        for i, wt in enumerate(wound_types, 1):
            print(f"{i}. {wt}")
            
        type_choice = input(f"Select wound type (1-{len(wound_types)}, default is burns): ")
        try:
            wound_type = wound_types[int(type_choice) - 1]
        except (ValueError, IndexError):
            wound_type = "burns"
            
        print(f"Using wound type: {wound_type}")
            
        num_points = input("How many data points to generate? (default: 4): ")
        try:
            num_points = int(num_points)
        except ValueError:
            num_points = 4
        
        setup_test_data(wound_id, user_id, num_points, wound_type)
    
    if choice == '2' or choice == '3':
        run_healing_test(wound_id)
