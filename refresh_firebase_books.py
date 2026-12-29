
from app import create_app
from models import db, Book
from auto_firebase_sync import sync_book_to_firestore

app = create_app()

def refresh_books():
    print("Starting Book Data Refresh...")
    with app.app_context():
        books = Book.query.all()
        print(f"Found {len(books)} books in local database.")
        
        for book in books:
            print(f"Syncing: {book.title} (ISBN: {book.isbn})")
            sync_book_to_firestore(book)
            
        print("\nAll books have been synced to Firebase!")

if __name__ == "__main__":
    refresh_books()
