import os
import hmac
import secrets
from flask import Flask, request, session, abort
from config import Config
from models import db, User
from flask_login import LoginManager
from sqlalchemy import inspect, text

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)

    login_manager = LoginManager()
    login_manager.login_view = 'app_routes.login'
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    def get_csrf_token():
        token = session.get('_csrf_token')
        if not token:
            token = secrets.token_hex(32)
            session['_csrf_token'] = token
        return token

    app.jinja_env.globals['csrf_token'] = get_csrf_token

    @app.before_request
    def check_csrf():
        if not app.config.get('CSRF_ENABLED', True):
            return
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            expected = session.get('_csrf_token')
            provided = request.form.get('csrf_token') or request.headers.get('X-CSRF-Token')
            if not expected or not provided or not hmac.compare_digest(expected, provided):
                abort(400, description='Invalid or missing CSRF token.')

    @app.after_request
    def set_security_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        return response

    with app.app_context():
        from routes import app_routes
        app.register_blueprint(app_routes)
        db.create_all()  # Create database tables for our data models
        inspector = inspect(db.engine)
        if 'transaction' in inspector.get_table_names():
            columns = [col['name'] for col in inspector.get_columns('transaction')]
            if 'fine_paid' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text('ALTER TABLE "transaction" ADD COLUMN fine_paid BOOLEAN DEFAULT 0'))
        if db.engine.dialect.name == 'postgresql' and 'user' in inspector.get_table_names():
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE "user" ALTER COLUMN password_hash TYPE VARCHAR(256)'))

    return app

if __name__ == '__main__':
    app = create_app()
    debug_mode = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    app.run(debug=debug_mode)
