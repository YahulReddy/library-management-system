import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from app import create_app
from config import Config, _normalize_database_url
from models import db, User, Category, Book, Transaction
import routes
import auto_firebase_sync
import firebase_full_sync


class FeatureTestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    SECRET_KEY = 'test-secret-key-for-automated-suite'
    CSRF_ENABLED = True
    MAX_LOGIN_ATTEMPTS = 3
    LOGIN_LOCKOUT_SECONDS = 60


class BaseLMSTestCase(unittest.TestCase):
    def setUp(self):
        routes._LOGIN_ATTEMPTS.clear()
        self.app = create_app(FeatureTestConfig)
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        self.mock_sync_user = patch('routes.sync_user_to_firestore', return_value=True).start()
        self.mock_sync_book = patch('routes.sync_book_to_firestore', return_value=True).start()
        self.mock_sync_tx = patch('routes.sync_transaction_to_firestore', return_value=True).start()
        self.mock_user_exists = patch('routes.user_exists_in_firestore', return_value=True).start()
        self.mock_del_user = patch('routes.delete_user_from_firestore', return_value=True).start()
        self.mock_del_book = patch('routes.delete_book_from_firestore', return_value=True).start()
        self.mock_del_tx = patch('routes.delete_transaction_from_firestore', return_value=True).start()
        self.addCleanup(patch.stopall)

        self.admin = User(username='Admin', email='admin@library.com', role='Admin')
        self.admin.set_password('admin123')
        self.staff = User(username='Staff1', email='staff@library.com', role='Staff')
        self.staff.set_password('staff123')
        self.student = User(username='Student1', email='student@library.com', role='Student')
        self.student.set_password('student123')
        db.session.add_all([self.admin, self.staff, self.student])

        self.cat_cs = Category(name='Computer Science')
        self.cat_empty = Category(name='Empty Category')
        db.session.add_all([self.cat_cs, self.cat_empty])
        db.session.commit()

        self.books = []
        for i in range(6):
            b = Book(
                title=f'Test Book {i}',
                author=f'Author {i}',
                isbn=f'978000000000{i}',
                category=self.cat_cs.name,
                category_id=self.cat_cs.id,
                pub_year=2024,
                total_copies=3,
                available_copies=3,
            )
            self.books.append(b)
            db.session.add(b)
        db.session.commit()

    def tearDown(self):
        routes._LOGIN_ATTEMPTS.clear()
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _csrf(self):
        with self.client.session_transaction() as sess:
            token = sess.get('_csrf_token')
            if not token:
                token = 'test-csrf-token-123456'
                sess['_csrf_token'] = token
            return token

    def _captcha(self, code='ABC123'):
        with self.client.session_transaction() as sess:
            sess['captcha'] = code
        return code

    def _post(self, url, data=None, include_csrf=True, **kwargs):
        payload = dict(data or {})
        if include_csrf:
            payload.setdefault('csrf_token', self._csrf())
        return self.client.post(url, data=payload, **kwargs)

    def _login(self, email, password, role):
        code = self._captcha()
        return self._post(
            '/login',
            {'email': email, 'password': password, 'role': role, 'captcha': code},
            follow_redirects=True,
        )

    def _logout(self):
        return self.client.get('/logout', follow_redirects=True)


class SecurityTests(BaseLMSTestCase):
    def test_csrf_enforced_and_security_headers_present(self):
        resp = self.client.get('/login')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get('X-Content-Type-Options'), 'nosniff')
        self.assertEqual(resp.headers.get('X-Frame-Options'), 'SAMEORIGIN')
        self.assertEqual(resp.headers.get('Referrer-Policy'), 'strict-origin-when-cross-origin')
        self.assertTrue(self.app.config['SESSION_COOKIE_HTTPONLY'])
        self.assertEqual(self.app.config['SESSION_COOKIE_SAMESITE'], 'Lax')

        # POST without CSRF token is rejected with 400
        code = self._captcha()
        bad = self._post(
            '/login',
            {'email': 'student@library.com', 'password': 'student123', 'role': 'Student', 'captcha': code},
            include_csrf=False,
        )
        self.assertEqual(bad.status_code, 400)

    def test_password_hash_column_supports_scrypt_for_postgres(self):
        col_len = User.__table__.c.password_hash.type.length
        self.assertGreaterEqual(col_len, 256)
        self.assertGreaterEqual(len(self.admin.password_hash), 100)

    def test_registration_security_and_email_validation(self):
        # Block Admin signup
        r = self._post('/register', {
            'username': 'EvilAdmin', 'email': 'evil@x.com', 'role': 'Admin',
            'password': 'password123', 'confirm_password': 'password123',
            'captcha': self._captcha(),
        }, follow_redirects=True)
        self.assertIn(b'Admin accounts cannot be created', r.data)

        # Block arbitrary role
        r = self._post('/register', {
            'username': 'BadRole', 'email': 'badrole@x.com', 'role': 'SuperUser',
            'password': 'password123', 'confirm_password': 'password123',
            'captcha': self._captcha(),
        }, follow_redirects=True)
        self.assertIn(b'Invalid role selected', r.data)

        # Reject invalid email format
        r = self._post('/register', {
            'username': 'BadEmail', 'email': 'not-an-email', 'role': 'Student',
            'password': 'password123', 'confirm_password': 'password123',
            'captcha': self._captcha(),
        }, follow_redirects=True)
        self.assertIn(b'valid email address', r.data)

        # Reject short password & mismatch
        r = self._post('/register', {
            'username': 'Short', 'email': 'short@x.com', 'role': 'Student',
            'password': 'abc', 'confirm_password': 'abc',
            'captcha': self._captcha(),
        }, follow_redirects=True)
        self.assertIn(b'at least 8 characters', r.data)
        r = self._post('/register', {
            'username': 'Mismatch', 'email': 'mismatch@x.com', 'role': 'Student',
            'password': 'password123', 'confirm_password': 'password999',
            'captcha': self._captcha(),
        }, follow_redirects=True)
        self.assertIn(b'Passwords do not match', r.data)

    def test_login_generic_error_single_use_captcha_and_lockout(self):
        # Single-use CAPTCHA
        self._captcha('ONCE01')
        r1 = self._post('/login', {
            'email': 'missing@library.com', 'password': 'wrong', 'role': 'Student', 'captcha': 'ONCE01'
        }, follow_redirects=True)
        self.assertIn(b'Invalid email, password, or role.', r1.data)

        # Replay of same CAPTCHA fails
        r2 = self._post('/login', {
            'email': 'student@library.com', 'password': 'student123', 'role': 'Student', 'captcha': 'ONCE01'
        }, follow_redirects=True)
        self.assertIn(b'Invalid CAPTCHA', r2.data)

        # Same generic error for wrong password vs missing email vs wrong role
        r_wrong_pw = self._post('/login', {
            'email': 'student@library.com', 'password': 'wrong', 'role': 'Student', 'captcha': self._captcha()
        }, follow_redirects=True)
        r_wrong_role = self._post('/login', {
            'email': 'student@library.com', 'password': 'student123', 'role': 'Admin', 'captcha': self._captcha()
        }, follow_redirects=True)
        self.assertIn(b'Invalid email, password, or role.', r_wrong_pw.data)
        self.assertIn(b'Invalid email, password, or role.', r_wrong_role.data)

        # 3rd failed attempt locks out account (MAX_LOGIN_ATTEMPTS=3 in test config)
        r_lock = self._post('/login', {
            'email': 'student@library.com', 'password': 'wrong', 'role': 'Student', 'captcha': self._captcha()
        }, follow_redirects=True)
        self.assertIn(b'Too many failed login attempts', r_lock.data)

        # Even valid password is blocked while locked out
        r_blocked = self._login('student@library.com', 'student123', 'Student')
        self.assertIn(b'Too many failed login attempts', r_blocked.data)

    def test_role_authorization_and_staff_cannot_return_other_users_book(self):
        tx = Transaction(
            user_id=self.student.id,
            book_id=self.books[0].id,
            due_date=datetime.utcnow() + timedelta(days=7),
            status='Approved',
        )
        self.books[0].available_copies = 2
        db.session.add(tx)
        db.session.commit()

        # Student blocked from admin/staff routes
        self._login('student@library.com', 'student123', 'Student')
        for url in ['/admin/fines', '/admin/categories', '/books/add']:
            self.assertIn(b'Access Denied', self.client.get(url, follow_redirects=True).data)
        # Non-numeric category query doesn't crash
        self.assertEqual(self.client.get('/search?category=abc').status_code, 200)
        self._logout()

        # Staff blocked from admin routes AND cannot return Student's book
        self._login('staff@library.com', 'staff123', 'Staff')
        for url in ['/admin/fines', '/admin/categories']:
            self.assertIn(b'Access Denied', self.client.get(url, follow_redirects=True).data)
        r = self._post(f'/return/{tx.id}', {'rating': '1'}, follow_redirects=True)
        self.assertIn(b'Access Denied', r.data)
        self.assertEqual(db.session.get(Transaction, tx.id).status, 'Approved')
        self._logout()

        # Admin CAN return Student's book
        self._login('admin@library.com', 'admin123', 'Admin')
        r = self._post(f'/return/{tx.id}', {'rating': '5'}, follow_redirects=True)
        self.assertIn(b'returned successfully', r.data)
        self.assertEqual(db.session.get(Transaction, tx.id).status, 'Returned')

    def test_unauthenticated_account_deletion_requires_captcha(self):
        r = self._post('/account/delete', {
            'email': 'student@library.com', 'password': 'student123', 'role': 'Student'
        }, follow_redirects=True)
        self.assertIn(b'Invalid CAPTCHA', r.data)
        self.assertIsNotNone(User.query.filter_by(email='student@library.com').first())

        r = self._post('/account/delete', {
            'email': 'student@library.com', 'password': 'student123', 'role': 'Student',
            'captcha': self._captcha(),
        }, follow_redirects=True)
        self.assertIn(b'Account deleted successfully', r.data)
        self.assertIsNone(User.query.filter_by(email='student@library.com').first())

    def test_login_blocked_when_user_deleted_in_firebase(self):
        # Simulate user deleted directly in Firebase Console
        self.mock_user_exists.return_value = False
        r = self._login('student@library.com', 'student123', 'Student')
        self.assertIn(b'removed from Firebase', r.data)
        # Stale local user (with no active loans) is cleaned up
        self.assertIsNone(User.query.filter_by(email='student@library.com').first())

        # Can re-register cleanly after Firebase deletion
        r_reg = self._post('/register', {
            'username': 'Student1', 'email': 'student@library.com', 'role': 'Student',
            'password': 'newpassword123', 'confirm_password': 'newpassword123',
            'captcha': self._captcha(),
        }, follow_redirects=True)
        self.assertIn(b'Registration successful', r_reg.data)
        self.assertIsNotNone(User.query.filter_by(email='student@library.com').first())

    def test_login_blocked_but_preserves_local_user_with_active_loan(self):
        tx = Transaction(
            user_id=self.student.id, book_id=self.books[0].id,
            due_date=datetime.utcnow() + timedelta(days=7), status='Approved',
        )
        db.session.add(tx)
        db.session.commit()
        self.mock_user_exists.return_value = False
        r = self._login('student@library.com', 'student123', 'Student')
        self.assertIn(b'removed from Firebase', r.data)
        # Active loan record preserved even though login is blocked
        self.assertIsNotNone(User.query.filter_by(email='student@library.com').first())

    def test_login_fails_safe_when_firebase_unreachable(self):
        self.mock_user_exists.return_value = None
        r = self._login('student@library.com', 'student123', 'Student')
        self.assertIn(b'Student Dashboard', r.data)


class RoleAndWorkflowTests(BaseLMSTestCase):
    def test_admin_and_staff_crud_workflows(self):
        self._login('admin@library.com', 'admin123', 'Admin')
        self.assertIn(b'Admin Dashboard', self.client.get('/dashboard').data)

        # Category add, duplicate, rename (updates books), delete guards
        self.assertIn(b'Category added successfully', self._post('/admin/categories', {'name': 'Physics'}, follow_redirects=True).data)
        self.assertIn(b'Category already exists', self._post('/admin/categories', {'name': 'Physics'}, follow_redirects=True).data)
        phys = Category.query.filter_by(name='Physics').first()
        self.assertIn(b'Cannot delete category with assigned books', self._post(f'/admin/categories/delete/{self.cat_cs.id}', follow_redirects=True).data)
        self.assertIn(b'Category deleted successfully', self._post(f'/admin/categories/delete/{self.cat_empty.id}', follow_redirects=True).data)

        # Add book with current year (2026) and edit
        year = datetime.utcnow().year
        self.assertIn(b'Book added successfully', self._post('/books/add', {
            'title': 'Modern Physics', 'author': 'Einstein', 'isbn': '9789999999991',
            'category_id': phys.id, 'pub_year': str(year), 'total_copies': '2',
        }, follow_redirects=True).data)
        book = Book.query.filter_by(isbn='9789999999991').first()
        self.assertIn(b'Book updated successfully', self._post(f'/books/edit/{book.id}', {
            'title': 'Modern Physics 2e', 'author': 'Einstein', 'isbn': '9789999999992',
            'category_id': phys.id, 'pub_year': str(year), 'total_copies': '4',
        }, follow_redirects=True).data)
        # Old title/ISBN deleted from Firestore on rename/ISBN change
        self.mock_del_book.assert_any_call(book.id, 'Modern Physics', '9789999999991')

        # Rename category syncs assigned books
        self.assertIn(b'Category updated successfully', self._post(f'/admin/categories/edit/{phys.id}', {'name': 'Astrophysics'}, follow_redirects=True).data)
        self.assertEqual(db.session.get(Book, book.id).category, 'Astrophysics')
        self._logout()

        # Staff dashboard exposes Add/Edit/Delete controls and Staff can delete unused book
        self._login('staff@library.com', 'staff123', 'Staff')
        dash = self.client.get('/dashboard')
        self.assertIn(b'Staff Dashboard', dash.data)
        self.assertIn(b'Add Book', dash.data)
        self.assertIn(b'Book deleted successfully', self._post(f'/books/delete/{book.id}', follow_redirects=True).data)
        self.assertIsNone(db.session.get(Book, book.id))

    def test_full_borrow_approve_reject_return_rating_and_fine_workflow(self):
        due = (datetime.utcnow() + timedelta(days=7)).strftime('%Y-%m-%d')
        past = (datetime.utcnow() - timedelta(days=1)).strftime('%Y-%m-%d')

        self._login('student@library.com', 'student123', 'Student')
        # Reject past due date
        self.assertIn(b'cannot be in the past', self._post(f'/borrow/{self.books[0].id}', {'due_date': past}, follow_redirects=True).data)

        # Borrow 5 distinct books; duplicate and 6th blocked
        self.assertIn(b'Awaiting Admin approval', self._post(f'/borrow/{self.books[0].id}', {'due_date': due}, follow_redirects=True).data)
        self.assertIn(b'already have a pending or active request', self._post(f'/borrow/{self.books[0].id}', {'due_date': due}, follow_redirects=True).data)
        for i in range(1, 5):
            self.assertIn(b'Awaiting Admin approval', self._post(f'/borrow/{self.books[i].id}', {'due_date': due}, follow_redirects=True).data)
        self.assertIn(b'Limit Reached', self._post(f'/borrow/{self.books[5].id}', {'due_date': due}, follow_redirects=True).data)

        tx_app = Transaction.query.filter_by(book_id=self.books[0].id).first()
        tx_rej = Transaction.query.filter_by(book_id=self.books[1].id).first()
        tx_cancel = Transaction.query.filter_by(book_id=self.books[2].id).first()
        self.assertIn(b'cancelled', self._post(f'/request/delete/{tx_cancel.id}', follow_redirects=True).data)
        self._logout()

        # Admin approve/reject guards
        self._login('admin@library.com', 'admin123', 'Admin')
        self.assertIn(b'approved', self._post(f'/admin/approve/{tx_app.id}', follow_redirects=True).data)
        self.assertEqual(db.session.get(Book, self.books[0].id).available_copies, 2)
        self.assertIn(b'Only pending requests can be approved', self._post(f'/admin/approve/{tx_app.id}', follow_redirects=True).data)
        self.assertEqual(db.session.get(Book, self.books[0].id).available_copies, 2)
        self.assertIn(b'Only pending requests can be rejected', self._post(f'/admin/reject/{tx_app.id}', {'message': 'nope'}, follow_redirects=True).data)
        self.assertIn(b'must provide a reason', self._post(f'/admin/reject/{tx_rej.id}', {'message': '   '}, follow_redirects=True).data)
        self.assertIn(b'Request rejected', self._post(f'/admin/reject/{tx_rej.id}', {'message': 'Out of quota'}, follow_redirects=True).data)
        self._logout()

        # Make tx_app overdue by 3 days -> fine ₹150.00
        tx_app = db.session.get(Transaction, tx_app.id)
        tx_app.due_date = datetime.utcnow() - timedelta(days=3)
        db.session.commit()

        # Admin cannot approve another pending request while user has overdue fine
        tx_other = Transaction.query.filter_by(book_id=self.books[3].id).first()
        self._login('admin@library.com', 'admin123', 'Admin')
        self.assertIn(b'outstanding fines or overdue books', self._post(f'/admin/approve/{tx_other.id}', follow_redirects=True).data)
        self._logout()

        # Student sees accruing fine in history, cannot delete history or borrow, invalid rating rejected
        self._login('student@library.com', 'student123', 'Student')
        hist = self.client.get('/history')
        self.assertIn(b'150.00', hist.data)
        self.assertIn(b'between 1 and 5', self._post(f'/return/{tx_app.id}', {'rating': '9'}, follow_redirects=True).data)

        # Late return records fine and syncs user to Firestore
        self.mock_sync_user.reset_mock()
        r = self._post(f'/return/{tx_app.id}', {'rating': '4'}, follow_redirects=True)
        self.assertIn(b'150.0', r.data)
        self.assertTrue(self.mock_sync_user.called)
        self.assertEqual(db.session.get(Book, self.books[0].id).average_rating, 4.0)
        self.assertEqual(db.session.get(Book, self.books[0].id).available_copies, 3)
        self.assertIn(b'unpaid fine', self._post(f'/history/delete/{tx_app.id}', follow_redirects=True).data)
        self._logout()

        # Admin marks fine paid -> unlocks user
        self._login('admin@library.com', 'admin123', 'Admin')
        self.assertIn(b'marked as paid', self._post(f'/admin/fines/pay/{tx_app.id}', follow_redirects=True).data)
        self._logout()

        self._login('student@library.com', 'student123', 'Student')
        self.assertFalse(db.session.get(User, self.student.id).has_outstanding_fine)
        # Clear history deletes Returned (paid) + Rejected, keeps Pending
        r = self._post('/history/clear', follow_redirects=True)
        self.assertIn(b'Cleared 2 history records', r.data)
        self.assertEqual(Transaction.query.filter_by(user_id=self.student.id, status='Pending').count(), 2)


class DatabasePersistenceTests(unittest.TestCase):
    def test_sqlite_data_persists_across_app_restarts(self):
        fd, tmp_db = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        try:
            class FileConfig(Config):
                TESTING = True
                SQLALCHEMY_DATABASE_URI = f'sqlite:///{tmp_db}'
                SECRET_KEY = 'persist-test-secret'
                CSRF_ENABLED = False

            # First app lifecycle: seed records
            app1 = create_app(FileConfig)
            with app1.app_context():
                u = User(username='PersistUser', email='persist@lib.com', role='Student')
                u.set_password('secret1234')
                c = Category(name='Databases')
                db.session.add_all([u, c])
                db.session.commit()
                b = Book(
                    title='SQLite Internals', author='D. Hipp', isbn='9781111111111',
                    category=c.name, category_id=c.id, pub_year=2025,
                    total_copies=2, available_copies=1,
                )
                db.session.add(b)
                db.session.commit()
                t = Transaction(
                    user_id=u.id, book_id=b.id,
                    due_date=datetime.utcnow() + timedelta(days=10),
                    status='Approved',
                )
                db.session.add(t)
                db.session.commit()
                db.session.remove()
                db.engine.dispose()

            # Second app lifecycle (simulates server restart)
            app2 = create_app(FileConfig)
            with app2.app_context():
                u2 = User.query.filter_by(email='persist@lib.com').first()
                b2 = Book.query.filter_by(isbn='9781111111111').first()
                t2 = Transaction.query.first()
                self.assertIsNotNone(u2)
                self.assertTrue(u2.check_password('secret1234'))
                self.assertEqual(b2.available_copies, 1)
                self.assertEqual(t2.status, 'Approved')
                self.assertFalse(t2.fine_paid)
                db.session.remove()
                db.engine.dispose()
        finally:
            if os.path.exists(tmp_db):
                try:
                    os.remove(tmp_db)
                except PermissionError:
                    pass

    def test_postgres_url_normalization(self):
        self.assertEqual(_normalize_database_url('postgres://u:p@h/db'), 'postgresql://u:p@h/db')
        self.assertEqual(_normalize_database_url('postgresql://u:p@h/db'), 'postgresql://u:p@h/db')

    def test_legacy_db_auto_migration_adds_fine_paid(self):
        fd, tmp_db = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        try:
            conn = sqlite3.connect(tmp_db)
            conn.execute('''CREATE TABLE "transaction" (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, book_id INTEGER NOT NULL,
                issue_date DATETIME, due_date DATETIME NOT NULL, return_date DATETIME,
                status VARCHAR(20), fine_amount FLOAT, admin_note VARCHAR(255), rating INTEGER
            )''')
            conn.commit()
            conn.close()

            class LegacyConfig(Config):
                TESTING = True
                SQLALCHEMY_DATABASE_URI = f'sqlite:///{tmp_db}'
                SECRET_KEY = 'legacy-test-secret'

            legacy_app = create_app(LegacyConfig)
            with legacy_app.app_context():
                cols = [r[1] for r in sqlite3.connect(tmp_db).execute('PRAGMA table_info("transaction")')]
                self.assertIn('fine_paid', cols)
                db.engine.dispose()
        finally:
            if os.path.exists(tmp_db):
                try:
                    os.remove(tmp_db)
                except PermissionError:
                    pass


class FirebaseSyncTests(unittest.TestCase):
    def test_firebase_sync_can_be_disabled_via_env(self):
        dummy_user = MagicMock(id=1, username='A', email='a@b.com', role='Student', has_outstanding_fine=False)
        with patch.dict(os.environ, {'FIREBASE_SYNC_ENABLED': 'false'}):
            with patch('auto_firebase_sync.requests.patch') as mock_patch:
                self.assertFalse(auto_firebase_sync.sync_user_to_firestore(dummy_user))
                mock_patch.assert_not_called()

    def test_sync_fine_respects_fine_paid_flag(self):
        tx = MagicMock(
            id=42, user_id=7, fine_amount=150.0, fine_paid=False,
            status='Returned', days_late=3, calculated_fine=150.0,
            due_date=datetime.utcnow() - timedelta(days=3),
            return_date=datetime.utcnow(),
        )
        tx.user.username = 'Yahul'
        tx.book.title = 'Clean Code'

        ok_resp = MagicMock(status_code=200)
        with patch('auto_firebase_sync.requests.patch', return_value=ok_resp) as mock_patch:
            self.assertTrue(auto_firebase_sync.sync_fine_to_firestore(tx))
            payload = mock_patch.call_args.kwargs['json']['fields']
            self.assertFalse(payload['is_settled']['booleanValue'])

            tx.fine_paid = True
            self.assertTrue(auto_firebase_sync.sync_fine_to_firestore(tx))
            payload_paid = mock_patch.call_args.kwargs['json']['fields']
            self.assertTrue(payload_paid['is_settled']['booleanValue'])

    def test_full_sync_list_all_documents_paginates(self):
        page1 = MagicMock(status_code=200)
        page1.json.return_value = {
            'documents': [{'name': f'doc/{i}'} for i in range(20)],
            'nextPageToken': 'token-2',
        }
        page2 = MagicMock(status_code=200)
        page2.json.return_value = {
            'documents': [{'name': f'doc/{i}'} for i in range(20, 35)],
        }
        with patch('firebase_full_sync.requests.get', side_effect=[page1, page2]) as mock_get:
            docs = firebase_full_sync._list_all_documents('https://example.com/books', 'key')
            self.assertEqual(len(docs), 35)
            self.assertEqual(mock_get.call_count, 2)
            self.assertEqual(mock_get.call_args_list[1].kwargs['params']['pageToken'], 'token-2')

    def test_fetch_books_from_firestore_paginates_and_parses(self):
        page1 = MagicMock(status_code=200)
        page1.json.return_value = {
            'documents': [{
                'fields': {
                    'isbn': {'stringValue': '978-1'},
                    'title': {'stringValue': 'Algorithms'},
                    'author': {'stringValue': 'CLRS'},
                    'category': {'stringValue': 'Computer Science'},
                    'pub_year': {'integerValue': '2022'},
                    'total_copies': {'integerValue': '5'},
                    'available_copies': {'integerValue': '3'},
                    'rating_sum': {'integerValue': '9'},
                    'rating_count': {'integerValue': '2'},
                }
            }],
            'nextPageToken': 'p2',
        }
        page2 = MagicMock(status_code=200)
        page2.json.return_value = {
            'documents': [{
                'fields': {
                    'isbn': {'stringValue': '978-2'},
                    'title': {'stringValue': 'AI Basics'},
                    'author': {'stringValue': 'Russell'},
                    'category': {'stringValue': 'Artificial Intelligence'},
                    'pub_year': {'integerValue': '2024'},
                    'total_copies': {'integerValue': '4'},
                    'available_copies': {'integerValue': '4'},
                    'rating_sum': {'doubleValue': 0.0},
                    'rating_count': {'integerValue': '0'},
                }
            }]
        }
        with patch('auto_firebase_sync.requests.get', side_effect=[page1, page2]):
            books = auto_firebase_sync.fetch_books_from_firestore()
            self.assertEqual(len(books), 2)
            self.assertEqual(books[0]['title'], 'Algorithms')
            self.assertEqual(books[0]['rating_sum'], 9.0)
            self.assertEqual(books[1]['category'], 'Artificial Intelligence')

    def test_user_exists_in_firestore_statuses(self):
        with patch('auto_firebase_sync.requests.get', return_value=MagicMock(status_code=200)):
            self.assertIs(auto_firebase_sync.user_exists_in_firestore('a@b.com'), True)
        with patch('auto_firebase_sync.requests.get', return_value=MagicMock(status_code=404)):
            self.assertIs(auto_firebase_sync.user_exists_in_firestore('a@b.com'), False)
        with patch('auto_firebase_sync.requests.get', return_value=MagicMock(status_code=403)):
            self.assertIsNone(auto_firebase_sync.user_exists_in_firestore('a@b.com'))
        with patch('auto_firebase_sync.requests.get', side_effect=RuntimeError('timeout')):
            self.assertIsNone(auto_firebase_sync.user_exists_in_firestore('a@b.com'))
        with patch.dict(os.environ, {'FIREBASE_SYNC_ENABLED': 'false'}):
            self.assertIsNone(auto_firebase_sync.user_exists_in_firestore('a@b.com'))


class TwoWayFirebaseSyncTests(BaseLMSTestCase):
    def setUp(self):
        super().setUp()
        auto_firebase_sync.reset_pull_throttle()

    def test_pull_books_adds_updates_and_safely_deletes(self):
        # Give book[1] a transaction so it must NOT be deleted even if missing from Firestore
        tx = Transaction(
            user_id=self.student.id, book_id=self.books[1].id,
            due_date=datetime.utcnow() + timedelta(days=5), status='Pending',
        )
        db.session.add(tx)
        db.session.commit()

        fs_books = [
            # Updated book[0]
            {'fields': {
                'isbn': {'stringValue': self.books[0].isbn},
                'title': {'stringValue': 'Updated Title From Firebase'},
                'author': {'stringValue': 'Author 0'},
                'category': {'stringValue': 'Science'},
                'pub_year': {'integerValue': '2026'},
                'total_copies': {'integerValue': '7'},
                'available_copies': {'integerValue': '5'},
                'rating_sum': {'doubleValue': 4.0},
                'rating_count': {'integerValue': '1'},
            }},
            # Brand-new book added directly in Firebase
            {'fields': {
                'isbn': {'stringValue': '978-NEW-001'},
                'title': {'stringValue': 'Firebase Added Book'},
                'author': {'stringValue': 'Cloud Author'},
                'category': {'stringValue': 'Cloud'},
                'pub_year': {'integerValue': '2025'},
                'total_copies': {'integerValue': '4'},
                'available_copies': {'integerValue': '4'},
                'rating_sum': {'doubleValue': 0.0},
                'rating_count': {'integerValue': '0'},
            }},
        ]
        with patch('auto_firebase_sync._fetch_collection_docs', return_value=fs_books):
            changed = auto_firebase_sync.pull_books_from_firestore()

        self.assertGreater(changed, 0)
        b0 = Book.query.filter_by(isbn=self.books[0].isbn).first()
        self.assertEqual(b0.title, 'Updated Title From Firebase')
        self.assertEqual(b0.category, 'Science')
        self.assertEqual(b0.total_copies, 7)
        self.assertIsNotNone(Book.query.filter_by(isbn='978-NEW-001').first())
        # book[1] preserved because it has a transaction; book[2] removed because unused
        self.assertIsNotNone(db.session.get(Book, self.books[1].id))
        self.assertIsNone(db.session.get(Book, self.books[2].id))

    def test_pull_users_updates_role_and_deletes_missing_safely(self):
        # Student has active loan -> preserved locally, still reported in deleted_emails
        tx = Transaction(
            user_id=self.student.id, book_id=self.books[0].id,
            due_date=datetime.utcnow() + timedelta(days=5), status='Approved',
        )
        db.session.add(tx)
        db.session.commit()

        fs_users = [
            {'fields': {
                'email': {'stringValue': self.admin.email},
                'username': {'stringValue': 'SuperAdmin'},
                'role': {'stringValue': 'Admin'},
            }},
            # Staff1 missing (no active loan -> deleted)
            # Student1 missing (has active loan -> preserved, flagged in deleted_emails)
        ]
        with patch('auto_firebase_sync._fetch_collection_docs', return_value=fs_users):
            changed, deleted = auto_firebase_sync.pull_users_from_firestore()

        self.assertGreater(changed, 0)
        self.assertEqual(User.query.filter_by(email=self.admin.email).first().username, 'SuperAdmin')
        self.assertIsNone(User.query.filter_by(email=self.staff.email).first())
        self.assertIsNotNone(User.query.filter_by(email=self.student.email).first())
        self.assertIn(self.staff.email.lower(), deleted)
        self.assertIn(self.student.email.lower(), deleted)

    def test_pull_transactions_updates_fine_paid_and_restores_copy_on_delete(self):
        self.books[0].available_copies = 2
        self.books[1].available_copies = 2
        tx_update = Transaction(
            user_id=self.student.id, book_id=self.books[0].id,
            due_date=datetime.utcnow() - timedelta(days=2),
            status='Returned', fine_amount=100.0, fine_paid=False,
        )
        tx_delete = Transaction(
            user_id=self.student.id, book_id=self.books[1].id,
            due_date=datetime.utcnow() + timedelta(days=5), status='Approved',
        )
        db.session.add_all([tx_update, tx_delete])
        db.session.commit()

        def fake_fetch(col):
            if col == 'transactions':
                return [{'fields': {
                    'id': {'integerValue': str(tx_update.id)},
                    'status': {'stringValue': 'Returned'},
                    'collected_fine': {'doubleValue': 100.0},
                    'due_date': {'stringValue': tx_update.due_date.isoformat()},
                    'return_date': {'stringValue': datetime.utcnow().isoformat()},
                    'admin_note': {'stringValue': 'Settled in console'},
                    'rating': {'integerValue': '5'},
                }}]
            if col == 'fines':
                return [{'fields': {
                    'transaction_id': {'integerValue': str(tx_update.id)},
                    'collected_fine': {'doubleValue': 100.0},
                    'is_settled': {'booleanValue': True},
                }}]
            return []

        with patch('auto_firebase_sync._fetch_collection_docs', side_effect=fake_fetch):
            changed = auto_firebase_sync.pull_transactions_from_firestore()

        self.assertGreater(changed, 0)
        u = db.session.get(Transaction, tx_update.id)
        self.assertTrue(u.fine_paid)
        self.assertEqual(u.admin_note, 'Settled in console')
        self.assertEqual(u.rating, 5)
        self.assertIsNone(db.session.get(Transaction, tx_delete.id))
        self.assertEqual(db.session.get(Book, self.books[1].id).available_copies, 3)

    def test_pull_fails_safe_when_firestore_unavailable(self):
        with patch('auto_firebase_sync._fetch_collection_docs', return_value=None):
            result = auto_firebase_sync.pull_from_firestore(force=True)
        self.assertFalse(result['pulled'])
        self.assertEqual(User.query.count(), 3)
        self.assertEqual(Book.query.count(), 6)

    def test_active_session_logged_out_when_deleted_in_firebase(self):
        self._login('student@library.com', 'student123', 'Student')
        self.app.config['FIREBASE_AUTO_PULL'] = True
        with patch('auto_firebase_sync.pull_from_firestore', return_value={
            'pulled': True,
            'deleted_emails': {'student@library.com'},
            'books_changed': 0,
            'users_changed': 1,
            'transactions_changed': 0,
        }):
            r = self.client.get('/dashboard', follow_redirects=True)
        self.assertIn(b'removed from Firebase', r.data)

    def test_admin_manual_sync_endpoint_rbac(self):
        self._login('student@library.com', 'student123', 'Student')
        r = self._post('/admin/firebase/sync', follow_redirects=True)
        self.assertIn(b'Access Denied', r.data)
        self._logout()

        self._login('admin@library.com', 'admin123', 'Admin')
        with patch('routes.pull_from_firestore', return_value={
            'pulled': True, 'deleted_emails': set(),
            'books_changed': 2, 'users_changed': 1, 'transactions_changed': 1,
        }) as mock_pull:
            r = self._post('/admin/firebase/sync', follow_redirects=True)
            mock_pull.assert_called_once_with(force=True)
            self.assertIn(b'Firebase sync complete', r.data)

    def test_pull_transactions_skips_cross_user_id_collision(self):
        tx = Transaction(
            user_id=self.student.id, book_id=self.books[0].id,
            due_date=datetime.utcnow() + timedelta(days=5), status='Pending',
        )
        db.session.add(tx)
        db.session.commit()

        # Firestore has same numeric tx.id, but belongs to a completely different user
        def fake_fetch(col):
            if col == 'transactions':
                return [{'fields': {
                    'id': {'integerValue': str(tx.id)},
                    'user_name': {'stringValue': 'SomeoneElse'},
                    'status': {'stringValue': 'Rejected'},
                    'admin_note': {'stringValue': 'Wrong user note'},
                    'collected_fine': {'doubleValue': 999.0},
                }}]
            return []

        with patch('auto_firebase_sync._fetch_collection_docs', side_effect=fake_fetch):
            changed = auto_firebase_sync.pull_transactions_from_firestore()

        self.assertEqual(changed, 0)
        refreshed = db.session.get(Transaction, tx.id)
        self.assertEqual(refreshed.status, 'Pending')
        self.assertIsNone(refreshed.admin_note)
        self.assertEqual(refreshed.fine_amount, 0.0)

    def test_before_request_auto_pull_logs_out_deleted_user_end_to_end(self):
        self._login('student@library.com', 'student123', 'Student')
        self.app.config['FIREBASE_AUTO_PULL'] = True
        auto_firebase_sync.reset_pull_throttle()

        def fake_fetch(col):
            if col == 'users':
                return [{'fields': {
                    'email': {'stringValue': self.admin.email},
                    'username': {'stringValue': self.admin.username},
                    'role': {'stringValue': self.admin.role},
                }}]
            if col == 'books':
                return [{
                    'fields': {
                        'isbn': {'stringValue': b.isbn},
                        'title': {'stringValue': b.title},
                        'author': {'stringValue': b.author},
                        'category': {'stringValue': b.category},
                        'pub_year': {'integerValue': str(b.pub_year)},
                        'total_copies': {'integerValue': str(b.total_copies)},
                        'available_copies': {'integerValue': str(b.available_copies)},
                        'rating_sum': {'doubleValue': b.rating_sum},
                        'rating_count': {'integerValue': str(b.rating_count)},
                    }
                } for b in self.books]
            return []

        with patch('auto_firebase_sync._fetch_collection_docs', side_effect=fake_fetch):
            r = self.client.get('/dashboard', follow_redirects=True)
        self.assertIn(b'removed from Firebase', r.data)
        self.assertIsNone(User.query.filter_by(email='student@library.com').first())


if __name__ == '__main__':
    unittest.main(verbosity=2)
