import os
from datetime import datetime, date
from decimal import Decimal
from io import BytesIO

from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, flash, send_file, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import func
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from pdf_text import draw_text, fit

load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-only-change-this-secret")
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv(
    "DATABASE_URL", "sqlite:///festival_dev.db"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

FESTIVAL_NAME = "శ్రీ వల్లి దేవసేన సమేత సుబ్రహ్మణ్యేశ్వర స్వామి షష్టి"


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="admin")  # superadmin/admin/viewer
    active = db.Column(db.Boolean, default=True, nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class FestivalYear(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    year = db.Column(db.Integer, unique=True, nullable=False)
    opening_balance = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    is_active = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Donor(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    phone = db.Column(db.String(30))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Donation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    year_id = db.Column(db.Integer, db.ForeignKey("festival_year.id"), nullable=False, index=True)
    donor_id = db.Column(db.Integer, db.ForeignKey("donor.id"), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    donated_on = db.Column(db.Date, nullable=False, default=date.today)
    payment_method = db.Column(db.String(30), nullable=False, default="Cash")
    reference = db.Column(db.String(120))
    notes = db.Column(db.String(500))
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    donor = db.relationship("Donor")
    year = db.relationship("FestivalYear")


class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    year_id = db.Column(db.Integer, db.ForeignKey("festival_year.id"), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    category = db.Column(db.String(80), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    paid_to = db.Column(db.String(150))
    spent_on = db.Column(db.Date, nullable=False, default=date.today)
    notes = db.Column(db.String(500))
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    year = db.relationship("FestivalYear")


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    action = db.Column(db.String(80), nullable=False)
    record_type = db.Column(db.String(40), nullable=False)
    record_id = db.Column(db.Integer)
    details = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User")
with app.app_context():
    db.create_all()

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def log_action(action, record_type, record_id=None, details=""):
    db.session.add(AuditLog(
        user_id=current_user.id, action=action, record_type=record_type,
        record_id=record_id, details=details
    ))


def selected_year():
    requested = request.args.get("year", type=int)
    if requested:
        found = FestivalYear.query.filter_by(year=requested).first()
        if found:
            return found
    active = FestivalYear.query.filter_by(is_active=True).first()
    return active or FestivalYear.query.order_by(FestivalYear.year.desc()).first()


def totals(year):
    if not year:
        return {"opening": Decimal("0"), "donations": Decimal("0"),
                "expenses": Decimal("0"), "closing": Decimal("0")}
    donations = db.session.query(func.coalesce(func.sum(Donation.amount), 0)).filter_by(year_id=year.id).scalar()
    expenses = db.session.query(func.coalesce(func.sum(Expense.amount), 0)).filter_by(year_id=year.id).scalar()
    opening = Decimal(year.opening_balance or 0)
    donations, expenses = Decimal(donations), Decimal(expenses)
    return {"opening": opening, "donations": donations, "expenses": expenses,
            "closing": opening + donations - expenses}


def admin_required(view):
    from functools import wraps
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role not in ("admin", "superadmin"):
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def superadmin_required(view):
    from functools import wraps
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role != "superadmin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@app.route("/")
def index():
    year = selected_year()
    years = FestivalYear.query.order_by(FestivalYear.year.desc()).all()
    summary = totals(year)
    donations = Donation.query.filter_by(year_id=year.id).order_by(Donation.donated_on.desc()).limit(8).all() if year else []
    expenses = Expense.query.filter_by(year_id=year.id).order_by(Expense.spent_on.desc()).limit(8).all() if year else []
    return render_template("index.html", festival=FESTIVAL_NAME, year=year, years=years,
                           summary=summary, donations=donations, expenses=expenses)


@app.route("/donors")
def donors():
    term = request.args.get("q", "").strip()
    results = []
    if term:
        results = Donor.query.filter(Donor.name.ilike(f"%{term}%")).order_by(Donor.name).limit(100).all()
    return render_template("donors.html", q=term, donors=results)


@app.route("/donor/<int:donor_id>")
def donor_detail(donor_id):
    donor = Donor.query.get_or_404(donor_id)
    entries = Donation.query.filter_by(donor_id=donor.id).order_by(Donation.donated_on.desc()).all()
    # Public donor view deliberately hides phone numbers.
    return render_template("donor_detail.html", donor=donor, entries=entries)


@app.route("/donations")
def public_donations():
    year = selected_year()
    rows = Donation.query.filter_by(year_id=year.id).order_by(Donation.donated_on.desc()).all() if year else []
    years = FestivalYear.query.order_by(FestivalYear.year.desc()).all()
    return render_template("donations.html", rows=rows, year=year, years=years)


@app.route("/expenses")
def public_expenses():
    year = selected_year()
    rows = Expense.query.filter_by(year_id=year.id).order_by(Expense.spent_on.desc()).all() if year else []
    years = FestivalYear.query.order_by(FestivalYear.year.desc()).all()
    return render_template("expenses.html", rows=rows, year=year, years=years)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(username=request.form.get("username", "").strip()).first()
        if user and user.active and user.check_password(request.form.get("password", "")):
            login_user(user)
            return redirect(url_for("admin_dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    years = FestivalYear.query.order_by(FestivalYear.year.desc()).all()
    year = selected_year()
    return render_template("admin.html", years=years, year=year, summary=totals(year))


@app.route("/admin/donation", methods=["GET", "POST"])
@admin_required
def add_donation():
    # Keep the entry form simple: donor name, amount and payment method only.
    # The festival year is selected automatically and the date is today's date.
    requested_year = request.args.get("year", type=int)
    year = FestivalYear.query.filter_by(year=requested_year).first() if requested_year else None
    year = year or FestivalYear.query.filter_by(is_active=True).first()
    year = year or FestivalYear.query.order_by(FestivalYear.year.desc()).first()

    if request.method == "POST":
        name = request.form.get("donor_name", "").strip()
        
        raw_amount = request.form.get("amount", "").strip()
        amount = Decimal(raw_amount) if raw_amount.isdecimal() else Decimal("0")
        payment_method = request.form.get("payment_method", "Cash").strip()
        if payment_method not in ("Cash", "Phone Pay"):
            flash("Choose Cash or Phone Pay as the payment method.", "danger")
            return redirect(url_for("add_donation", year=year.year if year else None))
        if not year:
            flash("Create a festival year before adding donations.", "danger")
            return redirect(url_for("admin_dashboard"))
        if not name or amount <= 0:
            flash("Enter a donor name and a valid positive amount.", "danger")
            return redirect(url_for("add_donation", year=year.year))
        donor = Donor.query.filter(func.lower(Donor.name) == name.lower()).first()
        if not donor:
            donor = Donor(name=name)
            db.session.add(donor)
            db.session.flush()
        row = Donation(
            year_id=year.id, donor_id=donor.id, amount=amount,
            donated_on=date.today(), payment_method=payment_method,
            created_by=current_user.id
        )
        db.session.add(row)
        db.session.flush()
        log_action("created", "donation", row.id, f"₹{amount} from {name}")
        db.session.commit()
        flash("Donation saved.", "success")
        return redirect(url_for("admin_dashboard", year=year.year))
    return render_template("donation_form.html", year=year)


@app.route("/admin/donation/<int:donation_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_donation(donation_id):
    row = Donation.query.get_or_404(donation_id)
    year = row.year

    if request.method == "POST":
        name = request.form.get("donor_name", "").strip()
        raw_amount = request.form.get("amount", "0").strip()
        payment_method = request.form.get("payment_method", "").strip()
        try:
            amount = Decimal(raw_amount)
        except Exception:
            amount = Decimal("0")

        if not name or len(name) > 150 or not amount.is_finite() or amount <= 0:
            flash("Enter a donor name and a valid positive amount.", "danger")
            return redirect(url_for("edit_donation", donation_id=row.id))
        if payment_method not in ("Cash", "Phone Pay"):
            flash("Choose Cash or Phone Pay as the payment method.", "danger")
            return redirect(url_for("edit_donation", donation_id=row.id))

        old_name, old_amount, old_payment = row.donor.name, row.amount, row.payment_method
        donor = Donor.query.filter(func.lower(Donor.name) == name.lower()).first()
        if donor and donor.id != row.donor_id:
            row.donor_id = donor.id
        else:
            row.donor.name = name

        row.amount = amount
        row.payment_method = payment_method
        log_action(
            "edited", "donation", row.id,
            f"Name: {old_name} -> {name}; Amount: ₹{old_amount} -> ₹{amount}; "
            f"Payment: {old_payment} -> {payment_method}"
        )
        db.session.commit()
        flash("Donation updated successfully. Original date and festival year were preserved.", "success")
        return redirect(url_for("public_donations", year=year.year))

    return render_template("edit_donation.html", donation=row, year=year)


@app.route("/admin/expense", methods=["GET", "POST"])
@admin_required
def add_expense():
    # Only the name and amount are entered. Year is the active one, date is today.
    year = FestivalYear.query.filter_by(is_active=True).first()
    year = year or FestivalYear.query.order_by(FestivalYear.year.desc()).first()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        try:
            amount = Decimal(request.form.get("amount", "0"))
        except Exception:
            amount = Decimal("0")
        if not year:
            flash("Create a festival year before adding expenses.", "danger")
            return redirect(url_for("admin_dashboard"))
        if not title or not amount.is_finite() or amount <= 0:
            flash("Enter an expense name and a valid positive amount.", "danger")
            return redirect(url_for("add_expense"))
        row = Expense(
            year_id=year.id, title=title, category="", amount=amount,
            spent_on=date.today(), created_by=current_user.id
        )
        db.session.add(row)
        db.session.flush()
        log_action("created", "expense", row.id, f"₹{amount}: {title}")
        db.session.commit()
        flash("Expense saved.", "success")
        return redirect(url_for("admin_dashboard", year=year.year))
    return render_template("expense_form.html", year=year)


@app.route("/admin/year", methods=["POST"])
@superadmin_required
def create_year():
    year_num = request.form.get("year", type=int)
    if not year_num or FestivalYear.query.filter_by(year=year_num).first():
        flash("Enter a valid year that does not already exist.", "danger")
        return redirect(url_for("admin_dashboard"))
    previous = FestivalYear.query.filter(FestivalYear.year < year_num).order_by(FestivalYear.year.desc()).first()
    opening = totals(previous)["closing"] if previous else Decimal("0")
    db.session.query(FestivalYear).update({FestivalYear.is_active: False})
    year = FestivalYear(year=year_num, opening_balance=opening, is_active=True)
    db.session.add(year)
    db.session.flush()
    log_action("created", "festival_year", year.id, f"Year {year_num}; opening balance ₹{opening}")
    db.session.commit()
    flash(f"{year_num} created with opening balance ₹{opening}.", "success")
    return redirect(url_for("admin_dashboard", year=year_num))


@app.route("/admin/year/<int:year_id>/activate", methods=["POST"])
@superadmin_required
def activate_year(year_id):
    year = FestivalYear.query.get_or_404(year_id)
    FestivalYear.query.update({FestivalYear.is_active: False})
    year.is_active = True
    log_action("activated", "festival_year", year.id, str(year.year))
    db.session.commit()
    flash(f"{year.year} is now the active year.", "success")
    return redirect(url_for("admin_dashboard", year=year.year))


@app.route("/admin/users", methods=["GET", "POST"])
@superadmin_required
def manage_users():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "admin")
        if not username or len(password) < 10 or role not in ("admin", "viewer", "superadmin"):
            flash("Provide a username, a password of at least 10 characters, and a valid role.", "danger")
        elif User.query.filter_by(username=username).first():
            flash("That username already exists.", "danger")
        else:
            user = User(username=username, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.flush()
            log_action("created", "user", user.id, f"{username} ({role})")
            db.session.commit()
            flash("User created.", "success")
        return redirect(url_for("manage_users"))
    users = User.query.order_by(User.username).all()
    return render_template("users.html", users=users)


@app.route("/reports/yearly.pdf")
def yearly_pdf():
    year = selected_year()
    if not year:
        flash("No festival year has been created yet.", "warning")
        return redirect(url_for("index"))
    summary = totals(year)
    donations = Donation.query.filter_by(year_id=year.id).order_by(Donation.amount.desc()).all()
    expenses = Expense.query.filter_by(year_id=year.id).order_by(Expense.spent_on).all()
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 50
    pdf.setFont("Helvetica-Bold", 24)
    draw_text(pdf, 42, y, f"{FESTIVAL_NAME} - {year.year}", 24, bold=True)
    y -= 34
    pdf.setFont("Helvetica", 18)
    for label, value in [
        ("గత సంవత్సరం నిల్వ", summary["opening"]),
        ("మొత్తం వచ్చిన విరాళములు", summary["donations"]),
        ("మొత్తం అయిన ఖర్చు", summary["expenses"]),
        ("ఈ సంవత్సరం నిల్వ", summary["closing"])
    ]:
        draw_text(pdf, 42, y, f"{label}: Rs. {value:,.2f}", 18)
        y -= 28
    y -= 10
    pdf.setFont("Helvetica-Bold", 18)
    draw_text(pdf, 42, y, "విరాళములు", 22, bold=True)
    y -= 28
    for d in donations:
        name = fit(d.donor.name, 260, 9)
        line = f"{d.donated_on} | {name} | Rs. {d.amount:,.0f} "
        draw_text(pdf, 42, y, line, 18)
        y -= 28
        if y < 65:
            pdf.showPage(); y = height - 50
    y -= 12
    pdf.setFont("Helvetica-Bold", 12)
    draw_text(pdf, 42, y, "ఖర్చులు", 22, bold= True)
    y -= 28
    for e in expenses:
        title, category = fit(e.title, 220, 9), fit(e.category, 100, 9)
        line = " | ".join(filter(None, [str(e.spent_on), title, category, f"Rs. {e.amount:,.0f}"]))
        draw_text(pdf, 42, y, line, 9)
        y -= 13
        if y < 65:
            pdf.showPage(); y = height - 50
    pdf.save()
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=f"festival-finance-{year.year}.pdf",
                     mimetype="application/pdf")


@app.errorhandler(403)
def forbidden(_):
    return render_template("message.html", title="Access denied",
                           message="Your account does not have permission to view this page."), 403


@app.cli.command("init-db")
def init_db():
    """Create database tables and an initial current festival year."""
    db.create_all()
    if not FestivalYear.query.first():
        this_year = date.today().year
        db.session.add(FestivalYear(year=this_year, opening_balance=0, is_active=True))
        db.session.commit()
    print("Database tables are ready.")


@app.cli.command("create-admin")
def create_admin():
    """Create the first superadmin interactively."""
    db.create_all()
    username = input("Superadmin username: ").strip()
    password = input("Password (minimum 10 characters): ").strip()
    if len(password) < 10:
        print("Password must contain at least 10 characters.")
        return
    if User.query.filter_by(username=username).first():
        print("Username already exists.")
        return
    user = User(username=username, role="superadmin")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    print("Superadmin created.")


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "0") == "1")
