import os
from flask import Flask, request, session, current_app
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_babel import Babel, lazy_gettext as _l
from config import Config

db = SQLAlchemy()
login_manager = LoginManager()
babel = Babel()

def get_locale():
    from flask import request, session, current_app
    if 'language' in session and session['language'] in current_app.config['LANGUAGES']:
        return session['language']
    return request.accept_languages.best_match(current_app.config['LANGUAGES']) or 'en'

def _ensure_schema():
    """Small, dependency-free schema upgrader.

    The project historically relied on ``db.create_all()`` only, which does not
    add columns to existing tables. These ALTER statements keep older local
    databases usable after the feedback changes.
    """
    from sqlalchemy import inspect, text
    from app.models import User, Quiz, Event, QuizAttempt, event_quizzes

    inspector = inspect(db.engine)
    is_sqlite = db.engine.dialect.name == 'sqlite'
    boolean_true = '1' if is_sqlite else 'TRUE'
    boolean_false = '0' if is_sqlite else 'FALSE'
    datetime_type = 'DATETIME' if is_sqlite else 'TIMESTAMP'

    additions = {
        'user': {
            'is_superadmin': f'BOOLEAN DEFAULT {boolean_false}',
        },
        'quiz': {
            'created_at': datetime_type,
            'owner_id': 'INTEGER',
            'team_mode': "VARCHAR(20) DEFAULT 'team'",
            'team_size': 'INTEGER DEFAULT 4',
            'time_limit_minutes': 'INTEGER',
            'number_of_blocks': 'INTEGER DEFAULT 0',
            'questions_per_block': 'INTEGER DEFAULT 0',
            'allow_breaks': f'BOOLEAN DEFAULT {boolean_true}',
        },
        'question_group': {
            'break_after': f'BOOLEAN DEFAULT {boolean_false}',
        },
        'question': {
            'image_filename': 'VARCHAR(255)',
        },
        'quiz_attempt': {
            'quiz_id': 'INTEGER',
            'session_id': 'INTEGER',
            'started_at': datetime_type,
        },
        'answer': {
            'session_id': 'INTEGER',
            'updated_at': datetime_type,
        },
    }

    existing_tables = set(inspector.get_table_names())
    with db.engine.begin() as connection:
        for table, columns in additions.items():
            if table not in existing_tables:
                continue
            existing_columns = {col['name'] for col in inspector.get_columns(table)}
            for column, ddl in columns.items():
                if column not in existing_columns:
                    connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {ddl}'))

    # Backfill data introduced by the feedback round.
    now = __import__('datetime').datetime.now()
    for event in Event.query.all():
        if event.quiz_id:
            if event.quiz_id not in {q.id for q in event.quizzes}:
                event.quizzes.append(event.quiz)
        if not event.quizzes:
            event.quizzes.append(event.quiz)

    owner = User.query.filter_by(is_admin=True).order_by(User.id).first()
    if owner and not User.query.filter_by(is_superadmin=True).first():
        owner.is_superadmin = True

    for quiz in Quiz.query.all():
        if quiz.owner_id is None and owner:
            quiz.owner_id = owner.id
        if quiz.created_at is None:
            quiz.created_at = now
        if quiz.team_mode is None:
            quiz.team_mode = 'team'
        if quiz.team_size is None:
            quiz.team_size = 4
        if quiz.allow_breaks is None:
            quiz.allow_breaks = True

    for attempt in QuizAttempt.query.all():
        if attempt.quiz_id is None and attempt.event and attempt.event.quiz_id:
            attempt.quiz_id = attempt.event.quiz_id
        if attempt.started_at is None:
            attempt.started_at = attempt.completed_at or now

    db.session.commit()


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    if app.config.get('MAX_CONTENT_LENGTH') is None:
        app.config['MAX_CONTENT_LENGTH'] = 6 * 1024 * 1024

    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = _l('Please log in to access this page.')
    from app.models import User

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    babel.init_app(app, locale_selector=get_locale)

    from app.main import bp as main_bp
    app.register_blueprint(main_bp)

    from app.auth import bp as auth_bp
    app.register_blueprint(auth_bp, url_prefix='/auth')

    from app.admin import bp as admin_bp
    app.register_blueprint(admin_bp, url_prefix='/admin')

    from app.quiz import bp as quiz_bp
    app.register_blueprint(quiz_bp, url_prefix='/quiz')

    from app.api import bp as api_bp
    app.register_blueprint(api_bp, url_prefix='/api')

    with app.app_context():
        db.create_all()
        try:
            _ensure_schema()
        except Exception as exc:  # Never prevent the app from booting
            app.logger.warning('Schema upgrade skipped: %s', exc)

    return app
