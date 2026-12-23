"""Database models for Dessie's MoMoBook."""

from datetime import datetime, timezone
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

# Initialize SQLAlchemy instance (bound to the Flask app in app.py)
db = SQLAlchemy()


def utc_now():
    """Return the current UTC time as a naive datetime for SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    """Represents a registered shop owner / vendor account."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    business_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    # One-to-many relationship with transactions; delete entries if user is removed
    transactions = db.relationship(
        "Transaction",
        backref="owner",
        lazy=True,
        cascade="all, delete-orphan",
    )

    def set_password(self, password: str) -> None:
        """Hash and store the user's password securely."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify a plain-text password against the stored hash."""
        return check_password_hash(self.password_hash, password)

    def __repr__(self) -> str:
        return f"<User {self.business_name} ({self.phone})>"


class Transaction(db.Model):
    """Represents a single daily sale or expense entry in GHS."""

    __tablename__ = "transactions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True,
    )
    entry_type = db.Column(db.String(20), nullable=False)  # "sale" or "expense"
    payment_method = db.Column(db.String(30), nullable=False)  # "MTN MoMo", "Telecel Cash", "Cash", "Bank"
    category = db.Column(db.String(50), nullable=False, default="Other")
    amount = db.Column(db.Float, nullable=False)
    note = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    def __repr__(self) -> str:
        return f"<Transaction {self.entry_type} GHS {self.amount:.2f} via {self.payment_method}>"
