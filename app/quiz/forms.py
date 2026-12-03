from flask_wtf import FlaskForm
from wtforms import StringField, IntegerField, SelectField, TextAreaField, SubmitField
from wtforms.validators import DataRequired, NumberRange, Length, Optional
from flask_babel import lazy_gettext as _l


class TeamCreateForm(FlaskForm):
    name = StringField(_l('Team Name'), validators=[DataRequired(), Length(min=2, max=64)])
    max_size = IntegerField(_l('Max Team Size'), default=4, validators=[DataRequired(), NumberRange(min=1, max=4)])
    submit = SubmitField(_l('Register Team'))


class ComplaintForm(FlaskForm):
    reason = SelectField(_l('Reason'), choices=[
        ('typo', _l('Typo / spelling mistake')),
        ('own_language', _l('I wrote it in my own language')),
        ('alternative_answer', _l('Another answer should also be accepted')),
        ('other', _l('Other')),
    ], validators=[DataRequired()])
    note = TextAreaField(_l('Explanation'), validators=[Optional(), Length(max=1000)])
    submit = SubmitField(_l('Submit Complaint'))
