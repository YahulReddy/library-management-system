import sqlite3
import os

db_path = 'instance/library.db'
if not os.path.exists(db_path):
    db_path = 'library.db'

if os.path.exists(db_path):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        # Check if column exists
        cursor.execute('PRAGMA table_info("transaction")')
        columns = [column[1] for column in cursor.fetchall()]
        
        if 'status' not in columns:
            print("Adding 'status' column to transaction table...")
            cursor.execute('ALTER TABLE "transaction" ADD COLUMN status VARCHAR(20) DEFAULT "Pending"')
            conn.commit()
            print("Successfully added 'status' column.")
        else:
            print("'status' column already exists.")

        if 'admin_note' not in columns:
            print("Adding 'admin_note' column to transaction table...")
            cursor.execute('ALTER TABLE "transaction" ADD COLUMN admin_note VARCHAR(255)')
            conn.commit()
            print("Successfully added 'admin_note' column.")
        
        if 'rating' not in columns:
            print("Adding 'rating' column to transaction table...")
            cursor.execute('ALTER TABLE "transaction" ADD COLUMN rating INTEGER')
            conn.commit()

        # Check book table
        cursor.execute('PRAGMA table_info("book")')
        book_columns = [column[1] for column in cursor.fetchall()]

        if 'rating_sum' not in book_columns:
            print("Adding rating columns to book table...")
            cursor.execute('ALTER TABLE "book" ADD COLUMN rating_sum FLOAT DEFAULT 0.0')
            cursor.execute('ALTER TABLE "book" ADD COLUMN rating_count INTEGER DEFAULT 0')
            conn.commit()
            print("Successfully added rating columns to book table.")
            
    except Exception as e:
        print(f"Error updating database: {e}")
    finally:
        conn.close()
else:
    print(f"Database file not found at {db_path}")
