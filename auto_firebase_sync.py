"""
Automatic Firebase Sync Helper
Syncs data to Firestore automatically when database changes occur
"""
import os
import threading
import time
import requests
import json
from datetime import datetime

_PULL_LOCK = threading.Lock()
_LAST_PULL_TIME = 0.0

def reset_pull_throttle():
    """Reset the pull throttle timer (useful for tests or forced syncs)."""
    global _LAST_PULL_TIME
    _LAST_PULL_TIME = 0.0

def is_firebase_sync_enabled():
    return os.environ.get('FIREBASE_SYNC_ENABLED', 'true').lower() not in ('0', 'false', 'no')

def get_firebase_config():
    """Get Firebase configuration from environment variables with project defaults"""
    return {
        'apiKey': os.environ.get('FIREBASE_API_KEY', 'AIzaSyBfPEv4QgjxIS9d3oJMtbfyAZKKJunCO00'),
        'authDomain': os.environ.get('FIREBASE_AUTH_DOMAIN', 'library-mangagement-system.firebaseapp.com'),
        'projectId': os.environ.get('FIREBASE_PROJECT_ID', 'library-mangagement-system'),
        'databaseURL': os.environ.get('FIREBASE_DATABASE_URL', 'https://library-mangagement-system-default-rtdb.firebaseio.com'),
    }

def sanitize_for_firestore_id(text):
    """Sanitize text to be used as Firestore document ID"""
    import re
    # Remove special characters and replace spaces with underscores
    sanitized = re.sub(r'[^a-zA-Z0-9 ]', '', text)
    sanitized = re.sub(r'\s+', '_', sanitized)
    return sanitized[:100]  # Limit length

def sync_user_to_firestore(user):
    """Automatically sync user to Firestore"""
    if not is_firebase_sync_enabled():
        return False
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        
        # Create document ID from email
        doc_id = user.email.replace('@', '_at_').replace('.', '_')
        
        user_data = {
            'fields': {
                'id': {'integerValue': str(user.id)},
                'username': {'stringValue': user.username},
                'email': {'stringValue': user.email},
                'role': {'stringValue': user.role},
                'has_outstanding_fine': {'booleanValue': user.has_outstanding_fine},
                'created_at': {'stringValue': user.created_at.isoformat() if user.created_at else datetime.utcnow().isoformat()},
                'synced_at': {'timestampValue': datetime.utcnow().isoformat() + 'Z'}
            }
        }
        
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/users/{doc_id}'
        
        # Use PATCH to create or update
        response = requests.patch(
            url,
            json=user_data,
            params={'key': config['apiKey']},
            timeout=10
        )
        
        if response.status_code in [200, 201]:
            print(f'[OK] Auto-synced user: {user.username}')
            return True
        else:
            print(f'[FAIL] Failed to sync user: {response.status_code}')
            return False
            
    except Exception as e:
        print(f'[FAIL] Error auto-syncing user: {str(e)}')
        return False

def sync_book_to_firestore(book):
    """Automatically sync book to Firestore"""
    if not is_firebase_sync_enabled():
        return False
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        
        # Create readable document ID from title and ISBN
        sanitized_title = sanitize_for_firestore_id(book.title)
        doc_id = f'{sanitized_title}_{book.isbn}'
        
        book_data = {
            'fields': {
                'id': {'integerValue': str(book.id)},
                'isbn': {'stringValue': book.isbn or ''},
                'title': {'stringValue': book.title or ''},
                'author': {'stringValue': book.author or ''},
                'category': {'stringValue': book.category or ''},
                'pub_year': {'integerValue': str(book.pub_year)},
                'total_copies': {'integerValue': str(book.total_copies)},
                'available_copies': {'integerValue': str(book.available_copies)},
                'rating_sum': {'doubleValue': float(book.rating_sum)},
                'rating_count': {'integerValue': str(book.rating_count)},
                'average_rating': {'doubleValue': float(book.average_rating)},
                'status': {'stringValue': book.status},
                'added_at': {'stringValue': book.added_at.isoformat() if book.added_at else datetime.utcnow().isoformat()},
                'synced_at': {'timestampValue': datetime.utcnow().isoformat() + 'Z'}
            }
        }
        
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/books/{doc_id}'
        
        response = requests.patch(
            url,
            json=book_data,
            params={'key': config['apiKey']},
            timeout=10
        )
        
        if response.status_code in [200, 201]:
            print(f'[OK] Auto-synced book: {book.title}')
            return True
        else:
            print(f'[FAIL] Failed to sync book: {response.status_code} - {response.text}')
            return False
            
    except Exception as e:
        print(f'[FAIL] Error auto-syncing book: {str(e)}')
        return False

def sync_transaction_to_firestore(transaction):
    """Automatically sync transaction to Firestore"""
    if not is_firebase_sync_enabled():
        return False
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        
        # Create readable document ID
        sanitized_title = sanitize_for_firestore_id(transaction.book.title if transaction.book else 'unknown')
        user_role = transaction.user.role if transaction.user else 'Unknown'
        doc_id = f"{user_role}_{transaction.user.username}_{sanitized_title}_{transaction.id}"
        
        trans_data = {
            'fields': {
                'id': {'integerValue': str(transaction.id)},
                'user_name': {'stringValue': transaction.user.username if transaction.user else 'Unknown'},
                'user_role': {'stringValue': transaction.user.role if transaction.user else 'Unknown'},
                'book_name': {'stringValue': transaction.book.title if transaction.book else 'Unknown'},
                'issue_date': {'stringValue': transaction.issue_date.isoformat() if transaction.issue_date else ''},
                'due_date': {'stringValue': transaction.due_date.isoformat() if transaction.due_date else ''},
                'return_date': {'stringValue': transaction.return_date.isoformat() if transaction.return_date else ''},
                'status': {'stringValue': transaction.status},
                'days_late': {'integerValue': str(transaction.days_late)},
                'collected_fine': {'doubleValue': float(transaction.fine_amount) if transaction.fine_amount else 0.0},
                'accruing_fine': {'doubleValue': float(transaction.calculated_fine)},
                'fine_paid': {'booleanValue': bool(transaction.fine_paid)},
                'admin_note': {'stringValue': transaction.admin_note or ''},
                'rating': {'integerValue': str(transaction.rating) if transaction.rating else '0'},
                'synced_at': {'timestampValue': datetime.utcnow().isoformat() + 'Z'}
            }
        }
        
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/transactions/{doc_id}'
        
        response = requests.patch(
            url,
            json=trans_data,
            params={'key': config['apiKey']},
            timeout=10
        )
        
        if response.status_code in [200, 201]:
            print(f'[OK] Auto-synced transaction: {transaction.id}')
            # Also sync to fines collection if applicable
            if transaction.days_late > 0 or (transaction.fine_amount and transaction.fine_amount > 0):
                sync_fine_to_firestore(transaction)
            return True
        else:
            print(f'[FAIL] Failed to sync transaction: {response.status_code}')
            return False
            
    except Exception as e:
        print(f'[FAIL] Error auto-syncing transaction: {str(e)}')
        return False

def sync_fine_to_firestore(transaction):
    """Specifically sync fine information to a separate 'fines' collection"""
    if not is_firebase_sync_enabled():
        return False
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        
        # Doc ID based on transaction ID
        doc_id = f"fine_trans_{transaction.id}"
        
        fine_data = {
            'fields': {
                'transaction_id': {'integerValue': str(transaction.id)},
                'user_id': {'integerValue': str(transaction.user_id)},
                'user_name': {'stringValue': transaction.user.username if transaction.user else 'Unknown'},
                'book_title': {'stringValue': transaction.book.title if transaction.book else 'Unknown'},
                'due_date': {'stringValue': transaction.due_date.isoformat() if transaction.due_date else ''},
                'return_date': {'stringValue': transaction.return_date.isoformat() if transaction.return_date else 'Not Returned'},
                'days_late': {'integerValue': str(transaction.days_late)},
                'collected_fine': {'doubleValue': float(transaction.fine_amount) if transaction.fine_amount else 0.0},
                'accruing_fine': {'doubleValue': float(transaction.calculated_fine)},
                'is_settled': {'booleanValue': bool(transaction.fine_paid) if (transaction.fine_amount and transaction.fine_amount > 0) else (transaction.status == 'Returned')},
                'currency': {'stringValue': 'INR'},
                'fine_rate_per_day': {'integerValue': '50'},
                'synced_at': {'timestampValue': datetime.utcnow().isoformat() + 'Z'}
            }
        }
        
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/fines/{doc_id}'
        
        response = requests.patch(
            url,
            json=fine_data,
            params={'key': config['apiKey']},
            timeout=10
        )
        
        if response.status_code in [200, 201]:
            print(f'[OK] Auto-synced fine record: {transaction.id}')
            return True
        else:
            print(f'[FAIL] Failed to sync fine: {response.status_code}')
            return False
            
    except Exception as e:
        print(f'[FAIL] Error auto-syncing fine: {str(e)}')
        return False

def user_exists_in_firestore(email):
    """Check whether a user document still exists in Firestore.

    Returns:
        True  - document exists (HTTP 200)
        False - document was deleted / does not exist (HTTP 404)
        None  - sync disabled, network error, or non-200/404 status (fail-safe)
    """
    if not is_firebase_sync_enabled():
        return None
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        doc_id = email.replace('@', '_at_').replace('.', '_')
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/users/{doc_id}'
        response = requests.get(url, params={'key': config['apiKey']}, timeout=10)
        if response.status_code == 200:
            return True
        if response.status_code == 404:
            return False
        print(f'[WARN] Unexpected status checking user in Firestore: {response.status_code}')
        return None
    except Exception as e:
        print(f'[WARN] Could not verify user in Firestore: {str(e)}')
        return None

def delete_user_from_firestore(user_id, email):
    """Delete user from Firestore"""
    if not is_firebase_sync_enabled():
        return False
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        doc_id = email.replace('@', '_at_').replace('.', '_')
        
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/users/{doc_id}'
        response = requests.delete(url, params={'key': config['apiKey']}, timeout=10)
        
        if response.status_code in [200, 204]:
            print(f'[OK] Deleted user from Firestore: {email}')
            return True
        return False
    except Exception as e:
        print(f'[FAIL] Error deleting user from Firestore: {str(e)}')
        return False

def delete_book_from_firestore(book_id, title, isbn):
    """Delete book from Firestore"""
    if not is_firebase_sync_enabled():
        return False
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        sanitized_title = sanitize_for_firestore_id(title)
        doc_id = f'{sanitized_title}_{isbn}'
        
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/books/{doc_id}'
        response = requests.delete(url, params={'key': config['apiKey']}, timeout=10)
        
        if response.status_code in [200, 204]:
            print(f'[OK] Deleted book from Firestore: {title}')
            return True
        else:
            print(f'[FAIL] Failed to delete book from Firestore: {response.status_code} - {response.text}')
            return False
    except Exception as e:
        print(f'[FAIL] Error deleting book from Firestore: {str(e)}')
        return False

def _fs_str(fields, key, default=''):
    val = fields.get(key, {})
    return val.get('stringValue', default)

def _fs_int(fields, key, default=0):
    val = fields.get(key, {})
    if 'integerValue' in val:
        return int(val['integerValue'])
    if 'doubleValue' in val:
        return int(val['doubleValue'])
    return default

def _fs_float(fields, key, default=0.0):
    val = fields.get(key, {})
    if 'doubleValue' in val:
        return float(val['doubleValue'])
    if 'integerValue' in val:
        return float(val['integerValue'])
    return default

def _fetch_collection_docs(collection_name):
    """Fetch all documents from a Firestore collection with pagination.

    Returns:
        list[dict] on HTTP 200
        None       if sync is disabled, network fails, or HTTP != 200 (fail-safe)
    """
    if not is_firebase_sync_enabled():
        return None
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/{collection_name}'

        docs = []
        page_token = None
        while True:
            params = {'key': config['apiKey'], 'pageSize': 200}
            if page_token:
                params['pageToken'] = page_token
            response = requests.get(url, params=params, timeout=15)
            if response.status_code != 200:
                print(f'[FAIL] Failed to fetch {collection_name} from Firestore: {response.status_code}')
                return None
            data = response.json()
            docs.extend(data.get('documents', []))
            page_token = data.get('nextPageToken')
            if not page_token:
                break
        return docs
    except Exception as e:
        print(f'[FAIL] Error fetching {collection_name} from Firestore: {str(e)}')
        return None

def _fs_bool(fields, key, default=False):
    val = fields.get(key, {})
    if 'booleanValue' in val:
        return bool(val['booleanValue'])
    return default

def _parse_iso_datetime(raw, fallback=None):
    if not raw:
        return fallback
    try:
        return datetime.fromisoformat(raw.replace('Z', ''))
    except ValueError:
        return fallback

def fetch_books_from_firestore():
    """Fetch all books from Firestore with pagination."""
    docs = _fetch_collection_docs('books')
    if docs is None:
        return []
    books = []
    for doc in docs:
        fields = doc.get('fields', {})
        isbn = _fs_str(fields, 'isbn').strip()
        title = _fs_str(fields, 'title').strip()
        if not isbn or not title:
            continue
        added_at = _parse_iso_datetime(_fs_str(fields, 'added_at'), datetime.utcnow())
        books.append({
            'isbn': isbn,
            'title': title,
            'author': _fs_str(fields, 'author', 'Unknown').strip() or 'Unknown',
            'category': _fs_str(fields, 'category', 'General').strip() or 'General',
            'pub_year': _fs_int(fields, 'pub_year', 2024),
            'total_copies': max(1, _fs_int(fields, 'total_copies', 1)),
            'available_copies': max(0, _fs_int(fields, 'available_copies', 0)),
            'rating_sum': _fs_float(fields, 'rating_sum', 0.0),
            'rating_count': max(0, _fs_int(fields, 'rating_count', 0)),
            'added_at': added_at,
        })
    return books

def pull_books_from_firestore():
    """Pull book additions, edits, and safe deletions from Firestore into SQLite."""
    from models import db, Book, Category, Transaction

    docs = _fetch_collection_docs('books')
    if docs is None:
        return None

    changed = 0
    fs_isbns = set()

    def get_or_create_category(name):
        cat = Category.query.filter_by(name=name).first()
        if not cat:
            cat = Category(name=name)
            db.session.add(cat)
            db.session.flush()
        return cat

    for doc in docs:
        fields = doc.get('fields', {})
        isbn = _fs_str(fields, 'isbn').strip()
        title = _fs_str(fields, 'title').strip()
        if not isbn or not title:
            continue
        fs_isbns.add(isbn)

        author = _fs_str(fields, 'author', 'Unknown').strip() or 'Unknown'
        category_name = _fs_str(fields, 'category', 'General').strip() or 'General'
        pub_year = _fs_int(fields, 'pub_year', 2024)
        total_copies = max(1, _fs_int(fields, 'total_copies', 1))
        available_copies = min(total_copies, max(0, _fs_int(fields, 'available_copies', 0)))
        rating_sum = max(0.0, _fs_float(fields, 'rating_sum', 0.0))
        rating_count = max(0, _fs_int(fields, 'rating_count', 0))
        added_at = _parse_iso_datetime(_fs_str(fields, 'added_at'), datetime.utcnow())

        cat = get_or_create_category(category_name)
        book = Book.query.filter_by(isbn=isbn).first()
        if not book:
            db.session.add(Book(
                isbn=isbn,
                title=title,
                author=author,
                category=cat.name,
                category_id=cat.id,
                pub_year=pub_year,
                total_copies=total_copies,
                available_copies=available_copies,
                rating_sum=rating_sum,
                rating_count=rating_count,
                added_at=added_at,
            ))
            changed += 1
        else:
            dirty = (
                book.title != title
                or book.author != author
                or book.category != cat.name
                or book.category_id != cat.id
                or book.pub_year != pub_year
                or book.total_copies != total_copies
                or book.available_copies != available_copies
                or book.rating_sum != rating_sum
                or book.rating_count != rating_count
            )
            if dirty:
                book.title = title
                book.author = author
                book.category = cat.name
                book.category_id = cat.id
                book.pub_year = pub_year
                book.total_copies = total_copies
                book.available_copies = available_copies
                book.rating_sum = rating_sum
                book.rating_count = rating_count
                changed += 1

    # Remove books deleted in Firebase only if they have no local transaction records
    for book in Book.query.all():
        if book.isbn not in fs_isbns:
            if not Transaction.query.filter_by(book_id=book.id).first():
                db.session.delete(book)
                changed += 1

    if changed:
        db.session.commit()
    return changed

def pull_users_from_firestore():
    """Pull user updates and deletions from Firestore into SQLite.

    Does not create new passwordless users from Firestore.
    Returns (changed_count, deleted_emails_set) or (None, set()) on error/fail-safe.
    """
    from models import db, User, Transaction

    docs = _fetch_collection_docs('users')
    if docs is None:
        return None, set()

    fs_users = {}
    for doc in docs:
        fields = doc.get('fields', {})
        email = _fs_str(fields, 'email').strip()
        if email:
            fs_users[email.lower()] = fields

    changed = 0
    deleted_emails = set()

    for user in list(User.query.all()):
        key = user.email.lower()
        if key not in fs_users:
            deleted_emails.add(key)
            has_active_loan = Transaction.query.filter_by(user_id=user.id, status='Approved').first() is not None
            if not has_active_loan:
                db.session.delete(user)
                changed += 1
        else:
            fields = fs_users[key]
            new_username = _fs_str(fields, 'username', user.username).strip()
            new_role = _fs_str(fields, 'role', user.role).strip()
            if new_role in ('Admin', 'Staff', 'Student') and user.role != new_role:
                user.role = new_role
                changed += 1
            if new_username and new_username != user.username:
                clash = User.query.filter_by(username=new_username).first()
                if not clash or clash.id == user.id:
                    user.username = new_username
                    changed += 1

    if changed:
        db.session.commit()
    return changed, deleted_emails

def pull_transactions_from_firestore():
    """Pull transaction and fine updates/deletions from Firestore into SQLite."""
    from models import db, Book, Transaction

    tx_docs = _fetch_collection_docs('transactions')
    if tx_docs is None:
        return None
    fine_docs = _fetch_collection_docs('fines') or []

    fines_by_tx_id = {}
    for doc in fine_docs:
        fields = doc.get('fields', {})
        tx_id = _fs_int(fields, 'transaction_id', -1)
        if tx_id > 0:
            fines_by_tx_id[tx_id] = fields

    allowed_statuses = {'Pending', 'Approved', 'Rejected', 'Returned'}
    fs_tx_by_id = {}
    for doc in tx_docs:
        fields = doc.get('fields', {})
        tx_id = _fs_int(fields, 'id', -1)
        if tx_id > 0:
            fs_tx_by_id[tx_id] = fields

    changed = 0
    for tx in list(Transaction.query.all()):
        if tx.id not in fs_tx_by_id:
            if tx.status == 'Approved':
                book = db.session.get(Book, tx.book_id)
                if book and book.available_copies < book.total_copies:
                    book.available_copies += 1
            db.session.delete(tx)
            changed += 1
            continue

        fields = fs_tx_by_id[tx.id]
        # Guard against cross-environment ID collisions (e.g. fresh Render SQLite vs local DB)
        fs_user = _fs_str(fields, 'user_name', '').strip().lower()
        local_user = (tx.user.username if tx.user else '').strip().lower()
        if fs_user and local_user and fs_user != local_user:
            continue
        fine_fields = fines_by_tx_id.get(tx.id, {})
        dirty = False

        new_status = _fs_str(fields, 'status', tx.status)
        if new_status in allowed_statuses and tx.status != new_status:
            tx.status = new_status
            dirty = True

        new_due = _parse_iso_datetime(_fs_str(fields, 'due_date'))
        if new_due and tx.due_date != new_due:
            tx.due_date = new_due
            dirty = True

        ret_raw = _fs_str(fields, 'return_date')
        new_ret = _parse_iso_datetime(ret_raw) if ret_raw else None
        if new_ret != tx.return_date:
            tx.return_date = new_ret
            dirty = True

        new_fine = _fs_float(fields, 'collected_fine', tx.fine_amount or 0.0)
        if fine_fields and 'collected_fine' in fine_fields:
            new_fine = _fs_float(fine_fields, 'collected_fine', new_fine)
        if float(tx.fine_amount or 0.0) != float(new_fine):
            tx.fine_amount = float(new_fine)
            dirty = True

        if 'fine_paid' in fields:
            new_paid = _fs_bool(fields, 'fine_paid', bool(tx.fine_paid))
        elif fine_fields and 'is_settled' in fine_fields and tx.fine_amount > 0:
            new_paid = _fs_bool(fine_fields, 'is_settled', bool(tx.fine_paid))
        else:
            new_paid = bool(tx.fine_paid)
        if bool(tx.fine_paid) != new_paid:
            tx.fine_paid = new_paid
            dirty = True

        new_note = _fs_str(fields, 'admin_note', '') or None
        if tx.admin_note != new_note:
            tx.admin_note = new_note
            dirty = True

        new_rating_raw = _fs_int(fields, 'rating', 0)
        new_rating = new_rating_raw if 1 <= new_rating_raw <= 5 else None
        if tx.rating != new_rating:
            tx.rating = new_rating
            dirty = True

        if dirty:
            changed += 1

    if changed:
        db.session.commit()
    return changed

def pull_from_firestore(force=False):
    """Run throttled, thread-safe two-way pull from Firestore into SQLite."""
    global _LAST_PULL_TIME
    result = {
        'pulled': False,
        'deleted_emails': set(),
        'books_changed': 0,
        'users_changed': 0,
        'transactions_changed': 0,
    }
    if not is_firebase_sync_enabled():
        return result

    interval = float(os.environ.get('FIREBASE_PULL_INTERVAL_SECONDS', '10'))
    now = time.monotonic()
    if not force and (now - _LAST_PULL_TIME) < interval:
        return result

    if not _PULL_LOCK.acquire(blocking=force):
        return result
    try:
        now = time.monotonic()
        if not force and (now - _LAST_PULL_TIME) < interval:
            return result
        books_changed = pull_books_from_firestore()
        users_changed, deleted_emails = pull_users_from_firestore()
        tx_changed = pull_transactions_from_firestore()
        _LAST_PULL_TIME = time.monotonic()
        result['pulled'] = any(x is not None for x in (books_changed, users_changed, tx_changed))
        result['deleted_emails'] = deleted_emails
        result['books_changed'] = books_changed or 0
        result['users_changed'] = users_changed or 0
        result['transactions_changed'] = tx_changed or 0
        return result
    finally:
        _PULL_LOCK.release()

def delete_transaction_from_firestore(transaction_id, username, user_role, book_title):
    """Delete transaction (and any matching fine record) from Firestore"""
    if not is_firebase_sync_enabled():
        return False
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        sanitized_title = sanitize_for_firestore_id(book_title or 'unknown')
        role = user_role or 'Unknown'
        doc_id = f'{role}_{username}_{sanitized_title}_{transaction_id}'

        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/transactions/{doc_id}'
        response = requests.delete(url, params={'key': config['apiKey']}, timeout=10)

        # Also clean up any associated fine record
        fine_url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/fines/fine_trans_{transaction_id}'
        requests.delete(fine_url, params={'key': config['apiKey']}, timeout=10)

        if response.status_code in [200, 204]:
            print(f'[OK] Deleted transaction from Firestore: {transaction_id}')
            return True
        else:
            print(f'[FAIL] Failed to delete transaction from Firestore: {response.status_code} - {response.text}')
            return False
    except Exception as e:
        print(f'[FAIL] Error deleting transaction from Firestore: {str(e)}')
        return False
