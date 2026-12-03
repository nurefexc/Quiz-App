# Quiz Website - Flask Application

A multi-language quiz website with admin interface, built with Flask.

## Features

- **Multi-language support**: English and Hungarian (easily extensible for more languages)
- **Admin interface**: Create and manage quizzes, events, teams and complaints
- **Multiple admins**: The first (super) administrator can create further administrators
- **Multi-quiz events**: Assign one or more quizzes to an event, with searchable multi-select and creation dates
- **Editable events**: Edit inactive events, change their status and delete them
- **Flexible participation**: Individual quizzes and team quizzes with a maximum of 4 players
- **Blocks & generation**: Configure the number of blocks and questions per block, generate editable questions, and add optional breaks between blocks
- **Quiz timer**: Optional countdown displayed in the top-right corner; answers are saved automatically when time runs out
- **Collaborative teams**: All team members join the same session and can pass the writing rights around
- **Continuous saving**: Answers are saved while typing/selecting, with no separate submit step
- **Complaints**: Players can contest free-text answers (typo, own language, alternative answer, other); complaints are routed to the quiz owner
- **Docker support**: Easy deployment with Docker Compose

## Project Structure

```
FlaskProject/
├── app/
│   ├── __init__.py          # App factory
│   ├── models.py            # Database models
│   ├── main/                # Main routes
│   ├── auth/                # Authentication routes
│   ├── admin/               # Admin interface
│   ├── quiz/                # Quiz functionality
│   └── templates/           # HTML templates
├── config.py                # Configuration
├── requirements.txt         # Python dependencies
├── Dockerfile               # Docker image
├── docker-compose.yml      # Docker Compose configuration
└── run.py                   # Application entry point
```

## Setup Instructions

### Local Development

1. **Clone the repository**
   ```bash
   cd FlaskProject
   ```

2. **Create a virtual environment**
   ```bash
   python3 -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set up environment variables**
   ```bash
   cp .env.example .env
   # Edit .env and set your SECRET_KEY
   ```

5. **Compile translations**
   ```bash
   pybabel compile -d app/translations
   ```

6. **Create an admin user**
   Run Python and execute:
   ```python
   from app import create_app, db
   from app.models import User

   app = create_app()
   with app.app_context():
       admin = User(username='admin', email='admin@example.com', is_admin=True)
       admin.set_password('your-password')
       db.session.add(admin)
       db.session.commit()
   ```

7. **Run the application**
   ```bash
   python run.py
   ```

   The app will be available at `http://localhost:5000`

### Docker Deployment

1. **Build and run with Docker Compose (Demo Mode)**
   ```bash
   docker-compose up --build
   ```

   By default, this runs in **demo mode** which automatically loads sample data including:
   - Admin user (username: `admin`, password: `admin123`)
   - 5 regular users (username: `user1`-`user5`, password: `user123`)
   - A sample quiz with 5 questions
   - An active event
   - 3 teams with users assigned

   The app will be available at `http://localhost:5000`

2. **Run without demo mode (clean installation)**
   ```bash
   DEMO_MODE=false docker-compose up --build
   ```

3. **Create an admin user (if not using demo mode)**
   ```bash
   docker-compose exec web python
   ```
   Then run:
   ```python
   from app import create_app, db
   from app.models import User

   app = create_app()
   with app.app_context():
       admin = User(username='admin', email='admin@example.com', is_admin=True)
       admin.set_password('your-password')
       db.session.add(admin)
       db.session.commit()
   ```

## Usage

### For Admin Users

1. Log in with admin credentials
2. Go to the **Admin** dashboard
3. **Create a Quiz**: Set the title, participation mode (individual/team), team size (max 4), optional timer, and block/question generation values
4. **Generate Blocks & Questions**: Use **Generate** on the quiz editor, then edit the generated free-text questions
5. **Add Questions**: Add multiple choice, multi-select or free-text questions with points and correct answers
6. **Create an Event**: Schedule a quiz event, pick one or more quizzes (searchable), and set its status
7. **Edit Events**: Inactive events remain editable; their status can be toggled and they can be deleted from the dashboard
8. **Manage Complaints**: Complaints for your quizzes appear on the dashboard and the Complaints page
9. **Manage Administrators**: The first administrator can create or revoke other administrators

### For Regular Users

1. Register an account
2. Browse active events on the home page
3. Register for an individual quiz, or create/join a team for a team quiz (max 4 players)
4. Start the quiz when the event is active
5. Answers save automatically while you type or select; the timer completes the quiz when time runs out
6. Team members share the same session and can pass the writing rights
7. After completion, review your results and submit a complaint for a free-text answer if needed

## Adding New Languages

1. Extract translatable strings:
   ```bash
   pybabel extract -F babel.cfg -o messages.pot .
   ```

2. Create a new translation catalog:
   ```bash
   pybabel init -i messages.pot -d app/translations -l <language_code>
   ```

3. Edit the translation file in `app/translations/<language_code>/LC_MESSAGES/messages.po`

4. Compile the translations:
   ```bash
   pybabel compile -d app/translations
   ```

## Database Models

- **User**: User accounts with admin/superadmin flags and team membership
- **Quiz**: Quiz settings (participation mode, team size, timer, blocks) and ownership
- **QuestionGroup**: Blocks/pages of questions with optional break and backtracking settings
- **Question**: Multiple choice, multi-select or free-text questions with options and points
- **Event**: Scheduled events linked to one or more quizzes
- **Team**: Teams with member limits (max 4) and scores
- **QuizSession**: Shared team session with the active writer and timer
- **QuizAttempt**: Per-user progress and completion state for a quiz
- **Answer**: Continuously saved answers with grading and review state
- **Complaint**: Player complaints about free-text answers, routed to the quiz owner
- **EventRegistration**: Registration of a user for an event quiz

## Database Upgrades

The application uses a lightweight schema upgrader (`_ensure_schema()` in
`app/__init__.py`) at startup. It adds new columns to existing SQLite/PostgreSQL
databases without dropping data. New tables are created by `db.create_all()`.

## Configuration

Edit `config.py` to customize:
- `SECRET_KEY`: Application secret key
- `DATABASE_URL`: Database connection string
- `LANGUAGES`: Available languages
- `BABEL_DEFAULT_LOCALE`: Default language

## Security Notes

- Change the `SECRET_KEY` in production
- Use a production database (PostgreSQL recommended)
- Enable HTTPS in production
- Review and update dependencies regularly

## License

This project is provided as-is for educational purposes.
