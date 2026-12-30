from flask import Blueprint, render_template, redirect, url_for, flash, request, session, Response, jsonify, current_app
from flask_login import login_user, logout_user, login_required, current_user
from models import db, User, Book, Transaction, Category
from email_validator import validate_email, EmailNotValidError
from captcha.image import ImageCaptcha
import time
import io
import random
import string

_LOGIN_ATTEMPTS = {}

def _is_locked_out(key):
    record = _LOGIN_ATTEMPTS.get(key)
    if not record:
        return False
    count, locked_until = record
    if locked_until and time.monotonic() < locked_until:
        return True
    if locked_until and time.monotonic() >= locked_until:
        _LOGIN_ATTEMPTS.pop(key, None)
    return False

def _record_failed_attempt(key):
    max_attempts = current_app.config.get('MAX_LOGIN_ATTEMPTS', 5)
    lockout_seconds = current_app.config.get('LOGIN_LOCKOUT_SECONDS', 300)
    count, _ = _LOGIN_ATTEMPTS.get(key, (0, 0.0))
    count += 1
    locked_until = time.monotonic() + lockout_seconds if count >= max_attempts else 0.0
    _LOGIN_ATTEMPTS[key] = (count, locked_until)
    return count >= max_attempts

def _clear_failed_attempts(key):
    _LOGIN_ATTEMPTS.pop(key, None)

from auto_firebase_sync import (
    sync_user_to_firestore,
    sync_book_to_firestore,
    sync_transaction_to_firestore,
    user_exists_in_firestore,
    pull_from_firestore,
    delete_user_from_firestore,
    delete_book_from_firestore,
    delete_transaction_from_firestore,
)

app_routes = Blueprint('app_routes', __name__)

@app_routes.route('/captcha-image')
def captcha_image():
    image = ImageCaptcha(width=280, height=90)
    captcha_text = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    session['captcha'] = captcha_text
    data = image.generate(captcha_text)
    return Response(data, mimetype='image/png')

@app_routes.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('app_routes.dashboard'))
    return redirect(url_for('app_routes.login'))

@app_routes.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('app_routes.dashboard'))
    
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip()
        password = request.form.get('password') or ''
        role = request.form.get('role')
        captcha_input = (request.form.get('captcha') or '').strip()
        expected_captcha = session.pop('captcha', None)
        
        if not expected_captcha or captcha_input.upper() != expected_captcha:
            flash('Invalid CAPTCHA. Please try again.', 'danger')
            return redirect(url_for('app_routes.login'))

        attempt_key = (request.remote_addr or 'unknown', email.lower())
        if _is_locked_out(attempt_key):
            flash('Too many failed login attempts. Please wait a few minutes and try again.', 'danger')
            return redirect(url_for('app_routes.login'))

        user = User.query.filter_by(email=email).first()
        
        # Generic error message to prevent account enumeration
        if not user or not user.check_password(password) or user.role != role:
            locked = _record_failed_attempt(attempt_key)
            if locked:
                flash('Too many failed login attempts. Please wait a few minutes and try again.', 'danger')
            else:
                flash('Invalid email, password, or role.', 'danger')
        else:
            # Verify user was not deleted directly in Firebase Firestore
            if user_exists_in_firestore(user.email) is False:
                has_active_loan = Transaction.query.filter_by(user_id=user.id, status='Approved').first() is not None
                if not has_active_loan:
                    db.session.delete(user)
                    db.session.commit()
                _clear_failed_attempts(attempt_key)
                flash('This account has been removed from Firebase and cannot log in.', 'danger')
                return redirect(url_for('app_routes.login'))
            _clear_failed_attempts(attempt_key)
            login_user(user)
            flash('Login Successful!', 'success')
            return redirect(url_for('app_routes.dashboard'))
            
    return render_template('login.html')

@app_routes.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('app_routes.dashboard'))

    if request.method == 'POST':
        username = (request.form.get('username') or '').strip()
        email = (request.form.get('email') or '').strip()
        password = request.form.get('password') or ''
        confirm_password = request.form.get('confirm_password') or ''
        role = request.form.get('role')
        captcha_input = (request.form.get('captcha') or '').strip()
        expected_captcha = session.pop('captcha', None)
        
        if not expected_captcha or captcha_input.upper() != expected_captcha:
            flash('Invalid CAPTCHA. Please try again.', 'danger')
            return redirect(url_for('app_routes.register'))
        
        if role not in ('Student', 'Staff'):
            flash('Admin accounts cannot be created via public registration.' if role == 'Admin' else 'Invalid role selected.', 'danger')
            return redirect(url_for('app_routes.register'))

        if not username or not email:
            flash('Username and email are required.', 'danger')
            return redirect(url_for('app_routes.register'))

        try:
            email = validate_email(email, check_deliverability=False).normalized
        except EmailNotValidError:
            flash('Please enter a valid email address.', 'danger')
            return redirect(url_for('app_routes.register'))
        
        if len(password) < 8:
            flash('Password must be at least 8 characters long.', 'danger')
            return redirect(url_for('app_routes.register'))

        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return redirect(url_for('app_routes.register'))

        existing_by_username = User.query.filter_by(username=username).first()
        if existing_by_username:
            if user_exists_in_firestore(existing_by_username.email) is False and not Transaction.query.filter_by(user_id=existing_by_username.id, status='Approved').first():
                db.session.delete(existing_by_username)
                db.session.commit()
            else:
                flash('Username already exists.', 'danger')
                return redirect(url_for('app_routes.register'))

        existing_by_email = User.query.filter_by(email=email).first()
        if existing_by_email:
            if user_exists_in_firestore(existing_by_email.email) is False and not Transaction.query.filter_by(user_id=existing_by_email.id, status='Approved').first():
                db.session.delete(existing_by_email)
                db.session.commit()
            else:
                flash('Email already exists.', 'danger')
                return redirect(url_for('app_routes.register'))
            
        user = User(username=username, email=email, role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        

        

        
        
        # Auto-sync to Firebase
        db.session.refresh(user)
        sync_user_to_firestore(user)
        
        flash('Registration successful. Please login.', 'success')
        return redirect(url_for('app_routes.login'))
        
    return render_template('register.html')

@app_routes.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('app_routes.index'))

@app_routes.route('/dashboard')
@login_required
def dashboard():
    from datetime import datetime
    from sqlalchemy import func
    now = datetime.utcnow()

    if current_user.role == 'Admin':
        categories = Category.query.all()
        books = Book.query.all()
        pending_requests = Transaction.query.filter_by(status='Pending').all()
        all_transactions = Transaction.query.order_by(Transaction.issue_date.desc()).all()
        
        # Admin Stats
        stats = {
            'total_titles': Book.query.count(),
            'total_books': db.session.query(func.sum(Book.total_copies)).scalar() or 0,
            'issued_books': Transaction.query.filter_by(status='Approved').count(),
            'overdue_books': Transaction.query.filter(
                Transaction.status == 'Approved',
                func.date(Transaction.due_date) < func.date(now)
            ).count(),
            'active_users': User.query.filter(User.role != 'Admin').count()
        }
        
        return render_template('admin_dashboard.html', 
                             books=books, 
                             categories=categories, 
                             pending_requests=pending_requests,
                             all_transactions=all_transactions,
                             stats=stats)
                             
    elif current_user.role == 'Staff':
        books = Book.query.order_by(Book.category).all()
        user_transactions = Transaction.query.filter_by(user_id=current_user.id).filter(Transaction.status.in_(['Approved', 'Pending', 'Rejected'])).all()
        
        # Staff Stats
        stats = {
            'books_issued': sum(1 for t in user_transactions if t.status == 'Approved'),
            'pending_requests': sum(1 for t in user_transactions if t.status == 'Pending'),
            'total_fine': current_user.has_outstanding_fine # We can calculate current total fine
        }
        # Calculate precise fine for stats
        total_fine_value = sum(t.calculated_fine for t in user_transactions if t.status == 'Approved')
        stats['total_fine_value'] = total_fine_value
        
        return render_template('staff_dashboard.html', 
                             books=books, 
                             transactions=user_transactions, 
                             now=now,
                             stats=stats)
    else:
        # Default to Student dashboard
        books = Book.query.order_by(Book.category).all()
        user_transactions = Transaction.query.filter_by(user_id=current_user.id).filter(Transaction.status.in_(['Approved', 'Pending', 'Rejected'])).all()
        
        # Student Stats
        stats = {
            'books_issued': sum(1 for t in user_transactions if t.status == 'Approved'),
            'pending_requests': sum(1 for t in user_transactions if t.status == 'Pending'),
            'total_fine_value': sum(t.calculated_fine for t in user_transactions if t.status == 'Approved')
        }
        
        return render_template('student_dashboard.html', 
                             transactions=user_transactions, 
                             books=books, 
                             now=now,
                             stats=stats)

@app_routes.route('/admin/firebase/sync', methods=['POST'])
@login_required
def admin_firebase_sync():
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    active_email = current_user.email.lower()
    result = pull_from_firestore(force=True)
    if active_email in result.get('deleted_emails', set()):
        logout_user()
        flash('Your account has been removed from Firebase.', 'danger')
        return redirect(url_for('app_routes.login'))
    if result['pulled']:
        flash(
            f"Firebase sync complete (Books: {result['books_changed']}, "
            f"Users: {result['users_changed']}, Transactions: {result['transactions_changed']} updated).",
            'success',
        )
    else:
        flash('Could not reach Firebase right now. Please try again shortly.', 'warning')
    return redirect(url_for('app_routes.dashboard'))

@app_routes.route('/admin/fines')
@login_required
def admin_fines():
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    from datetime import datetime
    now = datetime.utcnow()
    
    # Get all Approved or Returned transactions where a fine exists or is accruing
    all_transactions = Transaction.query.filter(Transaction.status.in_(['Approved', 'Returned'])).all()
    transactions_with_fines = []
    
    total_uncollected = 0
    total_collected = 0
    
    for t in all_transactions:
        current_fine = t.calculated_fine
        
        if current_fine > 0 or t.fine_amount > 0:
            transactions_with_fines.append(t)
            if t.status == 'Returned':
                if t.fine_paid:
                    total_collected += t.fine_amount
                else:
                    total_uncollected += t.fine_amount
            else:
                total_uncollected += current_fine
                
    return render_template('admin_fines.html', 
                          transactions=transactions_with_fines, 
                          total_collected=total_collected, 
                          total_uncollected=total_uncollected,
                          now=now)

@app_routes.route('/admin/fines/pay/<int:transaction_id>', methods=['POST'])
@login_required
def mark_fine_paid(transaction_id):
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    transaction = Transaction.query.get_or_404(transaction_id)
    if transaction.status != 'Returned' or not transaction.fine_amount or transaction.fine_amount <= 0:
        flash('No recorded fine to mark as paid for this transaction.', 'warning')
        return redirect(url_for('app_routes.admin_fines'))
    if transaction.fine_paid:
        flash('This fine is already marked as paid.', 'info')
        return redirect(url_for('app_routes.admin_fines'))

    transaction.fine_paid = True
    db.session.commit()
    db.session.refresh(transaction)
    sync_transaction_to_firestore(transaction)
    if transaction.user:
        sync_user_to_firestore(transaction.user)
    flash(f'Fine of ₹{transaction.fine_amount:.2f} marked as paid.', 'success')
    return redirect(url_for('app_routes.admin_fines'))

@app_routes.route('/books/add', methods=['GET', 'POST'])
@login_required
def add_book():
    if current_user.role != 'Staff' and current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    from datetime import datetime
    max_year = datetime.utcnow().year
    categories = Category.query.all()
    
    if request.method == 'POST':
        title = (request.form.get('title') or '').strip()
        author = (request.form.get('author') or '').strip()
        isbn = (request.form.get('isbn') or '').strip()
        category_id = request.form.get('category_id')
        try:
            pub_year = int(request.form.get('pub_year'))
            total_copies = int(request.form.get('total_copies'))
        except (TypeError, ValueError):
            flash('Publication year and total copies must be valid numbers.', 'danger')
            return redirect(url_for('app_routes.add_book'))

        if not title or not author or not isbn:
            flash('Title, author, and ISBN are required.', 'danger')
            return redirect(url_for('app_routes.add_book'))
        if pub_year < 1500 or pub_year > max_year:
            flash(f'Publication year must be between 1500 and {max_year}.', 'danger')
            return redirect(url_for('app_routes.add_book'))
        if total_copies < 1:
            flash('Total copies must be at least 1.', 'danger')
            return redirect(url_for('app_routes.add_book'))
        
        cat = Category.query.get(category_id) if category_id else None
        if not cat:
            flash('Please select a valid category.', 'danger')
            return redirect(url_for('app_routes.add_book'))

        existing_book = Book.query.filter_by(isbn=isbn).first()
        if existing_book:
            flash('Book with this ISBN already exists', 'danger')
        else:
            new_book = Book(
                title=title, 
                author=author, 
                isbn=isbn, 
                category_id=cat.id, 
                category=cat.name,
                pub_year=pub_year, 
                total_copies=total_copies, 
                available_copies=total_copies
            )
            db.session.add(new_book)
            db.session.commit()
            
            # Auto-sync to Firebase
            sync_book_to_firestore(new_book)
            
            flash('Book added successfully', 'success')
            return redirect(url_for('app_routes.dashboard'))

    return render_template('add_book.html', categories=categories, max_year=max_year)

@app_routes.route('/books/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_book(id):
    if current_user.role != 'Staff' and current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    from datetime import datetime
    max_year = datetime.utcnow().year
    book = Book.query.get_or_404(id)
    categories = Category.query.all()
    
    if request.method == 'POST':
        old_title = book.title
        old_isbn = book.isbn
        new_title = (request.form.get('title') or '').strip()
        new_author = (request.form.get('author') or '').strip()
        new_isbn = (request.form.get('isbn') or '').strip()
        category_id = request.form.get('category_id')

        try:
            new_pub_year = int(request.form.get('pub_year'))
            new_total = int(request.form.get('total_copies'))
        except (TypeError, ValueError):
            flash('Publication year and total copies must be valid numbers.', 'danger')
            return redirect(url_for('app_routes.edit_book', id=id))

        if not new_title or not new_author or not new_isbn:
            flash('Title, author, and ISBN are required.', 'danger')
            return redirect(url_for('app_routes.edit_book', id=id))
        if new_pub_year < 1500 or new_pub_year > max_year:
            flash(f'Publication year must be between 1500 and {max_year}.', 'danger')
            return redirect(url_for('app_routes.edit_book', id=id))
        if new_total < 1:
            flash('Total copies must be at least 1.', 'danger')
            return redirect(url_for('app_routes.edit_book', id=id))

        cat = Category.query.get(category_id) if category_id else None
        if not cat:
            flash('Please select a valid category.', 'danger')
            return redirect(url_for('app_routes.edit_book', id=id))

        existing = Book.query.filter_by(isbn=new_isbn).first()
        if existing and existing.id != book.id:
            flash('Another book with this ISBN already exists.', 'danger')
            return redirect(url_for('app_routes.edit_book', id=id))

        issued_count = book.total_copies - book.available_copies
        if new_total < issued_count:
            flash(f'Total copies cannot be less than currently issued copies ({issued_count}).', 'danger')
            return redirect(url_for('app_routes.edit_book', id=id))

        book.title = new_title
        book.author = new_author
        book.isbn = new_isbn
        book.category_id = cat.id
        book.category = cat.name
        
        book.pub_year = new_pub_year
        diff = new_total - book.total_copies
        book.total_copies = new_total
        book.available_copies += diff
        
        db.session.commit()
        
        # Avoid leaving a stale document if title or ISBN changed
        if old_title != book.title or old_isbn != book.isbn:
            delete_book_from_firestore(book.id, old_title, old_isbn)
        # Auto-sync to Firebase
        sync_book_to_firestore(book)
        
        flash('Book updated successfully', 'success')
        return redirect(url_for('app_routes.dashboard'))

    return render_template('edit_book.html', book=book, categories=categories, max_year=max_year)

@app_routes.route('/admin/categories', methods=['GET', 'POST'])
@login_required
def manage_categories():
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    if request.method == 'POST':
        name = request.form.get('name')
        if name:
            existing = Category.query.filter_by(name=name).first()
            if existing:
                flash('Category already exists', 'warning')
            else:
                new_cat = Category(name=name)
                db.session.add(new_cat)
                db.session.commit()
                flash('Category added successfully', 'success')
        return redirect(url_for('app_routes.manage_categories'))
    
    categories = Category.query.all()
    return render_template('manage_categories.html', categories=categories)

@app_routes.route('/admin/categories/edit/<int:id>', methods=['POST'])
@login_required
def edit_category(id):
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    category = Category.query.get_or_404(id)
    new_name = (request.form.get('name') or '').strip()
    if not new_name:
        flash('Category name cannot be empty.', 'danger')
        return redirect(url_for('app_routes.manage_categories'))
    
    existing = Category.query.filter_by(name=new_name).first()
    if existing and existing.id != category.id:
        flash('Another category with this name already exists.', 'warning')
        return redirect(url_for('app_routes.manage_categories'))
    
    category.name = new_name
    for book in category.books:
        book.category = new_name
    db.session.commit()
    for book in category.books:
        sync_book_to_firestore(book)
    flash('Category updated successfully', 'success')
    return redirect(url_for('app_routes.manage_categories'))

@app_routes.route('/admin/categories/delete/<int:id>', methods=['POST'])
@login_required
def delete_category(id):
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    category = Category.query.get_or_404(id)
    # Check if books are assigned to this category
    if category.books:
        flash('Cannot delete category with assigned books. Please reassign the books first.', 'danger')
    else:
        db.session.delete(category)
        db.session.commit()
        flash('Category deleted successfully', 'success')
    
    return redirect(url_for('app_routes.manage_categories'))

@app_routes.route('/books/delete/<int:id>', methods=['POST'])
@login_required
def delete_book(id):
    if current_user.role != 'Staff' and current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    book = Book.query.get_or_404(id)
    
    if book.transactions:
        flash('Cannot delete book with existing transaction records.', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    # Store these for Firebase deletion before local deletion
    title = book.title
    isbn = book.isbn
    
    db.session.delete(book)
    db.session.commit()
    
    # Auto-delete from Firebase
    delete_book_from_firestore(id, title, isbn)
    
    flash('Book deleted successfully', 'success')
    return redirect(url_for('app_routes.dashboard'))

@app_routes.route('/search')
@login_required
def search():
    query = request.args.get('q', '')
    filter_type = request.args.get('filter', 'all')
    category_id = request.args.get('category', '')
    
    books_query = Book.query
    
    if query:
        if filter_type == 'title':
            books_query = books_query.filter(Book.title.ilike(f'%{query}%'))
        elif filter_type == 'author':
            books_query = books_query.filter(Book.author.ilike(f'%{query}%'))
        elif filter_type == 'isbn':
            books_query = books_query.filter(Book.isbn.ilike(f'%{query}%'))
        else:
            books_query = books_query.filter(
                (Book.title.ilike(f'%{query}%')) | 
                (Book.author.ilike(f'%{query}%')) | 
                (Book.isbn.ilike(f'%{query}%'))
            )
            
    if category_id:
        try:
            books_query = books_query.filter(Book.category_id == int(category_id))
        except ValueError:
            books_query = books_query.filter(False)
        
    books = books_query.all()
    categories = Category.query.all()
    
    return render_template('search.html', 
                          books=books, 
                          query=query, 
                          filter_type=filter_type, 
                          categories=categories,
                          selected_category=category_id)

@app_routes.route('/borrow/<int:book_id>', methods=['POST'])
@login_required
def borrow_book(book_id):
    book = Book.query.get_or_404(book_id)
    
    # NEW: Check for outstanding fines
    if current_user.has_outstanding_fine:
        flash('Action Denied! You have outstanding fines or overdue books. Please settle them before requesting new books.', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    # Check if user (Student or Staff) has already borrowed or requested max books (5)
    if current_user.role in ['Student', 'Staff']:
        active_count = Transaction.query.filter(
            Transaction.user_id == current_user.id, 
            Transaction.status.in_(['Pending', 'Approved'])
        ).count()
        if active_count >= 5:
            flash('Limit Reached! A person can only have five books or requests at a time.', 'danger')
            return redirect(url_for('app_routes.dashboard'))

    # Prevent duplicate active/pending requests for the same book
    existing_request = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        Transaction.book_id == book.id,
        Transaction.status.in_(['Pending', 'Approved'])
    ).first()
    if existing_request:
        flash('You already have a pending or active request for this book.', 'warning')
        return redirect(url_for('app_routes.dashboard'))

    from datetime import datetime, timedelta
    
    # Get custom due date from form
    due_date_str = request.form.get('due_date')
    if due_date_str:
        try:
            due_date = datetime.strptime(due_date_str, '%Y-%m-%d')
        except ValueError:
            flash('Invalid due date format.', 'danger')
            return redirect(url_for('app_routes.dashboard'))
        if due_date.date() < datetime.utcnow().date():
            flash('Due date cannot be in the past.', 'danger')
            return redirect(url_for('app_routes.dashboard'))
    else:
        due_date = datetime.utcnow() + timedelta(days=14)

    if book.available_copies > 0:
        # Create a Pending request instead of immediate checkout
        transaction = Transaction(
            user_id=current_user.id, 
            book_id=book.id, 
            due_date=due_date,
            status='Pending'
        )
        db.session.add(transaction)
        db.session.commit()
        

        
        # Auto-sync to Firebase
        db.session.refresh(transaction)
        sync_transaction_to_firestore(transaction)
        
        flash(f'Request for "{book.title}" sent with due date {due_date.strftime("%Y-%m-%d")}. Awaiting Admin approval.', 'info')
    else:
        flash('Book is currently out of stock.', 'danger')
        
    return redirect(url_for('app_routes.dashboard'))

@app_routes.route('/admin/approve/<int:transaction_id>', methods=['POST'])
@login_required
def approve_request(transaction_id):
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    transaction = Transaction.query.get_or_404(transaction_id)
    if transaction.status != 'Pending':
        flash('Only pending requests can be approved.', 'warning')
        return redirect(url_for('app_routes.dashboard'))
    if transaction.user and transaction.user.has_outstanding_fine:
        flash('Cannot approve request: this user has outstanding fines or overdue books.', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    book = db.session.get(Book, transaction.book_id)
    
    if book.available_copies > 0:
        book.available_copies -= 1
        transaction.status = 'Approved'
        db.session.commit()
        

        
        # Auto-sync to Firebase
        db.session.refresh(transaction)
        sync_transaction_to_firestore(transaction)
        sync_book_to_firestore(book)
        
        flash(f'Request for "{book.title}" approved.', 'success')
    else:
        flash('No copies available to fulfill this request.', 'danger')
        
    return redirect(url_for('app_routes.dashboard'))

@app_routes.route('/admin/reject/<int:transaction_id>', methods=['POST'])
@login_required
def reject_request(transaction_id):
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    transaction = Transaction.query.get_or_404(transaction_id)
    if transaction.status != 'Pending':
        flash('Only pending requests can be rejected.', 'warning')
        return redirect(url_for('app_routes.dashboard'))
    message = request.form.get('message')
    
    if not message or message.strip() == "":
        flash('You must provide a reason/message when rejecting a request.', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    transaction.status = 'Rejected'
    transaction.admin_note = message
    db.session.commit()
    db.session.refresh(transaction)
    sync_transaction_to_firestore(transaction)
    flash(f'Request rejected with message: {message}', 'info')
    return redirect(url_for('app_routes.dashboard'))

@app_routes.route('/return/<int:transaction_id>', methods=['POST'])
@login_required
def return_book(transaction_id):
    transaction = Transaction.query.get_or_404(transaction_id)
    
    if transaction.user_id != current_user.id and current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    if transaction.status == 'Returned':
        flash('Book already returned', 'info')
        return redirect(url_for('app_routes.dashboard'))

    if transaction.status != 'Approved':
        flash('Only approved (active) loans can be returned.', 'warning')
        return redirect(url_for('app_routes.dashboard'))

    # Handle rating validation before modifying state
    rating_raw = (request.form.get('rating') or '').strip()
    rating = None
    if rating_raw:
        try:
            rating = int(rating_raw)
        except ValueError:
            flash('Rating must be a number between 1 and 5.', 'danger')
            return redirect(url_for('app_routes.dashboard'))
        if rating < 1 or rating > 5:
            flash('Rating must be between 1 and 5.', 'danger')
            return redirect(url_for('app_routes.dashboard'))

    from datetime import datetime
    transaction.return_date = datetime.utcnow()
    transaction.status = 'Returned'
    
    if rating is not None:
        transaction.rating = rating
        book = Book.query.get(transaction.book_id)
        book.rating_sum += rating
        book.rating_count += 1
    
    # Calculate fine logic
    transaction.fine_amount = transaction.calculated_fine
    if transaction.fine_amount > 0:
        flash(f'Book returned late. Days late: {transaction.days_late}. Total Fine: ₹{transaction.fine_amount}', 'warning')
    else:
        flash('Book returned successfully.', 'success')

    book = Book.query.get(transaction.book_id)
    book.available_copies += 1
    db.session.commit()
    

    
    # Auto-sync to Firebase
    db.session.refresh(transaction)
    sync_transaction_to_firestore(transaction)
    sync_book_to_firestore(book)
    if transaction.user:
        sync_user_to_firestore(transaction.user)
    
    return redirect(url_for('app_routes.dashboard'))

@app_routes.route('/history')
@login_required
def history():
    if current_user.role not in ['Student', 'Staff']:
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    user_history = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.issue_date.desc()).all()
    return render_template('history.html', history=user_history)

@app_routes.route('/history/delete/<int:transaction_id>', methods=['POST'])
@login_required
def delete_history_entry(transaction_id):
    if current_user.role not in ['Student', 'Staff']:
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
        
    transaction = Transaction.query.get_or_404(transaction_id)
    
    # Security check: User can only delete their own history
    if transaction.user_id != current_user.id:
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.history'))
    
    # Prevent deleting active loans to maintain database integrity
    if transaction.status == 'Approved':
        flash('Cannot delete an active loan. Please return the book first.', 'warning')
        return redirect(url_for('app_routes.history'))
    if transaction.fine_amount and transaction.fine_amount > 0 and not transaction.fine_paid:
        flash('Cannot delete a history record with an unpaid fine.', 'warning')
        return redirect(url_for('app_routes.history'))
    
    tx_meta = (
        transaction.id,
        transaction.user.username if transaction.user else 'Unknown',
        transaction.user.role if transaction.user else 'Unknown',
        transaction.book.title if transaction.book else 'unknown',
    )
    db.session.delete(transaction)
    db.session.commit()
    delete_transaction_from_firestore(*tx_meta)
    flash('History entry removed successfully.', 'success')
    return redirect(url_for('app_routes.history'))

@app_routes.route('/history/clear', methods=['POST'])
@login_required
def clear_history():
    if current_user.role not in ['Student', 'Staff']:
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    # Clear only finished transactions without unpaid fines
    deletable = [
        t for t in Transaction.query.filter_by(user_id=current_user.id).filter(
            Transaction.status.in_(['Returned', 'Rejected'])
        ).all()
        if not (t.fine_amount and t.fine_amount > 0 and not t.fine_paid)
    ]
    deleted_meta = [
        (
            t.id,
            t.user.username if t.user else 'Unknown',
            t.user.role if t.user else 'Unknown',
            t.book.title if t.book else 'unknown',
        )
        for t in deletable
    ]
    deleted_count = len(deletable)
    for t in deletable:
        db.session.delete(t)
    db.session.commit()
    for meta in deleted_meta:
        delete_transaction_from_firestore(*meta)
    
    if deleted_count > 0:
        flash(f'Cleared {deleted_count} history records.', 'success')
    else:
        flash('No deletable history records found (active or pending requests are kept).', 'info')
        
    return redirect(url_for('app_routes.history'))

@app_routes.route('/request/delete/<int:transaction_id>', methods=['POST'])
@login_required
def delete_request(transaction_id):
    if current_user.role not in ['Student', 'Staff']:
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
        
    transaction = Transaction.query.get_or_404(transaction_id)
    
    # Security check
    if transaction.user_id != current_user.id:
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    # Logic: Can only delete Pending or Rejected from dashboard
    # Approved books must be returned
    if transaction.status == 'Approved':
        flash('Cannot delete an active loan. Please return the book first.', 'warning')
    elif transaction.status == 'Returned':
        # This shouldn't happen from dashboard, but for safety:
        tx_meta = (
            transaction.id,
            transaction.user.username if transaction.user else 'Unknown',
            transaction.user.role if transaction.user else 'Unknown',
            transaction.book.title if transaction.book else 'unknown',
        )
        db.session.delete(transaction)
        db.session.commit()
        delete_transaction_from_firestore(*tx_meta)
        flash('Transaction removed from dashboard.', 'success')
    else:
        # Pending or Rejected
        tx_meta = (
            transaction.id,
            transaction.user.username if transaction.user else 'Unknown',
            transaction.user.role if transaction.user else 'Unknown',
            transaction.book.title if transaction.book else 'unknown',
        )
        db.session.delete(transaction)
        db.session.commit()
        delete_transaction_from_firestore(*tx_meta)
        flash('Request removed/cancelled. You can now request another book.', 'success')
        
    return redirect(url_for('app_routes.dashboard'))

@app_routes.route('/admin/request/delete/<int:transaction_id>', methods=['POST'])
@login_required
def admin_delete_request(transaction_id):
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
        
    transaction = Transaction.query.get_or_404(transaction_id)
    tx_meta = (
        transaction.id,
        transaction.user.username if transaction.user else 'Unknown',
        transaction.user.role if transaction.user else 'Unknown',
        transaction.book.title if transaction.book else 'unknown',
    )
    book_to_sync = None
    if transaction.status == 'Approved':
        book = Book.query.get(transaction.book_id)
        if book:
            book.available_copies += 1
            book_to_sync = book
            
    user_to_sync = transaction.user
    db.session.delete(transaction)
    db.session.commit()
    delete_transaction_from_firestore(*tx_meta)
    if book_to_sync:
        sync_book_to_firestore(book_to_sync)
    if user_to_sync:
        sync_user_to_firestore(user_to_sync)
    flash('Transaction record deleted permanently.', 'success')
    return redirect(url_for('app_routes.dashboard'))

@app_routes.route('/account/delete', methods=['GET', 'POST'])
def delete_account():
    if request.method == 'POST':
        # If logged in, we use current_user. If not, we expect email/password from login page deletion
        if current_user.is_authenticated:
            if current_user.role == 'Admin':
                flash('Admins cannot delete their accounts.', 'danger')
                return redirect(url_for('app_routes.dashboard'))
            
            # Fetch the actual user object from DB (current_user is a proxy)
            user_to_delete = User.query.get(current_user.id)

            # Check for active loans OR fines
            if user_to_delete.has_outstanding_fine:
                flash('Account Deletion Refused: You have outstanding fines or overdue books. Please settle all obligations before deleting your account.', 'danger')
                return redirect(url_for('app_routes.dashboard'))

            active_loans = Transaction.query.filter_by(user_id=user_to_delete.id, status='Approved').first()
            if active_loans:
                flash('You cannot delete your account while you have active book loans. Please return all books first.', 'danger')
                return redirect(url_for('app_routes.dashboard'))
            
            user_email = user_to_delete.email
            user_id = user_to_delete.id
            tx_metas = [
                (t.id, user_to_delete.username, user_to_delete.role, t.book.title if t.book else 'unknown')
                for t in user_to_delete.transactions
            ]
            
            logout_user()
            db.session.delete(user_to_delete)
            db.session.commit()
            
            # Auto-delete from Firebase
            for meta in tx_metas:
                delete_transaction_from_firestore(*meta)
            delete_user_from_firestore(user_id, user_email)
            
            flash('Your account has been deleted successfully.', 'success')
            return redirect(url_for('app_routes.login'))
        else:
            # Handle deletion from login page (not logged in)
            email = (request.form.get('email') or '').strip()
            password = request.form.get('password') or ''
            role = request.form.get('role')
            captcha_input = (request.form.get('captcha') or '').strip()
            expected_captcha = session.pop('captcha', None)

            if not expected_captcha or captcha_input.upper() != expected_captcha:
                flash('Invalid CAPTCHA. Please try again.', 'danger')
                return redirect(url_for('app_routes.delete_account'))

            attempt_key = (request.remote_addr or 'unknown', f'del:{email.lower()}')
            if _is_locked_out(attempt_key):
                flash('Too many failed attempts. Please wait a few minutes and try again.', 'danger')
                return redirect(url_for('app_routes.delete_account'))
            
            user = User.query.filter_by(email=email).first()
            if not user or not user.check_password(password) or user.role != role:
                _record_failed_attempt(attempt_key)
                flash('Invalid credentials for account deletion.', 'danger')
                return redirect(url_for('app_routes.delete_account'))
            _clear_failed_attempts(attempt_key)
            
            if user.role == 'Admin':
                flash('Admins cannot delete their accounts.', 'danger')
                return redirect(url_for('app_routes.login'))
                
            if user.has_outstanding_fine:
                flash('Account cannot be deleted. Outstanding fines or overdue books detected.', 'danger')
                return redirect(url_for('app_routes.login'))
                
            active_loans = Transaction.query.filter_by(user_id=user.id, status='Approved').first()
            if active_loans:
                flash('This account cannot be deleted yet. Please return all borrowed books first.', 'danger')
                return redirect(url_for('app_routes.login'))
                
            # Store ID and Email before session deletion if needed, though user object is still in memory scope
            user_id = user.id
            user_email = user.email
            tx_metas = [
                (t.id, user.username, user.role, t.book.title if t.book else 'unknown')
                for t in user.transactions
            ]
            
            db.session.delete(user)
            db.session.commit()
            
            # Auto-delete from Firebase
            for meta in tx_metas:
                delete_transaction_from_firestore(*meta)
            delete_user_from_firestore(user_id, user_email)
            
            flash('Account deleted successfully.', 'success')
            return redirect(url_for('app_routes.login'))
            
    return render_template('delete_account.html')


