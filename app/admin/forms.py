from flask_wtf import FlaskForm
from wtforms import (
    StringField, TextAreaField, DateTimeLocalField, IntegerField, SelectField,
    SelectMultipleField, SubmitField, BooleanField, PasswordField, FileField
)
from wtforms.validators import DataRequired, Optional, NumberRange, Length, EqualTo, Email
from flask_babel import lazy_gettext as _l


class QuizForm(FlaskForm):
    title = StringField(_l('Title'), validators=[DataRequired()])
    description = TextAreaField(_l('Description'))
    instant_feedback = BooleanField(_l('Instant feedback on answers'), default=False)
    show_score_at_end = BooleanField(_l('Show score at quiz end'), default=True)
    show_correct_answers_at_end = BooleanField(_l('Show correct answers at quiz end'), default=True)
    team_mode = SelectField(_l('Participation mode'), choices=[
        ('team', _l('Team (max 4 players)')),
        ('individual', _l('Individual')),
    ], default='team', validators=[DataRequired()])
    team_size = IntegerField(_l('Team size'), default=4, validators=[Optional(), NumberRange(min=1, max=4)])
    time_limit_minutes = IntegerField(_l('Time limit (minutes)'), validators=[Optional(), NumberRange(min=1, max=1440)])
    number_of_blocks = IntegerField(_l('Number of blocks'), default=0, validators=[Optional(), NumberRange(min=0, max=100)])
    questions_per_block = IntegerField(_l('Questions per block'), default=0, validators=[Optional(), NumberRange(min=0, max=100)])
    allow_breaks = BooleanField(_l('Allow a break between blocks'), default=True)
    submit = SubmitField(_l('Save Quiz'))


class QuestionGroupForm(FlaskForm):
    name = StringField(_l('Block Name'), validators=[DataRequired()])
    description = TextAreaField(_l('Description'), validators=[Optional()])
    allow_backtrack = BooleanField(_l('Allow returning to previous block'), default=False)
    break_after = BooleanField(_l('Show a break after this block'), default=False)
    submit = SubmitField(_l('Save Block'))


class QuestionForm(FlaskForm):
    group_id = SelectField(_l('Question Block / Page'), coerce=int, validators=[Optional()])
    question_text = TextAreaField(_l('Question'), validators=[DataRequired()])
    question_type = SelectField(_l('Question Type'), choices=[
        ('free_text', _l('Free Text')),
        ('multiple_choice', _l('Multiple Choice')),
        ('multiple_select', _l('Multiple Select'))
    ], default='free_text', validators=[DataRequired()])
    option_a = StringField(_l('Option A'), validators=[Optional()])
    option_b = StringField(_l('Option B'), validators=[Optional()])
    option_c = StringField(_l('Option C'), validators=[Optional()])
    option_d = StringField(_l('Option D'), validators=[Optional()])
    correct_answer = StringField(_l('Correct Answer (a,b,c,d or comma-separated)'), validators=[Optional()])
    correct_answers = TextAreaField(_l('Correct Answers (one per line for free-text)'), validators=[Optional()])
    points = IntegerField(_l('Points'), default=1, validators=[DataRequired(), NumberRange(min=0, max=1000)])
    requires_review = BooleanField(_l('Requires Manual Review (legacy)'), default=False)
    question_image = FileField(_l('Question image (optional)'), validators=[Optional()])
    remove_image = BooleanField(_l('Remove current image'), default=False)
    submit = SubmitField(_l('Save Question'))


class EventForm(FlaskForm):
    name = StringField(_l('Event Name'), validators=[DataRequired()])
    description = TextAreaField(_l('Description'))
    start_time = DateTimeLocalField(_l('Start Time'), format='%Y-%m-%dT%H:%M', validators=[DataRequired()])
    end_time = DateTimeLocalField(_l('End Time'), format='%Y-%m-%dT%H:%M', validators=[DataRequired()])
    quiz_ids = SelectMultipleField(_l('Quizzes'), coerce=int, validators=[DataRequired()])
    is_active = BooleanField(_l('Active'), default=False)
    submit = SubmitField(_l('Save Event'))


class TeamForm(FlaskForm):
    name = StringField(_l('Team Name'), validators=[DataRequired()])
    max_size = IntegerField(_l('Max Team Size'), default=4, validators=[DataRequired(), NumberRange(min=1, max=4)])
    event_id = SelectField(_l('Event'), coerce=int, validators=[DataRequired()])
    submit = SubmitField(_l('Create Team'))


class AdminForm(FlaskForm):
    username = StringField(_l('Username'), validators=[DataRequired(), Length(min=3, max=64)])
    email = StringField(_l('Email'), validators=[DataRequired(), Email()])
    password = PasswordField(_l('Password'), validators=[DataRequired(), Length(min=6)])
    password2 = PasswordField(_l('Repeat Password'), validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField(_l('Create Admin'))
