from app import create_app
from models import db, Book, Category
import random

def seed_books():
    app = create_app()
    with app.app_context():
        db.drop_all()
        db.create_all()
        
        categories = {
            "Computer Science": ["Intro to CS", "Algorithms", "Operating Systems", "Computer Architecture", "Theory of Computation", "Security", "Databases"],
            "Software Engineering": ["Clean Code", "Design Patterns", "Agile Development", "System Design", "Testing & QA", "DevOps"],
            "Data Structures": ["LinkedLists & Stacks", "Trees & Graphs", "Hash Tables", "Sorting & Searching", "Advanced DS"],
            "Artificial Intelligence": ["Neural Networks", "Machine Learning", "Natural Language Processing", "Robotics", "Computer Vision", "Deep Learning"],
            "Networking": ["Computer Networks", "TCP/IP Protocol", "Network Security", "Wireless Networks", "Cloud Computing"],
            "Mathematics": ["Calculus", "Linear Algebra", "Discrete Math", "Statistics", "Number Theory", "Probability"],
            "Physics": ["Classical Mechanics", "Quantum Physics", "Electromagnetism", "Thermodynamics", "Relativity", "Optics"],
            "Literature": ["Classic Literature", "Modern Novels", "Poetry Anthology", "Drama & Plays", "World Literature"],
            "Business": ["Microeconomics", "Macroeconomics", "Financial Accounting", "Marketing Principles", "Management Strategy"],
            "History": ["World History", "Ancient Civilizations", "The Industrial Revolution", "Modern History", "Philosophy of History"]
        }

        authors = ["J. Smith", "A. Johnson", "B. Williams", "C. Brown", "D. Jones", "E. Garcia", "F. Miller", "G. Davis", "H. Wilson", "I. Taylor"]
        
        count = 0
        for category_name, titles in categories.items():
            # Create category if not exists
            cat = Category.query.filter_by(name=category_name).first()
            if not cat:
                cat = Category(name=category_name)
                db.session.add(cat)
                db.session.commit()
            
            # Ensure at least 6 books per category
            for i in range(1, 8):
                title = f"{random.choice(titles)} vol. {i}"
                author = random.choice(authors)
                isbn = f"978-{random.randint(100, 999)}-{random.randint(1000, 9999)}-{count:03d}"
                pub_year = random.randint(2000, 2024)
                total_copies = random.randint(5, 15)
                available_copies = random.randint(1, 10)
                
                book = Book(
                    title=title,
                    author=author,
                    isbn=isbn,
                    category=category_name,
                    category_id=cat.id,
                    pub_year=pub_year,
                    total_copies=total_copies,
                    available_copies=available_copies
                )
                db.session.add(book)
                count += 1

        db.session.commit()
        print(f"Successfully seeded {count} books across {len(categories)} categories!")

if __name__ == "__main__":
    seed_books()
