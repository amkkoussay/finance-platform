import os

from flask import Flask, jsonify
from flask_cors import CORS

from config import Config
from models import db


def create_app(config_object=Config):
    """Application factory — lets tests spin up an isolated app instance."""
    app = Flask(__name__)
    app.config.from_object(config_object)

    # SECRET_KEY must come from the environment. The old "dev-key" fallback
    # let anyone forge a valid JWT (the key was public in this repo), so a
    # missing key is a startup failure, not a silent default — except in
    # tests, where TestConfig already sets its own key.
    if not app.config.get("SECRET_KEY"):
        if app.config.get("TESTING"):
            app.config["SECRET_KEY"] = "test-only-secret"
        else:
            raise RuntimeError(
                "SECRET_KEY is not set. Set SECRET_KEY in the environment "
                "or in a backend/.env file before starting the app "
                "(see backend/.env.example for the format)."
            )

    # CORS is restricted to the local frontend origin(s). The previous
    # unrestricted CORS(app) allowed any website to call this JWT API
    # from a victim's browser. Override with FRONTEND_ORIGIN (comma-
    # separated list) when the frontend is deployed elsewhere.
    frontend_origins = [
        origin.strip()
        for origin in os.environ.get(
            "FRONTEND_ORIGIN", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ]
    CORS(app, origins=frontend_origins)

    # Initialize SQLAlchemy database
    db.init_app(app)

    # Register blueprints
    from routes.auth import bp as auth_bp
    from routes.transactions import bp as transactions_bp
    from routes.analytics import bp as analytics_bp
    from routes.categories import bp as categories_bp
    from routes.predictions import bp as predictions_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(categories_bp)
    app.register_blueprint(predictions_bp)

    @app.route("/", methods=["GET"])
    def index():
        """Simple health-check route to confirm the backend is running."""
        return jsonify({"message": "Backend working"})

    return app


def __getattr__(name):
    """Build the module-level app lazily.

    Importing this module (e.g. the test suite importing create_app) must
    not fail when SECRET_KEY is unset; any real use of ``app`` still goes
    through create_app() and fails loudly, as above.
    """
    if name == "app":
        return create_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    # Module __getattr__ above only fires for `from app import app`, not
    # for the bare name inside this module -- build the app explicitly.
    app = create_app()
    with app.app_context():
        db.create_all()
    # Never run with debug=True on a shared host: the debugger allows
    # arbitrary code execution. Opt in locally with FLASK_DEBUG=1.
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG", "0") == "1",
    )
