
import os

from dotenv import load_dotenv
from flask import Flask, jsonify
from flask_cors import CORS
from sqlalchemy import text
from sqlalchemy.engine import URL

from extensions import db, migrate, limiter

load_dotenv()

app = Flask(__name__)

# Trusted frontend origin for CORS and request-origin validation.
app.config["STUDENT_FRONTEND_ORIGIN"] = os.getenv(
    "STUDENT_FRONTEND_ORIGIN",
    "http://localhost:5173",
)

CORS(
    app,
    origins=[app.config["STUDENT_FRONTEND_ORIGIN"]],
    supports_credentials=True
)


# Flask authentication session configuration
app.config["SECRET_KEY"] = os.environ["FLASK_SECRET_KEY"]

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SECURE"] = False  # Local HTTP development only
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

app.config["PERMANENT_SESSION_LIFETIME"] = 1800


connection_string = (
    f"DRIVER={{{os.environ['DB_DRIVER']}}};"
    f"SERVER={os.environ['DB_SERVER']};"
    f"DATABASE={os.environ['DB_NAME']};"
    "Trusted_Connection=yes;"
    "Encrypt=yes;"
    f"TrustServerCertificate={os.getenv('DB_TRUST_SERVER_CERTIFICATE', 'no')};"
)

database_url = URL.create(
    "mssql+pyodbc",
    query={"odbc_connect": connection_string}
)

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
migrate.init_app(app, db)

# Initialize rate limiting
# In-memory storage is for local development only.
app.config["RATELIMIT_STORAGE_URI"] = "memory://"
limiter.init_app(app)

# Import models so Flask-Migrate can discover the tables.
from models import User, StudentProfile, StaffProfile
from routes.auth import auth_bp
from routes.student import student_bp
from routes.staff import staff_bp
from security.authorization import roles_required

app.register_blueprint(auth_bp)
app.register_blueprint(student_bp)
app.register_blueprint(staff_bp)
from routes.admin import admin_bp
app.register_blueprint(admin_bp)

@app.errorhandler(429)
def handle_rate_limit_error(error):
    response = error.get_response()

    response.set_data(app.json.dumps({
        "status": "error",
        "message": "Too many requests. Please wait before trying again."
    }))

    response.content_type = "application/json"

    return response

@app.get("/api/health")
def health_check():
    return jsonify({
        "status": "success",
        "message": "University Student Support Portal API is running"
    }), 200


@app.get("/api/database-test")
@roles_required("admin")
def database_test():
    try:
        with db.engine.connect() as connection:
            result = connection.execute(
                text("SELECT DB_NAME() AS database_name")
            )
            database_name = result.scalar()

        return jsonify({
            "status": "success",
            "message": "SQL Server connection successful",
            "database": database_name
        }), 200

    except Exception:
        app.logger.exception("Database connection test failed")

        return jsonify({
            "status": "error",
            "message": "Database connection failed. Check Flask terminal logs."
        }), 500


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )
