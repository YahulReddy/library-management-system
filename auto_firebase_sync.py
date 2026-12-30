"""
Automatic Firebase Sync Helper
Syncs data to Firestore automatically when database changes occur
"""
import os
import requests
import json
from datetime import datetime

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

def fetch_books_from_firestore():
    """Fetch all books from Firestore with pagination."""
    if not is_firebase_sync_enabled():
        return []
    try:
        config = get_firebase_config()
        project_id = config['projectId']
        url = f'https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/books'

        books = []
        page_token = None
        while True:
            params = {'key': config['apiKey'], 'pageSize': 200}
            if page_token:
                params['pageToken'] = page_token
            response = requests.get(url, params=params, timeout=15)
            if response.status_code != 200:
                print(f'[FAIL] Failed to fetch books from Firestore: {response.status_code}')
                return []
            data = response.json()
            for doc in data.get('documents', []):
                fields = doc.get('fields', {})
                isbn = _fs_str(fields, 'isbn').strip()
                title = _fs_str(fields, 'title').strip()
                if not isbn or not title:
                    continue
                added_at_raw = _fs_str(fields, 'added_at')
                try:
                    added_at = datetime.fromisoformat(added_at_raw) if added_at_raw else datetime.utcnow()
                except ValueError:
                    added_at = datetime.utcnow()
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
            page_token = data.get('nextPageToken')
            if not page_token:
                break
        return books
    except Exception as e:
        print(f'[FAIL] Error fetching books from Firestore: {str(e)}')
        return []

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
