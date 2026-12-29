from app import create_app
from models import db, Book, Category

app = create_app()

def migrate():
    with app.app_context():
        # Create tables if they don't exist
        db.create_all()
        
        # Get all unique categories from existing books
        books = Book.query.all()
        unique_categories = set(b.category for b in books if b.category)
        
        print(f"Found unique categories: {unique_categories}")
        
        for cat_name in unique_categories:
            if not Category.query.filter_by(name=cat_name).first():
                new_cat = Category(name=cat_name)
                db.session.add(new_cat)
        
        db.session.commit()
        
        # Link books to categories
        categories = {c.name: c.id for c in Category.query.all()}
        for book in books:
            if book.category in categories:
                book.category_id = categories[book.category]
        
        db.session.commit()
        print("Migration completed successfully.")

if __name__ == "__main__":
    migrate()
