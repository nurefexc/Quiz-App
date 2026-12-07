import secrets
from datetime import datetime
from app import db, login_manager
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash


# An event can contain more than one quiz. The legacy `Event.quiz_id` column is
# kept as the primary quiz so older parts of the application (and old databases)
# keep working.
event_quizzes = db.Table(
    'event_quizzes',
    db.Column('event_id', db.Integer, db.ForeignKey('event.id'), primary_key=True),
    db.Column('quiz_id', db.Integer, db.ForeignKey('quiz.id'), primary_key=True),
)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256))
    is_admin = db.Column(db.Boolean, default=False)
    # The first administrator (historically Csaba) may create further admins.
    is_superadmin = db.Column(db.Boolean, default=False)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_captain(self):
        if not self.team:
            return False
        return self.team.captain_id == self.id

    @property
    def can_manage_admins(self):
        return bool(self.is_admin and (self.is_superadmin or self.username.lower() == 'csaba'))

    def completed_quiz_ids_for_event(self, event_id):
        """Return quiz ids for this event where the user already finished."""
        rows = QuizAttempt.query.filter_by(
            user_id=self.id, event_id=event_id, is_completed=True
        ).all()
        return {row.quiz_id for row in rows if row.quiz_id is not None}


class Team(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), unique=True, nullable=False)
    max_size = db.Column(db.Integer, default=5)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id'), nullable=False)
    event = db.relationship('Event', backref='teams')
    score = db.Column(db.Integer, default=0)
    captain_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    captain = db.relationship('User', foreign_keys=[captain_id], backref='captained_teams')
    invite_token = db.Column(db.String(64), unique=True, index=True, default=lambda: secrets.token_urlsafe(16))
    members = db.relationship('User', foreign_keys=[User.team_id], backref='team')

    def generate_invite_token(self):
        self.invite_token = secrets.token_urlsafe(16)
        return self.invite_token


class Event(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    description = db.Column(db.Text)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    is_active = db.Column(db.Boolean, default=False)
    quiz_id = db.Column(db.Integer, db.ForeignKey('quiz.id'), nullable=False)
    quiz = db.relationship('Quiz', backref='events', foreign_keys=[quiz_id])
    quizzes = db.relationship(
        'Quiz', secondary=event_quizzes, backref='linked_events', lazy='select'
    )

    @property
    def quiz_list(self):
        """All quizzes assigned to the event, primary quiz first."""
        result = []
        if self.quiz:
            result.append(self.quiz)
        for quiz in self.quizzes:
            if quiz.id not in {q.id for q in result}:
                result.append(quiz)
        return result

    @property
    def primary_quiz(self):
        return self.quiz or (self.quizzes[0] if self.quizzes else None)

    def quiz_for(self, quiz_id=None):
        if quiz_id is None:
            return self.primary_quiz
        for quiz in self.quiz_list:
            if quiz.id == quiz_id:
                return quiz
        return None


class Quiz(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(128), nullable=False)
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.now)
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    owner = db.relationship('User', backref='owned_quizzes', foreign_keys=[owner_id])
    instant_feedback = db.Column(db.Boolean, default=False)
    show_score_at_end = db.Column(db.Boolean, default=True)
    show_correct_answers_at_end = db.Column(db.Boolean, default=True)
    # 'team' or 'individual'
    team_mode = db.Column(db.String(20), default='team')
    # Maximum number of players in a team (feedback asks for max 4).
    team_size = db.Column(db.Integer, default=4)
    # Quiz timer in minutes. NULL means no timer.
    time_limit_minutes = db.Column(db.Integer, nullable=True)
    # Block/question generation helper values.
    number_of_blocks = db.Column(db.Integer, default=0)
    questions_per_block = db.Column(db.Integer, default=0)
    allow_breaks = db.Column(db.Boolean, default=True)
    groups = db.relationship('QuestionGroup', backref='quiz', lazy='dynamic', cascade='all, delete-orphan', order_by='QuestionGroup.order')
    questions = db.relationship('Question', backref='quiz', lazy='dynamic', cascade='all, delete-orphan', order_by='Question.order')

    @property
    def is_individual(self):
        return self.team_mode == 'individual'


class QuestionGroup(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    quiz_id = db.Column(db.Integer, db.ForeignKey('quiz.id'), nullable=False)
    name = db.Column(db.String(128), nullable=False)
    description = db.Column(db.Text, nullable=True)
    order = db.Column(db.Integer, default=0)
    allow_backtrack = db.Column(db.Boolean, default=False)
    # If enabled, the quiz shows a break screen after this block.
    break_after = db.Column(db.Boolean, default=False)
    questions = db.relationship('Question', backref='group', lazy='dynamic', order_by='Question.order')


class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    quiz_id = db.Column(db.Integer, db.ForeignKey('quiz.id'), nullable=False)
    group_id = db.Column(db.Integer, db.ForeignKey('question_group.id'), nullable=True)
    question_text = db.Column(db.Text, nullable=False)
    # Free text is the default question type (feedback point 9).
    question_type = db.Column(db.String(20), default='free_text')  # 'multiple_choice', 'free_text', 'multiple_select'
    option_a = db.Column(db.String(256), nullable=True)
    option_b = db.Column(db.String(256), nullable=True)
    option_c = db.Column(db.String(256), nullable=True)
    option_d = db.Column(db.String(256), nullable=True)
    correct_answer = db.Column(db.Text, nullable=True)  # Can be 'a', 'b', 'c', 'd', or comma-separated for multiple
    correct_answers = db.Column(db.Text, nullable=True)  # JSON/Newline array of correct answers for free-text
    image_filename = db.Column(db.String(255), nullable=True)
    points = db.Column(db.Integer, default=1)
    order = db.Column(db.Integer, default=0)
    requires_review = db.Column(db.Boolean, default=False)  # Legacy flag, replaced by complaints


class QuizSession(db.Model):
    """A shared quiz session for a team. It makes collaborative playing and
    passing the writing rights between team members possible."""
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id'), nullable=False)
    quiz_id = db.Column(db.Integer, db.ForeignKey('quiz.id'), nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=True)
    active_writer_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    current_group_index = db.Column(db.Integer, default=0)
    highest_group_index = db.Column(db.Integer, default=0)
    timer_ends_at = db.Column(db.DateTime, nullable=True)
    is_completed = db.Column(db.Boolean, default=False)
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    event = db.relationship('Event', backref='quiz_sessions')
    quiz = db.relationship('Quiz', backref='quiz_sessions')
    team = db.relationship('Team', backref='quiz_sessions')
    active_writer = db.relationship('User', foreign_keys=[active_writer_id], backref='active_quiz_sessions')


class QuizAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id'), nullable=False)
    quiz_id = db.Column(db.Integer, db.ForeignKey('quiz.id'), nullable=True)
    session_id = db.Column(db.Integer, db.ForeignKey('quiz_session.id'), nullable=True)
    is_completed = db.Column(db.Boolean, default=False)
    completed_at = db.Column(db.DateTime, nullable=True)
    started_at = db.Column(db.DateTime, default=datetime.now)
    current_group_index = db.Column(db.Integer, default=0)
    highest_group_index = db.Column(db.Integer, default=0)
    user = db.relationship('User', backref='quiz_attempts')
    event = db.relationship('Event', backref='quiz_attempts')
    quiz = db.relationship('Quiz', backref='quiz_attempts')
    session = db.relationship('QuizSession', backref='attempts')


class Answer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('question.id'), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey('quiz_session.id'), nullable=True)
    selected_answer = db.Column(db.Text, nullable=True)  # Changed to Text to support free-text
    is_correct = db.Column(db.Boolean, default=False)
    points_earned = db.Column(db.Integer, default=0)
    timestamp = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    is_reviewed = db.Column(db.Boolean, default=False)  # For manual review / complaint resolution
    review_comment = db.Column(db.Text, nullable=True)  # Admin comment on review
    user = db.relationship('User', backref='answers')
    question = db.relationship('Question', backref='answers')
    session = db.relationship('QuizSession', backref='answers')


class Complaint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    answer_id = db.Column(db.Integer, db.ForeignKey('answer.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    quiz_id = db.Column(db.Integer, db.ForeignKey('quiz.id'), nullable=False)
    group_id = db.Column(db.Integer, db.ForeignKey('question_group.id'), nullable=True)
    reason = db.Column(db.String(50), nullable=False)  # typo, own_language, alternative_answer, other
    note = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default='pending')  # pending, accepted, rejected
    admin_comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    resolved_at = db.Column(db.DateTime, nullable=True)
    resolved_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    answer = db.relationship('Answer', backref='complaints')
    user = db.relationship('User', foreign_keys=[user_id], backref='complaints')
    quiz = db.relationship('Quiz', backref='complaints')
    group = db.relationship('QuestionGroup', backref='complaints')
    resolved_by = db.relationship('User', foreign_keys=[resolved_by_id])


class EventRegistration(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id'), nullable=False)
    quiz_id = db.Column(db.Integer, db.ForeignKey('quiz.id'), nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    user = db.relationship('User', backref='event_registrations')
    event = db.relationship('Event', backref='registrations')
    quiz = db.relationship('Quiz', backref='registrations')
    team = db.relationship('Team', backref='registrations')
    __table_args__ = (db.UniqueConstraint('user_id', 'quiz_id', name='uq_registration_user_quiz'),)
