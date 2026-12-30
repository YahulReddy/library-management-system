from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='Student') # Student, Staff, Admin
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    @property
    def has_outstanding_fine(self):
        # Check for any unpaid recorded fines in history
        recorded_fine = any(t.fine_amount > 0 and not t.fine_paid for t in self.transactions)
        
        # Check for any currently accruing fines from overdue active loans
        accruing_fine = any(t.status == 'Approved' and t.calculated_fine > 0 for t in self.transactions)
        
        return recorded_fine or accruing_fine
    
    # Relationships
    transactions = db.relationship('Transaction', backref='user', lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    books = db.relationship('Book', backref='category_rel', lazy=True)

    def __repr__(self):
        return f'<Category {self.name}>'

class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    isbn = db.Column(db.String(20), unique=True, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    author = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=True) # Keep for migration, then remove or use as backup
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=True)
    pub_year = db.Column(db.Integer, nullable=False)
    total_copies = db.Column(db.Integer, default=1)
    available_copies = db.Column(db.Integer, default=1)
    added_at = db.Column(db.DateTime, default=datetime.utcnow)
    rating_sum = db.Column(db.Float, default=0.0)
    rating_count = db.Column(db.Integer, default=0)

    @property
    def average_rating(self):
        if self.rating_count == 0:
            return 0.0
        return round(self.rating_sum / self.rating_count, 1)

    @property
    def status(self):
        return "Available" if self.available_copies > 0 else "Issued"

    # Relationships
    transactions = db.relationship('Transaction', backref='book', lazy=True)

class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey('book.id'), nullable=False)
    issue_date = db.Column(db.DateTime, default=datetime.utcnow)
    due_date = db.Column(db.DateTime, nullable=False)
    return_date = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), default='Pending') # Pending, Approved, Rejected, Returned
    fine_amount = db.Column(db.Float, default=0.0)
    fine_paid = db.Column(db.Boolean, default=False)
    admin_note = db.Column(db.String(255), nullable=True)
    rating = db.Column(db.Integer, nullable=True)

    @property
    def days_late(self):
        if not self.due_date or self.status not in ('Approved', 'Returned'):
            return 0
        end_date = self.return_date if self.return_date else datetime.utcnow()
        
        # Compare dates only to ignore time-of-day differences
        if end_date.date() > self.due_date.date():
            return (end_date.date() - self.due_date.date()).days
        return 0

    @property
    def calculated_fine(self):
        if self.status not in ('Approved', 'Returned'):
            return 0.0
        # Using ₹50.00 per day as standard fine
        return float(self.days_late * 50.0)
