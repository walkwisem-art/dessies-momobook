"""Main Flask application for Dessie's MoMoBook — simple daily bookkeeping for Ghana."""

import math
import os
import re
from datetime import timedelta

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import (
    LoginManager,
    current_user,
    login_required,
    login_user,
    logout_user,
)

from models import Transaction, User, db, utc_now

# ---------------------------------------------------------------------------
# App Configuration
# ---------------------------------------------------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-fallback-key")

# Read DATABASE_URL from environment (fixing Heroku-style postgres:// prefix),
# falling back to a local SQLite database for development.
database_url = os.environ.get("DATABASE_URL", "").strip()
if database_url:
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
else:
    database_url = f"sqlite:///{os.path.join(BASE_DIR, 'momobook.db')}"

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Connect SQLAlchemy and Flask-Login to the app
db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to access Dessie's MoMoBook."
login_manager.login_message_category = "warning"

# Supported payment methods and categories for Ghana small businesses
PAYMENT_METHODS = ["MTN MoMo", "Telecel Cash", "Cash", "Bank"]
CATEGORIES = [
    "Product Sale",
    "Service",
    "Restock",
    "MoMo Fee",
    "Transport",
    "Other",
]


@login_manager.user_loader
def load_user(user_id):
    """Load the logged-in user by ID for Flask-Login."""
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


# Automatically create SQLite database tables on first run
with app.app_context():
    db.create_all()


# ---------------------------------------------------------------------------
# Helpers & Template Filters
# ---------------------------------------------------------------------------
@app.template_filter("cedis")
def format_cedis(value):
    """Format a numeric amount in Ghana Cedis, e.g. ₵ 1,250.00 or -₵ 45.00."""
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        amount = 0.0
    if amount < 0:
        return f"-₵ {abs(amount):,.2f}"
    return f"₵ {amount:,.2f}"


def normalize_phone(raw_phone: str) -> str:
    """Remove spaces, dashes, and parentheses from a phone number."""
    return re.sub(r"[\s\-()]+", "", (raw_phone or "").strip())


def is_valid_phone(phone: str) -> bool:
    """Check that a normalized phone number contains 9 to 15 digits (optional +)."""
    return bool(re.fullmatch(r"\+?\d{9,15}", phone))


# ---------------------------------------------------------------------------
# Authentication Routes
# ---------------------------------------------------------------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    """Register a new vendor account using business name, phone, and password."""
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        business_name = request.form.get("business_name", "").strip()
        phone = normalize_phone(request.form.get("phone", ""))
        password = request.form.get("password", "")

        # Validate inputs clearly for mobile users
        if not business_name:
            flash("Please enter your shop or business name.", "danger")
            return render_template("register.html", business_name=business_name, phone=phone)

        if not is_valid_phone(phone):
            flash("Please enter a valid phone number (e.g. 0241234567).", "danger")
            return render_template("register.html", business_name=business_name, phone=phone)

        if len(password) < 4:
            flash("Password must be at least 4 characters long.", "danger")
            return render_template("register.html", business_name=business_name, phone=phone)

        # Prevent duplicate accounts on the same phone number
        existing_user = User.query.filter_by(phone=phone).first()
        if existing_user:
            flash(
                "This phone number is already registered. Please log in instead.",
                "warning",
            )
            return redirect(url_for("login"))

        new_user = User(business_name=business_name, phone=phone)
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()

        login_user(new_user, remember=True)
        flash(f"Welcome to Dessie's MoMoBook, {new_user.business_name}!", "success")
        return redirect(url_for("dashboard"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log in an existing vendor using their phone number and password."""
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        phone = normalize_phone(request.form.get("phone", ""))
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))

        user = User.query.filter_by(phone=phone).first()
        if user and user.check_password(password):
            login_user(user, remember=remember)
            flash("Logged in successfully!", "success")

            # Redirect safely to the requested page if it is a relative local path
            next_page = request.args.get("next")
            if next_page and next_page.startswith("/") and not next_page.startswith("//"):
                return redirect(next_page)
            return redirect(url_for("dashboard"))

        flash("Invalid phone number or password. Please try again.", "danger")
        return render_template("login.html", phone=phone)

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    """Log out the current user and return to the login screen."""
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Core Bookkeeping Routes
# ---------------------------------------------------------------------------
@app.route("/")
@login_required
def dashboard():
    """Display summary cards, payment method breakdown, and recent 15 entries."""
    period = request.args.get("period", "today").lower()
    if period not in ("today", "week", "all"):
        period = "today"

    # Ghana runs on GMT (UTC+0) year-round, so UTC midnight matches local midnight
    now = utc_now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=now.weekday())

    query = Transaction.query.filter_by(user_id=current_user.id)
    if period == "today":
        query = query.filter(Transaction.created_at >= today_start)
    elif period == "week":
        query = query.filter(Transaction.created_at >= week_start)

    all_entries = query.order_by(
        Transaction.created_at.desc(), Transaction.id.desc()
    ).all()

    # Summary totals across the entire selected period
    total_sales = sum(t.amount for t in all_entries if t.entry_type == "sale")
    total_expenses = sum(t.amount for t in all_entries if t.entry_type == "expense")
    net_profit = total_sales - total_expenses

    # Payment method breakdown for quick daily reconciliation
    breakdown_map = {
        method: {"name": method, "sales": 0.0, "expenses": 0.0, "net": 0.0, "count": 0}
        for method in PAYMENT_METHODS
    }
    for entry in all_entries:
        bucket = breakdown_map.setdefault(
            entry.payment_method,
            {
                "name": entry.payment_method,
                "sales": 0.0,
                "expenses": 0.0,
                "net": 0.0,
                "count": 0,
            },
        )
        bucket["count"] += 1
        if entry.entry_type == "sale":
            bucket["sales"] += entry.amount
            bucket["net"] += entry.amount
        else:
            bucket["expenses"] += entry.amount
            bucket["net"] -= entry.amount

    # Show the 15 most recent entries for fast scrolling on mobile
    recent_transactions = all_entries[:15]

    return render_template(
        "dashboard.html",
        period=period,
        total_sales=total_sales,
        total_expenses=total_expenses,
        net_profit=net_profit,
        payment_breakdown=list(breakdown_map.values()),
        transactions=recent_transactions,
        total_entries_count=len(all_entries),
    )


@app.route("/add", methods=["GET", "POST"])
@login_required
def add_entry():
    """Fast mobile form to record a sale or expense in under 10 seconds."""
    default_type = request.args.get("type", "sale").lower()
    if default_type not in ("sale", "expense"):
        default_type = "sale"

    default_category = "Product Sale" if default_type == "sale" else "Restock"

    if request.method == "POST":
        entry_type = request.form.get("entry_type", "sale").strip().lower()
        payment_method = request.form.get("payment_method", "").strip()
        category = request.form.get("category", "Other").strip() or "Other"
        raw_amount = request.form.get("amount", "").strip()
        note = request.form.get("note", "").strip()[:200]

        form_state = {
            "entry_type": entry_type if entry_type in ("sale", "expense") else "sale",
            "payment_method": payment_method or PAYMENT_METHODS[0],
            "category": category,
            "amount": raw_amount,
            "note": note,
        }

        if entry_type not in ("sale", "expense"):
            flash("Please choose Sale or Expense.", "danger")
            return render_template(
                "add_entry.html",
                payment_methods=PAYMENT_METHODS,
                categories=CATEGORIES,
                **form_state,
            )

        if payment_method not in PAYMENT_METHODS:
            flash("Please select a valid payment method.", "danger")
            return render_template(
                "add_entry.html",
                payment_methods=PAYMENT_METHODS,
                categories=CATEGORIES,
                **form_state,
            )

        try:
            amount = float(raw_amount)
        except ValueError:
            flash("Please enter a valid amount in GHS.", "danger")
            return render_template(
                "add_entry.html",
                payment_methods=PAYMENT_METHODS,
                categories=CATEGORIES,
                **form_state,
            )

        if not math.isfinite(amount) or amount <= 0:
            flash("Amount must be greater than ₵ 0.00.", "danger")
            return render_template(
                "add_entry.html",
                payment_methods=PAYMENT_METHODS,
                categories=CATEGORIES,
                **form_state,
            )

        transaction = Transaction(
            user_id=current_user.id,
            entry_type=entry_type,
            payment_method=payment_method,
            category=category[:50],
            amount=round(amount, 2),
            note=note or None,
        )
        db.session.add(transaction)
        db.session.commit()

        success_msg = (
            "Sale added successfully!"
            if entry_type == "sale"
            else "Expense added successfully!"
        )
        flash(success_msg, "success")
        return redirect(url_for("dashboard"))

    return render_template(
        "add_entry.html",
        payment_methods=PAYMENT_METHODS,
        categories=CATEGORIES,
        entry_type=default_type,
        payment_method="MTN MoMo",
        category=default_category,
        amount="",
        note="",
    )


@app.route("/delete/<int:tx_id>", methods=["POST"])
@login_required
def delete_entry(tx_id):
    """Delete a transaction owned by the current user for quick corrections."""
    period = request.form.get("period", "today").lower()
    if period not in ("today", "week", "all"):
        period = "today"

    transaction = db.session.get(Transaction, tx_id)
    if not transaction or transaction.user_id != current_user.id:
        flash("Transaction not found.", "danger")
        return redirect(url_for("dashboard", period=period))

    db.session.delete(transaction)
    db.session.commit()
    flash("Entry deleted.", "info")
    return redirect(url_for("dashboard", period=period))


@app.route("/sw.js")
def service_worker():
    """Serve the PWA service worker from the root scope ('/')."""
    response = send_from_directory(
        app.static_folder, "sw.js", mimetype="application/javascript"
    )
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true",
    )
