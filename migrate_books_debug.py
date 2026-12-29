
from app import create_app
from models import db, Book
from auto_firebase_sync import sync_book_to_firestore, get_firebase_config
import requests
import sys

# Ensure stdout is flushed immediately for real-time logs
sys.stdout.reconfigure(line_buffering=True)

app = create_app()

def migrate_books():
    print("Starting migration...")
    with app.app_context():
        try:
            books = Book.query.all()
        except Exception as e:
            print(f"Error querying DB: {e}")
            return
            
        print(f"Found {len(books)} books. Migrating from Numeric IDs to Named IDs...")
        
        config = get_firebase_config()
        project_id = config['projectId']
        base_url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/books'
        
        for book in books:
            # 1. Delete the old numeric ID document (e.g., '1', '10')
            old_doc_id = str(book.id)
            delete_url = f'{base_url}/{old_doc_id}'
            
            # Attempt delete
            print(f"Attempting to delete document: {old_doc_id}")
            resp = requests.delete(delete_url, params={'key': config['apiKey']})
            
            if resp.status_code in [200, 204]:
                print(f"[Deleted] Old ID: {old_doc_id}")
            else:
                print(f"[Skipped] Old ID {old_doc_id} - Response:{resp.status_code}")
            
            # 2. Sync using the new Named format (Title_ISBN)
            print(f"Syncing: {book.title}")
            sync_book_to_firestore(book)
            
        print("\nMigration complete. Please check Firebase.")

if __name__ == "__main__":
    migrate_books()
