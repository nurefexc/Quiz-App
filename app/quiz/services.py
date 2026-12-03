"""Shared quiz helpers used by both the HTML routes and the JSON API."""
from datetime import datetime, timedelta

from app import db
from app.models import (
    Quiz, QuizAttempt, QuizSession, Answer, EventRegistration, Question
)


class AlreadyAnswered(Exception):
    pass


def get_quiz_for_event(event, quiz_id=None):
    if quiz_id is None:
        return event.primary_quiz
    try:
        quiz_id = int(quiz_id)
    except (TypeError, ValueError):
        return None
    return event.quiz_for(quiz_id)


def grade_answer(question, selected_answer):
    """Return (is_correct, points, normalised_answer)."""
    is_correct = False
    points = 0

    if question.question_type == 'free_text':
        selected_str = (selected_answer or '').strip() if isinstance(selected_answer, str) else str(selected_answer or '').strip()
        if question.requires_review:
            is_correct = False
        else:
            correct_answers = [
                a.strip().lower() for a in (question.correct_answers or '').split('\n') if a.strip()
            ]
            is_correct = selected_str.lower() in correct_answers
        points = question.points if is_correct else 0
        return is_correct, points, selected_str

    if question.question_type == 'multiple_select':
        if isinstance(selected_answer, list):
            selected_answers = [str(a).strip() for a in selected_answer if str(a).strip()]
        elif isinstance(selected_answer, str):
            selected_answers = [a.strip() for a in selected_answer.split(',') if a.strip()]
        else:
            selected_answers = []
        correct_answers = [
            a.strip() for a in (question.correct_answer or '').split(',') if a.strip()
        ]
        is_correct = set(selected_answers) == set(correct_answers)
        points = question.points if is_correct else 0
        return is_correct, points, ','.join(sorted(selected_answers))

    # multiple_choice
    selected_str = str(selected_answer or '').strip()
    is_correct = bool(question.correct_answer) and selected_str.lower() == str(question.correct_answer).strip().lower()
    points = question.points if is_correct else 0
    return is_correct, points, selected_str


def find_answer(user, question, session=None):
    query = Answer.query.filter_by(question_id=question.id)
    if session is not None:
        query = query.filter_by(session_id=session.id)
    else:
        query = query.filter_by(user_id=user.id, session_id=None)
    return query.first()


def save_answer(user, question, selected_answer, session=None, allow_update=False):
    """Create or update an answer and keep the team score in sync.

    Returns (answer, created, score_delta). Raises AlreadyAnswered when the
    legacy submit endpoint tries to submit twice.
    """
    existing = find_answer(user, question, session)
    if existing and not allow_update:
        raise AlreadyAnswered()

    is_correct, points, normalised = grade_answer(question, selected_answer)

    if existing:
        old_points = existing.points_earned or 0
        existing.selected_answer = normalised
        existing.is_correct = is_correct
        existing.points_earned = points
        existing.is_reviewed = not question.requires_review
        existing.updated_at = datetime.now()
        if session is not None:
            existing.session_id = session.id
        answer = existing
        created = False
    else:
        old_points = 0
        answer = Answer(
            user_id=user.id,
            question_id=question.id,
            session_id=session.id if session is not None else None,
            selected_answer=normalised,
            is_correct=is_correct,
            points_earned=points,
            is_reviewed=not question.requires_review
        )
        db.session.add(answer)
        created = True

    delta = points - old_points
    if session is not None:
        team = session.team
    elif question.quiz.team_mode == 'team':
        team = user.team
    else:
        # Individual quizzes are scored per player, never on a team.
        team = None
    if delta and team is not None:
        team.score = (team.score or 0) + delta

    return answer, created, delta


def get_or_create_session(team, event, quiz):
    session = QuizSession.query.filter_by(
        team_id=team.id, event_id=event.id, quiz_id=quiz.id
    ).order_by(QuizSession.id.desc()).first()
    if session is not None:
        return session

    writer_id = team.captain_id
    if writer_id is None and team.members:
        writer_id = team.members[0].id

    timer_ends_at = None
    if quiz.time_limit_minutes:
        timer_ends_at = datetime.now() + timedelta(minutes=quiz.time_limit_minutes)

    session = QuizSession(
        event_id=event.id,
        quiz_id=quiz.id,
        team_id=team.id,
        active_writer_id=writer_id,
        timer_ends_at=timer_ends_at,
        created_at=datetime.now()
    )
    db.session.add(session)
    db.session.flush()
    return session


def get_or_create_attempt(user, event, quiz, session=None):
    attempt = QuizAttempt.query.filter_by(
        user_id=user.id, event_id=event.id, quiz_id=quiz.id
    ).order_by(QuizAttempt.id.desc()).first()
    if attempt is None:
        attempt = QuizAttempt(
            user_id=user.id,
            event_id=event.id,
            quiz_id=quiz.id,
            session_id=session.id if session is not None else None,
            started_at=datetime.now()
        )
        db.session.add(attempt)
        db.session.flush()
    elif session is not None and attempt.session_id != session.id:
        attempt.session_id = session.id
    return attempt


def trial_attempt(user, event, quiz):
    return QuizAttempt.query.filter_by(
        user_id=user.id, event_id=event.id, quiz_id=quiz.id
    ).order_by(QuizAttempt.id.desc()).first()


def remaining_seconds(quiz, started_at, timer_ends_at=None):
    if not quiz.time_limit_minutes:
        return None
    if timer_ends_at is not None:
        end = timer_ends_at
    elif started_at is not None:
        end = started_at + timedelta(minutes=quiz.time_limit_minutes)
    else:
        return quiz.time_limit_minutes * 60
    return max(0, int((end - datetime.now()).total_seconds()))


def session_answers(session):
    return Answer.query.filter_by(session_id=session.id).all()


def answers_for_user(user, event, quiz, session=None):
    if session is not None:
        rows = session_answers(session)
    else:
        rows = Answer.query.filter(
            Answer.user_id == user.id,
            Answer.session_id.is_(None)
        ).all()
        question_ids = {q.id for q in Question.query.filter_by(quiz_id=quiz.id).all()}
        rows = [a for a in rows if a.question_id in question_ids]
    return {a.question_id: a for a in rows}


def register_user_for_event_quizzes(user, event, team=None):
    """Create registrations for all suitable quizzes of an event."""
    created = []
    for quiz in event.quiz_list:
        if quiz.team_mode == 'team' and team is None:
            continue
        existing = EventRegistration.query.filter_by(user_id=user.id, quiz_id=quiz.id).first()
        if existing is None:
            existing = EventRegistration(
                user_id=user.id,
                event_id=event.id,
                quiz_id=quiz.id,
                team_id=team.id if team is not None else None
            )
            db.session.add(existing)
            created.append(existing)
        elif team is not None and existing.team_id != team.id:
            existing.team_id = team.id
    return created


def user_completed_event_quiz(user, event, quiz=None):
    query = QuizAttempt.query.filter_by(
        user_id=user.id, event_id=event.id, is_completed=True
    )
    if quiz is not None:
        query = query.filter_by(quiz_id=quiz.id)
    return query.first() is not None


def user_completed_team_quiz_in_event(user, event):
    """True if the user already finished a team quiz in this event.

    Such a player must not be able to play again in a newly formed team. This
    also covers members who never opened the quiz themselves: if their team's
    shared session was completed, they count as finished too.
    """
    attempts = QuizAttempt.query.filter_by(
        user_id=user.id, event_id=event.id, is_completed=True
    ).all()
    for attempt in attempts:
        quiz = attempt.quiz or event.quiz_for(attempt.quiz_id)
        if quiz is not None and quiz.team_mode == 'team':
            return True

    team_ids = {
        reg.team_id for reg in EventRegistration.query.filter_by(
            user_id=user.id, event_id=event.id
        ).all() if reg.team_id is not None
    }
    if user.team_id:
        team_ids.add(user.team_id)
    if team_ids:
        sessions = QuizSession.query.filter(
            QuizSession.team_id.in_(team_ids),
            QuizSession.event_id == event.id,
            QuizSession.is_completed.is_(True)
        ).all()
        for session in sessions:
            quiz = session.quiz or event.quiz_for(session.quiz_id)
            if quiz is not None and quiz.team_mode == 'team':
                return True
    return False
