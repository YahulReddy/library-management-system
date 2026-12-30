import unittest
from app import create_app
from models import db, User, Book, Transaction
from config import Config

class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'

class UserModelCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_password_hashing(self):
        u = User(username='susan', email='susan@example.com')
        u.set_password('cat')
        self.assertFalse(u.check_password('dog'))
        self.assertTrue(u.check_password('cat'))

    def test_book_creation(self):
        b = Book(title='Test Book', author='Test Author', isbn='1234567890', pub_year=2023, total_copies=5, available_copies=5)
        db.session.add(b)
        db.session.commit()
        self.assertEqual(Book.query.count(), 1)
        self.assertEqual(Book.query.first().title, 'Test Book')

    def test_borrow_logic(self):
        u = User(username='john', email='john@example.com')
        u.set_password('password123')
        db.session.add(u)
        b = Book(title='Test Book', author='Test Author', isbn='1234567890', pub_year=2023, total_copies=1, available_copies=1)
        db.session.add(b)
        db.session.commit()

        # Simulate borrow
        b.available_copies -= 1
        from datetime import datetime, timedelta
        due_date = datetime.utcnow() + timedelta(days=14)
        t = Transaction(user_id=u.id, book_id=b.id, due_date=due_date)
        db.session.add(t)
        db.session.commit()

        self.assertEqual(b.available_copies, 0)
        self.assertEqual(Transaction.query.count(), 1)

if __name__ == '__main__':
    unittest.main()
