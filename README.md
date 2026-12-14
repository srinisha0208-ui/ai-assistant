# AI Assistant

A AI Powered chatbot web application where users can register, log in, and chat with an AI assistant powered by Google Gemini. Users can manage multiple private conversations, which are securely stored in a PostgreSQL database.

**Live Application:** https://sri-nisha.onrender.com
## Features

- User registration and login with hashed passwords
- Google Sign-In authentication
- Session-based authentication using Flask-Login
- Multiple conversations per user, with a sidebar to switch and delete chats
- AI replies streamed word by word using the Google Gemini API
- Markdown and code-block rendering, sanitized with DOMPurify
- Per-user data isolation: every query is filtered by the logged-in user
- Persistent conversation and message history
- Cloud deployment using Render

## Tech Stack

- **Backend:** Python, Flask, Flask-Login, Flask-SQLAlchemy
- **Database:** PostgreSQL (hosted on Supabase)
- **AI:** Google Gemini API (google-genai)
- **Authentication:** Flask-Login, Google OAuth
- **Frontend:** HTML, CSS, JavaScript, marked.js, DOMPurify
- **Version Control:** Git and GitHub
- **Deployment:** Render

## Database Design

- `users`: id, email, password_hash, created_at, updated_at
- `conversations`: id, user_id, title, created_at, updated_at
- `messages`: id, user_id, conversation_id, role, content, created_at

One user has many conversations, and one conversation has many messages.

## How to Run Locally

1. Clone the repository:

   ```bash
   git clone https://github.com/srinisha0208-ui/ai-assistant.git
   cd ai-assistant
   ```

2. Create and activate a virtual environment:

   ```bash
   python -m venv venv
   venv\Scripts\activate
   ```

3. Install the packages:

   ```bash
   pip install -r requirements.txt
   ```

4. Configure your environment variables by copying `.env.example` to `.env` and filling in the required values:

   - `GEMINI_API_KEY`: Google Gemini API key
   - `DATABASE_URL`: PostgreSQL connection string
   - `SECRET_KEY`: A secure random string
   - Google OAuth credentials: Configure the credentials required by your Google Sign-In implementation.

5. Run the application:

   ```bash
   python app.py
   ```

6. Open your browser:

   http://127.0.0.1:5000

## Deployment

The application is deployed on **Render**, with **Supabase PostgreSQL** used for cloud database hosting.

Live URL: https://sri-nisha.onrender.com

## Security Notes

- Passwords are stored as hashes, never as plain text.
- Application secrets and API keys are stored in environment variables and are not uploaded to GitHub.
- AI-generated output is sanitized before being displayed in the browser.
- Every conversation is checked against its owner before it can be accessed.
- Google Sign-In uses OAuth authentication.

## Planned Improvements

- Forgot-password functionality with email
- Rate limiting and CSRF protection
- Additional security enhancements

## Author

**Sri Nisha V N**

B.Tech – Artificial Intelligence and Data Science

Panimalar Engineering College

- GitHub: https://github.com/srinisha0208-ui
- LinkedIn: https://www.linkedin.com/in/srinisha-v-n-90ab44407
