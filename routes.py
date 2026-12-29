from flask import Blueprint, render_template, redirect, url_for, flash, request, session, Response, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from models import db, User, Book, Transaction, Category
from werkzeug.security import check_password_hash
from captcha.image import ImageCaptcha
import io
import random
import string

from auto_firebase_sync import (
    sync_user_to_firestore,
    sync_book_to_firestore,
    sync_transaction_to_firestore,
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
        email = request.form.get('email')
        password = request.form.get('password')
        role = request.form.get('role')
        captcha_input = request.form.get('captcha')
        
        if 'captcha' not in session or captcha_input.upper() != session['captcha']:
            flash('Invalid CAPTCHA. Please try again.', 'danger')
            return redirect(url_for('app_routes.login'))

        user = User.query.filter_by(email=email).first()
        
        # Validation Logic
        if not user:
            # 1. Email does not exist
            flash('Account not found. Please register first.', 'danger')
        elif not user.check_password(password):
            # 2. Wrong password
            flash('Invalid password.', 'danger')
        elif user.role != role:
            # 3. Role mismatch
            flash('Invalid Role Selected', 'danger')
        else:
            # Success
            login_user(user)
            # Add session lockout? (Assuming core logic for now, basic lockout handled differently)
            flash('Login Successful!', 'success')
            return redirect(url_for('app_routes.dashboard'))
            
    return render_template('login.html')

@app_routes.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('app_routes.dashboard'))

    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        role = request.form.get('role')
        captcha_input = request.form.get('captcha')
        
        if 'captcha' not in session or captcha_input.upper() != session['captcha']:
            flash('Invalid CAPTCHA. Please try again.', 'danger')
            return redirect(url_for('app_routes.register'))
        
        if role == 'Admin':
            flash('Admin accounts cannot be created via public registration.', 'danger')
            return redirect(url_for('app_routes.register'))
        
        if len(password) < 8:
            flash('Password must be at least 8 characters long.', 'danger')
            return redirect(url_for('app_routes.register'))

        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return redirect(url_for('app_routes.register'))

        if User.query.filter_by(username=username).first():
            flash('Username already exists.', 'danger')
            return redirect(url_for('app_routes.register'))

        if User.query.filter_by(email=email).first():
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

@app_routes.route('/admin/fines')
@login_required
def admin_fines():
    if current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    from datetime import datetime
    now = datetime.utcnow()
    
    # Get all transactions where a fine exists or is accruing
    all_transactions = Transaction.query.all()
    transactions_with_fines = []
    
    total_uncollected = 0
    total_collected = 0
    
    for t in all_transactions:
        # Fine is accruing if status is Approved and due_date < now
        # OR fine was recorded when returned
        current_fine = t.calculated_fine
        
        if current_fine > 0 or t.fine_amount > 0:
            transactions_with_fines.append(t)
            if t.status == 'Returned':
                total_collected += t.fine_amount
            else:
                total_uncollected += current_fine
                
    return render_template('admin_fines.html', 
                          transactions=transactions_with_fines, 
                          total_collected=total_collected, 
                          total_uncollected=total_uncollected,
                          now=now)

@app_routes.route('/books/add', methods=['GET', 'POST'])
@login_required
def add_book():
    if current_user.role != 'Staff' and current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    categories = Category.query.all()
    
    if request.method == 'POST':
        title = request.form.get('title')
        author = request.form.get('author')
        isbn = request.form.get('isbn')
        category_id = request.form.get('category_id')
        pub_year = int(request.form.get('pub_year'))
        total_copies = int(request.form.get('total_copies'))
        
        existing_book = Book.query.filter_by(isbn=isbn).first()
        if existing_book:
            flash('Book with this ISBN already exists', 'danger')
        else:
            cat = Category.query.get(category_id)
            new_book = Book(
                title=title, 
                author=author, 
                isbn=isbn, 
                category_id=category_id, 
                category=cat.name if cat else None,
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

    return render_template('add_book.html', categories=categories)

@app_routes.route('/books/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_book(id):
    if current_user.role != 'Staff' and current_user.role != 'Admin':
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    book = Book.query.get_or_404(id)
    categories = Category.query.all()
    
    if request.method == 'POST':
        old_title = book.title
        old_isbn = book.isbn
        new_title = request.form.get('title')
        new_isbn = request.form.get('isbn')

        existing = Book.query.filter_by(isbn=new_isbn).first()
        if existing and existing.id != book.id:
            flash('Another book with this ISBN already exists.', 'danger')
            return redirect(url_for('app_routes.edit_book', id=id))

        new_total = int(request.form.get('total_copies'))
        issued_count = book.total_copies - book.available_copies
        if new_total < issued_count:
            flash(f'Total copies cannot be less than currently issued copies ({issued_count}).', 'danger')
            return redirect(url_for('app_routes.edit_book', id=id))

        book.title = new_title
        book.author = request.form.get('author')
        book.isbn = new_isbn
        book.category_id = request.form.get('category_id')
        cat = Category.query.get(book.category_id)
        book.category = cat.name if cat else None
        
        book.pub_year = int(request.form.get('pub_year'))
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

    return render_template('edit_book.html', book=book, categories=categories)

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
        books_query = books_query.filter(Book.category_id == category_id)
        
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

    from datetime import datetime, timedelta
    
    # Get custom due date from form
    due_date_str = request.form.get('due_date')
    if due_date_str:
        try:
            due_date = datetime.strptime(due_date_str, '%Y-%m-%d')
        except ValueError:
            due_date = datetime.utcnow() + timedelta(days=14)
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
    book = Book.query.get(transaction.book_id)
    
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
    
    if transaction.user_id != current_user.id and current_user.role not in ['Staff', 'Admin']:
        flash('Access Denied', 'danger')
        return redirect(url_for('app_routes.dashboard'))
    
    if transaction.status == 'Returned':
        flash('Book already returned', 'info')
        return redirect(url_for('app_routes.dashboard'))

    if transaction.status != 'Approved':
        flash('Only approved (active) loans can be returned.', 'warning')
        return redirect(url_for('app_routes.dashboard'))

    from datetime import datetime
    transaction.return_date = datetime.utcnow()
    transaction.status = 'Returned'
    
    # Handle rating
    rating = request.form.get('rating')
    if rating:
        rating = int(rating)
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
    
    # Clear only finished transactions (Returned or Rejected)
    deletable = Transaction.query.filter_by(user_id=current_user.id).filter(
        Transaction.status.in_(['Returned', 'Rejected'])
    ).all()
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
            
    db.session.delete(transaction)
    db.session.commit()
    delete_transaction_from_firestore(*tx_meta)
    if book_to_sync:
        sync_book_to_firestore(book_to_sync)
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
            email = request.form.get('email')
            password = request.form.get('password')
            role = request.form.get('role')
            
            user = User.query.filter_by(email=email).first()
            if not user or not user.check_password(password) or user.role != role:
                flash('Invalid credentials for account deletion.', 'danger')
                return redirect(url_for('app_routes.delete_account'))
            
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


