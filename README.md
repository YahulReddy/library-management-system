# Library Management System

**Live Demo:** https://library-management-system-c02f.onrender.com

> *Note: Hosted on Render's free tier — the first load after inactivity may take ~50 seconds to wake up.*

A full-stack **Flask** web application for managing library books, categories, borrowing requests, returns, fines, and user accounts with role-based dashboards (**Admin**, **Staff**, and **Student**), CAPTCHA-protected authentication, local **SQLite** storage, and automatic **Firebase Firestore** synchronization.

## Features

### Authentication & Security
- Registration and login with **image CAPTCHA** verification (`captcha`)
- Password hashing using Werkzeug security utilities
- Role-based access control (`Admin`, `Staff`, `Student`)
- Public registration blocks creating `Admin` accounts
- Minimum 8-character password validation and duplicate username/email checks
- Account deletion (while logged in or via credentials) blocked if active loans or outstanding fines exist

### Admin Dashboard
- Live summary stats (total titles, total copies, issued books, overdue books, active users)
- Add, edit, and delete book categories (blocks deleting categories with assigned books)
- Add, edit, and delete books (blocks deleting books with existing transactions and prevents lowering total copies below issued copies)
- Approve or reject borrowing requests (rejection requires a reason message)
- Permanently delete transactions and view collected/uncollected fines (`₹50/day`)

### Student & Staff Dashboards
- Browse books grouped by category
- Search and filter by Title, Author, ISBN, or Category
- Send borrowing requests with a custom due date (default 14 days)
- Maximum **5 active books/requests** enforced per Student/Staff user
- Users with outstanding fines or overdue books are blocked from new requests
- Return approved books with a star rating and automatic late-fine calculation
- View transaction history, delete individual finished entries, or clear completed history
- Staff users can also add, edit, and delete books

### Firebase Firestore Sync
- Automatically syncs users, books, transactions, and fines to Firebase Firestore via REST API (`auto_firebase_sync.py`)
- Cleans up deleted books/transactions/fines and stale book documents when title or ISBN changes
- Includes manual sync utilities (`firebase_full_sync.py`, `refresh_firebase_books.py`, `refresh_firebase_transactions.py`)

## Tech Stack

- **Backend:** Python, Flask, Flask-SQLAlchemy, Flask-Login, Werkzeug
- **Database:** SQLite (local), Firebase Firestore (cloud sync via REST API)
- **Frontend:** HTML5, CSS3, Jinja2 templates
- **Utilities:** `captcha`, `email-validator`, `requests`

## Project Structure

```text
Library Mangagement System/
├── app.py                              # Flask app factory & login manager
├── config.py                           # App configuration (env-var ready)
├── models.py                           # User, Category, Book, Transaction models
├── routes.py                           # All route handlers & business logic
├── auto_firebase_sync.py               # Automatic Firestore REST sync helper
├── firebase_full_sync.py               # Full Firestore cleanup & resync script
├── refresh_firebase_books.py           # Sync all books to Firestore
├── refresh_firebase_transactions.py    # Sync all transactions to Firestore
├── seed_db.py                          # Seed demo users & sample books
├── seed_books.py                       # Seed additional sample books
├── requirements.txt                    # Python dependencies
├── static/
│   └── style.css                       # Application styles
├── templates/                          # Jinja2 HTML templates (14 pages)
└── tests/
    └── test_basic.py                   # Unit tests
```

## Getting Started (Local)

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Seed the database (first time only, on an empty DB):**
   ```bash
   python seed_db.py
   ```

3. **Run the server:**
   ```bash
   python app.py
   ```

4. **Open in browser:**
   ```text
   http://127.0.0.1:5000
   **Live Demo:** https://library-management-system-c02f.onrender.com
   
   ```

### Default Demo Accounts (from `seed_db.py`)
| Role | Email | Password |
| :--- | :--- | :--- |
| Admin | `admin@library.com` | `admin123` |
| Staff | `staff@library.com` | `staff123` |
| Student | `student@library.com` | `student123` |

## Running Tests

```bash
python -m unittest tests/test_basic.py
```

## Deployment Notes

The live app is deployed on **Render** at https://library-management-system-c02f.onrender.com using `Procfile` and:

```bash
python seed_db.py && gunicorn "app:create_app()"
```

Set a strong `SECRET_KEY` environment variable (and `DATABASE_URL` if using PostgreSQL for persistent storage instead of SQLite).
