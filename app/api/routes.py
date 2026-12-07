from datetime import datetime, timedelta

from flask import jsonify, request, url_for
from flask_login import current_user, login_required
from flask_babel import _

from app.api import bp
from app import db
from app.models import (
    Event, Quiz, QuestionGroup, Question, Answer, QuizAttempt, QuizSession,
    Team, User, Complaint, EventRegistration
)
from app.quiz.services import (
    AlreadyAnswered, get_quiz_for_event, get_or_create_session, get_or_create_attempt,
    save_answer, trial_attempt, remaining_seconds, session_answers, answers_for_user,
    register_user_for_event_quizzes
)

COMPLAINT_REASONS = {'typo', 'own_language', 'alternative_answer', 'other'}


def _team_for_event(event):
    team = current_user.team
    if team and team.event_id == event.id:
        return team
    return None


def _session_for(event, quiz):
    if quiz.team_mode != 'team':
        return None
    team = _team_for_event(event)
    if not team:
        return None
    return QuizSession.query.filter_by(
        team_id=team.id, event_id=event.id, quiz_id=quiz.id
    ).order_by(QuizSession.id.desc()).first()


def _complete_session(session):
    now = datetime.now()
    session.is_completed = True
    session.completed_at = now
    for attempt in QuizAttempt.query.filter_by(session_id=session.id).all():
        attempt.is_completed = True
        attempt.completed_at = now


def _complete_attempt(attempt):
    attempt.is_completed = True
    attempt.completed_at = datetime.now()


def _context(event_id):
    event = Event.query.get_or_404(event_id)
    quiz = get_quiz_for_event(event, request.args.get('quiz_id') or (request.get_json(silent=True) or {}).get('quiz_id'))
    return event, quiz


@bp.route('/events/<int:event_id>/quiz', methods=['GET'])
@login_required
def get_quiz_data(event_id):
    """Retrieve full quiz structure, groups, questions, settings and progress."""
    event = Event.query.get_or_404(event_id)
    quiz = get_quiz_for_event(event, request.args.get('quiz_id'))
    if quiz is None:
        return jsonify({'error': _('Quiz not found for this event')}), 404

    if not event.is_active:
        return jsonify({'error': _('Event is not active')}), 400

    team = _team_for_event(event)
    if quiz.team_mode == 'team' and not team:
        return jsonify({'error': _('You must join a team first')}), 400

    if quiz.team_mode == 'team' and team and len(team.members) > quiz.team_size:
        return jsonify({'error': _('Your team is bigger than the allowed team size')}), 400

    session = _session_for(event, quiz)
    if quiz.team_mode == 'team':
        if session is None and team:
            session = get_or_create_session(team, event, quiz)
        attempt = get_or_create_attempt(current_user, event, quiz, session)
        timer_ends_at = session.timer_ends_at if session else None
    else:
        attempt = get_or_create_attempt(current_user, event, quiz)
        timer_ends_at = None
        if quiz.time_limit_minutes and attempt.started_at:
            timer_ends_at = attempt.started_at + timedelta(minutes=quiz.time_limit_minutes)

    seconds_left = remaining_seconds(quiz, attempt.started_at, timer_ends_at)

    # Expired quiz is saved/completed automatically (feedback point 16).
    if seconds_left == 0 and not attempt.is_completed:
        if session is not None:
            _complete_session(session)
        else:
            _complete_attempt(attempt)
        db.session.commit()

    register_user_for_event_quizzes(current_user, event, team)

    groups = QuestionGroup.query.filter_by(quiz_id=quiz.id).order_by(QuestionGroup.order).all()
    all_questions = Question.query.filter_by(quiz_id=quiz.id).order_by(Question.order).all()

    if not groups:
        group_list = [{
            'id': None, 'name': _('Questions'), 'description': '', 'order': 0,
            'allow_backtrack': True, 'break_after': False, 'questions': []
        }]
    else:
        group_list = [{
            'id': g.id,
            'name': g.name,
            'description': g.description or '',
            'order': g.order,
            'allow_backtrack': g.allow_backtrack,
            'break_after': bool(g.break_after and quiz.allow_breaks),
            'questions': []
        } for g in groups]

    group_map = {g['id']: g for g in group_list if isinstance(g['id'], int)}
    ungrouped = []

    if session is not None:
        user_answers = {a.question_id: a for a in session_answers(session)}
    else:
        question_ids = {q.id for q in all_questions}
        user_answers = {
            a.question_id: a for a in Answer.query.filter(
                Answer.user_id == current_user.id, Answer.session_id.is_(None)
            ).all() if a.question_id in question_ids
        }

    for q in all_questions:
        ans = user_answers.get(q.id)
        q_data = {
            'id': q.id,
            'group_id': q.group_id,
            'question_text': q.question_text,
            'image_url': url_for('static', filename=f'uploads/questions/{q.image_filename}') if q.image_filename else None,
            'question_type': q.question_type,
            'option_a': q.option_a,
            'option_b': q.option_b,
            'option_c': q.option_c,
            'option_d': q.option_d,
            'points': q.points,
            'order': q.order,
            'requires_review': q.requires_review,
            'answered': ans is not None,
            'user_answer': ans.selected_answer if ans else None,
            'answer_id': ans.id if ans else None,
            'complaint_allowed': bool(ans and q.question_type == 'free_text' and not ans.is_correct),
            'complaint_status': ans.complaints[-1].status if ans and ans.complaints else None,
        }

        if ans and quiz.instant_feedback:
            q_data['is_correct'] = ans.is_correct
            q_data['points_earned'] = ans.points_earned
            q_data['is_reviewed'] = ans.is_reviewed

        if q.group_id is not None and q.group_id in group_map:
            group_map[q.group_id]['questions'].append(q_data)
        elif group_list and group_list[0]['id'] is None:
            group_list[0]['questions'].append(q_data)
        else:
            ungrouped.append(q_data)

    if ungrouped:
        if group_list and group_list[0]['id'] is None:
            group_list[0]['questions'].extend(ungrouped)
        else:
            group_list.append({
                'id': -1, 'name': _('General Questions'), 'description': '',
                'order': 999, 'allow_backtrack': True, 'break_after': False,
                'questions': ungrouped
            })

    group_list = [g for g in group_list if len(g['questions']) > 0]
    if not group_list:
        group_list = [{
            'id': None, 'name': _('Questions'), 'description': '', 'order': 0,
            'allow_backtrack': True, 'break_after': False, 'questions': []
        }]

    if session is not None and session.is_completed:
        attempt.is_completed = True
        attempt.completed_at = session.completed_at
    db.session.commit()

    can_write = True
    writer = None
    members = []
    if session is not None:
        can_write = session.active_writer_id in (None, current_user.id)
        writer = session.active_writer
        if team:
            members = [{'id': m.id, 'username': m.username, 'is_writer': m.id == session.active_writer_id} for m in team.members]

    return jsonify({
        'quiz': {
            'id': quiz.id,
            'title': quiz.title,
            'description': quiz.description or '',
            'instant_feedback': quiz.instant_feedback,
            'show_score_at_end': quiz.show_score_at_end,
            'show_correct_answers_at_end': quiz.show_correct_answers_at_end,
            'team_mode': quiz.team_mode,
            'team_size': quiz.team_size,
            'time_limit_minutes': quiz.time_limit_minutes,
            'allow_breaks': quiz.allow_breaks,
            'can_write': can_write,
        },
        'event': {
            'id': event.id,
            'name': event.name,
            'description': event.description or '',
            'start_time': event.start_time.isoformat(),
            'end_time': event.end_time.isoformat(),
            'is_active': event.is_active,
        },
        'team': {
            'id': team.id if team else None,
            'name': team.name if team else '',
            'score': team.score if team else 0,
        },
        'session': {
            'id': session.id if session else None,
            'active_writer_id': session.active_writer_id if session else None,
            'active_writer_name': writer.username if writer else None,
            'current_group_index': session.current_group_index if session else 0,
            'is_completed': session.is_completed if session else False,
            'members': members,
        },
        'timer': {
            'time_limit_seconds': (quiz.time_limit_minutes or 0) * 60 if quiz.time_limit_minutes else None,
            'remaining_seconds': seconds_left,
            'ends_at': timer_ends_at.isoformat() if timer_ends_at else None,
        },
        'attempt': {
            'is_completed': attempt.is_completed,
            'completed_at': attempt.completed_at.isoformat() if attempt.completed_at else None,
            'current_group_index': session.current_group_index if session else attempt.current_group_index,
            'highest_group_index': session.highest_group_index if session else attempt.highest_group_index,
        },
        'groups': group_list,
        'total_questions': len(all_questions),
        'answered_count': len([q for q in all_questions if q.id in user_answers]),
        'current_user_id': current_user.id,
    })


@bp.route('/quiz/save_answer', methods=['POST'])
@login_required
def auto_save_answer():
    """Upsert an answer. Called continuously while the user types/selects."""
    data = request.get_json(silent=True) or request.form
    question_id = data.get('question_id')
    selected_answer = data.get('answer')
    quiz_id = data.get('quiz_id')

    if not question_id:
        return jsonify({'error': _('Question ID is required')}), 400

    question = Question.query.get_or_404(question_id)
    quiz = question.quiz
    if quiz_id:
        try:
            if int(quiz_id) != quiz.id:
                return jsonify({'error': _('Question does not belong to this quiz')}), 400
        except (TypeError, ValueError):
            return jsonify({'error': _('Invalid quiz')}), 400

    event = None
    event_id = data.get('event_id')
    if event_id:
        try:
            event = Event.query.get(int(event_id))
        except (TypeError, ValueError):
            event = None
        if event is not None and event.quiz_for(quiz.id) is None:
            event = None
    if event is None:
        event = Event.query.filter(Event.quizzes.any(id=quiz.id)).first() or Event.query.filter_by(quiz_id=quiz.id).first()

    session = _session_for(event, quiz) if event and quiz.team_mode == 'team' else None
    if quiz.team_mode == 'team':
        if session is None:
            return jsonify({'error': _('You must join a team first')}), 400
        if session.active_writer_id not in (None, current_user.id):
            return jsonify({'error': _('Only the member with writing rights can answer')}), 403
        seconds_left = remaining_seconds(quiz, None, session.timer_ends_at)
        if seconds_left == 0 and not session.is_completed:
            _complete_session(session)
            db.session.commit()
            return jsonify({'error': _('Time is up'), 'expired': True}), 400
    else:
        attempt = trial_attempt(current_user, event, quiz) if event else None
        if attempt and attempt.is_completed:
            return jsonify({'error': _('Quiz already completed')}), 400
        if attempt is not None:
            seconds_left = remaining_seconds(quiz, attempt.started_at)
            if seconds_left == 0 and not attempt.is_completed:
                _complete_attempt(attempt)
                db.session.commit()
                return jsonify({'error': _('Time is up'), 'expired': True}), 400

    try:
        answer, created, delta = save_answer(
            current_user, question, selected_answer, session=session, allow_update=True
        )
        db.session.commit()
    except Exception as exc:  # pragma: no cover - defensive
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400

    resp = {
        'success': True,
        'saved': True,
        'question_id': question.id,
        'answer_id': answer.id,
        'user_answer': answer.selected_answer,
        'team_score': session.team.score if session and session.team else (current_user.team.score if current_user.team else 0),
        'created': created,
    }
    resp['complaint_allowed'] = bool(question.question_type == 'free_text' and not answer.is_correct)
    resp['complaint_status'] = answer.complaints[-1].status if answer.complaints else None
    if quiz.instant_feedback:
        resp['is_correct'] = answer.is_correct
        resp['points_earned'] = answer.points_earned
        resp['requires_review'] = question.requires_review
    return jsonify(resp)


@bp.route('/quiz/submit_answer', methods=['POST'])
@login_required
def submit_answer():
    """Legacy submit endpoint (kept for backwards compatibility)."""
    data = request.get_json() or request.form
    question_id = data.get('question_id')
    selected_answer = data.get('answer')

    if not question_id:
        return jsonify({'error': _('Question ID is required')}), 400

    question = Question.query.get_or_404(question_id)
    quiz = question.quiz
    event = Event.query.filter(Event.quizzes.any(id=quiz.id)).first() or Event.query.filter_by(quiz_id=quiz.id).first()
    session = _session_for(event, quiz) if event and quiz.team_mode == 'team' else None

    try:
        answer, _created, _delta = save_answer(
            current_user, question, selected_answer, session=session, allow_update=False
        )
        db.session.commit()
    except AlreadyAnswered:
        return jsonify({'error': _('You have already answered this question'), 'already_answered': True}), 400

    resp = {
        'success': True,
        'question_id': question.id,
        'answer_id': answer.id,
        'user_answer': answer.selected_answer,
        'team_score': session.team.score if session and session.team else (current_user.team.score if current_user.team else 0)
    }
    if quiz.instant_feedback:
        resp['is_correct'] = answer.is_correct
        resp['points_earned'] = answer.points_earned
        resp['requires_review'] = question.requires_review
        resp['message'] = _('Correct!') if answer.is_correct else (
            _('Answer submitted! It will be reviewed manually.') if question.requires_review else _('Incorrect!')
        )
    else:
        resp['message'] = _('Answer saved!')
    return jsonify(resp)


@bp.route('/answers/<int:answer_id>/complaint', methods=['POST'])
@login_required
def submit_complaint(answer_id):
    answer = Answer.query.get_or_404(answer_id)
    question = answer.question
    quiz = question.quiz
    event = Event.query.filter(Event.quizzes.any(id=quiz.id)).first() or Event.query.filter_by(quiz_id=quiz.id).first()
    session = _session_for(event, quiz) if event and quiz.team_mode == 'team' else None

    # Only the answer owner or a member of the same team session can complain.
    allowed = answer.user_id == current_user.id
    if session is not None and answer.session_id == session.id:
        allowed = True
    if not allowed:
        return jsonify({'error': _('You cannot submit a complaint for this answer')}), 403

    if answer.is_correct:
        return jsonify({'error': _('The answer is already correct')}), 400

    data = request.get_json(silent=True) or request.form
    reason = data.get('reason')
    note = (data.get('note') or '').strip()
    if reason not in COMPLAINT_REASONS:
        return jsonify({'error': _('Invalid complaint reason')}), 400
    if reason == 'other' and not note:
        return jsonify({'error': _('Please explain your complaint')}), 400

    existing = Complaint.query.filter_by(answer_id=answer.id, status='pending').first()
    if existing:
        return jsonify({'success': True, 'complaint_id': existing.id, 'status': existing.status, 'already_exists': True})

    complaint = Complaint(
        answer_id=answer.id,
        user_id=current_user.id,
        quiz_id=quiz.id,
        group_id=question.group_id,
        reason=reason,
        note=note,
        status='pending'
    )
    db.session.add(complaint)
    db.session.commit()
    return jsonify({'success': True, 'complaint_id': complaint.id, 'status': complaint.status})


@bp.route('/events/<int:event_id>/update_progress', methods=['POST'])
@login_required
def update_progress(event_id):
    """Update current group index during quiz navigation."""
    event = Event.query.get_or_404(event_id)
    data = request.get_json(silent=True) or {}
    group_index = int(data.get('group_index', 0))
    quiz = get_quiz_for_event(event, data.get('quiz_id'))

    session = _session_for(event, quiz) if quiz else None
    if session is not None:
        if session.active_writer_id not in (None, current_user.id):
            return jsonify({'error': _('Only the member with writing rights can navigate')}), 403
        session.current_group_index = group_index
        if group_index > (session.highest_group_index or 0):
            session.highest_group_index = group_index
        db.session.commit()
        return jsonify({
            'success': True,
            'current_group_index': session.current_group_index,
            'highest_group_index': session.highest_group_index
        })

    attempt = get_or_create_attempt(current_user, event, quiz) if quiz else None
    if attempt is None:
        return jsonify({'error': _('Quiz not found for this event')}), 404
    attempt.current_group_index = group_index
    if group_index > attempt.highest_group_index:
        attempt.highest_group_index = group_index
    db.session.commit()
    return jsonify({
        'success': True,
        'current_group_index': attempt.current_group_index,
        'highest_group_index': attempt.highest_group_index
    })


@bp.route('/events/<int:event_id>/complete', methods=['POST'])
@login_required
def complete_quiz(event_id):
    """Mark quiz as completed for the user/team and calculate summary."""
    event = Event.query.get_or_404(event_id)
    data = request.get_json(silent=True) or {}
    quiz = get_quiz_for_event(event, data.get('quiz_id'))
    if quiz is None:
        return jsonify({'error': _('Quiz not found for this event')}), 404

    session = _session_for(event, quiz) if quiz.team_mode == 'team' else None
    if session is not None:
        _complete_session(session)
        db.session.commit()
        return jsonify({'success': True, 'completed_at': session.completed_at.isoformat()})

    attempt = get_or_create_attempt(current_user, event, quiz)
    _complete_attempt(attempt)
    db.session.commit()
    return jsonify({'success': True, 'completed_at': attempt.completed_at.isoformat()})


@bp.route('/events/<int:event_id>/session', methods=['GET'])
@login_required
def get_session_state(event_id):
    """Polled by team members to stay in sync and to see who is writing."""
    event = Event.query.get_or_404(event_id)
    quiz = get_quiz_for_event(event, request.args.get('quiz_id'))
    if quiz is None:
        return jsonify({'error': _('Quiz not found for this event')}), 404
    session = _session_for(event, quiz)
    if session is None:
        return jsonify({'error': _('No active team session')}), 404

    seconds_left = remaining_seconds(quiz, None, session.timer_ends_at)
    if seconds_left == 0 and not session.is_completed:
        _complete_session(session)
        db.session.commit()

    team = session.team
    answers = [{
        'question_id': a.question_id,
        'answer_id': a.id,
        'selected_answer': a.selected_answer,
        'is_correct': a.is_correct,
        'points_earned': a.points_earned,
    } for a in session_answers(session)]

    return jsonify({
        'session_id': session.id,
        'active_writer_id': session.active_writer_id,
        'active_writer_name': session.active_writer.username if session.active_writer else None,
        'current_group_index': session.current_group_index,
        'is_completed': session.is_completed,
        'remaining_seconds': seconds_left,
        'answers': answers,
        'members': [{'id': m.id, 'username': m.username} for m in team.members] if team else [],
        'can_write': session.active_writer_id in (None, current_user.id),
        'can_pass_writing': session.active_writer_id == current_user.id or (team and team.captain_id == current_user.id),
    })


@bp.route('/events/<int:event_id>/session/pass_writing', methods=['POST'])
@login_required
def pass_writing(event_id):
    event = Event.query.get_or_404(event_id)
    data = request.get_json(silent=True) or request.form
    quiz = get_quiz_for_event(event, data.get('quiz_id'))
    session = _session_for(event, quiz) if quiz else None
    if session is None:
        return jsonify({'error': _('No active team session')}), 404

    team = session.team
    can_pass = session.active_writer_id == current_user.id or (team and team.captain_id == current_user.id)
    if not can_pass:
        return jsonify({'error': _('Only the writer or the captain can pass writing rights')}), 403

    try:
        target_id = int(data.get('user_id'))
    except (TypeError, ValueError):
        return jsonify({'error': _('Invalid user')}), 400
    target = User.query.get(target_id)
    if target is None or target.team_id != team.id:
        return jsonify({'error': _('The selected user is not in your team')}), 400

    session.active_writer_id = target.id
    db.session.commit()
    return jsonify({'success': True, 'active_writer_id': target.id, 'active_writer_name': target.username})


@bp.route('/events/<int:event_id>/results', methods=['GET'])
@login_required
def get_quiz_results(event_id):
    """Get final results and breakdown for the quiz."""
    event = Event.query.get_or_404(event_id)
    quiz = get_quiz_for_event(event, request.args.get('quiz_id'))
    if quiz is None:
        return jsonify({'error': _('Quiz not found for this event')}), 404

    attempt = trial_attempt(current_user, event, quiz)
    session = _session_for(event, quiz) if quiz.team_mode == 'team' else None
    all_questions = Question.query.filter_by(quiz_id=quiz.id).order_by(Question.order).all()

    if session is not None:
        user_answers = {a.question_id: a for a in session_answers(session)}
    else:
        user_answers = answers_for_user(current_user, event, quiz, None)

    total_points_possible = sum((q.points or 0) for q in all_questions)
    user_points_earned = sum((a.points_earned or 0) for a in user_answers.values())
    correct_count = sum(1 for a in user_answers.values() if a.is_correct)
    total_questions = len(all_questions)

    questions_summary = []
    for q in all_questions:
        ans = user_answers.get(q.id)
        q_item = {
            'id': q.id,
            'question_text': q.question_text,
            'image_url': url_for('static', filename=f'uploads/questions/{q.image_filename}') if q.image_filename else None,
            'question_type': q.question_type,
            'group_id': q.group_id,
            'points': q.points,
            'points_earned': ans.points_earned if ans else 0,
            'is_correct': ans.is_correct if ans else False,
            'is_reviewed': ans.is_reviewed if ans else True,
            'user_answer': ans.selected_answer if ans else None,
            'answer_id': ans.id if ans else None,
            'complaint_allowed': bool(ans and q.question_type == 'free_text' and not ans.is_correct),
            'complaint_status': ans.complaints[-1].status if ans and ans.complaints else None,
        }
        if quiz.show_correct_answers_at_end:
            if q.question_type == 'free_text':
                q_item['correct_answers'] = q.correct_answers.split('\n') if q.correct_answers else []
            else:
                q_item['correct_answer'] = q.correct_answer
            q_item['option_a'] = q.option_a
            q_item['option_b'] = q.option_b
            q_item['option_c'] = q.option_c
            q_item['option_d'] = q.option_d
        questions_summary.append(q_item)

    is_completed = bool((session and session.is_completed) or (attempt and attempt.is_completed))
    team = session.team if session is not None else (_team_for_event(event) if quiz.team_mode == 'team' else None)
    return jsonify({
        'quiz_title': quiz.title,
        'event_name': event.name,
        'quiz_id': quiz.id,
        'is_completed': is_completed,
        'show_score': quiz.show_score_at_end,
        'show_correct_answers': quiz.show_correct_answers_at_end,
        'total_questions': total_questions,
        'answered_count': len(user_answers),
        'correct_count': correct_count,
        'total_points_possible': total_points_possible,
        'user_points_earned': user_points_earned,
        'team_score': team.score if team else 0,
        'team_name': current_user.username if quiz.team_mode == 'individual' else (team.name if team else ''),
        'percentage': round((user_points_earned / total_points_possible * 100), 1) if total_points_possible > 0 else 0,
        'questions': questions_summary
    })
