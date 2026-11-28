from app import create_app
from models import db


def init_db():
    """Create all database tables from the SQLAlchemy models."""
    flask_app = create_app()
    with flask_app.app_context():
        db.create_all()
    print("Database initialized successfully")


if __name__ == "__main__":
    init_db()
