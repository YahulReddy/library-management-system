import sqlite3
import os

db_path = 'instance/library.db'
if not os.path.exists(db_path):
    db_path = 'library.db'

if os.path.exists(db_path):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        # Create Category table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS category (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name VARCHAR(100) UNIQUE NOT NULL
            )
        ''')
        print("Category table created or already exists.")

        # Check if category_id column exists in book table
        cursor.execute('PRAGMA table_info("book")')
        book_columns = [column[1] for column in cursor.fetchall()]
        
        if 'category_id' not in book_columns:
            print("Adding 'category_id' column to book table...")
            cursor.execute('ALTER TABLE "book" ADD COLUMN category_id INTEGER REFERENCES category(id)')
            conn.commit()
            print("Successfully added 'category_id' column.")
        else:
            print("'category_id' column already exists.")

    except Exception as e:
        print(f"Error updating database: {e}")
    finally:
        conn.close()
else:
    print(f"Database file not found at {db_path}")
