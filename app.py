from flask import Flask
from config import Config
from models import db, User
from flask_login import LoginManager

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

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)
