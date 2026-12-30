from app import create_app
from models import db, User, Book, Category
from auto_firebase_sync import fetch_books_from_firestore

app = create_app()

with app.app_context():
    # Create Admin
    if not User.query.filter_by(email='admin@library.com').first():
        admin = User(username='Admin', email='admin@library.com', role='Admin')
        admin.set_password('admin123')
        db.session.add(admin)
        print("Admin user created.")

    # Create Staff
    if not User.query.filter_by(email='staff@library.com').first():
        staff = User(username='Staff', email='staff@library.com', role='Staff')
        staff.set_password('staff123')
        db.session.add(staff)
        print("Staff user created.")
    
    # Create Student
    if not User.query.filter_by(email='student@library.com').first():
        student = User(username='Student', email='student@library.com', role='Student')
        student.set_password('student123')
        db.session.add(student)
        print("Student user created.")

    # Ensure Categories exist
    def get_or_create_category(name):
        cat = Category.query.filter_by(name=name).first()
        if not cat:
            cat = Category(name=name)
            db.session.add(cat)
            db.session.flush()
        return cat

    # Sync all books from Firebase Firestore so deployed environments match Firebase
    firestore_books = fetch_books_from_firestore()
    imported_count = 0
    if firestore_books:
        for data in firestore_books:
            if Book.query.filter_by(isbn=data['isbn']).first():
                continue
            cat = get_or_create_category(data['category'])
            book = Book(
                isbn=data['isbn'],
                title=data['title'],
                author=data['author'],
                category=cat.name,
                category_id=cat.id,
                pub_year=data['pub_year'],
                total_copies=data['total_copies'],
                available_copies=min(data['available_copies'], data['total_copies']),
                rating_sum=data['rating_sum'],
                rating_count=data['rating_count'],
                added_at=data['added_at'],
            )
            db.session.add(book)
            imported_count += 1
        print(f"Imported {imported_count} books from Firebase Firestore.")

    # Fallback sample books only if the database is still completely empty
    if not Book.query.first():
        fiction = get_or_create_category('Fiction')
        cse = get_or_create_category('CSE')
        b1 = Book(title='The Great Gatsby', author='F. Scott Fitzgerald', isbn='9780743273565', category=fiction.name, category_id=fiction.id, pub_year=1925, total_copies=5, available_copies=5)
        b2 = Book(title='1984', author='George Orwell', isbn='9780451524935', category=fiction.name, category_id=fiction.id, pub_year=1949, total_copies=3, available_copies=3)
        b3 = Book(title='Python Crash Course', author='Eric Matthes', isbn='9781593279288', category=cse.name, category_id=cse.id, pub_year=2015, total_copies=10, available_copies=10)
        db.session.add_all([b1, b2, b3])
        print("Sample books created.")

    db.session.commit()
    print(f"Database seeded successfully. Total books: {Book.query.count()}, categories: {Category.query.count()}.")
