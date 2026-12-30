
import requests
from app import create_app
from models import db, Book, Transaction, User
from auto_firebase_sync import (
    sync_book_to_firestore,
    sync_transaction_to_firestore,
    sync_user_to_firestore,
    get_firebase_config,
)

app = create_app()

def _list_all_documents(base_url, api_key):
    docs = []
    page_token = None
    while True:
        params = {'key': api_key, 'pageSize': 200}
        if page_token:
            params['pageToken'] = page_token
        resp = requests.get(base_url, params=params, timeout=10)
        if resp.status_code != 200:
            print(f"Could not fetch documents from {base_url}: HTTP {resp.status_code}")
            break
        data = resp.json()
        docs.extend(data.get('documents', []))
        page_token = data.get('nextPageToken')
        if not page_token:
            break
    return docs

def cleanup_and_resync():
    config = get_firebase_config()
    project_id = config['projectId']
    api_key = config['apiKey']
    
    collections = ['books', 'transactions', 'users', 'fines']
    
    print("--- STEP 1: Cleaning up old Firebase data ---")
    for col in collections:
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/{col}'
        print(f"Fetching documents from {col}...")
        docs = _list_all_documents(url, api_key)
        print(f"Found {len(docs)} documents in {col}.")
        for doc in docs:
            doc_name = doc['name']
            print(f"Deleting from {col}: {doc_name.split('/')[-1]}")
            requests.delete(f'https://firestore.googleapis.com/v1/{doc_name}', params={'key': api_key}, timeout=10)

    print("\n--- STEP 2: Resyncing everything from Local Database ---")
    with app.app_context():
        users = User.query.all()
        for u in users:
            print(f"Syncing User: {u.username}")
            sync_user_to_firestore(u)
            
        books = Book.query.all()
        for b in books:
            print(f"Syncing Book: {b.title}")
            sync_book_to_firestore(b)
            
        trans = Transaction.query.all()
        for t in trans:
            print(f"Syncing Transaction: {t.id} ({t.user.username} -> {t.book.title})")
            sync_transaction_to_firestore(t)

    print("\n[SUCCESS] Your Firebase is now clean and fully updated.")

if __name__ == "__main__":
    cleanup_and_resync()
