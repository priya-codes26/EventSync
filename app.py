from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone
from sqlalchemy import func
import os
import secrets

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-key")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL",
    "sqlite:///eventsync.db"
).replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="organizer")


class Session(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    capacity = db.Column(db.Integer, nullable=False, default=50)


class Participant(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), nullable=False)
    code = db.Column(db.String(30), unique=True, nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("session.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Checkin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id"), nullable=False)
    checked_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        db.UniqueConstraint("participant_id", name="unique_participant_checkin"),
    )


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@app.route("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()

        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for("dashboard"))

        flash("Invalid username or password.", "error")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    total = Participant.query.count()
    checked = Checkin.query.count()
    remaining = max(total - checked, 0)

    sessions = Session.query.all()
    participants = Participant.query.order_by(
        Participant.created_at.desc()
    ).all()

    attendance = []
    for session in sessions:
        registered = Participant.query.filter_by(session_id=session.id).count()
        present = (
            db.session.query(Checkin)
            .join(Participant, Checkin.participant_id == Participant.id)
            .filter(Participant.session_id == session.id)
            .count()
        )
        attendance.append({
            "name": session.name,
            "registered": registered,
            "checked": present
        })

    return render_template(
        "dashboard.html",
        total=total,
        checked=checked,
        remaining=remaining,
        sessions=sessions,
        participants=participants,
        attendance=attendance
    )


@app.route("/register", methods=["GET", "POST"])
@login_required
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        session_id = request.form.get("session_id", type=int)

        workshop = db.session.get(Session, session_id) if session_id else None

        if not name or not email or not workshop:
            flash("Please enter valid participant details.", "error")
            return redirect(url_for("register"))

        registered = Participant.query.filter_by(session_id=workshop.id).count()

        if registered >= workshop.capacity:
            flash("This workshop session is full.", "error")
            return redirect(url_for("register"))

        code = secrets.token_hex(4).upper()

        participant = Participant(
            name=name,
            email=email,
            code=code,
            session_id=workshop.id
        )

        db.session.add(participant)
        db.session.commit()

        flash(f"Participant registered. Check-in code: {code}", "success")
        return redirect(url_for("register"))

    sessions = Session.query.all()
    return render_template("register.html", sessions=sessions)


@app.route("/checkin", methods=["GET", "POST"])
@login_required
def checkin():
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        participant = Participant.query.filter_by(code=code).first()

        if not participant:
            flash("Invalid participant code.", "error")
            return redirect(url_for("checkin"))

        existing = Checkin.query.filter_by(
            participant_id=participant.id
        ).first()

        if existing:
            flash("Participant has already checked in.", "error")
            return redirect(url_for("checkin"))

        session = db.session.get(Session, participant.session_id)
        if not session:
            flash("Workshop session not found.", "error")
            return redirect(url_for("checkin"))

        db.session.add(Checkin(participant_id=participant.id))
        db.session.commit()

        flash(f"Check-in successful for {participant.name}.", "success")
        return redirect(url_for("checkin"))

    return render_template("checkin.html")


@app.route("/sessions", methods=["GET", "POST"])
@login_required
def sessions():
    if current_user.role != "organizer":
        flash("Organizer access required.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        capacity = request.form.get("capacity", type=int)

        if name and capacity and capacity > 0:
            db.session.add(Session(name=name, capacity=capacity))
            db.session.commit()
            flash("Workshop session created.", "success")
        else:
            flash("Enter a valid session name and capacity.", "error")

        return redirect(url_for("sessions"))

    all_sessions = Session.query.all()
    return render_template("sessions.html", sessions=all_sessions)


@app.route("/api/attendance")
@login_required
def attendance_api():
    total = Participant.query.count()
    checked = Checkin.query.count()

    return jsonify({
        "total": total,
        "checked": checked,
        "remaining": max(total - checked, 0),
        "updated_at": datetime.now(timezone.utc).isoformat()
    })


@app.route("/api/participants")
@login_required
def participants_api():
    participants = Participant.query.order_by(
        Participant.created_at.desc()
    ).all()

    result = []
    for participant in participants:
        checkin_record = Checkin.query.filter_by(
            participant_id=participant.id
        ).first()

        workshop = db.session.get(Session, participant.session_id)

        result.append({
            "name": participant.name,
            "code": participant.code,
            "session": workshop.name if workshop else "Unknown",
            "status": "Checked In" if checkin_record else "Not Checked In"
        })

    return jsonify(result)


def initialize_database():
    with app.app_context():
        db.create_all()

        if not User.query.filter_by(username="admin").first():
            admin = User(
                username="admin",
                password=generate_password_hash(
                    os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
                ),
                role="organizer"
            )
            db.session.add(admin)

        if Session.query.count() == 0:
            db.session.add_all([
                Session(name="Python Workshop", capacity=50),
                Session(name="AI Workshop", capacity=40),
                Session(name="Web Development", capacity=60)
            ])

        db.session.commit()


initialize_database()


if __name__ == "__main__":
    app.run(debug=True)