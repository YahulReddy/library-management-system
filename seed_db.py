from app import create_app
from models import db, User, Book, Category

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

    fiction = get_or_create_category('Fiction')
    cse = get_or_create_category('CSE')

    # Create some Books
    if not Book.query.first():
        b1 = Book(title='The Great Gatsby', author='F. Scott Fitzgerald', isbn='9780743273565', category=fiction.name, category_id=fiction.id, pub_year=1925, total_copies=5, available_copies=5)
        b2 = Book(title='1984', author='George Orwell', isbn='9780451524935', category=fiction.name, category_id=fiction.id, pub_year=1949, total_copies=3, available_copies=3)
        b3 = Book(title='Python Crash Course', author='Eric Matthes', isbn='9781593279288', category=cse.name, category_id=cse.id, pub_year=2015, total_copies=10, available_copies=10)
        db.session.add_all([b1, b2, b3])
        print("Sample books created.")

    db.session.commit()
    print("Database seeded successfully.")
