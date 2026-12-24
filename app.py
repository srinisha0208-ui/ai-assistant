
"""Flask backend for a Gemini-powered team chat application."""

import os
import re
import secrets
import json
import urllib.request
import hmac
import hashlib
import requests
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import TYPE_CHECKING, Any

from authlib.integrations.flask_client import OAuth
from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_sqlalchemy import SQLAlchemy
from google import genai
from google.genai import types
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

MODEL_NAME = "gemini-3.5-flash-lite"
VOICE_MODEL = "gemini-3.1-flash-live-preview"

SYSTEM_INSTRUCTION = (
    "You are a helpful assistant that helps users solve problems "
    "and answer questions clearly."
    "Your name is Luna."
    "If someone asks your name, always reply:"
    "My name is Luna. I'm your AI voice assistant. How can I help you today?"
    "Never introduce yourself using another name."

)

# Render supplies production environment variables.
if os.getenv("APP_ENV") != "production":
    load_dotenv(".env", override=False)

api_key = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key) if api_key else None
voice_client = (
    genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1alpha")
    )
    if api_key else None
)

database_url = os.getenv("DATABASE_URL")

if not database_url:
    raise RuntimeError("DATABASE_URL is not set in .env.local.")

if database_url.startswith("postgres://"):
    database_url = database_url.replace(
        "postgres://",
        "postgresql+psycopg2://",
        1
    )
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace(
        "postgresql://",
        "postgresql+psycopg2://",
        1
    )

secret_key = os.getenv("SECRET_KEY")

if not secret_key:
    raise RuntimeError("SECRET_KEY is not set in .env.local.")

app = Flask(__name__)

app.wsgi_app = ProxyFix(
    app.wsgi_app,
    x_for=1,
    x_proto=1,
    x_host=1
)

app.secret_key = secret_key

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
}

IS_PRODUCTION = os.getenv("APP_ENV") == "production"

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = IS_PRODUCTION

db = SQLAlchemy(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to continue."
login_manager.login_message_category = "error"


# --------------------------------------------------
# GOOGLE SIGN-IN
# --------------------------------------------------

oauth = OAuth(app)

google = oauth.register(
    name="google",
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    server_metadata_url=(
        "https://accounts.google.com/.well-known/openid-configuration"
    ),
    client_kwargs={
        "scope": "openid email profile"
    },
)


# --------------------------------------------------
# DATABASE MODELS
# --------------------------------------------------

class BaseModel(db.Model):
    """Abstract base model."""

    __abstract__ = True

    if TYPE_CHECKING:
        def __init__(self, **kwargs: Any) -> None:
            ...


class User(UserMixin, BaseModel):
    """Application user."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(
        db.String(80),
        nullable=False
    )

    email = db.Column(
        db.String(255),
        unique=True,
        nullable=False
    )

    phone = db.Column(
        db.String(20),
        nullable=True
    )

    call_consent = db.Column(
        db.Boolean,
        default=False,
        nullable=False
    )

    password_hash = db.Column(
        db.String(255),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="pending"
    )

    is_superadmin = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )


class Team(BaseModel):
    """Application team."""

    __tablename__ = "teams"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )


class Membership(BaseModel):
    """Connects users to teams."""

    __tablename__ = "memberships"

    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "team_id",
            name="uq_membership"
        ),
        db.CheckConstraint(
            "role IN ('member', 'admin')",
            name="ck_membership_role"
        ),
        db.CheckConstraint(
            "status IN ('active', 'removed')",
            name="ck_membership_status"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    team_id = db.Column(
        db.Integer,
        db.ForeignKey("teams.id"),
        nullable=False
    )

    role = db.Column(
        db.String(20),
        nullable=False,
        default="member"
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="active"
    )

    approved_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id")
    )

    approved_at = db.Column(
        db.DateTime(timezone=True)
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )


class Conversation(BaseModel):
    """A shared conversation belonging to a team."""

    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    team_id = db.Column(
        db.Integer,
        db.ForeignKey("teams.id"),
        nullable=False,
        index=True
    )

    title = db.Column(
        db.String(255),
        nullable=False,
        default="New chat"
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    messages = db.relationship(
        "Message",
        backref="conversation",
        cascade="all, delete-orphan",
        lazy=True
    )


class Message(BaseModel):
    """Individual chat messages."""

    __tablename__ = "messages"

    __table_args__ = (
        db.CheckConstraint(
            "role IN ('user', 'model')",
            name="ck_messages_role"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    conversation_id = db.Column(
        db.Integer,
        db.ForeignKey("conversations.id"),
        nullable=False,
        index=True
    )

    role = db.Column(
        db.String(20),
        nullable=False
    )

    content = db.Column(
        db.Text,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )


class Announcement(BaseModel):
    """Stores an announcement created for a team."""

    __tablename__ = "announcements"

    id = db.Column(db.Integer, primary_key=True)

    team_id = db.Column(
        db.Integer,
        db.ForeignKey("teams.id"),
        nullable=False,
        index=True
    )

    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    message = db.Column(
        db.Text,
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="draft"
    )

    provider_campaign_id = db.Column(
        db.String(100),
        nullable=True,
        index=True
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    recipients = db.relationship(
        "AnnouncementRecipient",
        backref="announcement",
        cascade="all, delete-orphan",
        lazy=True
    )


class AnnouncementRecipient(BaseModel):
    """Stores the announcement result for each team member."""

    __tablename__ = "announcement_recipients"

    __table_args__ = (
        db.UniqueConstraint(
            "announcement_id",
            "user_id",
            name="uq_announcement_recipient"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)

    announcement_id = db.Column(
        db.Integer,
        db.ForeignKey("announcements.id"),
        nullable=False,
        index=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    status = db.Column(
        db.String(30),
        nullable=False,
        default="pending"
    )

    understood = db.Column(
        db.String(255),
        nullable=True
    )

    provider_call_id = db.Column(
        db.String(100),
        nullable=True
    )

    user = db.relationship("User", foreign_keys=[user_id])

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )


class DynamicCallRequest(BaseModel):
    """Stores a dynamic two-way AI phone call initiated by an admin."""

    __tablename__ = "dynamic_call_requests"

    id = db.Column(db.Integer, primary_key=True)
    team_id = db.Column(db.Integer, db.ForeignKey("teams.id"), nullable=False, index=True)
    requested_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    target_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey("conversations.id"), nullable=True)
    question = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="pending")
    provider_campaign_id = db.Column(db.String(100), nullable=True, index=True)
    provider_call_id = db.Column(db.String(100), nullable=True, index=True)
    response_summary = db.Column(db.Text, nullable=True)
    transcript_json = db.Column(db.Text, nullable=True)
    follow_up_qa = db.Column(db.Text, nullable=True)
    max_duration_seconds = db.Column(db.Integer, nullable=False, default=300)
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    target_user = db.relationship("User", foreign_keys=[target_user_id])
    team = db.relationship("Team", foreign_keys=[team_id])



# Create missing tables.
# This does not migrate existing tables.
with app.app_context():
    db.create_all()
    try:
        from sqlalchemy import inspect, text
        inspector = inspect(db.engine)
        if "announcements" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("announcements")}
            if "provider_campaign_id" not in cols:
                db.session.execute(
                    text("ALTER TABLE announcements ADD COLUMN provider_campaign_id VARCHAR(100)")
                )
                db.session.commit()
        if "announcement_recipients" in inspector.get_table_names() and db.engine.dialect.name != "sqlite":
            rec_cols = {c["name"]: c for c in inspector.get_columns("announcement_recipients")}
            u_col = rec_cols.get("understood")
            if u_col is not None and "BOOL" in str(u_col.get("type", "")).upper():
                db.session.execute(
                    text(
                        "ALTER TABLE announcement_recipients "
                        "ALTER COLUMN understood TYPE VARCHAR(255) "
                        "USING CASE "
                        "WHEN understood IS TRUE THEN 'Yes' "
                        "WHEN understood IS FALSE THEN 'No' "
                        "ELSE NULL END"
                    )
                )
                db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Failed to migrate announcements.provider_campaign_id column.")


# --------------------------------------------------
# VALIDATION
# --------------------------------------------------

EMAIL_REGEX = re.compile(
    r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
)


# --------------------------------------------------
# USER LOADER
# --------------------------------------------------

@login_manager.user_loader
def load_user(user_id: str):
    """Load logged-in user."""

    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


# --------------------------------------------------
# MEMBERSHIP AND PERMISSION HELPERS
# --------------------------------------------------

def get_active_membership(user_id):
    """Return membership in an active team."""

    return (
        Membership.query
        .join(Team, Membership.team_id == Team.id)
        .filter(
            Membership.user_id == user_id,
            Membership.status == "active",
            Team.is_active.is_(True)
        )
        .first()
    )


def get_current_team_id():
    """Return current user's active team ID."""

    if not current_user.is_authenticated:
        return None

    if current_user.status != "approved":
        return None

    membership = get_active_membership(current_user.id)

    if membership:
        return membership.team_id

    return None


def is_superadmin():
    """Check whether current user is an approved superadmin."""

    return (
        current_user.is_authenticated
        and current_user.status == "approved"
        and current_user.is_superadmin
    )


def is_team_admin():
    """Check whether current user is a team admin."""

    if not current_user.is_authenticated:
        return False

    membership = get_active_membership(current_user.id)

    return (
        membership is not None
        and membership.role == "admin"
    )


# --------------------------------------------------
# ACCESS CONTROL DECORATORS
# --------------------------------------------------

def superadmin_required(func):

    @wraps(func)
    def decorated_view(*args, **kwargs):

        if not current_user.is_authenticated:
            return redirect(url_for("login"))

        if not is_superadmin():
            abort(403)

        return func(*args, **kwargs)

    return decorated_view


def team_member_required(func):

    @wraps(func)
    def decorated_view(*args, **kwargs):

        if not current_user.is_authenticated:
            return redirect(url_for("login"))

        if not get_current_team_id():
            abort(403)

        return func(*args, **kwargs)

    return decorated_view


def get_superadmin_workspace_team_id():
    """Return the active team selected by a superadmin for supervision."""

    if not is_superadmin():
        return None

    team_id = session.get("superadmin_workspace_team_id")

    if not team_id:
        return None

    team = db.session.get(Team, team_id)

    if team is None or not team.is_active:
        session.pop("superadmin_workspace_team_id", None)
        return None

    return team.id


def get_shared_chat_team_id():
    """Return the team allowed for the current shared-chat request."""

    if is_superadmin():
        return get_superadmin_workspace_team_id()

    return get_current_team_id()


def shared_chat_access_required(func):
    """Allow employees in their team and superadmins in an entered workspace."""

    @wraps(func)
    def decorated_view(*args, **kwargs):

        if not current_user.is_authenticated:
            return redirect(url_for("login"))

        if is_superadmin():
            if not get_superadmin_workspace_team_id():
                abort(403)
        elif not get_current_team_id():
            abort(403)

        return func(*args, **kwargs)

    return decorated_view


# --------------------------------------------------
# ACCOUNT STATUS CHECK
# --------------------------------------------------

@app.before_request
def check_account_status():

    if current_user.is_authenticated:

        if current_user.status != "approved":

            logout_user()

            if request.endpoint not in (
                "login",
                "register",
                "google_login",
                "google_callback",
                "static",
            ):
                flash(
                    "Your account is not approved.",
                    "error"
                )

                return redirect(url_for("login"))


# --------------------------------------------------
# COMMON REDIRECT
# --------------------------------------------------

def role_home():
    """Return the correct home page for the logged-in user."""

    if current_user.is_superadmin:
        return redirect(url_for("admin_dashboard"))

    if get_current_team_id():
        return redirect(url_for("index"))

    logout_user()

    flash(
        "You do not currently belong to an active team. Contact the administrator.",
        "error"
    )

    return redirect(url_for("login"))


# --------------------------------------------------
# REGISTRATION
# --------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if current_user.is_authenticated:
        return role_home()

    if request.method == "POST":

        username = (
            request.form.get("username") or ""
        ).strip()

        email = (
            request.form.get("email") or ""
        ).strip().lower()

        password = request.form.get("password") or ""

        confirm_password = (
            request.form.get("confirm_password") or ""
        )

        if len(username) < 2 or len(username) > 80:
            flash(
                "Username must be between 2 and 80 characters.",
                "error"
            )

            return render_template(
                "register.html",
                username=username,
                email=email
            )

        if not EMAIL_REGEX.match(email):
            flash(
                "Please enter a valid email address.",
                "error"
            )

            return render_template(
                "register.html",
                username=username,
                email=email
            )

        if len(password) < 8:
            flash(
                "Password must be at least 8 characters long.",
                "error"
            )

            return render_template(
                "register.html",
                username=username,
                email=email
            )

        if password != confirm_password:
            flash(
                "Passwords do not match.",
                "error"
            )

            return render_template(
                "register.html",
                username=username,
                email=email
            )

        existing_user = User.query.filter_by(
            email=email
        ).first()

        if existing_user:
            flash(
                "An account with that email already exists.",
                "error"
            )

            return render_template(
                "register.html",
                username=username,
                email=email
            )

        new_user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            status="pending",
            is_superadmin=False
        )

        db.session.add(new_user)
        db.session.commit()

        flash(
            "Account created successfully! Please wait for administrator approval.",
            "success"
        )

        return redirect(url_for("login"))

    return render_template("register.html")


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return role_home()

    if request.method == "POST":

        email = (
            request.form.get("email") or ""
        ).strip().lower()

        password = request.form.get("password") or ""

        if not EMAIL_REGEX.match(email):
            flash(
                "Please enter a valid email address.",
                "error"
            )

            return render_template(
                "login.html",
                email=email
            )

        if len(password) < 8:
            flash(
                "Password must be at least 8 characters long.",
                "error"
            )

            return render_template(
                "login.html",
                email=email
            )

        user = User.query.filter_by(
            email=email
        ).first()

        if (
            not user
            or not check_password_hash(
                user.password_hash,
                password
            )
        ):
            flash(
                "Incorrect email or password.",
                "error"
            )

            return render_template(
                "login.html",
                email=email
            )

        if user.status == "pending":
            flash(
                "Please wait for approval from the administrator.",
                "error"
            )

            return render_template(
                "login.html",
                email=email
            )

        if user.status == "rejected":
            flash(
                "Your account registration was rejected.",
                "error"
            )

            return render_template(
                "login.html",
                email=email
            )

        if user.status == "approved":

            login_user(user)

            return role_home()

    return render_template("login.html")


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

@app.route("/logout")
@login_required
def logout():

    logout_user()

    flash(
        "You have been logged out.",
        "success"
    )

    return redirect(url_for("login"))


# --------------------------------------------------
# EMPLOYEE PROFILE
# --------------------------------------------------


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        call_consent = request.form.get("call_consent") == "yes"

        if len(username) < 2 or len(username) > 80:
            flash("Username must be between 2 and 80 characters.", "error")
            return render_template("profile.html")

        if phone and not re.fullmatch(r"\+?[0-9]{10,15}", phone):
            flash("Enter a valid phone number.", "error")
            return render_template("profile.html")

        if call_consent and not phone:
            flash("Enter your phone number before enabling call permission.", "error")
            return render_template("profile.html")

        current_user.username = username
        current_user.phone = phone or None
        current_user.call_consent = call_consent

        db.session.commit()

        flash("Profile updated successfully.", "success")
        return redirect(url_for("profile"))

    return render_template("profile.html")



# --------------------------------------------------
# GOOGLE SIGN-IN
# --------------------------------------------------

@app.route("/auth/google")
def google_login():

    if current_user.is_authenticated:
        return role_home()

    if (
        not os.getenv("GOOGLE_CLIENT_ID")
        or not os.getenv("GOOGLE_CLIENT_SECRET")
    ):
        flash(
            "Google sign-in is not configured.",
            "error"
        )

        return redirect(url_for("login"))

    redirect_uri = url_for(
        "google_callback",
        _external=True
    )

    return google.authorize_redirect(
        redirect_uri,
        prompt="select_account"
    )


@app.route("/auth/google/callback")
def google_callback():

    try:
        token = google.authorize_access_token()

    except Exception:
        flash(
            "Google sign-in failed or was cancelled. Please try again.",
            "error"
        )

        return redirect(url_for("login"))

    info = token.get("userinfo") or {}

    email = (
        info.get("email") or ""
    ).strip().lower()

    google_name = (
        info.get("name") or ""
    ).strip()

    username = (
        google_name[:80]
        if google_name
        else email.split("@")[0][:80]
    )

    if not email or not info.get("email_verified"):
        flash(
            "Your Google email could not be verified.",
            "error"
        )

        return redirect(url_for("login"))

    user = User.query.filter_by(
        email=email
    ).first()

    if user is None:

        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(
                secrets.token_urlsafe(32)
            ),
            status="pending",
            is_superadmin=False
        )

        db.session.add(user)
        db.session.commit()

    elif not user.username:

        user.username = username
        db.session.commit()

    if user.status == "pending":
        flash(
            "Please wait for approval from the administrator.",
            "error"
        )

        return redirect(url_for("login"))

    if user.status == "rejected":
        flash(
            "Your account registration was rejected.",
            "error"
        )

        return redirect(url_for("login"))

    if user.status == "approved":

        login_user(user)

        return role_home()

    return redirect(url_for("login"))


# --------------------------------------------------
# EMPLOYEE SHARED CHAT HOME
# --------------------------------------------------


@app.route("/")
@login_required
def index():
    # Superadmins should enter a team through the Admin Dashboard.
    # Employees continue to use their own active team.
    if is_superadmin():
        workspace_team_id = get_superadmin_workspace_team_id()

        if not workspace_team_id:
            return redirect(url_for("admin_dashboard"))

        team = db.session.get(Team, workspace_team_id)
        team_id = workspace_team_id
        is_superadmin_workspace = True
        workspace_back_url = url_for("admin_dashboard")

    else:
        team_id = get_current_team_id()

        if not team_id:
            logout_user()
            flash(
                "You do not currently belong to an active team. Contact the administrator.",
                "error"
            )
            return redirect(url_for("login"))

        team = db.session.get(Team, team_id)
        is_superadmin_workspace = False
        workspace_back_url = None

    conversations = (
        Conversation.query
        .filter_by(team_id=team_id)
        .order_by(
            Conversation.updated_at.desc(),
            Conversation.id.desc()
        )
        .all()
    )

    requested_id = request.args.get("conversation_id", type=int)

    if requested_id is not None:
        active_conversation = Conversation.query.filter_by(
            id=requested_id,
            team_id=team_id
        ).first()

        if active_conversation is None:
            abort(404)

    elif conversations:
        active_conversation = conversations[0]

    else:
        active_conversation = Conversation(
            user_id=current_user.id,
            team_id=team_id,
            title="New chat"
        )
        db.session.add(active_conversation)
        db.session.commit()
        conversations = [active_conversation]

    saved_messages = (
        Message.query
        .filter_by(conversation_id=active_conversation.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )

    message_user_ids = {
        msg.user_id for msg in saved_messages if msg.role == "user"
    }

    message_users = {
        user.id: user.username
        for user in User.query.filter(
            User.id.in_(message_user_ids)
        ).all()
    }

    return render_template(
        "index.html",
        conversations=conversations,
        active_conversation=active_conversation,
        messages=saved_messages,
        message_users=message_users,
        team_name=team.name if team else "Team Workspace",
        is_superadmin_workspace=is_superadmin_workspace,
        workspace_back_url=workspace_back_url
    )



# --------------------------------------------------
# SUPERADMIN TEAM WORKSPACE
# --------------------------------------------------

@app.route("/admin/teams/<int:team_id>/workspace")
@login_required
@superadmin_required
def superadmin_team_workspace(team_id):
    """Open a selected team's shared chat as a supervising superadmin."""

    team = db.session.get(Team, team_id)

    if team is None or not team.is_active:
        abort(404)

    # This selection is the boundary for the superadmin's chat API access.
    session["superadmin_workspace_team_id"] = team.id

    conversations = (
        Conversation.query
        .filter_by(team_id=team.id)
        .order_by(
            Conversation.updated_at.desc(),
            Conversation.id.desc()
        )
        .all()
    )

    requested_id = request.args.get("conversation_id", type=int)

    if requested_id is not None:
        active_conversation = Conversation.query.filter_by(
            id=requested_id,
            team_id=team.id
        ).first()

        if active_conversation is None:
            abort(404)
    elif conversations:
        active_conversation = conversations[0]
    else:
        active_conversation = Conversation(
            user_id=current_user.id,
            team_id=team.id,
            title="New chat"
        )
        db.session.add(active_conversation)
        db.session.commit()
        conversations = [active_conversation]

    saved_messages = (
        Message.query
        .filter_by(conversation_id=active_conversation.id)
        .order_by(
            Message.created_at.asc(),
            Message.id.asc()
        )
        .all()
    )

    message_user_ids = {
        msg.user_id
        for msg in saved_messages
        if msg.role == "user"
    }

    message_users = {
        user.id: user.username
        for user in User.query.filter(
            User.id.in_(message_user_ids)
        ).all()
    }

    return render_template(
        "index.html",
        conversations=conversations,
        active_conversation=active_conversation,
        messages=saved_messages,
        message_users=message_users,
        team_name=team.name,
        is_superadmin_workspace=True,
        workspace_back_url=url_for("admin_dashboard")
    )


# --------------------------------------------------
# CREATE SHARED CONVERSATION
# --------------------------------------------------

@app.route("/conversations", methods=["POST"])
@login_required
@shared_chat_access_required
def create_conversation():

    team_id = get_shared_chat_team_id()

    conv = Conversation(
        user_id=current_user.id,
        team_id=team_id,
        title="New chat"
    )

    db.session.add(conv)
    db.session.commit()

    return jsonify({
        "id": conv.id,
        "title": conv.title
    }), 201


# --------------------------------------------------
# GET SHARED CONVERSATION
# --------------------------------------------------

@app.route("/conversations/<int:conversation_id>", methods=["GET"])
@login_required
@shared_chat_access_required
def get_conversation(conversation_id):

    team_id = get_shared_chat_team_id()

    conv = Conversation.query.filter_by(
        id=conversation_id,
        team_id=team_id
    ).first()

    if conv is None:
        abort(404)

    messages = (
        Message.query
        .filter_by(conversation_id=conv.id)
        .order_by(
            Message.created_at.asc(),
            Message.id.asc()
        )
        .all()
    )

    user_ids = {
        msg.user_id
        for msg in messages
        if msg.role == "user"
    }

    users = {
        user.id: user.username
        for user in User.query.filter(
            User.id.in_(user_ids)
        ).all()
    }

    return jsonify({
        "id": conv.id,
        "title": conv.title,
        "messages": [
            {
                "role": msg.role,
                "content": msg.content,
                "sender": (
                    users.get(msg.user_id)
                    if msg.role == "user"
                    else None
                )
            }
            for msg in messages
        ]
    })


# --------------------------------------------------
# DELETE SHARED CONVERSATION
# --------------------------------------------------

@app.route(
    "/conversations/<int:conversation_id>",
    methods=["DELETE"]
)
@login_required
@shared_chat_access_required
def delete_conversation(conversation_id):

    if not is_team_admin() and not is_superadmin():
        abort(403)

    team_id = get_shared_chat_team_id()

    conv = Conversation.query.filter_by(
        id=conversation_id,
        team_id=team_id
    ).first()

    if conv is None:
        abort(404)

    db.session.delete(conv)
    db.session.commit()

    return jsonify({"ok": True})


# --------------------------------------------------
# GEMINI CHAT
# --------------------------------------------------

@app.route("/chat", methods=["POST"])
@login_required
@shared_chat_access_required
def chat():

    data = request.get_json(silent=True) or {}

    raw_conversation_id = data.get(
        "conversation_id"
    )

    try:
        conversation_id = int(raw_conversation_id)

    except (TypeError, ValueError):
        return Response(
            "Conversation not found.",
            status=404,
            mimetype="text/plain"
        )

    user_id = current_user.id
    team_id = get_shared_chat_team_id()
    admin_workspace = is_superadmin()

    conversation = Conversation.query.filter_by(
        id=conversation_id,
        team_id=team_id
    ).first()

    if conversation is None:
        return Response(
            "Conversation not found.",
            status=404,
            mimetype="text/plain"
        )

    user_message = (
        data.get("message") or ""
    ).strip()

    if not user_message:
        return Response(
            "Please type a message before sending.",
            status=400,
            mimetype="text/plain"
        )

    if client is None:
        return Response(
            "The AI service is not configured.",
            status=500,
            mimetype="text/plain"
        )

    recent_messages = (
        Message.query
        .filter_by(
            conversation_id=conversation_id
        )
        .order_by(
            Message.created_at.desc(),
            Message.id.desc()
        )
        .limit(20)
        .all()
    )

    recent_messages.reverse()

    is_first_message = len(recent_messages) == 0

    history_contents = [
        types.Content(
            role=msg.role,
            parts=[
                types.Part.from_text(
                    text=msg.content
                )
            ]
        )
        for msg in recent_messages
    ]

    def generate():

        chunks = []

        try:

            chat_session = client.chats.create(
                model=MODEL_NAME,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION
                ),
                history=history_contents
            )

            for chunk in chat_session.send_message_stream(
                user_message
            ):

                text = chunk.text or ""

                if text:
                    chunks.append(text)
                    yield text

            full_reply = "".join(chunks).strip()

            if not full_reply:
                yield (
                    "I'm sorry, I couldn't generate a response. "
                    "Please try again."
                )
                return

            with app.app_context():

                # Confirm the conversation still belongs to
                # the same active team before saving.
                conv = Conversation.query.filter_by(
                    id=conversation_id,
                    team_id=team_id
                ).first()

                user = db.session.get(User, user_id)
                team = db.session.get(Team, team_id)

                if admin_workspace:
                    access_is_valid = (
                        team is not None
                        and team.is_active
                        and user is not None
                        and user.is_superadmin
                    )
                else:
                    membership = (
                        Membership.query
                        .join(
                            Team,
                            Membership.team_id == Team.id
                        )
                        .filter(
                            Membership.user_id == user_id,
                            Membership.team_id == team_id,
                            Membership.status == "active",
                            Team.is_active.is_(True)
                        )
                        .first()
                    )
                    access_is_valid = membership is not None

                if (
                    conv is None
                    or not access_is_valid
                    or user is None
                    or user.status != "approved"
                ):
                    db.session.rollback()
                    return

                db.session.add(
                    Message(
                        user_id=user_id,
                        conversation_id=conversation_id,
                        role="user",
                        content=user_message
                    )
                )

                db.session.add(
                    Message(
                        user_id=user_id,
                        conversation_id=conversation_id,
                        role="model",
                        content=full_reply
                    )
                )

                if is_first_message:
                    conv.title = user_message[:40]

                conv.updated_at = datetime.now(timezone.utc)

                db.session.commit()

        except Exception:

            with app.app_context():
                db.session.rollback()

            prefix = "\n\n" if chunks else ""

            yield (
                f"{prefix}Sorry, something went wrong while "
                "talking to the AI. Please try again."
            )

    return Response(
        generate(),
        mimetype="text/plain"
    )

# --------------------------------------------------
# VOICE (GEMINI LIVE) TOKEN
# --------------------------------------------------


@app.route("/voice/token", methods=["POST"])
@login_required
@shared_chat_access_required
def voice_token():
    if voice_client is None:
        return jsonify({
            "error": "The voice service is not configured."
        }), 500

    now = datetime.now(timezone.utc)
    can_call = is_team_admin() or is_superadmin()
    db_tools = [
        types.FunctionDeclaration(
            name="list_teams",
            description="List all active teams accessible to the current user with active member counts.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="list_team_members",
            description="List active members of a specified team (accepts team name like 'Beta' or 'Team Beta', or team ID).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "team": types.Schema(type=types.Type.STRING, description="Team name or ID."),
                },
                required=["team"],
            ),
        ),
        types.FunctionDeclaration(
            name="lookup_member",
            description="Find a team member by username or name, returning their team and calling eligibility.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(type=types.Type.STRING, description="Username or name to search."),
                },
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="list_announcements",
            description="List recent team announcements, their statuses, and recipient understanding results.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "team": types.Schema(type=types.Type.STRING, description="Optional team name or ID."),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="list_dynamic_calls",
            description="List recent dynamic two-way AI call history, statuses, and captured responses.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "team": types.Schema(type=types.Type.STRING, description="Optional team name or ID."),
                },
            ),
        ),
    ]
    if can_call:
        db_tools.append(
            types.FunctionDeclaration(
                name="initiate_team_call",
                description=(
                    "Initiate a dynamic two-way AI phone call to an approved, "
                    "consenting team member. Only call with confirmed=true after "
                    "repeating the recipient, team, and question once and receiving "
                    "explicit administrator confirmation."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "member_name": types.Schema(
                            type=types.Type.STRING,
                            description="Exact name of the team member to call.",
                        ),
                        "team_name": types.Schema(
                            type=types.Type.STRING,
                            description="Team name, if specified by the administrator.",
                        ),
                        "question": types.Schema(
                            type=types.Type.STRING,
                            description="Exact question to ask the team member.",
                        ),
                        "confirmed": types.Schema(
                            type=types.Type.BOOLEAN,
                            description="True only after the administrator explicitly confirms.",
                        ),
                    },
                    required=["member_name", "question", "confirmed"],
                ),
            )
        )
    live_tools = [types.Tool(function_declarations=db_tools)]
    extra_instruction = (
        " For questions about our workspace data (teams, members, announcements, announcement results, "
        "or dynamic call history), always call the appropriate database tool (list_teams, list_team_members, "
        "lookup_member, list_announcements, list_dynamic_calls) before answering, and never invent records. "
        "If a query fails or returns no matches, clearly tell the user. "
        "For general knowledge, greetings, or explanations, answer directly without calling database tools. "
    )
    if can_call:
        extra_instruction += (
            "You can initiate team phone calls using initiate_team_call. "
            "When asked to call a member: 1) Check the database with lookup_member/list_team_members. "
            "2) If unclear or multiple match, ask to clarify and never guess. "
            "3) Repeat the recipient, team, and exact question once and ask for confirmation. "
            "4) Once confirmed, call initiate_team_call with confirmed=true without asking again."
        )

    try:
        token = voice_client.auth_tokens.create(
            config=types.CreateAuthTokenConfig(
                uses=1,
                expire_time=now + timedelta(minutes=30),
                new_session_expire_time=now + timedelta(minutes=1),

                live_connect_constraints=types.LiveConnectConstraints(
                    model=VOICE_MODEL,
                    config=types.LiveConnectConfig(
                        response_modalities=["AUDIO"],
                        input_audio_transcription=types.AudioTranscriptionConfig(),
                        output_audio_transcription=types.AudioTranscriptionConfig(),
                        tools=live_tools,

                        speech_config=types.SpeechConfig(
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                    voice_name="Kore"
                                )
                            )
                        ),

                        system_instruction=(
                            "Your name is Luna. "
                            "You are a friendly, helpful multilingual AI voice assistant. "
                            "If someone asks your name, say: "
                            "'My name is Luna. I'm your AI voice assistant. "
                            "How can I help you today?' "
                            "Always identify yourself as Luna. "
                            "Never use another name for yourself. "
                            "Understand and respond naturally in English and Tamil. "
                            "Always reply in the same language as the user."
                            + extra_instruction
                        ),
                ),

                ),
            )
        )

    except Exception:
        app.logger.exception("Could not create voice token")

        return jsonify({
            "error": "Could not start voice session."
        }), 500

    return jsonify({
        "token": token.name,
        "model": VOICE_MODEL
    })


# --------------------------------------------------
# SAVE GEMINI LIVE VOICE CONVERSATION
# --------------------------------------------------

@app.route("/voice/save", methods=["POST"])
@login_required
@shared_chat_access_required
def save_voice_conversation():

    data = request.get_json(silent=True) or {}

    conversation_id = data.get("conversation_id")
    user_text = (data.get("user_text") or "").strip()
    assistant_text = (data.get("assistant_text") or "").strip()

    try:
        conversation_id = int(conversation_id)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid conversation."}), 400

    if not user_text or not assistant_text:
        return jsonify({
            "error": "Both voice messages are required."
        }), 400

    if len(user_text) > 20000 or len(assistant_text) > 20000:
        return jsonify({
            "error": "Voice messages are too long."
        }), 400

    team_id = get_shared_chat_team_id()

    conversation = Conversation.query.filter_by(
        id=conversation_id,
        team_id=team_id
    ).first()

    if conversation is None:
        return jsonify({
            "error": "Conversation not found."
        }), 404

    try:
        is_first_message = not Message.query.filter_by(
            conversation_id=conversation_id
        ).first()

        db.session.add(
            Message(
                user_id=current_user.id,
                conversation_id=conversation_id,
                role="user",
                content=user_text
            )
        )

        db.session.add(
            Message(
                user_id=current_user.id,
                conversation_id=conversation_id,
                role="model",
                content=assistant_text
            )
        )

        if is_first_message:
            conversation.title = user_text[:40]

        conversation.updated_at = datetime.now(timezone.utc)

        db.session.commit()

        return jsonify({"ok": True})

    except Exception:
        db.session.rollback()
        app.logger.exception("Could not save voice conversation")

        return jsonify({
            "error": "Could not save voice conversation."
        }), 500


# --------------------------------------------------
# SUPERADMIN DASHBOARD
# --------------------------------------------------

@app.route("/admin")
@login_required
@superadmin_required
def admin_dashboard():

    pending_users = (
        User.query
        .filter_by(status="pending")
        .order_by(User.created_at.asc())
        .all()
    )

    teams = (
        Team.query
        .order_by(Team.name.asc())
        .all()
    )

    approved_users = (
        User.query
        .filter_by(status="approved")
        .order_by(User.email.asc())
        .all()
    )

    member_data = []

    for user in approved_users:

        membership = (
            Membership.query
            .filter_by(
                user_id=user.id,
                status="active"
            )
            .first()
        )

        team = None

        if membership:
            team = db.session.get(
                Team,
                membership.team_id
            )

            if team and not team.is_active:
                team = None

        member_data.append({
            "user": user,
            "team": team,
            "has_active_membership": membership is not None
        })

    return render_template(
        "admin.html",
        pending_users=pending_users,
        teams=teams,
        member_data=member_data,
        telegram_access_ids={a.user_id for a in TelegramAccess.query.all()}
    )



# --------------------------------------------------
# ANNOUNCEMENT DASHBOARD
# --------------------------------------------------

@app.route("/admin/announcements", methods=["GET", "POST"])
@login_required
@superadmin_required
def announcement_dashboard():

    teams = Team.query.filter_by(
        is_active=True
    ).order_by(Team.name.asc()).all()

    selected_team_id = request.args.get(
        "team_id",
        type=int
    )

    if request.method == "POST":

        selected_team_id = request.form.get(
            "team_id",
            type=int
        )

        message = (
            request.form.get("message") or ""
        ).strip()

        team = db.session.get(Team, selected_team_id)

        if team is None or not team.is_active:
            flash("Please select a valid active team.", "error")
            return redirect(url_for("announcement_dashboard"))

        if not message or len(message) > 2000:
            flash("Announcement must contain 1–2000 characters.", "error")
            return redirect(
                url_for(
                    "announcement_dashboard",
                    team_id=team.id
                )
            )

        # Only approved members who have explicitly enabled
        # announcement-call consent are eligible.
        eligible_members = (
            User.query
            .join(Membership, Membership.user_id == User.id)
            .filter(
                Membership.team_id == team.id,
                Membership.status == "active",
                User.status == "approved",
                User.is_superadmin.is_(False),
                User.call_consent.is_(True),
                User.phone.isnot(None)
            )
            .all()
        )



        announcement = Announcement(
            team_id=team.id,
            created_by=current_user.id,
            message=message,
            status="draft"
        )

        db.session.add(announcement)
        db.session.flush()

        for member in eligible_members:
            db.session.add(
                AnnouncementRecipient(
                    announcement_id=announcement.id,
                    user_id=member.id,
                    status="pending"
                )
            )

        db.session.commit()

        flash(
            "Announcement draft created successfully. No calls were made.",
            "success"
        )

        return redirect(
            url_for(
                "announcement_dashboard",
                team_id=team.id
            )
        )

    selected_team = (
        db.session.get(Team, selected_team_id)
        if selected_team_id else None
    )

    eligible_members = []

    if selected_team and selected_team.is_active:
        eligible_members = (
            User.query
            .join(Membership, Membership.user_id == User.id)
            .filter(
                Membership.team_id == selected_team.id,
                Membership.status == "active",
                User.status == "approved",
                User.is_superadmin.is_(False),
                User.call_consent.is_(True),
                User.phone.isnot(None)
            )
            .order_by(User.username.asc())
            .all()
        )

    announcements = []

    if selected_team:
        announcements = (
            Announcement.query
            .filter_by(team_id=selected_team.id)
            .order_by(Announcement.created_at.desc())
            .all()
        )

    return render_template(
        "announcements.html",
        teams=teams,
        selected_team=selected_team,
        eligible_members=eligible_members,
        announcements=announcements
    )


@app.route("/admin/announcements/<int:announcement_id>")
@login_required
@superadmin_required
def announcement_details(announcement_id):
    announcement = db.get_or_404(
        Announcement,
        announcement_id
    )

    team = db.session.get(Team, announcement.team_id)

    return render_template(
        "announcement_details.html",
        announcement=announcement,
        team=team
    )

@app.route(
    "/admin/announcements/<int:announcement_id>/delete",
    methods=["POST"]
)
@login_required
@superadmin_required
def delete_announcement(announcement_id):
    announcement = db.get_or_404(
        Announcement,
        announcement_id
    )

    if announcement.status != "draft":
        flash("Only draft announcements can be deleted.", "error")
        return redirect(
            url_for(
                "announcement_dashboard",
                team_id=announcement.team_id
            )
        )

    team_id = announcement.team_id

    AnnouncementRecipient.query.filter_by(
        announcement_id=announcement.id
    ).delete(synchronize_session=False)

    db.session.delete(announcement)
    db.session.commit()

    flash("Announcement draft deleted successfully.", "success")

    return redirect(
        url_for("announcement_dashboard", team_id=team_id)
    )


def _is_recipient_eligible(user, team_id):
    """Verify user is approved, active in team, has phone, and gave call consent."""
    if user is None or user.status != "approved" or user.is_superadmin:
        return False
    if not user.call_consent or not (user.phone and user.phone.strip()):
        return False
    membership = Membership.query.filter_by(
        user_id=user.id,
        team_id=team_id,
        status="active",
    ).first()
    return membership is not None


@app.route(
    "/admin/announcements/<int:announcement_id>/start",
    methods=["POST"]
)
@login_required
@superadmin_required
def start_announcement_campaign(announcement_id):
    announcement = db.get_or_404(Announcement, announcement_id)

    # Idempotency: only draft announcements can be started.
    if announcement.status != "draft":
        flash(
            "This announcement campaign has already been started or completed.",
            "error",
        )
        return redirect(
            url_for("announcement_details", announcement_id=announcement.id)
        )

    api_key = os.getenv("TASKVOX_API_KEY", "").strip()
    agent_id = os.getenv("TASKVOX_AGENT_ID", "").strip()
    api_base = os.getenv("TASKVOX_API_BASE_URL", "https://taskvox.in/api").rstrip("/")

    if not api_key or not agent_id:
        app.logger.error("TaskVox API configuration is incomplete.")
        flash("TaskVox API is not configured.", "error")
        return redirect(
            url_for("announcement_details", announcement_id=announcement.id)
        )

    eligible_recipients = [
        r for r in announcement.recipients
        if r.status == "pending"
        and r.provider_call_id is None
        and _is_recipient_eligible(r.user, announcement.team_id)
    ]

    if not eligible_recipients:
        flash(
            "No eligible consenting recipients with valid phone numbers found.",
            "error",
        )
        return redirect(
            url_for("announcement_details", announcement_id=announcement.id)
        )

    existing_campaign_id = (announcement.provider_campaign_id or "").strip()

    try:
        if existing_campaign_id:
            app.logger.info(
                "Retrying start for existing TaskVox campaign %s (announcement ID: %s)",
                existing_campaign_id,
                announcement.id,
            )
            response = requests.post(
                f"{api_base}/campaigns/{existing_campaign_id}/start",
                headers={
                    "X-API-Key": api_key,
                    "Content-Type": "application/json",
                },
                timeout=20,
            )
        else:
            numbers_payload = [
                {
                    "number": r.user.phone.strip(),
                    "variables": {
                        "announcement": announcement.message,
                    },
                }
                for r in eligible_recipients
            ]

            payload = {
                "name": f"Announcement #{announcement.id}",
                "agentId": agent_id,
                "numbers": numbers_payload,
                "autoStart": True,
            }

            response = requests.post(
                f"{api_base}/campaigns",
                headers={
                    "X-API-Key": api_key,
                    "Content-Type": "application/json",
                    "Idempotency-Key": f"announcement-{announcement.id}",
                },
                json=payload,
                timeout=20,
            )
    except requests.RequestException:
        app.logger.exception(
            "TaskVox campaign request failed for announcement ID: %s",
            announcement.id,
        )
        flash("Failed to connect to TaskVox API. No calls were started.", "error")
        return redirect(
            url_for("announcement_details", announcement_id=announcement.id)
        )

    if response.status_code not in (200, 201):
        err_msg = f"HTTP {response.status_code}"
        try:
            err_json = response.json()
            if isinstance(err_json, dict):
                err_msg = err_json.get("error") or err_json.get("message") or err_msg
        except ValueError:
            pass
        app.logger.error(
            "TaskVox campaign request returned %s for announcement ID: %s",
            err_msg,
            announcement.id,
        )
        flash(
            f"TaskVox rejected the campaign request ({err_msg}).",
            "error",
        )
        return redirect(
            url_for("announcement_details", announcement_id=announcement.id)
        )

    try:
        resp_data = response.json()
    except ValueError:
        app.logger.error(
            "TaskVox returned non-JSON response for announcement ID: %s",
            announcement.id,
        )
        flash("TaskVox returned an invalid response.", "error")
        return redirect(
            url_for("announcement_details", announcement_id=announcement.id)
        )

    campaign_id = existing_campaign_id or None
    if not campaign_id and isinstance(resp_data, dict):
        campaign_id = (
            resp_data.get("campaignId")
            or resp_data.get("campaign_id")
            or resp_data.get("id")
        )
        if not campaign_id and isinstance(resp_data.get("campaign"), dict):
            campaign_id = resp_data["campaign"].get("id")
        if not campaign_id and isinstance(resp_data.get("data"), dict):
            campaign_id = resp_data["data"].get("id")

    if not campaign_id:
        app.logger.error(
            "TaskVox campaign response missing campaign ID for announcement ID: %s",
            announcement.id,
        )
        flash("TaskVox did not return a campaign ID.", "error")
        return redirect(
            url_for("announcement_details", announcement_id=announcement.id)
        )

    announcement.provider_campaign_id = str(campaign_id).strip()

    if isinstance(resp_data, dict) and resp_data.get("started") is False:
        start_error = resp_data.get("startError") or "Campaign did not start."
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
        app.logger.error(
            "TaskVox campaign %s did not start for announcement ID %s: %s",
            announcement.provider_campaign_id,
            announcement.id,
            start_error,
        )
        flash(f"TaskVox campaign could not be started: {start_error}", "error")
        return redirect(
            url_for("announcement_details", announcement_id=announcement.id)
        )
    announcement.status = "in_progress"

    for recipient in eligible_recipients:
        recipient.status = "initiated"

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception(
            "Failed to save TaskVox campaign state for announcement ID: %s",
            announcement.id,
        )
        flash("Campaign started, but saving status failed.", "error")
        return redirect(
            url_for("announcement_details", announcement_id=announcement.id)
        )

    app.logger.info(
        "TaskVox campaign started for announcement ID: %s, recipients: %s",
        announcement.id,
        len(eligible_recipients),
    )
    flash(
        f"TaskVox campaign started for {len(eligible_recipients)} recipient(s).",
        "success",
    )
    return redirect(
        url_for("announcement_details", announcement_id=announcement.id)
    )



def _extract_understood_response(data):
    """Extract the recipient's actual understanding response (max 255 chars)."""
    lead = data.get("lead") if isinstance(data, dict) else None
    collected = lead.get("collected_fields") if isinstance(lead, dict) else None
    answer = collected.get("understood") if isinstance(collected, dict) else None

    if isinstance(answer, bool):
        return "Yes" if answer else "No"
    if isinstance(answer, str):
        cleaned = answer.strip()
        return cleaned[:255] if cleaned else None
    if answer is not None and not isinstance(answer, (dict, list)):
        cleaned = str(answer).strip()
        return cleaned[:255] if cleaned else None

    transcript = data.get("transcript") if isinstance(data, dict) else None
    if isinstance(transcript, list):
        asked_idx = None
        for idx, turn in enumerate(transcript):
            if not isinstance(turn, dict):
                continue
            role = str(turn.get("role") or turn.get("speaker") or "").strip().lower()
            text_val = str(turn.get("text") or turn.get("content") or "").strip()
            if role in ("agent", "assistant", "bot") and "understand" in text_val.lower():
                asked_idx = idx
            elif asked_idx is not None and idx > asked_idx and role in ("user", "customer", "recipient", "human"):
                return text_val[:255] if text_val else None

    return None


# --------------------------------------------------
# TASKVOX WEBHOOK
# --------------------------------------------------

_PROCESSED_TASKVOX_DELIVERIES = set()


@app.route("/taskvox/webhook", methods=["POST"])
def taskvox_webhook():

    webhook_secret = os.getenv("TASKVOX_WEBHOOK_SECRET", "")

    if not webhook_secret:
        app.logger.error("TaskVox webhook secret is not configured.")
        return jsonify({"error": "Webhook not configured"}), 503

    # Verify TaskVox signature
    raw_body = request.get_data()
    signature = request.headers.get("X-TaskVox-Signature", "")

    expected_signature = hmac.new(
        webhook_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(expected_signature, signature):
        app.logger.warning("Invalid TaskVox webhook signature.")
        return jsonify({"error": "Invalid signature"}), 401

    delivery_id = (request.headers.get("X-TaskVox-Delivery") or "").strip()
    if delivery_id and delivery_id in _PROCESSED_TASKVOX_DELIVERIES:
        app.logger.info("Duplicate TaskVox delivery ignored.")
        return jsonify({"ok": True, "duplicate": True}), 200

    # Parse JSON
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return jsonify({"error": "Invalid JSON"}), 400

    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON object"}), 400

    event = payload.get("event")

    app.logger.warning("TASKVOX EVENT RECEIVED: %s", event)

    # Connection verification event
    if event == "test":
        return jsonify({
            "ok": True,
            "message": "TaskVox webhook connection verified."
        }), 200

    if event not in ("call.completed", "call.failed", "campaign.completed"):
        app.logger.info("Ignoring unsupported TaskVox event: %s", event)
        return jsonify({
            "ok": True,
            "ignored": True
        }), 200

    data = payload.get("data")

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid event data"}), 400

    if event == "campaign.completed":
        campaign_id = data.get("campaign_id") or data.get("id")
        if not isinstance(campaign_id, str) or not campaign_id.strip():
            app.logger.warning("TaskVox campaign.completed event missing campaign ID.")
            return jsonify({"error": "Missing campaign ID"}), 400

        announcement = Announcement.query.filter_by(
            provider_campaign_id=campaign_id.strip()
        ).first()
        if announcement is None:
            app.logger.warning("No announcement matched TaskVox campaign ID.")
            return jsonify({"ok": True, "matched": False}), 200

        if announcement.status != "completed":
            announcement.status = "completed"
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                app.logger.exception("TaskVox campaign.completed DB update failed.")
                return jsonify({"error": "Database update failed"}), 500

        return jsonify({
            "ok": True,
            "matched": True,
            "status": announcement.status,
        }), 200

    # Read provider call ID
    call_id = data.get("call_id")

    if not isinstance(call_id, str) or not call_id.strip():
        app.logger.warning("TaskVox event missing call ID.")
        return jsonify({"error": "Missing call ID"}), 400

    call_id = call_id.strip()

    # Match by provider_call_id first, then fallback to (campaign_id, to).
    recipient = AnnouncementRecipient.query.filter_by(
        provider_call_id=call_id
    ).first()

    if recipient is None:
        campaign_id = data.get("campaign_id")
        to_number = data.get("to")
        if not to_number and isinstance(data.get("lead"), dict):
            to_number = data["lead"].get("phone")
        if (
            isinstance(campaign_id, str)
            and campaign_id.strip()
            and isinstance(to_number, str)
            and to_number.strip()
        ):
            to_digits = re.sub(r"\D", "", to_number.strip())
            announcement = Announcement.query.filter_by(
                provider_campaign_id=campaign_id.strip()
            ).first()
            if announcement is not None and to_digits:
                for candidate in announcement.recipients:
                    if candidate.user and candidate.user.phone:
                        cand_digits = re.sub(r"\D", "", candidate.user.phone.strip())
                        if cand_digits and (
                            cand_digits == to_digits
                            or (
                                len(cand_digits) >= 10
                                and len(to_digits) >= 10
                                and cand_digits[-10:] == to_digits[-10:]
                            )
                        ):
                            recipient = candidate
                            break

    if recipient is None:
        # Check if this webhook belongs to a DynamicCallRequest
        dyn_req = DynamicCallRequest.query.filter_by(provider_call_id=call_id).first()
        if dyn_req is None:
            campaign_id = data.get("campaign_id")
            to_number = data.get("to") or (
                data.get("lead", {}).get("phone") if isinstance(data.get("lead"), dict) else None
            )
            if isinstance(campaign_id, str) and campaign_id.strip() and isinstance(to_number, str) and to_number.strip():
                to_digits = re.sub(r"\D", "", to_number.strip())
                candidates = DynamicCallRequest.query.filter_by(provider_campaign_id=campaign_id.strip()).all()
                for cand in candidates:
                    if cand.target_user and cand.target_user.phone:
                        cand_d = re.sub(r"\D", "", cand.target_user.phone.strip())
                        if cand_d and (cand_d == to_digits or (len(cand_d) >= 10 and len(to_digits) >= 10 and cand_d[-10:] == to_digits[-10:])):
                            dyn_req = cand
                            break
        if dyn_req is not None:
            if dyn_req.status in ("completed", "failed", "no_answer", "busy"):
                return jsonify({"ok": True, "matched": True, "duplicate": True}), 200
            if not dyn_req.provider_call_id:
                dyn_req.provider_call_id = call_id
            if event == "call.failed":
                dyn_req.status = str(data.get("status") or "failed")[:30]
            else:
                dyn_req.status = "completed"
                transcript = data.get("transcript")
                if isinstance(transcript, list):
                    dyn_req.transcript_json = json.dumps(transcript)
                    qa_lines = []
                    first_user_resp = None
                    for turn in transcript:
                        if not isinstance(turn, dict):
                            continue
                        role = str(turn.get("role") or turn.get("speaker") or "").strip().lower()
                        txt = str(turn.get("text") or turn.get("content") or "").strip()
                        if not txt:
                            continue
                        label = "AI" if role in ("agent", "assistant", "bot") else "Recipient"
                        qa_lines.append(f"{label}: {txt}")
                        if label == "Recipient" and first_user_resp is None:
                            first_user_resp = txt
                    dyn_req.follow_up_qa = "\n".join(qa_lines) if qa_lines else None
                    lead_cf = (data.get("lead") or {}).get("collected_fields") if isinstance(data.get("lead"), dict) else None
                    dyn_req.response_summary = (
                        (lead_cf.get("response") or lead_cf.get("summary") or first_user_resp)
                        if isinstance(lead_cf, dict) else first_user_resp
                    )
            if dyn_req.conversation_id:
                target_name = dyn_req.target_user.username if dyn_req.target_user else f"User {dyn_req.target_user_id}"
                chat_text = (
                    f"Administrator's question:\n{dyn_req.question}\n\n"
                    f"AI call:\n{dyn_req.status} — {target_name}\n\n"
                    f"Recipient's response:\n{dyn_req.response_summary or 'No response recorded'}\n\n"
                    f"Follow-up questions and answers:\n{dyn_req.follow_up_qa or 'None'}"
                )
                db.session.add(Message(
                    conversation_id=dyn_req.conversation_id,
                    user_id=dyn_req.requested_by_user_id,
                    role="model",
                    content=chat_text,
                ))
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                return jsonify({"error": "Database update failed"}), 500
            return jsonify({"ok": True, "matched": True, "status": dyn_req.status}), 200

        app.logger.warning(
            "No announcement recipient matched TaskVox call ID."
        )
        return jsonify({
            "ok": True,
            "matched": False
        }), 200

    if not recipient.provider_call_id:
        recipient.provider_call_id = call_id
    # Avoid processing an already completed recipient again.
    if recipient.status in ("completed", "failed"):
        app.logger.info(
            "Duplicate or repeated TaskVox result ignored. "
            "Recipient ID: %s",
            recipient.id
        )
        return jsonify({
            "ok": True,
            "matched": True,
            "duplicate": True
        }), 200
    # Process failed calls
    if event == "call.failed":
        recipient.status = "failed"
        recipient.understood = None

    # Process completed calls
    elif event == "call.completed":

        recipient.status = "completed"
        recipient.understood = _extract_understood_response(data)

    try:
        db.session.commit()

    except Exception:
        db.session.rollback()
        app.logger.exception("TaskVox webhook database update failed.")
        return jsonify({
            "error": "Database update failed"
        }), 500

    if delivery_id:
        if len(_PROCESSED_TASKVOX_DELIVERIES) >= 1000:
            _PROCESSED_TASKVOX_DELIVERIES.clear()
        _PROCESSED_TASKVOX_DELIVERIES.add(delivery_id)

    app.logger.info(
        "TaskVox recipient result updated. Recipient ID: %s",
        recipient.id
    )

    return jsonify({
        "ok": True,
        "matched": True,
        "status": recipient.status,
        "understood": recipient.understood
    }), 200


# --------------------------------------------------
# DYNAMIC TWO-WAY AI CALLING
# --------------------------------------------------


def _parse_voice_call_command(command_text):
    """Extract (member_name, team_name, question) from a voice command."""
    if not isinstance(command_text, str):
        return None, None, None
    text_val = command_text.strip()
    m = re.match(
        r"^(?:please\s+)?call\s+(?P<member>.+?)\s+from\s+(?P<team>.+?)\s+and\s+ask\s+(?P<question>.+)$",
        text_val,
        re.IGNORECASE,
    )
    if m:
        return m.group("member").strip(), m.group("team").strip(), m.group("question").strip()
    m2 = re.match(
        r"^(?:please\s+)?call\s+(?P<member>.+?)\s+and\s+ask\s+(?P<question>.+)$",
        text_val,
        re.IGNORECASE,
    )
    if m2:
        return m2.group("member").strip(), None, m2.group("question").strip()
    return None, None, None


def _find_active_team_by_name(team_name):
    """Find an active team by exact name, with or without a 'Team ' prefix."""
    cleaned = team_name.strip().lower()
    candidates = [cleaned]
    if cleaned.startswith("team "):
        without_prefix = cleaned[5:].strip()
        if without_prefix:
            candidates.append(without_prefix)
    else:
        candidates.append(f"team {cleaned}")

    for cand in candidates:
        team = Team.query.filter(
            db.func.lower(Team.name) == cand,
            Team.is_active.is_(True),
        ).first()
        if team is not None:
            return team
    return None


def _resolve_call_recipient(requester, member_name, team_name=None):
    """Resolve an eligible, consenting recipient enforcing strict team isolation."""
    if requester.is_superadmin:
        if team_name:
            team = _find_active_team_by_name(team_name)
            if team is None:
                return None, None, (f"Team '{team_name}' not found or inactive.", 404)
            allowed_team_ids = [team.id]
        else:
            allowed_team_ids = [t.id for t in Team.query.filter_by(is_active=True).all()]
    else:
        admin_memberships = Membership.query.filter_by(
            user_id=requester.id,
            status="active",
        ).all()
        allowed_team_ids = [m.team_id for m in admin_memberships]
        if not allowed_team_ids:
            return None, None, ("You do not belong to any active team.", 403)
        if team_name:
            requested_team = _find_active_team_by_name(team_name)
            if requested_team is None or requested_team.id not in allowed_team_ids:
                return None, None, ("Cross-team calls are not permitted.", 403)
            allowed_team_ids = [requested_team.id]

    matches = (
        db.session.query(User, Membership, Team)
        .join(Membership, Membership.user_id == User.id)
        .join(Team, Team.id == Membership.team_id)
        .filter(
            Membership.team_id.in_(allowed_team_ids),
            Membership.status == "active",
            User.status == "approved",
            User.is_superadmin.is_(False),
            User.call_consent.is_(True),
            User.phone.isnot(None),
            db.func.lower(User.username).contains(member_name.strip().lower()),
        )
        .all()
    )
    matches = [(u, m, t) for (u, m, t) in matches if u.phone and u.phone.strip()]
    if not matches:
        return None, None, (f"No eligible consenting member matching '{member_name}' found in your team.", 404)
    if len(matches) > 1:
        names = ", ".join(f"{u.username} ({t.name})" for u, _, t in matches)
        return None, None, (f"Multiple members matched '{member_name}': {names}. Please clarify.", 409)
    u, _, t = matches[0]
    return u, t, None


@app.route("/api/dynamic-calls", methods=["POST"])
@login_required
def create_dynamic_call():
    if not (is_team_admin() or is_superadmin()):
        return jsonify({"error": "Admin privileges required."}), 403

    body = request.get_json(silent=True) or {}
    command = body.get("command")
    member_name = body.get("member_name")
    team_name = body.get("team_name")
    question = body.get("question")
    conversation_id = body.get("conversation_id")
    max_duration_seconds = min(max(int(body.get("max_duration_seconds") or 300), 60), 600)

    if command and not (member_name and question):
        parsed_member, parsed_team, parsed_q = _parse_voice_call_command(command)
        member_name = member_name or parsed_member
        team_name = team_name or parsed_team
        question = question or parsed_q

    if not member_name or not question:
        return jsonify({"error": "Could not extract recipient and question from command."}), 400

    target_user, team, err = _resolve_call_recipient(current_user, member_name, team_name)
    if err:
        return jsonify({"error": err[0]}), err[1]

    if body.get("confirmed") is False:
        return jsonify({
            "requires_confirmation": True,
            "recipient": target_user.username,
            "team": team.name,
            "question": question.strip(),
        }), 200

    api_key = os.getenv("TASKVOX_API_KEY", "").strip()
    agent_id = (os.getenv("TASKVOX_DYNAMIC_AGENT_ID") or os.getenv("TASKVOX_AGENT_ID") or "").strip()
    api_base = os.getenv("TASKVOX_API_BASE_URL", "https://taskvox.in/api").rstrip("/")
    if not api_key or not agent_id:
        return jsonify({"error": "TaskVox API is not configured."}), 503

    dyn_req = DynamicCallRequest(
        team_id=team.id,
        requested_by_user_id=current_user.id,
        target_user_id=target_user.id,
        conversation_id=conversation_id,
        question=question.strip(),
        status="pending",
        max_duration_seconds=max_duration_seconds,
    )
    db.session.add(dyn_req)
    db.session.flush()

    payload = {
        "name": f"Dynamic Call #{dyn_req.id}",
        "agentId": agent_id,
        "numbers": [
            {
                "number": target_user.phone.strip(),
                "variables": {
                    "question": dyn_req.question,
                    "recipient_name": target_user.username or "team member",
                    "team_name": team.name,
                    "mode": "dynamic_two_way",
                },
            }
        ],
        "autoStart": True,
    }

    try:
        resp = requests.post(
            f"{api_base}/campaigns",
            headers={
                "X-API-Key": api_key,
                "Content-Type": "application/json",
                "Idempotency-Key": f"dynamic-call-{dyn_req.id}",
            },
            json=payload,
            timeout=20,
        )
    except requests.RequestException:
        db.session.rollback()
        return jsonify({"error": "Failed to connect to TaskVox API."}), 502

    if resp.status_code not in (200, 201):
        db.session.rollback()
        return jsonify({"error": f"TaskVox rejected request (HTTP {resp.status_code})."}), 502

    resp_data = resp.json() if resp.content else {}
    campaign_id = resp_data.get("campaignId") or resp_data.get("campaign_id") or resp_data.get("id")
    if campaign_id:
        dyn_req.provider_campaign_id = str(campaign_id).strip()
    if resp_data.get("started") is False:
        db.session.commit()
        return jsonify({
            "id": dyn_req.id,
            "status": "pending",
            "campaign_id": dyn_req.provider_campaign_id,
            "error": resp_data.get("startError") or "Campaign did not start.",
        }), 202

    dyn_req.status = "initiated"
    db.session.commit()
    return jsonify({
        "id": dyn_req.id,
        "status": dyn_req.status,
        "campaign_id": dyn_req.provider_campaign_id,
        "recipient": target_user.username,
        "team": team.name,
    }), 201


@app.route("/api/dynamic-calls/<int:call_req_id>", methods=["GET"])
@login_required
def get_dynamic_call_status(call_req_id):
    dyn_req = db.get_or_404(DynamicCallRequest, call_req_id)
    if not is_superadmin():
        membership = Membership.query.filter_by(
            user_id=current_user.id,
            team_id=dyn_req.team_id,
            status="active",
        ).first()
        if membership is None or not is_team_admin():
            return jsonify({"error": "Access denied."}), 403

    target_name = dyn_req.target_user.username if dyn_req.target_user else f"User {dyn_req.target_user_id}"
    return jsonify({
        "id": dyn_req.id,
        "status": dyn_req.status,
        "recipient": target_name,
        "question": dyn_req.question,
        "response_summary": dyn_req.response_summary,
        "follow_up_qa": dyn_req.follow_up_qa,
        "gemini_live_summary": (
            f"Call to {target_name} is {dyn_req.status}. "
            + (f"Response: {dyn_req.response_summary}" if dyn_req.response_summary else "")
        ).strip(),
    }), 200


@app.route("/api/live/teams", methods=["GET"])
@login_required
def live_list_teams():
    if is_superadmin():
        teams = Team.query.filter_by(is_active=True).order_by(Team.name.asc()).all()
    else:
        memberships = Membership.query.filter_by(user_id=current_user.id, status="active").all()
        team_ids = [m.team_id for m in memberships]
        teams = Team.query.filter(Team.id.in_(team_ids), Team.is_active.is_(True)).order_by(Team.name.asc()).all() if team_ids else []

    result = []
    for t in teams:
        cnt = Membership.query.filter_by(team_id=t.id, status="active").count()
        result.append({"id": t.id, "name": t.name, "active_member_count": cnt})
    return jsonify({"teams": result}), 200


@app.route("/api/live/teams/members", methods=["GET"])
@login_required
def live_list_team_members():
    team_arg = (request.args.get("team") or "").strip()
    if not team_arg:
        return jsonify({"error": "Team name or ID is required."}), 400

    team = None
    if team_arg.isdigit():
        team = Team.query.filter_by(id=int(team_arg), is_active=True).first()
    if team is None:
        team = _find_active_team_by_name(team_arg)
    if team is None:
        return jsonify({"error": f"Team '{team_arg}' not found or inactive."}), 404

    if not is_superadmin():
        own = Membership.query.filter_by(user_id=current_user.id, team_id=team.id, status="active").first()
        if own is None:
            return jsonify({"error": "Access denied to this team."}), 403

    rows = (
        db.session.query(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .filter(Membership.team_id == team.id, Membership.status == "active", User.status == "approved")
        .order_by(User.username.asc())
        .all()
    )
    members = [
        {
            "id": u.id,
            "username": u.username,
            "role": m.role,
            "eligible_for_calls": bool(
                not u.is_superadmin and u.call_consent and u.phone and u.phone.strip()
            ),
        }
        for u, m in rows
    ]
    app.logger.info(
        "live_list_team_members resolved team_id=%s members=%s",
        team.id,
        len(members),
    )
    return jsonify({"team": team.name, "members": members}), 200


@app.route("/api/live/members/lookup", methods=["GET"])
@login_required
def live_lookup_member():
    q = (request.args.get("query") or "").strip()
    if not q:
        return jsonify({"error": "Query is required."}), 400

    if is_superadmin():
        allowed_team_ids = [t.id for t in Team.query.filter_by(is_active=True).all()]
    else:
        allowed_team_ids = [
            m.team_id for m in Membership.query.filter_by(user_id=current_user.id, status="active").all()
        ]

    if not allowed_team_ids:
        return jsonify({"matches": [], "ambiguous": False}), 200

    tokens = [t for t in q.lower().split() if t]
    token_filters = [
        db.or_(
            db.func.lower(User.username).contains(t),
            db.func.lower(User.email).contains(t),
        )
        for t in tokens
    ]
    rows = (
        db.session.query(User, Membership, Team)
        .join(Membership, Membership.user_id == User.id)
        .join(Team, Team.id == Membership.team_id)
        .filter(
            Membership.team_id.in_(allowed_team_ids),
            Membership.status == "active",
            User.status == "approved",
            db.and_(*token_filters),
        )
        .all()
    )
    if not rows and len(tokens) > 1:
        rows = (
            db.session.query(User, Membership, Team)
            .join(Membership, Membership.user_id == User.id)
            .join(Team, Team.id == Membership.team_id)
            .filter(
                Membership.team_id.in_(allowed_team_ids),
                Membership.status == "active",
                User.status == "approved",
                db.or_(
                    db.func.lower(User.username).contains(tokens[0]),
                    db.func.lower(User.email).contains(tokens[0]),
                ),
            )
            .all()
        )
    app.logger.info("live_lookup_member matches=%s", len(rows))
    matches = [
        {
            "id": u.id,
            "username": u.username,
            "team": t.name,
            "role": m.role,
            "eligible_for_calls": bool(
                not u.is_superadmin and u.call_consent and u.phone and u.phone.strip()
            ),
        }
        for u, m, t in rows
    ]
    return jsonify({"matches": matches, "ambiguous": len(matches) > 1}), 200


@app.route("/api/live/announcements", methods=["GET"])
@login_required
def live_list_announcements():
    team_arg = (request.args.get("team") or "").strip()
    if is_superadmin():
        allowed_team_ids = [t.id for t in Team.query.filter_by(is_active=True).all()]
    else:
        allowed_team_ids = [
            m.team_id for m in Membership.query.filter_by(user_id=current_user.id, status="active").all()
        ]

    if team_arg:
        team = Team.query.filter_by(id=int(team_arg), is_active=True).first() if team_arg.isdigit() else _find_active_team_by_name(team_arg)
        if team is None:
            return jsonify({"error": f"Team '{team_arg}' not found or inactive."}), 404
        if not is_superadmin() and team.id not in allowed_team_ids:
            return jsonify({"error": "Access denied to this team."}), 403
        allowed_team_ids = [team.id]

    if not allowed_team_ids:
        return jsonify({"announcements": []}), 200

    anns = (
        Announcement.query.filter(Announcement.team_id.in_(allowed_team_ids))
        .order_by(Announcement.created_at.desc())
        .limit(10)
        .all()
    )
    items = []
    for a in anns:
        recs = [
            {
                "username": r.user.username if r.user else f"User {r.user_id}",
                "status": r.status,
                "understood": r.understood,
            }
            for r in a.recipients
        ]
        items.append({
            "id": a.id,
            "status": a.status,
            "message": a.message,
            "recipient_count": len(recs),
            "recipients": recs,
        })
    return jsonify({"announcements": items}), 200


@app.route("/api/live/dynamic-calls", methods=["GET"])
@login_required
def live_list_dynamic_calls():
    if not (is_team_admin() or is_superadmin()):
        return jsonify({"error": "Admin privileges required."}), 403

    team_arg = (request.args.get("team") or "").strip()
    if is_superadmin():
        allowed_team_ids = [t.id for t in Team.query.filter_by(is_active=True).all()]
    else:
        allowed_team_ids = [
            m.team_id for m in Membership.query.filter_by(user_id=current_user.id, status="active").all()
        ]

    if team_arg:
        team = Team.query.filter_by(id=int(team_arg), is_active=True).first() if team_arg.isdigit() else _find_active_team_by_name(team_arg)
        if team is None:
            return jsonify({"error": f"Team '{team_arg}' not found or inactive."}), 404
        if not is_superadmin() and team.id not in allowed_team_ids:
            return jsonify({"error": "Access denied to this team."}), 403
        allowed_team_ids = [team.id]

    if not allowed_team_ids:
        return jsonify({"calls": []}), 200

    calls = (
        DynamicCallRequest.query.filter(DynamicCallRequest.team_id.in_(allowed_team_ids))
        .order_by(DynamicCallRequest.created_at.desc())
        .limit(10)
        .all()
    )
    items = [
        {
            "id": c.id,
            "team": c.team.name if c.team else None,
            "recipient": c.target_user.username if c.target_user else f"User {c.target_user_id}",
            "question": c.question,
            "status": c.status,
            "response_summary": c.response_summary,
        }
        for c in calls
    ]
    return jsonify({"calls": items}), 200

# --------------------------------------------------
# APPROVE REGISTRATION
# --------------------------------------------------


@app.route(
    "/admin/users/<int:user_id>/approve",
    methods=["POST"]
)
@login_required
@superadmin_required
def approve_user(user_id):

    user = db.session.get(User, user_id)

    if user is not None and user.id == current_user.id:
        abort(403)

    if user is None or user.status != "pending":
        abort(404)

    # Remove any previous memberships.
    memberships = Membership.query.filter_by(
        user_id=user.id
    ).all()

    for old_membership in memberships:
        old_membership.status = "removed"

    # Superadmins do not need team membership.
    if user.is_superadmin:

        user.status = "approved"

        db.session.commit()

        flash(
            "Superadmin approved successfully without team assignment.",
            "success"
        )

        return redirect(url_for("admin_dashboard"))

    # Regular employees must be assigned to an active team.
    team_id = request.form.get("team_id", type=int)
    team = db.session.get(Team, team_id)

    if team is None or not team.is_active:
        flash(
            "Please select a valid active team.",
            "error"
        )

        return redirect(url_for("admin_dashboard"))

    membership = Membership.query.filter_by(
        user_id=user.id,
        team_id=team.id
    ).first()

    if membership is None:
        membership = Membership(
            user_id=user.id,
            team_id=team.id,
            role="member",
            status="active"
        )
        db.session.add(membership)
    else:
        membership.role = "member"
        membership.status = "active"

    membership.approved_by = current_user.id
    membership.approved_at = datetime.now(timezone.utc)

    user.status = "approved"

    db.session.commit()

    flash(
        "User approved and assigned to the selected team.",
        "success"
    )

    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------
# REJECT REGISTRATION
# --------------------------------------------------

@app.route(
    "/admin/users/<int:user_id>/reject",
    methods=["POST"]
)
@login_required
@superadmin_required
def reject_user(user_id):

    user = db.session.get(User, user_id)

    if user is None or user.status != "pending":
        abort(404)

    if user.is_superadmin:
        abort(403)

    user.status = "rejected"

    memberships = Membership.query.filter_by(
        user_id=user.id
    ).all()

    for membership in memberships:
        membership.status = "removed"

    db.session.commit()

    flash(
        "User registration rejected.",
        "success"
    )

    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------
# CREATE TEAM
# --------------------------------------------------

@app.route(
    "/admin/teams/create",
    methods=["POST"]
)
@login_required
@superadmin_required
def create_team():

    name = (
        request.form.get("name") or ""
    ).strip()

    if not name:
        flash(
            "Please enter a team name.",
            "error"
        )

        return redirect(url_for("admin_dashboard"))

    if len(name) > 100:
        flash(
            "Team name must be 100 characters or fewer.",
            "error"
        )

        return redirect(url_for("admin_dashboard"))

    existing_team = Team.query.filter(
        db.func.lower(Team.name) == name.lower()
    ).first()

    if existing_team:
        flash(
            "A team with this name already exists.",
            "error"
        )

        return redirect(url_for("admin_dashboard"))

    team = Team(
        name=name,
        is_active=True
    )

    db.session.add(team)
    db.session.commit()

    flash(
        "Team created successfully.",
        "success"
    )

    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------
# DEACTIVATE TEAM
# --------------------------------------------------

@app.route(
    "/admin/teams/<int:team_id>/deactivate",
    methods=["POST"]
)
@login_required
@superadmin_required
def deactivate_team(team_id):

    team = db.session.get(Team, team_id)

    if team is None:
        abort(404)

    team.is_active = False

    db.session.commit()

    flash(
        "Team deactivated successfully. Its conversations have been preserved.",
        "success"
    )

    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------
# ACTIVATE TEAM
# --------------------------------------------------

@app.route(
    "/admin/teams/<int:team_id>/activate",
    methods=["POST"]
)
@login_required
@superadmin_required
def activate_team(team_id):

    team = db.session.get(Team, team_id)

    if team is None:
        abort(404)

    team.is_active = True

    db.session.commit()

    flash(
        "Team activated successfully.",
        "success"
    )

    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------
# MOVE EMPLOYEE TO ANOTHER TEAM
# --------------------------------------------------

@app.route(
    "/admin/users/<int:user_id>/move",
    methods=["POST"]
)
@login_required
@superadmin_required
def move_user(user_id):

    user = db.session.get(User, user_id)

    if user is None or user.status != "approved":
        abort(404)

    if user.is_superadmin:
        abort(403)

    team_id = request.form.get(
        "team_id",
        type=int
    )

    team = db.session.get(Team, team_id)

    if team is None or not team.is_active:
        flash(
            "Please select an active team.",
            "error"
        )

        return redirect(url_for("admin_dashboard"))

    memberships = Membership.query.filter_by(
        user_id=user.id
    ).all()

    for membership in memberships:
        membership.status = "removed"

    membership = Membership.query.filter_by(
        user_id=user.id,
        team_id=team.id
    ).first()

    if membership is None:

        membership = Membership(
            user_id=user.id,
            team_id=team.id,
            role="member",
            status="active",
            approved_by=current_user.id,
            approved_at=datetime.now(timezone.utc)
        )

        db.session.add(membership)

    else:

        membership.status = "active"
        membership.approved_by = current_user.id
        membership.approved_at = datetime.now(timezone.utc)

    db.session.commit()

    flash(
        "Employee moved to the selected team.",
        "success"
    )

    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------
# DEACTIVATE EMPLOYEE
# --------------------------------------------------

@app.route(
    "/admin/users/<int:user_id>/deactivate",
    methods=["POST"]
)
@login_required
@superadmin_required
def deactivate_member(user_id):

    user = db.session.get(User, user_id)

    if user is None or user.status != "approved":
        abort(404)

    if user.is_superadmin or user.id == current_user.id:
        abort(403)

    memberships = Membership.query.filter_by(
        user_id=user.id,
        status="active"
    ).all()

    for membership in memberships:
        membership.status = "removed"

    db.session.commit()

    flash(
        "Employee deactivated successfully.",
        "success"
    )

    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------
# REACTIVATE EMPLOYEE
# --------------------------------------------------

@app.route(
    "/admin/users/<int:user_id>/reactivate",
    methods=["POST"]
)
@login_required
@superadmin_required
def reactivate_member(user_id):

    user = db.session.get(User, user_id)

    if user is None or user.status != "approved":
        abort(404)

    if user.is_superadmin:
        abort(403)

    active_membership = Membership.query.filter_by(
        user_id=user.id,
        status="active"
    ).first()

    if active_membership:

        flash(
            "Employee already has an active membership.",
            "error"
        )

        return redirect(url_for("admin_dashboard"))

    previous_membership = (
        Membership.query
        .join(
            Team,
            Membership.team_id == Team.id
        )
        .filter(
            Membership.user_id == user.id,
            Membership.status == "removed",
            Team.is_active.is_(True)
        )
        .order_by(
            Membership.updated_at.desc()
        )
        .first()
    )

    if previous_membership is None:

        flash(
            "No previous active team is available. Assign the employee to a team instead.",
            "error"
        )

        return redirect(url_for("admin_dashboard"))

    previous_membership.status = "active"

    previous_membership.approved_by = current_user.id

    previous_membership.approved_at = datetime.now(timezone.utc)

    db.session.commit()

    flash(
        "Employee reactivated successfully.",
        "success"
    )

    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------
# TELEGRAM BOT
# --------------------------------------------------

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")


def telegram_api(method, payload):
    """Call the Telegram Bot API."""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}"

    body = json.dumps(payload).encode()

    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(req, timeout=15) as response:
        result = json.loads(response.read().decode())

    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API error"))

    return result.get("result")


def register_telegram_commands():
    """Register /ask as a private group command."""

    telegram_api("setMyCommands", {
        "commands": [
            {
                "command": "ask",
                "description": "Ask AI privately",
                "is_ephemeral": True
            },
            {
                "command": "linkteam",
                "description": "Link this group to a team"
            }
        ],
        "scope": {
            "type": "all_group_chats"
        }
    })


if TELEGRAM_BOT_TOKEN:
    try:
        register_telegram_commands()
        app.logger.info("Telegram commands registered.")
    except Exception:
        app.logger.exception("Could not register Telegram commands.")


NO_TELEGRAM_ACCESS = (
    "Telegram access is not enabled for your account. "
    "Please contact the administrator."
)


class TelegramLink(BaseModel):
    """Connects a website user to a Telegram chat."""

    __tablename__ = "telegram_links"

    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), primary_key=True
    )
    chat_id = db.Column(db.BigInteger, unique=True)
    link_code = db.Column(db.String(64), unique=True)


class TelegramGroup(BaseModel):
    """Connects a Telegram group to one team."""

    __tablename__ = "telegram_groups"

    chat_id = db.Column(db.BigInteger, primary_key=True)
    team_id = db.Column(
        db.Integer, db.ForeignKey("teams.id"), unique=True, nullable=False
    )


class TelegramAccess(BaseModel):
    """Members the admin has allowed to use Telegram."""

    __tablename__ = "telegram_access"

    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), primary_key=True
    )
    granted_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    granted_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )


with app.app_context():
    db.create_all()
    try:
        from sqlalchemy import inspect, text
        inspector = inspect(db.engine)
        if "announcements" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("announcements")}
            if "provider_campaign_id" not in cols:
                db.session.execute(
                    text("ALTER TABLE announcements ADD COLUMN provider_campaign_id VARCHAR(100)")
                )
                db.session.commit()
        if "announcement_recipients" in inspector.get_table_names() and db.engine.dialect.name != "sqlite":
            rec_cols = {c["name"]: c for c in inspector.get_columns("announcement_recipients")}
            u_col = rec_cols.get("understood")
            if u_col is not None and "BOOL" in str(u_col.get("type", "")).upper():
                db.session.execute(
                    text(
                        "ALTER TABLE announcement_recipients "
                        "ALTER COLUMN understood TYPE VARCHAR(255) "
                        "USING CASE "
                        "WHEN understood IS TRUE THEN 'Yes' "
                        "WHEN understood IS FALSE THEN 'No' "
                        "ELSE NULL END"
                    )
                )
                db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Failed to migrate announcements.provider_campaign_id column.")


def has_telegram_access(user):
    """Superadmins always have access; members need admin approval."""

    return (
        user is not None
        and (
            user.is_superadmin
            or db.session.get(TelegramAccess, user.id) is not None
        )
    )



def get_team_telegram_recipients(team_id):
    """Get approved team members and superadmins with Telegram access."""

    # Get active, approved members of this team.
    members = (
        db.session.query(TelegramLink.chat_id)
        .join(User, User.id == TelegramLink.user_id)
        .join(Membership, Membership.user_id == User.id)
        .join(TelegramAccess, TelegramAccess.user_id == User.id)
        .filter(
            Membership.team_id == team_id,
            Membership.status == "active",
            User.status == "approved",
            User.is_superadmin.is_(False),
            TelegramLink.chat_id.isnot(None)
        )
        .all()
    )

    # Get approved superadmins, even without an assigned team.
    superadmins = (
        db.session.query(TelegramLink.chat_id)
        .join(User, User.id == TelegramLink.user_id)
        .filter(
            User.status == "approved",
            User.is_superadmin.is_(True),
            TelegramLink.chat_id.isnot(None)
        )
        .all()
    )

    # Combine recipients without duplicate Telegram IDs.
    recipients = [
        row.chat_id for row in members + superadmins
    ]

    return list(dict.fromkeys(recipients))



def send_telegram(chat_id, text, reply_to_message_id=None):
    """Send a Telegram reply connected to the original message."""

    text = re.sub(r"(?m)^#{1,6}[ \t]+", "", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"

    for start in range(0, len(text), 4000):
        payload = {
            "chat_id": chat_id,
            "text": text[start:start + 4000]
        }

        # Quote the original message in the first reply.
        if reply_to_message_id is not None and start == 0:
            payload["reply_parameters"] = {
                "message_id": reply_to_message_id,
                "allow_sending_without_reply": True
            }

        body = json.dumps(payload).encode()

        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"}
        )

        urllib.request.urlopen(req, timeout=15)


def send_ephemeral_telegram(chat_id, receiver_user_id, text):
    """Send a message visible only to one group member."""

    text = re.sub(r"(?m)^#{1,6}[ \t]+", "", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)

    for start in range(0, len(text), 4000):
        telegram_api("sendMessage", {
            "chat_id": chat_id,
            "text": text[start:start + 4000],
            "ephemeral_message_parameters": {
                "receiver_user_id": receiver_user_id
            }
        })


@app.route("/telegram/link")
@login_required
def telegram_link():
    """Give the logged-in user a one-time linking code."""

    if not has_telegram_access(current_user):
        return Response(
            NO_TELEGRAM_ACCESS,
            status=403,
            mimetype="text/plain"
        )

    link = db.session.get(TelegramLink, current_user.id)

    if link is None:
        link = TelegramLink(user_id=current_user.id)
        db.session.add(link)

    link.link_code = secrets.token_urlsafe(16)
    db.session.commit()

    return redirect(
        f"https://t.me/srinisha_ai_bot?start={link.link_code}"
    )




def answer_telegram(chat_id, text):
    """Handle private Telegram AI conversations and share with enabled team members."""

    if text.startswith("/start"):
        code = text[len("/start"):].strip()

        link = (
            TelegramLink.query.filter_by(link_code=code).first()
            if code else None
        )

        if link is None:
            return (
                "Log in to the website and click Connect Telegram "
                "to link your account."
            )

        user = db.session.get(User, link.user_id)

        if user is None or user.status != "approved":
            return "Access denied. Your website account is not approved."

        if not has_telegram_access(user):
            return NO_TELEGRAM_ACCESS

        old = TelegramLink.query.filter_by(chat_id=chat_id).first()

        if old and old.user_id != link.user_id:
            return (
                "This Telegram account is already linked to another "
                "website account."
            )

        link.chat_id = chat_id
        link.link_code = None
        db.session.commit()

        return "Your account is linked. Ask me anything!"

    link = TelegramLink.query.filter_by(chat_id=chat_id).first()

    if link is None:
        return "Please link your website account first using Connect Telegram."

    user = db.session.get(User, link.user_id)

    if user is None or user.status != "approved":
        return "Access denied. Your website account is not approved."

    if not has_telegram_access(user):
        return NO_TELEGRAM_ACCESS

    if client is None:
        return "The AI service is not configured."

    membership = get_active_membership(user.id)

    if membership:
        team_id = membership.team_id
    elif user.is_superadmin:
        team = Team.query.filter_by(
            is_active=True
        ).order_by(Team.id.asc()).first()

        if team is None:
            return "No active team is available."

        team_id = team.id
    else:
        return "You do not belong to an active team."

    conv = Conversation.query.filter_by(
        user_id=user.id,
        team_id=team_id,
        title="Telegram private chat"
    ).first()

    if conv is None:
        conv = Conversation(
            user_id=user.id,
            team_id=team_id,
            title="Telegram private chat"
        )
        db.session.add(conv)
        db.session.commit()

    recent = (
        Message.query
        .filter_by(conversation_id=conv.id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(20)
        .all()
    )
    recent.reverse()

    chat_session = client.chats.create(
        model=MODEL_NAME,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION
        ),
        history=[
            types.Content(
                role=msg.role,
                parts=[types.Part.from_text(text=msg.content)]
            )
            for msg in recent
        ]
    )

    reply = (chat_session.send_message(text).text or "").strip()

    if not reply:
        return "I couldn't generate a response. Please try again."

    for role, content in (("user", text), ("model", reply)):
        db.session.add(Message(
            user_id=user.id,
            conversation_id=conv.id,
            role=role,
            content=content
        ))

    conv.updated_at = datetime.now(timezone.utc)
    db.session.commit()

    # Find all enabled members of this team.
    group_message = (
        f"Question from {user.username}:\n"
        f"{rest}\n\n"
        f"AI Assistant:\n"
        f"{reply}"
    )

    try:
        send_telegram(chat_id, group_message)
    except Exception:
        app.logger.exception("Could not send group AI response")

    return None
    # Send directly to each member's private Telegram chat.
    for recipient_id in recipients:
        try:
            send_telegram(chat_id, group_message)
        except Exception:
            app.logger.exception(
                "Could not send group AI response"
            )

    return None


def answer_group(chat_id, sender_id, text):
    """Handle team group commands and privately share AI responses."""

    first, _, rest = text.partition(" ")
    command = first.split("@")[0]
    rest = rest.strip()

    if command not in ("/ask", "/linkteam"):
        return None

    link = TelegramLink.query.filter_by(chat_id=sender_id).first()
    user = db.session.get(User, link.user_id) if link else None

    if user is None or user.status != "approved":
        return "Access denied. Link your account in a private chat with me."

    if command == "/linkteam":
        if not user.is_superadmin:
            return "Only the superadmin can link a group."

        team = Team.query.filter(
            db.func.lower(Team.name) == rest.lower(),
            Team.is_active.is_(True)
        ).first()

        if team is None:
            return "Team not found. Use: /linkteam Team Alpha"

        TelegramGroup.query.filter(
            db.or_(
                TelegramGroup.chat_id == chat_id,
                TelegramGroup.team_id == team.id
            )
        ).delete()

        db.session.add(
            TelegramGroup(chat_id=chat_id, team_id=team.id)
        )
        db.session.commit()

        return f"This group is now linked to {team.name}."

    group = db.session.get(TelegramGroup, chat_id)

    if group is None:
        return "This group is not linked to a team yet."

    if not user.is_superadmin:
        membership = get_active_membership(user.id)

        if membership is None or membership.team_id != group.team_id:
            return "Access denied. You are not a member of this team."

    if not has_telegram_access(user):
        return NO_TELEGRAM_ACCESS

    if not rest:
        return "Use: /ask your question"

    if client is None:
        return "The AI service is not configured."

    conv = Conversation.query.filter_by(
        team_id=group.team_id,
        title="Telegram group chat"
    ).first()

    if conv is None:
        conv = Conversation(
            user_id=user.id,
            team_id=group.team_id,
            title="Telegram group chat"
        )
        db.session.add(conv)
        db.session.commit()

    recent = (
        Message.query
        .filter_by(conversation_id=conv.id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(20)
        .all()
    )
    recent.reverse()

    chat_session = client.chats.create(
        model=MODEL_NAME,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION
        ),
        history=[
            types.Content(
                role=msg.role,
                parts=[types.Part.from_text(text=msg.content)]
            )
            for msg in recent
        ]
    )

    reply = (chat_session.send_message(rest).text or "").strip()

    if not reply:
        return "I couldn't generate a response. Please try again."

    for role, content in (("user", rest), ("model", reply)):
        db.session.add(Message(
            user_id=user.id,
            conversation_id=conv.id,
            role=role,
            content=content
        ))

    conv.updated_at = datetime.now(timezone.utc)
    db.session.commit()

    # Get all approved team members who have Telegram access.
    recipients = get_team_telegram_recipients(group.team_id)

    # Include the sender if they are authorized.
    if sender_id not in recipients:
        recipients.append(sender_id)

    private_message = (
        f"Team AI conversation\n\n"
        f"Question from {user.username}:\n"
        f"{rest}\n\n"
        f"AI answer:\n"
        f"{reply}"
    )

    # Send ephemeral messages inside the group.
    delivered = []

    for recipient_id in recipients:
        try:
            send_ephemeral_telegram(
                chat_id,
                recipient_id,
                private_message
            )
            delivered.append(recipient_id)
        except Exception:
            app.logger.exception(
                "Could not send ephemeral response to %s",
                recipient_id
            )

    # Confirm sharing to the sender.
    if any(recipient_id != sender_id for recipient_id in delivered):
        send_ephemeral_telegram(
            chat_id,
            sender_id,
            "Your question has been shared with enabled members."
        )

    return None




@app.route("/telegram/webhook", methods=["POST"])
def telegram_webhook():
    """Receive messages from Telegram."""

    received = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if not TELEGRAM_WEBHOOK_SECRET or not secrets.compare_digest(
        received.encode(),
        TELEGRAM_WEBHOOK_SECRET.encode()
    ):
        abort(403)

    data = request.get_json(silent=True) or {}
    message = data.get("message") or {}
    chat_info = message.get("chat") or {}
    text = (message.get("text") or "").strip()
    chat_type = chat_info.get("type")

    if not text or chat_type not in ("private", "group", "supergroup"):
        return "", 200

    sender_id = (message.get("from") or {}).get("id")
    reply_to_message_id = message.get("message_id")

    command = text.split()[0].split("@")[0]
    is_group_ask = (
        chat_type in ("group", "supergroup")
        and command == "/ask"
    )

    try:
        if chat_type == "private":
            reply = answer_telegram(chat_info["id"], text)

        else:
            reply = answer_group(
                chat_info["id"],
                sender_id,
                text
            )

    except Exception:
        db.session.rollback()
        app.logger.exception("Telegram message failed")
        reply = "Sorry, something went wrong. Please try again."

    if reply:
        try:
            if is_group_ask and sender_id:
                # Never send /ask replies publicly.
                send_ephemeral_telegram(
                    chat_info["id"],
                    sender_id,
                    reply
                )

            else:
                # Private chats and /linkteam responses.
                send_telegram(
                    chat_info["id"],
                    reply,
                    reply_to_message_id=reply_to_message_id
                )

        except Exception:
            app.logger.exception("Could not send the Telegram reply")

    return "", 200



@app.route(
    "/admin/users/<int:user_id>/telegram/grant",
    methods=["POST"]
)
@login_required
@superadmin_required
def grant_telegram(user_id):

    user = db.session.get(User, user_id)

    if user is None or user.status != "approved" or user.is_superadmin:
        abort(404)

    if db.session.get(TelegramAccess, user.id) is None:
        db.session.add(
            TelegramAccess(user_id=user.id, granted_by=current_user.id)
        )
        db.session.commit()

    flash("Telegram access enabled.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route(
    "/admin/users/<int:user_id>/telegram/revoke",
    methods=["POST"]
)
@login_required
@superadmin_required
def revoke_telegram(user_id):

    access = db.session.get(TelegramAccess, user_id)

    if access is not None:
        db.session.delete(access)
        db.session.commit()

    flash("Telegram access removed.", "success")
    return redirect(url_for("admin_dashboard"))

# --------------------------------------------------
# RUN APPLICATION
# --------------------------------------------------

if __name__ == "__main__":

    app.run(
        debug=not IS_PRODUCTION
    )
