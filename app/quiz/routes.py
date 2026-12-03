from datetime import datetime, timedelta

from flask import render_template, redirect, url_for, flash, request, session as flask_session
from flask_login import login_required, current_user
from flask_babel import _

from app.quiz import bp
from app.models import Event, Team, Question, Answer, User, QuestionGroup, QuizAttempt, QuizSession, EventRegistration
from app.quiz.forms import TeamCreateForm
from app.quiz.services import (
    AlreadyAnswered, get_quiz_for_event, get_or_create_session, get_or_create_attempt,
    register_user_for_event_quizzes, save_answer, trial_attempt, user_completed_event_quiz,
    user_completed_team_quiz_in_event, remaining_seconds, answers_for_user
)
from app import db


def _team_for_event(user, event):
    team = user.team
    if team and team.event_id == event.id:
        return team
    return None


def _quiz_info(user, event, quiz):
    attempt = trial_attempt(user, event, quiz) if user.is_authenticated else None
    registration = None
    session = None
    if user.is_authenticated:
        registration = EventRegistration.query.filter_by(user_id=user.id, quiz_id=quiz.id).first()
        if quiz.team_mode == 'team':
            team = _team_for_event(user, event)
            if team:
                session = QuizSession.query.filter_by(
                    team_id=team.id, event_id=event.id, quiz_id=quiz.id
                ).order_by(QuizSession.id.desc()).first()
    return {
        'quiz': quiz,
        'attempt': attempt,
        'registration': registration,
        'session': session,
        'completed': bool(attempt and attempt.is_completed),
        'needs_team': quiz.team_mode == 'team',
    }


@bp.route('/event/<int:event_id>')
def event_detail(event_id):
    event = Event.query.get_or_404(event_id)
    attempt = None
    quiz_infos = []
    if current_user.is_authenticated:
        attempt = QuizAttempt.query.filter_by(user_id=current_user.id, event_id=event_id).first()
        quiz_infos = [_quiz_info(current_user, event, quiz) for quiz in event.quiz_list]
    return render_template(
        'quiz/event_detail.html', event=event, attempt=attempt,
        quiz_infos=quiz_infos, now=datetime.now()
    )


@bp.route('/event/<int:event_id>/register')
@login_required
def register(event_id):
    event = Event.query.get_or_404(event_id)
    quiz = get_quiz_for_event(event, request.args.get('quiz_id'))
    if quiz is None:
        flash(_('Quiz not found for this event'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))
    if not event.is_active:
        flash(_('Event is not active'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))
    if user_completed_event_quiz(current_user, event, quiz):
        flash(_('You have already completed this quiz'))
        return redirect(url_for('quiz.quiz_results', event_id=event.id, quiz_id=quiz.id))

    team = _team_for_event(current_user, event)
    if quiz.team_mode == 'team' and team is None:
        flash(_('You must join or create a team first'))
        return redirect(url_for('quiz.create_team', event_id=event.id, quiz_id=quiz.id))

    if team is not None and len(team.members) > quiz.team_size:
        flash(_('Your team has more members than allowed for this quiz'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    register_user_for_event_quizzes(current_user, event, team)
    if quiz.team_mode == 'team':
        session = get_or_create_session(team, event, quiz)
        get_or_create_attempt(current_user, event, quiz, session)
    else:
        get_or_create_attempt(current_user, event, quiz)
    db.session.commit()
    flash(_('You are registered for the quiz'))
    return redirect(url_for('quiz.start_quiz', event_id=event.id, quiz_id=quiz.id))


@bp.route('/event/<int:event_id>/team/create', methods=['GET', 'POST'])
@login_required
def create_team(event_id):
    event = Event.query.get_or_404(event_id)
    quiz = get_quiz_for_event(event, request.args.get('quiz_id') or request.form.get('quiz_id'))
    if not event.is_active:
        flash(_('Event is not active'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    if quiz is None:
        flash(_('Quiz not found for this event'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))
    if quiz.team_mode == 'individual':
        flash(_('This quiz is played individually, no team is needed'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    if user_completed_event_quiz(current_user, event, quiz) or user_completed_team_quiz_in_event(current_user, event):
        flash(_('You have already completed this quiz, you cannot start again in a new team'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    if current_user.team_id:
        flash(_('You are already in a team. You must leave your current team first.'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    form = TeamCreateForm()
    form.max_size.data = min(form.max_size.data or quiz.team_size, quiz.team_size, 4)
    if form.validate_on_submit():
        existing_team = Team.query.filter_by(name=form.name.data, event_id=event_id).first()
        if existing_team:
            flash(_('A team with this name already exists for this event'))
            return render_template('quiz/create_team.html', form=form, event=event, quiz=quiz)

        max_size = min(form.max_size.data or quiz.team_size, quiz.team_size, 4)
        team = Team(
            name=form.name.data,
            max_size=max_size,
            event_id=event_id,
            captain_id=current_user.id
        )
        db.session.add(team)
        db.session.flush()  # Get team.id

        current_user.team_id = team.id
        register_user_for_event_quizzes(current_user, event, team)
        db.session.commit()
        flash(_('Team registered successfully! You are the team captain.'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    return render_template('quiz/create_team.html', form=form, event=event, quiz=quiz)


@bp.route('/team/invite/<token>')
def team_invite(token):
    team = Team.query.filter_by(invite_token=token).first_or_404()
    event = team.event
    quiz = event.primary_quiz

    if not event.is_active:
        flash(_('This event is no longer active.'))
        return redirect(url_for('main.index'))

    if not current_user.is_authenticated:
        flask_session['pending_invite_token'] = token
        flash(_('Please log in or register to join the team: %(team)s', team=team.name))
        return redirect(url_for('auth.login'))

    # User is logged in
    if current_user.team_id == team.id:
        flash(_('You are already a member of this team.'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    if current_user.team_id and current_user.team_id != team.id:
        flash(_('You are already in another team. You can only belong to one team at a time.'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    if user_completed_event_quiz(current_user, event, quiz) or user_completed_team_quiz_in_event(current_user, event):
        flash(_('You have already completed this quiz, you cannot join a new team'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    member_count = User.query.filter_by(team_id=team.id).count()
    if member_count >= team.max_size:
        flash(_('This team is already full.'))
        return redirect(url_for('quiz.event_detail', event_id=event.id))

    current_user.team_id = team.id
    register_user_for_event_quizzes(current_user, event, team)
    db.session.commit()
    flash(_('You have successfully joined %(team)s!', team=team.name))
    return redirect(url_for('quiz.event_detail', event_id=event.id))


@bp.route('/team/<int:team_id>/remove_member/<int:user_id>', methods=['POST'])
@login_required
def remove_member(team_id, user_id):
    team = Team.query.get_or_404(team_id)
    if team.captain_id != current_user.id and not current_user.is_admin:
        flash(_('Only the team captain can remove members.'))
        return redirect(url_for('quiz.event_detail', event_id=team.event_id))

    if user_id == team.captain_id:
        flash(_('The captain cannot be removed from the team. Use leave team instead.'))
        return redirect(url_for('quiz.event_detail', event_id=team.event_id))

    target_user = User.query.get_or_404(user_id)
    if target_user.team_id != team.id:
        flash(_('User is not in this team.'))
        return redirect(url_for('quiz.event_detail', event_id=team.event_id))

    target_user.team_id = None
    QuizSession.query.filter_by(team_id=team.id, active_writer_id=target_user.id).update(
        {'active_writer_id': None}, synchronize_session=False
    )
    db.session.commit()
    flash(_('Member %(username)s has been removed from the team.', username=target_user.username))
    return redirect(url_for('quiz.event_detail', event_id=team.event_id))


@bp.route('/team/<int:team_id>/regenerate_token', methods=['POST'])
@login_required
def regenerate_invite_token(team_id):
    team = Team.query.get_or_404(team_id)
    if team.captain_id != current_user.id and not current_user.is_admin:
        flash(_('Only the team captain can regenerate the invite link.'))
        return redirect(url_for('quiz.event_detail', event_id=team.event_id))

    team.generate_invite_token()
    db.session.commit()
    flash(_('Invite link has been regenerated.'))
    return redirect(url_for('quiz.event_detail', event_id=team.event_id))


@bp.route('/team/<int:team_id>/join', methods=['POST'])
@login_required
def join_team(team_id):
    team = Team.query.get_or_404(team_id)
    flash(_('Joining teams is only possible via captain invite link.'))
    return redirect(url_for('quiz.event_detail', event_id=team.event_id))


@bp.route('/team/<int:team_id>/leave', methods=['POST'])
@login_required
def leave_team(team_id):
    team = Team.query.get_or_404(team_id)
    event_id = team.event_id
    if current_user.team_id != team_id:
        flash(_('You are not in this team'))
        return redirect(url_for('quiz.event_detail', event_id=event_id))

    current_user.team_id = None
    QuizSession.query.filter_by(team_id=team_id, active_writer_id=current_user.id).update(
        {'active_writer_id': None}, synchronize_session=False
    )

    # If the user was captain:
    if team.captain_id == current_user.id:
        # Find another member
        remaining_member = User.query.filter_by(team_id=team.id).first()
        if remaining_member:
            team.captain_id = remaining_member.id
            flash(_('You left the team. Leadership has been transferred to %(user)s.', user=remaining_member.username))
        else:
            team.captain_id = None
            db.session.delete(team)
            flash(_('You left and dissolved the team.'))
    else:
        flash(_('Left team successfully'))

    db.session.commit()
    return redirect(url_for('quiz.event_detail', event_id=event_id))


@bp.route('/event/<int:event_id>/start')
@login_required
def start_quiz(event_id):
    event = Event.query.get_or_404(event_id)
    quiz = get_quiz_for_event(event, request.args.get('quiz_id'))
    if quiz is None:
        flash(_('Quiz not found for this event'))
        return redirect(url_for('quiz.event_detail', event_id=event_id))
    if not event.is_active:
        flash(_('Event is not active'))
        return redirect(url_for('quiz.event_detail', event_id=event_id))

    if user_completed_event_quiz(current_user, event, quiz):
        return redirect(url_for('quiz.quiz_results', event_id=event_id, quiz_id=quiz.id))

    session = None
    if quiz.team_mode == 'team':
        team = _team_for_event(current_user, event)
        if not team:
            flash(_('You must join a team first'))
            return redirect(url_for('quiz.event_detail', event_id=event_id))
        if len(team.members) > quiz.team_size:
            flash(_('Your team is bigger than the allowed team size for this quiz'))
            return redirect(url_for('quiz.event_detail', event_id=event_id))
        session = get_or_create_session(team, event, quiz)
        if session.is_completed:
            flash(_('Your team has already completed this quiz'))
            return redirect(url_for('quiz.quiz_results', event_id=event_id, quiz_id=quiz.id))
        attempt = get_or_create_attempt(current_user, event, quiz, session)
        timer_ends_at = session.timer_ends_at
    else:
        attempt = get_or_create_attempt(current_user, event, quiz)
        timer_ends_at = None
        if quiz.time_limit_minutes and attempt.started_at:
            timer_ends_at = attempt.started_at + timedelta(minutes=quiz.time_limit_minutes)

    if attempt.is_completed:
        return redirect(url_for('quiz.quiz_results', event_id=event_id, quiz_id=quiz.id))

    register_user_for_event_quizzes(current_user, event, _team_for_event(current_user, event))
    db.session.commit()

    can_write = True
    if session is not None:
        can_write = session.active_writer_id in (None, current_user.id)

    return render_template(
        'quiz/quiz.html', event=event, quiz=quiz, attempt=attempt,
        quiz_session=session, can_write=can_write,
        timer_ends_at=timer_ends_at,
        remaining_seconds=remaining_seconds(quiz, attempt.started_at, timer_ends_at)
    )


@bp.route('/event/<int:event_id>/results')
@login_required
def quiz_results(event_id):
    event = Event.query.get_or_404(event_id)
    quiz = get_quiz_for_event(event, request.args.get('quiz_id'))
    if quiz is None:
        flash(_('Quiz not found for this event'))
        return redirect(url_for('quiz.event_detail', event_id=event_id))
    attempt = trial_attempt(current_user, event, quiz)
    session = None
    if quiz.team_mode == 'team':
        team = _team_for_event(current_user, event)
        if team:
            session = QuizSession.query.filter_by(
                team_id=team.id, event_id=event.id, quiz_id=quiz.id
            ).order_by(QuizSession.id.desc()).first()
    return render_template('quiz/results.html', event=event, quiz=quiz, attempt=attempt, quiz_session=session)


@bp.route('/submit_answer', methods=['POST'])
@login_required
def submit_answer():
    """Legacy form endpoint. The dynamic frontend uses /api/quiz/save_answer."""
    question_id = request.form.get('question_id')
    selected_answer = request.form.get('answer')
    multiple = request.form.getlist('answer')

    question = Question.query.get_or_404(question_id)
    quiz = question.quiz

    session = None
    if quiz.team_mode == 'team' and current_user.team:
        session = QuizSession.query.filter_by(
            team_id=current_user.team.id,
            event_id=current_user.team.event_id,
            quiz_id=quiz.id
        ).order_by(QuizSession.id.desc()).first()

    if question.question_type == 'multiple_select' and multiple:
        selected_answer = multiple

    try:
        answer, _created, _delta = save_answer(current_user, question, selected_answer, session=session, allow_update=False)
        db.session.commit()
    except AlreadyAnswered:
        flash(_('You have already answered this question'))
        return redirect(request.referrer or url_for('main.index'))

    if quiz.instant_feedback:
        if question.requires_review:
            flash(_('Answer submitted! It will be reviewed manually.'))
        elif answer.is_correct:
            flash(_('Answer submitted! Correct'))
        else:
            flash(_('Answer submitted! Incorrect'))
    else:
        flash(_('Answer saved!'))

    return redirect(request.referrer or url_for('main.index'))
