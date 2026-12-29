
import requests
from app import create_app
from models import db, Book, Transaction, User
from auto_firebase_sync import sync_book_to_firestore, sync_transaction_to_firestore, sync_user_to_firestore, get_firebase_config

app = create_app()

def cleanup_and_resync():
    config = get_firebase_config()
    project_id = config['projectId']
    api_key = config['apiKey']
    
    collections = ['books', 'transactions', 'users', 'fines']
    
    print("--- STEP 1: Cleaning up old Firebase data ---")
    for col in collections:
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/{col}'
        print(f"Fetching documents from {col}...")
        resp = requests.get(url, params={'key': api_key})
        
        if resp.status_code == 200:
            data = resp.json()
            if 'documents' in data:
                for doc in data['documents']:
                    doc_name = doc['name'] # This is the full path
                    print(f"Deleting from {col}: {doc_name.split('/')[-1]}")
                    requests.delete(f'https://firestore.googleapis.com/v1/{doc_name}', params={'key': api_key})
        else:
            print(f"Collection {col} is already empty or inaccessible.")

    print("\n--- STEP 2: Resyncing everything from Local Database ---")
    with app.app_context():
        from auto_firebase_sync import sync_fine_to_firestore
        # Sync Users
        users = User.query.all()
        for u in users:
            print(f"Syncing User: {u.username}")
            sync_user_to_firestore(u)
            
        # Sync Books
        books = Book.query.all()
        for b in books:
            print(f"Syncing Book: {b.title}")
            sync_book_to_firestore(b)
            
        # Sync Transactions & Fines
        trans = Transaction.query.all()
        for t in trans:
            print(f"Syncing Transaction: {t.id} ({t.user.username} -> {t.book.title})")
            sync_transaction_to_firestore(t)
            # The fine sync is now handled inside sync_transaction_to_firestore, 
            # but we can call it explicitly here if we want to be sure
            if t.days_late > 0 or (t.fine_amount and t.fine_amount > 0):
                print(f"  -> Syncing Fine Record for Trans {t.id}")
                sync_fine_to_firestore(t)

    print("\n[SUCCESS] Your Firebase is now clean and fully updated.")

if __name__ == "__main__":
    cleanup_and_resync()
