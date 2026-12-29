
from app import create_app
from models import db, Transaction
from auto_firebase_sync import sync_transaction_to_firestore, get_firebase_config
import requests

app = create_app()

def refresh_transactions():
    print("Starting Transaction Data Refresh...")
    with app.app_context():
        transactions = Transaction.query.all()
        print(f"Found {len(transactions)} transactions in local database.")

        config = get_firebase_config()
        project_id = config['projectId']
        
        for trans in transactions:
            # 1. Sync or Update with the new Named format (Role_User_Book_ID)
            print(f"Updating: {trans.user.username} - {trans.book.title}")
            sync_transaction_to_firestore(trans)
            
        print("\nAll transactions have been updated with User Roles and readable names!")
        print("Please check your Firebase 'transactions' collection.")

if __name__ == "__main__":
    refresh_transactions()
