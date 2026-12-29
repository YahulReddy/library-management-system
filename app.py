from flask import Flask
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
        return User.query.get(int(user_id))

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

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)
