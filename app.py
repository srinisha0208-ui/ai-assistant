"""Flask backend for a simple Gemini-powered chat website."""
import secrets
from authlib.integrations.flask_client import OAuth
from werkzeug.middleware.proxy_fix import ProxyFix
from sqlalchemy.engine import make_url
from datetime import datetime, timezone
import os
import re
from typing import TYPE_CHECKING, Any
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
from werkzeug.security import check_password_hash, generate_password_hash

# Model used for all chat requests (easy to swap in one place)
MODEL_NAME = "gemini-3.5-flash-lite"

# System instruction that guides the assistant's tone and behavior
SYSTEM_INSTRUCTION = (
    "You are a helpful assistant that helps users solve problems "
    "and answer questions clearly."
)

# Load environment variables (including GEMINI_API_KEY and DATABASE_URL) from the .env file
load_dotenv()

# Read the API key from the environment and initialize the GenAI client if available
api_key = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key) if api_key else None

# Read the PostgreSQL connection string from the environment
database_url = os.getenv("DATABASE_URL")
if not database_url:
    raise RuntimeError("DATABASE_URL is not set in the .env file.")
# Normalize the URL scheme so SQLAlchemy 2.1+ explicitly uses the installed psycopg2 driver
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg2://", 1)

# Read the Flask secret key from the environment (required for session cookies)
secret_key = os.getenv("SECRET_KEY")
if not secret_key:
    raise RuntimeError("SECRET_KEY is not set in the .env file.")

# Initialize the Flask web application and configure PostgreSQL with Flask-SQLAlchemy
app = Flask(__name__)
# Render terminates HTTPS in front of the app; this makes url_for build https:// links
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.secret_key = secret_key
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Keep database connections healthy (Neon sleeps when idle)
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 300}

# Safer login cookies (the secure flag turns on only when APP_ENV=production)
IS_PRODUCTION = os.getenv("APP_ENV") == "production"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = IS_PRODUCTION

# Initialize the SQLAlchemy database extension
db = SQLAlchemy(app)

# Configure Flask-Login for session-based user authentication
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to continue."
login_manager.login_message_category = "error"
# Configure Google sign-in (OpenID Connect) with Authlib
oauth = OAuth(app)
google = oauth.register(
    name="google",
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)

class BaseModel(db.Model):
    """Abstract base model adding static __init__ typing for SQLAlchemy keyword arguments."""

    __abstract__ = True

    if TYPE_CHECKING:

        def __init__(self, **kwargs: Any) -> None: ...


class User(UserMixin, BaseModel):
    """Database model representing an application user."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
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


class Conversation(BaseModel):
    """Database model representing a named chat conversation owned by a user."""

    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    title = db.Column(db.String(255), nullable=False, default="New chat")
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
    messages = db.relationship(
        "Message",
        backref="conversation",
        cascade="all, delete-orphan",
        lazy=True,
    )


class Message(BaseModel):
    """Database model storing individual chat messages inside a conversation."""

    __tablename__ = "messages"
    __table_args__ = (
        db.CheckConstraint("role IN ('user', 'model')", name="ck_messages_role"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("conversations.id"), nullable=False, index=True
    )
    role = db.Column(db.String(20), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


# Create any missing tables on startup
with app.app_context():
    db.create_all()

# Simple email format validation pattern
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@login_manager.user_loader
def load_user(user_id: str):
    """Load the logged-in user by ID for Flask-Login."""
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


@app.route("/register", methods=["GET", "POST"])
def register():
    """Handle new user registration with email and password validation."""
    # Redirect users who are already signed in straight to the chat page
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        # Validate email format and password rules before touching the database
        if not EMAIL_REGEX.match(email):
            flash("Please enter a valid email address.", "error")
            return render_template("register.html", email=email)

        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "error")
            return render_template("register.html", email=email)

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("register.html", email=email)

        # Prevent duplicate accounts with the same email address
        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash("An account with that email already exists. Please log in.", "error")
            return render_template("register.html", email=email)

        # Hash the password before storing the new user in PostgreSQL
        new_user = User(
            email=email,
            password_hash=generate_password_hash(password),
        )
        db.session.add(new_user)
        db.session.commit()

        flash("Account created successfully! Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing user and start a Flask-Login session."""
    # Redirect users who are already signed in straight to the chat page
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        # Validate basic email and password input
        if not EMAIL_REGEX.match(email):
            flash("Please enter a valid email address.", "error")
            return render_template("login.html", email=email)

        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "error")
            return render_template("login.html", email=email)

        # Look up the user and verify the hashed password
        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password_hash, password):
            flash("Incorrect email or password. Please try again.", "error")
            return render_template("login.html", email=email)

        # Log the user in and redirect to the protected chat page
        login_user(user)
        return redirect(url_for("index"))

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    """Log out the current user and redirect to the login page."""
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))

@app.route("/auth/google")
def google_login():
    """Send the user to Google's sign-in page."""
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if not os.getenv("GOOGLE_CLIENT_ID") or not os.getenv("GOOGLE_CLIENT_SECRET"):
        flash("Google sign-in is not configured.", "error")
        return redirect(url_for("login"))

    redirect_uri = url_for("google_callback", _external=True)
    return google.authorize_redirect(redirect_uri)


@app.route("/auth/google/callback")
def google_callback():
    """Google sends the user back here with a signed proof of who they are."""
    try:
        token = google.authorize_access_token()  # verifies the response with Google
    except Exception:
        flash("Google sign-in failed or was cancelled. Please try again.", "error")
        return redirect(url_for("login"))

    info = token.get("userinfo") or {}
    email = (info.get("email") or "").strip().lower()

    # Only accept emails that Google has verified
    if not email or not info.get("email_verified"):
        flash("Your Google email could not be verified.", "error")
        return redirect(url_for("login"))

    # Find the user, or create an account on first Google sign-in
    user = User.query.filter_by(email=email).first()
    if user is None:
        user = User(
            email=email,
            # Google users never type a password, so store a random unusable one
            password_hash=generate_password_hash(secrets.token_urlsafe(32)),
        )
        db.session.add(user)
        db.session.commit()

    login_user(user)
    return redirect(url_for("index"))


@app.route("/")
@login_required
def index():
    """Render the chat page with the user's conversation sidebar and active chat messages."""
    # Load all conversations owned by the logged-in user, newest first
    conversations = (
        Conversation.query.filter_by(user_id=current_user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .all()
    )

    # Select the requested conversation (enforcing ownership) or default to the newest one
    requested_id = request.args.get("conversation_id", type=int)
    if requested_id is not None:
        active_conversation = Conversation.query.filter_by(
            id=requested_id, user_id=current_user.id
        ).first()
        if active_conversation is None:
            abort(404)
    elif conversations:
        active_conversation = conversations[0]
    else:
        # Create an initial conversation for first-time users or after deleting all chats
        active_conversation = Conversation(
            user_id=current_user.id,
            title="New chat",
        )
        db.session.add(active_conversation)
        db.session.commit()
        conversations = [active_conversation]

    # Load saved messages for the active conversation in chronological order
    saved_messages = (
        Message.query.filter_by(
            user_id=current_user.id,
            conversation_id=active_conversation.id,
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )

    return render_template(
        "index.html",
        conversations=conversations,
        active_conversation=active_conversation,
        messages=saved_messages,
    )


@app.route("/conversations", methods=["POST"])
@login_required
def create_conversation():
    """Create a new empty conversation for the current user."""
    conv = Conversation(user_id=current_user.id, title="New chat")
    db.session.add(conv)
    db.session.commit()
    return jsonify({"id": conv.id, "title": conv.title}), 201


@app.route("/conversations/<int:conversation_id>", methods=["GET"])
@login_required
def get_conversation(conversation_id: int):
    """Return a conversation's messages as JSON if it belongs to the current user."""
    conv = Conversation.query.filter_by(
        id=conversation_id, user_id=current_user.id
    ).first()
    if conv is None:
        abort(404)

    messages = (
        Message.query.filter_by(
            user_id=current_user.id,
            conversation_id=conv.id,
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )
    return jsonify(
        {
            "id": conv.id,
            "title": conv.title,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
    )


@app.route("/conversations/<int:conversation_id>", methods=["DELETE"])
@login_required
def delete_conversation(conversation_id: int):
    """Delete a conversation and its messages if it belongs to the current user."""
    conv = Conversation.query.filter_by(
        id=conversation_id, user_id=current_user.id
    ).first()
    if conv is None:
        abort(404)

    db.session.delete(conv)
    db.session.commit()
    return jsonify({"ok": True})


@app.route("/chat", methods=["POST"])
@login_required
def chat():
    """Receive a message and conversation_id, stream Gemini's reply, and save both turns."""
    # Parse the incoming JSON payload safely
    data = request.get_json(silent=True) or {}
    raw_conversation_id = data.get("conversation_id")

    # Verify conversation_id is valid and belongs to current_user; otherwise return 404
    try:
        conversation_id = int(raw_conversation_id)
    except (TypeError, ValueError):
        return Response("Conversation not found.", status=404, mimetype="text/plain")

    conversation = Conversation.query.filter_by(
        id=conversation_id, user_id=current_user.id
    ).first()
    if conversation is None:
        return Response("Conversation not found.", status=404, mimetype="text/plain")

    user_message = (data.get("message") or "").strip()

    # Reject empty messages before calling the Gemini API
    if not user_message:
        return Response(
            "Please type a message before sending.",
            status=400,
            mimetype="text/plain",
        )

    # Return a friendly error if the API key was not configured
    if client is None:
        return Response(
            "The AI service is not configured. Please check GEMINI_API_KEY in .env.",
            status=500,
            mimetype="text/plain",
        )

    # Capture user_id and load this conversation's last 20 messages BEFORE starting the generator,
    # because Flask-Login's current_user proxy is not available inside the streaming generator
    user_id = current_user.id
    recent_messages = (
        Message.query.filter_by(
            user_id=user_id,
            conversation_id=conversation_id,
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(20)
        .all()
    )
    recent_messages.reverse()
    is_first_message = len(recent_messages) == 0

    # Convert saved database messages into types.Content objects for chat history
    history_contents = [
        types.Content(
            role=msg.role,
            parts=[types.Part.from_text(text=msg.content)],
        )
        for msg in recent_messages
    ]

    def generate():
        """Stream response chunks from Gemini and persist the conversation once complete."""
        chunks: list[str] = []
        try:
            # Create a chat session pre-loaded with this conversation's recent history
            chat_session = client.chats.create(
                model=MODEL_NAME,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                ),
                history=history_contents,
            )

            # Yield each text chunk as it arrives from Gemini
            for chunk in chat_session.send_message_stream(user_message):
                text = chunk.text or ""
                if text:
                    chunks.append(text)
                    yield text

            full_reply = "".join(chunks).strip()
            if not full_reply:
                yield "I'm sorry, I couldn't generate a response. Please try again."
                return

            # Save both turns and update the conversation title/timestamp after streaming succeeds
            with app.app_context():
                db.session.add(
                    Message(
                        user_id=user_id,
                        conversation_id=conversation_id,
                        role="user",
                        content=user_message,
                    )
                )
                db.session.add(
                    Message(
                        user_id=user_id,
                        conversation_id=conversation_id,
                        role="model",
                        content=full_reply,
                    )
                )
                conv = db.session.get(Conversation, conversation_id)
                if conv is not None and conv.user_id == user_id:
                    if is_first_message:
                        conv.title = user_message[:40]
                    conv.updated_at = datetime.now(timezone.utc)
                db.session.commit()

        except Exception:
            # Do not save anything if the Gemini stream fails; yield a friendly error message
            with app.app_context():
                db.session.rollback()
            prefix = "\n\n" if chunks else ""
            yield f"{prefix}Sorry, something went wrong while talking to the AI. Please try again."

    return Response(generate(), mimetype="text/plain")


if __name__ == "__main__":
    # Debug mode only on your own computer, never online
    app.run(debug=not IS_PRODUCTION)