# AI Assistant

A ChatGPT-style web app where users register, log in, and chat with an AI assistant. Each user has private conversations that are saved in a database.

## Features

- User registration and login with hashed passwords
- Session-based authentication (Flask-Login)
- Multiple conversations per user, with a sidebar to switch and delete chats
- AI replies streamed word by word (Google Gemini API)
- Markdown and code-block rendering, sanitized with DOMPurify
- Per-user data isolation: every query is filtered by the logged-in user

## Tech stack

- **Backend:** Python, Flask, Flask-Login, Flask-SQLAlchemy
- **Database:** PostgreSQL
- **AI:** Google Gemini API (google-genai)
- **Frontend:** HTML, CSS, JavaScript, marked.js, DOMPurify

## Database design

- `users`: id, email, password_hash, created_at, updated_at
- `conversations`: id, user_id, title, created_at, updated_at
- `messages`: id, user_id, conversation_id, role, content, created_at

One user has many conversations, and one conversation has many messages.

## How to run locally

1. Clone the repository
   ```
   git clone https://github.com/srinisha0208-ui/ai-assistant.git
   cd ai-assistant
   ```
2. Create and activate a virtual environment
   ```
   python -m venv venv
   venv\Scripts\activate
   ```
3. Install the packages
   ```
   pip install -r requirements.txt
   ```
4. Create a PostgreSQL database named `ai_assistant`.
5. Copy `.env.example` to `.env` and fill in your values:
   - `GEMINI_API_KEY`: a free key from Google AI Studio
   - `DATABASE_URL`: your PostgreSQL connection string
   - `SECRET_KEY`: a random string (generate one with `python -c "import secrets; print(secrets.token_hex(32))"`)
6. Run the app
   ```
   python app.py
   ```
7. Open http://127.0.0.1:5000

## Security notes

- Passwords are stored as hashes, never as plain text
- Secrets are kept in `.env`, which is not uploaded to GitHub
- AI output is sanitized before it is shown in the browser
- Every conversation is checked against its owner before it can be opened

## Planned improvements

- Forgot-password with email
- Rate limiting and CSRF protection
- Deployment with HTTPS

## Author

[SRI NISHA V N] - B.Tech AI & Data Science