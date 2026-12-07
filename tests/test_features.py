"""Regression tests for the 1.0 feedback features.

These tests cover the newer event/quiz configuration, registration modes,
continuous saving, team sessions, complaints, administrator hierarchy and the
lightweight schema upgrader.
"""
import base64
import json
import sqlite3
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from babel.messages.pofile import read_po
from sqlalchemy import inspect

from app import create_app, db
from app.admin.forms import QuestionForm
from app.models import (
    Answer, Complaint, Event, EventRegistration, Question, QuestionGroup, Quiz,
    QuizAttempt, QuizSession, Team, User
)
from config import Config


class FeatureTestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    BABEL_DEFAULT_LOCALE = 'en'
    SECRET_KEY = 'feature-test-secret'


def _seed_database():
    now = datetime.now()
    superadmin = User(
        username='csaba', email='csaba@test.local',
        is_admin=True, is_superadmin=True
    )
    superadmin.set_password('pass123')
    admin = User(username='admin', email='admin@test.local', is_admin=True)
    admin.set_password('pass123')

    players = []
    for number in range(1, 7):
        player = User(
            username=f'player{number}',
            email=f'player{number}@test.local'
        )
        player.set_password('pass123')
        players.append(player)

    db.session.add_all([superadmin, admin, *players])
    db.session.flush()

    team_quiz = Quiz(
        title='Feature Team Quiz', description='Team collaboration test quiz',
        owner_id=superadmin.id, created_at=now - timedelta(days=3),
        instant_feedback=True, show_score_at_end=True,
        show_correct_answers_at_end=True, team_mode='team', team_size=2,
        time_limit_minutes=10, number_of_blocks=2, questions_per_block=2,
        allow_breaks=True
    )
    individual_quiz = Quiz(
        title='Feature Individual Quiz', description='Individual test quiz',
        owner_id=admin.id, created_at=now - timedelta(days=2),
        instant_feedback=True, show_score_at_end=True,
        show_correct_answers_at_end=True, team_mode='individual', team_size=4,
        time_limit_minutes=10, allow_breaks=False
    )
    second_quiz = Quiz(
        title='Feature Second Team Quiz', description='Another team quiz',
        owner_id=superadmin.id, created_at=now - timedelta(days=1),
        instant_feedback=True, show_score_at_end=True,
        show_correct_answers_at_end=True, team_mode='team', team_size=3,
        allow_breaks=False
    )
    db.session.add_all([team_quiz, individual_quiz, second_quiz])
    db.session.flush()

    block_one = QuestionGroup(
        quiz_id=team_quiz.id, name='Team Block 1', order=0,
        allow_backtrack=True, break_after=True
    )
    block_two = QuestionGroup(
        quiz_id=team_quiz.id, name='Team Block 2', order=1,
        allow_backtrack=True, break_after=False
    )
    db.session.add_all([block_one, block_two])
    db.session.flush()

    team_mc = Question(
        quiz_id=team_quiz.id, group_id=block_one.id,
        question_text='Feature team MC', question_type='multiple_choice',
        option_a='No', option_b='Yes', option_c='Maybe', option_d='Never',
        correct_answer='b', points=10, order=0
    )
    team_text = Question(
        quiz_id=team_quiz.id, group_id=block_one.id,
        question_text='Feature team text', question_type='free_text',
        correct_answers='Budapest', points=5, order=1
    )
    team_multi = Question(
        quiz_id=team_quiz.id, group_id=block_two.id,
        question_text='Feature team multi', question_type='multiple_select',
        option_a='2', option_b='3', option_c='4', option_d='6',
        correct_answer='a,b', points=8, order=2
    )
    individual_mc = Question(
        quiz_id=individual_quiz.id, question_text='Feature individual MC',
        question_type='multiple_choice', option_a='Right', option_b='Wrong',
        option_c='Maybe', option_d='Never', correct_answer='a', points=4,
        order=0
    )
    individual_text = Question(
        quiz_id=individual_quiz.id, question_text='Feature individual text',
        question_type='free_text', correct_answers='Blue', points=3, order=1
    )
    second_text = Question(
        quiz_id=second_quiz.id, question_text='Feature second text',
        question_type='free_text', correct_answers='Yes', points=6, order=0
    )
    db.session.add_all([
        team_mc, team_text, team_multi, individual_mc, individual_text,
        second_text
    ])

    active_event = Event(
        name='Feature Active Event', description='Active event for tests',
        start_time=now - timedelta(days=1), end_time=now + timedelta(days=1),
        quiz_id=team_quiz.id, is_active=True
    )
    active_event.quizzes = [team_quiz, individual_quiz]
    second_event = Event(
        name='Feature Second Event', description='Second active event',
        start_time=now - timedelta(days=1), end_time=now + timedelta(days=1),
        quiz_id=second_quiz.id, is_active=True
    )
    second_event.quizzes = [second_quiz]

    db.session.add_all([active_event, second_event])
    db.session.commit()


@pytest.fixture
def app():
    app = create_app(FeatureTestConfig)
    with app.app_context():
        db.create_all()
        _seed_database()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def data(app):
    with app.app_context():
        def one(model, **kwargs):
            return model.query.filter_by(**kwargs).one()

        return SimpleNamespace(
            superadmin_id=one(User, username='csaba').id,
            admin_id=one(User, username='admin').id,
            player1_id=one(User, username='player1').id,
            player2_id=one(User, username='player2').id,
            player3_id=one(User, username='player3').id,
            player4_id=one(User, username='player4').id,
            team_quiz_id=one(Quiz, title='Feature Team Quiz').id,
            individual_quiz_id=one(Quiz, title='Feature Individual Quiz').id,
            second_quiz_id=one(Quiz, title='Feature Second Team Quiz').id,
            team_q1_id=one(Question, question_text='Feature team MC').id,
            team_q2_id=one(Question, question_text='Feature team text').id,
            team_q3_id=one(Question, question_text='Feature team multi').id,
            individual_q1_id=one(Question, question_text='Feature individual MC').id,
            individual_q2_id=one(Question, question_text='Feature individual text').id,
            second_q1_id=one(Question, question_text='Feature second text').id,
            active_event_id=one(Event, name='Feature Active Event').id,
            second_event_id=one(Event, name='Feature Second Event').id,
        )


def login(client, username, password='pass123'):
    return client.post(
        '/auth/login',
        data={'username': username, 'password': password},
        follow_redirects=True
    )


def logout(client):
    return client.get('/auth/logout', follow_redirects=True)


def post_json(client, url, payload):
    return client.post(
        url, data=json.dumps(payload), content_type='application/json'
    )


def _create_team(client, event_id, quiz_id, name, max_size=4):
    return client.post(
        f'/quiz/event/{event_id}/team/create?quiz_id={quiz_id}',
        data={'name': name, 'max_size': str(max_size)},
        follow_redirects=True
    )


@pytest.mark.parametrize('language', ['en', 'hu'])
def test_translation_catalogs_are_complete(language):
    path = (
        Path(__file__).resolve().parents[1]
        / 'app' / 'translations' / language / 'LC_MESSAGES' / 'messages.po'
    )
    with path.open('rb') as catalog_file:
        catalog = read_po(catalog_file)

    missing = [
        message.id for message in catalog
        if message.id and not message.string
    ]
    fuzzy = [
        message.id for message in catalog
        if message.id and message.fuzzy
    ]

    assert missing == []
    assert fuzzy == []


def test_event_multi_quiz_create_edit_toggle_and_delete(client, app, data):
    login(client, 'csaba')
    form_response = client.get('/admin/event/create')
    assert 'data-datetime-field="start_time"' in form_response.text
    assert 'data-part="year"' in form_response.text
    start = (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')
    end = (datetime.now() + timedelta(days=4)).strftime('%Y-%m-%dT%H:%M')
    quiz_ids = [str(data.team_quiz_id), str(data.individual_quiz_id)]

    res = client.post('/admin/event/create', data={
        'name': 'New Multi Quiz Event',
        'description': 'Created by the feature test',
        'start_time': start,
        'end_time': end,
        'quiz_ids': quiz_ids,
    }, follow_redirects=True)
    assert res.status_code == 200

    with app.app_context():
        event = Event.query.filter_by(name='New Multi Quiz Event').one()
        event_id = event.id
        assert event.is_active is False
        assert {quiz.id for quiz in event.quiz_list} == {
            data.team_quiz_id, data.individual_quiz_id
        }

    # Inactive events remain editable.
    res = client.get(f'/admin/event/{event_id}/edit')
    assert res.status_code == 200
    assert 'New Multi Quiz Event' in res.text

    res = client.post(f'/admin/event/{event_id}/edit', data={
        'name': 'New Multi Quiz Event Edited',
        'description': 'Edited while inactive',
        'start_time': start,
        'end_time': end,
        'quiz_ids': quiz_ids,
    }, follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        event = db.session.get(Event, event_id)
        assert event.name == 'New Multi Quiz Event Edited'
        assert event.is_active is False

    # The status can be changed from the dashboard and from the editor.
    res = client.post(f'/admin/event/{event_id}/toggle', follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(Event, event_id).is_active is True

    res = client.post(f'/admin/event/{event_id}/edit', data={
        'name': 'New Multi Quiz Event Active',
        'description': 'Only one quiz remains',
        'start_time': start,
        'end_time': end,
        'quiz_ids': [str(data.individual_quiz_id)],
        'is_active': 'y',
    }, follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        event = db.session.get(Event, event_id)
        assert event.is_active is True
        assert [quiz.id for quiz in event.quiz_list] == [data.individual_quiz_id]

    res = client.post(f'/admin/event/{event_id}/delete', follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(Event, event_id) is None


def test_generate_blocks_and_editable_questions(client, app):
    login(client, 'csaba')
    res = client.post('/admin/quiz/create', data={
        'title': 'Generated Feature Quiz',
        'description': 'Block generation test',
        'team_mode': 'team',
        'team_size': '2',
        'time_limit_minutes': '5',
        'number_of_blocks': '3',
        'questions_per_block': '2',
        'allow_breaks': 'y',
    }, follow_redirects=True)
    assert res.status_code == 200

    with app.app_context():
        quiz = Quiz.query.filter_by(title='Generated Feature Quiz').one()
        quiz_id = quiz.id
        assert quiz.team_mode == 'team'
        assert quiz.team_size == 2
        assert quiz.time_limit_minutes == 5
        assert quiz.number_of_blocks == 3
        assert quiz.questions_per_block == 2

    res = client.post(f'/admin/quiz/{quiz_id}/generate', data={
        'number_of_blocks': '3',
        'questions_per_block': '2',
    }, follow_redirects=True)
    assert res.status_code == 200

    with app.app_context():
        groups = QuestionGroup.query.filter_by(quiz_id=quiz_id).order_by(
            QuestionGroup.order
        ).all()
        questions = Question.query.filter_by(quiz_id=quiz_id).all()
        assert len(groups) == 3
        assert [group.break_after for group in groups] == [True, True, False]
        assert all(not group.allow_backtrack for group in groups)
        assert len(questions) == 6
        assert all(question.question_type == 'free_text' for question in questions)
        assert all(question.points == 1 for question in questions)
        first_question = Question.query.filter_by(quiz_id=quiz_id).order_by(
            Question.order
        ).first()
        first_question.question_text = 'Custom edited generated question'
        db.session.commit()

    # Increasing the block count keeps existing content and fixes the break flags.
    res = client.post(f'/admin/quiz/{quiz_id}/generate', data={
        'number_of_blocks': '4',
        'questions_per_block': '2',
    }, follow_redirects=True)
    assert res.status_code == 200

    with app.app_context():
        groups = QuestionGroup.query.filter_by(quiz_id=quiz_id).order_by(
            QuestionGroup.order
        ).all()
        questions = Question.query.filter_by(quiz_id=quiz_id).all()
        assert len(groups) == 4
        assert [group.break_after for group in groups] == [True, True, True, False]
        assert len(questions) == 8
        assert any(
            question.question_text == 'Custom edited generated question'
            for question in questions
        )
        for group in groups:
            assert Question.query.filter_by(
                quiz_id=quiz_id, group_id=group.id
            ).count() == 2


def test_question_defaults_are_free_text_and_one_point(client, app, data):
    with app.app_context():
        form = QuestionForm()
        assert form.question_type.default == 'free_text'
        assert form.points.default == 1
        question = db.session.get(Question, data.team_q1_id)
        assert question.question_type in {
            'multiple_choice', 'free_text', 'multiple_select'
        }

    login(client, 'csaba')
    res = client.get(f'/admin/quiz/{data.team_quiz_id}/question/add')
    assert res.status_code == 200
    assert 'Default is 1 point.' in res.text
    assert 'free_text' in res.text


def test_quiz_editor_filters_questions_by_block(client, app, data):
    login(client, 'csaba')
    response = client.get(f'/admin/quiz/{data.team_quiz_id}/edit')

    assert response.status_code == 200
    assert 'id="question-block-select"' in response.text
    assert 'Team Block 1' in response.text
    assert 'Team Block 2' in response.text


def test_question_reordering_is_limited_to_selected_block(client, app, data):
    login(client, 'csaba')
    with app.app_context():
        group_id = db.session.get(Question, data.team_q1_id).group_id

    response = post_json(
        client, f'/admin/quiz/{data.team_quiz_id}/reorder',
        {'group_id': group_id, 'question_ids': [data.team_q2_id, data.team_q1_id]}
    )
    assert response.status_code == 200
    response = post_json(
        client, f'/admin/quiz/{data.team_quiz_id}/reorder',
        {'group_id': group_id, 'question_ids': [data.team_q1_id, data.individual_q1_id]}
    )
    assert response.status_code == 400


def test_optional_question_image_is_saved_and_served(client, app, data, tmp_path):
    app.static_folder = str(tmp_path)
    login(client, 'csaba')
    png = base64.b64decode(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l2sAAAAASUVORK5CYII='
    )
    response = client.post(
        f'/admin/quiz/{data.individual_quiz_id}/question/add',
        data={
            'group_id': '0',
            'question_text': 'Image-backed question',
            'question_type': 'free_text',
            'points': '1',
            'question_image': (BytesIO(png), 'diagram.png'),
        },
        content_type='multipart/form-data',
        follow_redirects=True
    )

    assert response.status_code == 200
    with app.app_context():
        question = Question.query.filter_by(
            quiz_id=data.individual_quiz_id,
            question_text='Image-backed question'
        ).one()
        image_filename = question.image_filename

    assert image_filename.endswith('.png')
    image_response = client.get(f'/static/uploads/questions/{image_filename}')
    assert image_response.status_code == 200
    assert image_response.data == png

    logout(client)
    login(client, 'player1')
    quiz_response = client.get(
        f'/api/events/{data.active_event_id}/quiz?quiz_id={data.individual_quiz_id}'
    )
    assert quiz_response.status_code == 200
    question_data = next(
        question
        for group in quiz_response.get_json()['groups']
        for question in group['questions']
        if question['question_text'] == 'Image-backed question'
    )
    assert question_data['image_url'] == f'/static/uploads/questions/{image_filename}'


def test_registration_modes_and_team_size_limit(client, app, data):
    # Individual quiz registration does not require a team.
    login(client, 'player1')
    res = client.get(
        f'/quiz/event/{data.active_event_id}/register'
        f'?quiz_id={data.individual_quiz_id}'
    )
    assert res.status_code == 302
    assert (
        f'/quiz/event/{data.active_event_id}/start'
        in res.headers['Location']
    )
    with app.app_context():
        assert EventRegistration.query.filter_by(
            user_id=data.player1_id, quiz_id=data.individual_quiz_id
        ).count() == 1
        assert QuizAttempt.query.filter_by(
            user_id=data.player1_id, quiz_id=data.individual_quiz_id
        ).count() == 1

    res = client.get(
        f'/quiz/event/{data.active_event_id}/start'
        f'?quiz_id={data.individual_quiz_id}'
    )
    assert res.status_code == 200
    assert 'Individual quiz' in res.text

    # A team quiz sends a player without a team to the team creation page.
    logout(client)
    login(client, 'player2')
    res = client.get(
        f'/quiz/event/{data.active_event_id}/register'
        f'?quiz_id={data.team_quiz_id}'
    )
    assert res.status_code == 302
    assert 'team/create' in res.headers['Location']

    # The team size is clamped to the quiz setting (2), even if the form says 4.
    res = _create_team(
        client, data.active_event_id, data.team_quiz_id,
        'Feature Session Team', max_size=4
    )
    assert res.status_code == 200
    with app.app_context():
        team = Team.query.filter_by(name='Feature Session Team').one()
        team_id = team.id
        token = team.invite_token
        assert team.max_size == 2
        assert team.captain_id == data.player2_id
        assert db.session.get(User, data.player2_id).team_id == team_id

    # The first invitee fits, the second one is rejected because the team is full.
    logout(client)
    login(client, 'player3')
    res = client.get(f'/quiz/team/invite/{token}', follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(User, data.player3_id).team_id == team_id

    logout(client)
    login(client, 'player4')
    res = client.get(f'/quiz/team/invite/{token}', follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(User, data.player4_id).team_id is None


def test_team_larger_than_quiz_setting_is_blocked(client, app, data):
    login(client, 'player2')
    _create_team(
        client, data.active_event_id, data.team_quiz_id,
        'Too Large Team', max_size=2
    )
    with app.app_context():
        team = Team.query.filter_by(name='Too Large Team').one()
        team_id = team.id
        db.session.get(User, data.player3_id).team_id = team_id
        db.session.get(User, data.player4_id).team_id = team_id
        db.session.commit()
        registrations_before = EventRegistration.query.filter_by(
            user_id=data.player2_id, quiz_id=data.team_quiz_id
        ).count()

    res = client.get(
        f'/quiz/event/{data.active_event_id}/register'
        f'?quiz_id={data.team_quiz_id}'
    )
    assert res.status_code == 302

    res = client.get(
        f'/quiz/event/{data.active_event_id}/start'
        f'?quiz_id={data.team_quiz_id}'
    )
    assert res.status_code == 302
    with app.app_context():
        assert EventRegistration.query.filter_by(
            user_id=data.player2_id, quiz_id=data.team_quiz_id
        ).count() == registrations_before
        assert QuizSession.query.filter_by(
            team_id=team_id, quiz_id=data.team_quiz_id
        ).count() == 0


def test_individual_auto_save_upserts_and_never_changes_team_score(
        client, app, data):
    login(client, 'player1')
    _create_team(
        client, data.second_event_id, data.second_quiz_id,
        'Other Event Team', max_size=3
    )
    with app.app_context():
        team = Team.query.filter_by(name='Other Event Team').one()
        team.score = 50
        db.session.commit()

    client.get(
        f'/quiz/event/{data.active_event_id}/register'
        f'?quiz_id={data.individual_quiz_id}', follow_redirects=True
    )

    res = post_json(client, '/api/quiz/save_answer', {
        'question_id': data.individual_q1_id,
        'answer': 'b',
        'quiz_id': data.individual_quiz_id,
        'event_id': data.active_event_id,
    })
    assert res.status_code == 200
    first = res.get_json()
    assert first['created'] is True
    assert first['is_correct'] is False

    res = post_json(client, '/api/quiz/save_answer', {
        'question_id': data.individual_q1_id,
        'answer': 'a',
        'quiz_id': data.individual_quiz_id,
        'event_id': data.active_event_id,
    })
    assert res.status_code == 200
    second = res.get_json()
    assert second['created'] is False
    assert second['answer_id'] == first['answer_id']
    assert second['is_correct'] is True
    assert second['points_earned'] == 4

    with app.app_context():
        answer = db.session.get(Answer, first['answer_id'])
        assert answer.selected_answer == 'a'
        assert answer.points_earned == 4
        assert Team.query.filter_by(name='Other Event Team').one().score == 50

    # The legacy submit endpoint still prevents duplicate submissions.
    res = post_json(client, '/api/quiz/submit_answer', {
        'question_id': data.individual_q2_id,
        'answer': 'Green',
    })
    assert res.status_code == 200
    res = post_json(client, '/api/quiz/submit_answer', {
        'question_id': data.individual_q2_id,
        'answer': 'Blue',
    })
    assert res.status_code == 400
    assert res.get_json()['already_answered'] is True


def test_individual_timer_expiry_saves_and_completes_attempt(
        client, app, data):
    login(client, 'player2')
    client.get(
        f'/quiz/event/{data.active_event_id}/register'
        f'?quiz_id={data.individual_quiz_id}', follow_redirects=True
    )
    client.get(
        f'/quiz/event/{data.active_event_id}/start'
        f'?quiz_id={data.individual_quiz_id}', follow_redirects=True
    )

    with app.app_context():
        quiz = db.session.get(Quiz, data.individual_quiz_id)
        attempt = QuizAttempt.query.filter_by(
            user_id=data.player2_id, quiz_id=quiz.id
        ).order_by(QuizAttempt.id.desc()).first()
        attempt.started_at = datetime.now() - timedelta(
            minutes=quiz.time_limit_minutes + 1
        )
        db.session.commit()
        attempt_id = attempt.id

    res = post_json(client, '/api/quiz/save_answer', {
        'question_id': data.individual_q1_id,
        'answer': 'a',
        'quiz_id': data.individual_quiz_id,
        'event_id': data.active_event_id,
    })
    assert res.status_code == 400
    assert res.get_json()['expired'] is True

    with app.app_context():
        attempt = db.session.get(QuizAttempt, attempt_id)
        assert attempt.is_completed is True
        assert attempt.completed_at is not None


def test_individual_complaint_reasons_resolution_and_team_isolation(
        client, app, data):
    with app.app_context():
        team = Team(
            name='Complaint Isolation Team', max_size=2,
            event_id=data.second_event_id, captain_id=data.player1_id,
            score=70
        )
        db.session.add(team)
        db.session.flush()
        db.session.get(User, data.player1_id).team_id = team.id
        db.session.commit()

    login(client, 'player1')
    client.get(
        f'/quiz/event/{data.active_event_id}/register'
        f'?quiz_id={data.individual_quiz_id}', follow_redirects=True
    )
    res = post_json(client, '/api/quiz/save_answer', {
        'question_id': data.individual_q2_id,
        'answer': 'Wrong',
        'quiz_id': data.individual_quiz_id,
        'event_id': data.active_event_id,
    })
    assert res.status_code == 200
    saved = res.get_json()
    assert saved['complaint_allowed'] is True
    answer_id = saved['answer_id']

    res = post_json(client, f'/api/answers/{answer_id}/complaint', {
        'reason': 'other', 'note': ''
    })
    assert res.status_code == 400

    res = post_json(client, f'/api/answers/{answer_id}/complaint', {
        'reason': 'typo', 'note': ''
    })
    assert res.status_code == 200
    complaint_id = res.get_json()['complaint_id']

    res = post_json(client, f'/api/answers/{answer_id}/complaint', {
        'reason': 'alternative_answer', 'note': ''
    })
    assert res.status_code == 200
    assert res.get_json()['already_exists'] is True

    # Another player cannot complain about somebody else's answer.
    logout(client)
    login(client, 'player2')
    res = post_json(client, f'/api/answers/{answer_id}/complaint', {
        'reason': 'typo', 'note': ''
    })
    assert res.status_code == 403

    logout(client)
    login(client, 'admin')
    res = client.get('/admin/complaints')
    assert res.status_code == 200
    assert 'Feature individual text' in res.text

    res = client.post(f'/admin/complaints/{complaint_id}/resolve', data={
        'action': 'accept', 'admin_comment': 'Accepted by test'
    }, follow_redirects=True)
    assert res.status_code == 200

    with app.app_context():
        complaint = db.session.get(Complaint, complaint_id)
        answer = db.session.get(Answer, answer_id)
        assert complaint.status == 'accepted'
        assert complaint.resolved_by_id == data.admin_id
        assert answer.is_correct is True
        assert answer.points_earned == 3
        assert Team.query.filter_by(
            name='Complaint Isolation Team'
        ).one().score == 70


def test_team_session_sharing_breaks_writing_rights_and_completion(
        client, app, data):
    login(client, 'player2')
    res = _create_team(
        client, data.active_event_id, data.team_quiz_id,
        'Shared Session Team', max_size=2
    )
    assert res.status_code == 200
    with app.app_context():
        team = Team.query.filter_by(name='Shared Session Team').one()
        team_id = team.id
        token = team.invite_token

    res = client.get(
        f'/quiz/event/{data.active_event_id}/start'
        f'?quiz_id={data.team_quiz_id}'
    )
    assert res.status_code == 200
    with app.app_context():
        session = QuizSession.query.filter_by(
            team_id=team_id, quiz_id=data.team_quiz_id
        ).one()
        session_id = session.id
        assert session.active_writer_id == data.player2_id

    res = client.get(
        f'/api/events/{data.active_event_id}/quiz'
        f'?quiz_id={data.team_quiz_id}'
    )
    quiz_data = res.get_json()
    assert quiz_data['session']['id'] == session_id
    assert quiz_data['quiz']['can_write'] is True
    assert quiz_data['groups'][0]['break_after'] is True
    assert quiz_data['groups'][-1]['break_after'] is False
    assert quiz_data['total_questions'] == 3

    logout(client)
    login(client, 'player3')
    client.get(f'/quiz/team/invite/{token}', follow_redirects=True)

    res = client.get(
        f'/api/events/{data.active_event_id}/session'
        f'?quiz_id={data.team_quiz_id}'
    )
    state = res.get_json()
    assert state['session_id'] == session_id
    assert state['active_writer_id'] == data.player2_id
    assert state['can_write'] is False

    res = post_json(client, '/api/quiz/save_answer', {
        'question_id': data.team_q1_id,
        'answer': 'b',
        'quiz_id': data.team_quiz_id,
        'event_id': data.active_event_id,
    })
    assert res.status_code == 403

    res = post_json(
        client,
        f'/api/events/{data.active_event_id}/session/pass_writing',
        {'quiz_id': data.team_quiz_id, 'user_id': data.player2_id}
    )
    assert res.status_code == 403

    # The captain can pass the writing rights, but only to a team member.
    logout(client)
    login(client, 'player2')
    res = post_json(
        client,
        f'/api/events/{data.active_event_id}/session/pass_writing',
        {'quiz_id': data.team_quiz_id, 'user_id': data.player3_id}
    )
    assert res.status_code == 200

    res = post_json(
        client,
        f'/api/events/{data.active_event_id}/session/pass_writing',
        {'quiz_id': data.team_quiz_id, 'user_id': data.player4_id}
    )
    assert res.status_code == 400

    logout(client)
    login(client, 'player3')
    res = post_json(client, '/api/quiz/save_answer', {
        'question_id': data.team_q1_id,
        'answer': 'b',
        'quiz_id': data.team_quiz_id,
        'event_id': data.active_event_id,
    })
    assert res.status_code == 200
    assert res.get_json()['team_score'] == 10

    # The former writer cannot answer until the rights are passed back.
    logout(client)
    login(client, 'player2')
    res = post_json(client, '/api/quiz/save_answer', {
        'question_id': data.team_q2_id,
        'answer': 'Budapest',
        'quiz_id': data.team_quiz_id,
        'event_id': data.active_event_id,
    })
    assert res.status_code == 403
    res = post_json(
        client,
        f'/api/events/{data.active_event_id}/update_progress',
        {'quiz_id': data.team_quiz_id, 'group_index': 1}
    )
    assert res.status_code == 403

    res = post_json(
        client,
        f'/api/events/{data.active_event_id}/session/pass_writing',
        {'quiz_id': data.team_quiz_id, 'user_id': data.player2_id}
    )
    assert res.status_code == 200
    res = post_json(
        client,
        f'/api/events/{data.active_event_id}/update_progress',
        {'quiz_id': data.team_quiz_id, 'group_index': 1}
    )
    assert res.status_code == 200
    assert res.get_json()['current_group_index'] == 1

    res = post_json(
        client, f'/api/events/{data.active_event_id}/complete',
        {'quiz_id': data.team_quiz_id}
    )
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(QuizSession, session_id).is_completed is True
        attempts = QuizAttempt.query.filter_by(session_id=session_id).all()
        assert len(attempts) >= 1
        assert all(attempt.is_completed for attempt in attempts)

    res = client.get(
        f'/api/events/{data.active_event_id}/results'
        f'?quiz_id={data.team_quiz_id}'
    )
    results = res.get_json()
    assert results['is_completed'] is True
    assert results['team_score'] == 10
    assert results['team_name'] == 'Shared Session Team'

    res = client.get(
        f'/quiz/event/{data.active_event_id}/results'
        f'?quiz_id={data.team_quiz_id}'
    )
    assert res.status_code == 200
    assert 'Team Total Score' in res.text

    # A member who already completed the team quiz cannot start over in a new team.
    logout(client)
    login(client, 'player3')
    res = _create_team(
        client, data.active_event_id, data.team_quiz_id,
        'New Team After Completion', max_size=2
    )
    assert res.status_code == 200
    assert 'already completed' in res.text.lower()

    # Leaving the team returns to the event page, not to an unrelated page.
    res = client.post(f'/quiz/team/{team_id}/leave', follow_redirects=False)
    assert res.status_code == 302
    assert res.headers['Location'].endswith(
        f'/quiz/event/{data.active_event_id}'
    )


def test_team_timer_expiry_completes_the_shared_session(client, app, data):
    login(client, 'player2')
    _create_team(
        client, data.active_event_id, data.team_quiz_id,
        'Expiring Session Team', max_size=2
    )
    client.get(
        f'/quiz/event/{data.active_event_id}/start'
        f'?quiz_id={data.team_quiz_id}'
    )
    with app.app_context():
        session = QuizSession.query.filter_by(
            team_id=Team.query.filter_by(name='Expiring Session Team').one().id,
            quiz_id=data.team_quiz_id
        ).one()
        session.timer_ends_at = datetime.now() - timedelta(minutes=1)
        db.session.commit()
        session_id = session.id

    res = post_json(client, '/api/quiz/save_answer', {
        'question_id': data.team_q1_id,
        'answer': 'b',
        'quiz_id': data.team_quiz_id,
        'event_id': data.active_event_id,
    })
    assert res.status_code == 400
    assert res.get_json()['expired'] is True

    with app.app_context():
        assert db.session.get(QuizSession, session_id).is_completed is True

    res = client.get(
        f'/api/events/{data.active_event_id}/session'
        f'?quiz_id={data.team_quiz_id}'
    )
    assert res.status_code == 200
    assert res.get_json()['is_completed'] is True
    assert res.get_json()['remaining_seconds'] == 0


def test_individual_results_hide_team_score(client, data):
    login(client, 'player4')
    client.get(
        f'/quiz/event/{data.active_event_id}/register'
        f'?quiz_id={data.individual_quiz_id}', follow_redirects=True
    )
    client.get(
        f'/quiz/event/{data.active_event_id}/start'
        f'?quiz_id={data.individual_quiz_id}', follow_redirects=True
    )
    res = post_json(client, '/api/quiz/save_answer', {
        'question_id': data.individual_q1_id,
        'answer': 'a',
        'quiz_id': data.individual_quiz_id,
        'event_id': data.active_event_id,
    })
    assert res.status_code == 200
    post_json(
        client, f'/api/events/{data.active_event_id}/complete',
        {'quiz_id': data.individual_quiz_id}
    )

    res = client.get(
        f'/api/events/{data.active_event_id}/results'
        f'?quiz_id={data.individual_quiz_id}'
    )
    results = res.get_json()
    assert results['is_completed'] is True
    assert results['team_score'] == 0
    assert results['team_name'] == 'player4'
    assert results['user_points_earned'] == 4

    res = client.get(
        f'/quiz/event/{data.active_event_id}/results'
        f'?quiz_id={data.individual_quiz_id}'
    )
    assert res.status_code == 200
    assert 'Your Score' in res.text
    assert 'Team Total Score' not in res.text


def test_admin_hierarchy_and_complaint_routing(client, app, data):
    # A normal admin cannot manage administrators.
    login(client, 'admin')
    res = client.get('/admin/admins')
    assert res.status_code == 302
    assert res.headers['Location'].endswith('/admin/dashboard')
    res = client.post('/admin/admins', data={
        'username': 'forbidden-admin', 'email': 'forbidden@example.com',
        'password': 'secret1', 'password2': 'secret1',
    })
    assert res.status_code == 302
    with app.app_context():
        assert User.query.filter_by(username='forbidden-admin').count() == 0

    # The first/super administrator can create and revoke another admin.
    logout(client)
    login(client, 'csaba')
    res = client.post('/admin/admins', data={
        'username': 'admin2', 'email': 'admin2@example.com',
        'password': 'secret1', 'password2': 'secret1',
    }, follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        admin2 = User.query.filter_by(username='admin2').one()
        assert admin2.is_admin is True
        assert admin2.is_superadmin is False
        admin2_id = admin2.id

    res = client.post('/admin/admins', data={
        'username': 'admin2', 'email': 'another@example.com',
        'password': 'secret1', 'password2': 'secret1',
    }, follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        assert User.query.filter_by(username='admin2').count() == 1

    res = client.post(
        f'/admin/admins/{admin2_id}/revoke', follow_redirects=True
    )
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(User, admin2_id).is_admin is False

    # The superadmin cannot revoke their own rights.
    res = client.post(
        f'/admin/admins/{data.superadmin_id}/revoke', follow_redirects=True
    )
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(User, data.superadmin_id).is_admin is True
        assert db.session.get(User, data.superadmin_id).is_superadmin is True

    # Complaint routing: a normal admin only sees and resolves their own quizzes.
    with app.app_context():
        individual_answer = Answer(
            user_id=data.player1_id, question_id=data.individual_q2_id,
            selected_answer='Wrong', is_correct=False, points_earned=0
        )
        team_answer = Answer(
            user_id=data.player1_id, question_id=data.team_q1_id,
            selected_answer='a', is_correct=False, points_earned=0
        )
        db.session.add_all([individual_answer, team_answer])
        db.session.flush()
        individual_complaint = Complaint(
            answer_id=individual_answer.id, user_id=data.player1_id,
            quiz_id=data.individual_quiz_id, reason='typo', status='pending'
        )
        team_complaint = Complaint(
            answer_id=team_answer.id, user_id=data.player1_id,
            quiz_id=data.team_quiz_id, reason='typo', status='pending'
        )
        db.session.add_all([individual_complaint, team_complaint])
        db.session.commit()
        individual_complaint_id = individual_complaint.id
        team_complaint_id = team_complaint.id

    logout(client)
    login(client, 'admin')
    res = client.get('/admin/complaints')
    assert res.status_code == 200
    assert 'Feature individual text' in res.text
    assert 'Feature team MC' not in res.text

    res = client.post(
        f'/admin/complaints/{team_complaint_id}/resolve',
        data={'action': 'accept', 'admin_comment': 'not mine'},
        follow_redirects=True
    )
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(Complaint, team_complaint_id).status == 'pending'

    res = client.post(
        f'/admin/complaints/{individual_complaint_id}/resolve',
        data={'action': 'accept', 'admin_comment': 'mine'},
        follow_redirects=True
    )
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(
            Complaint, individual_complaint_id
        ).status == 'accepted'

    # The superadmin sees and can resolve every complaint.
    logout(client)
    login(client, 'csaba')
    res = client.get('/admin/complaints')
    assert res.status_code == 200
    assert 'Feature individual text' in res.text
    assert 'Feature team MC' in res.text
    res = client.post(
        f'/admin/complaints/{team_complaint_id}/resolve',
        data={'action': 'accept', 'admin_comment': 'owner'},
        follow_redirects=True
    )
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(
            Complaint, team_complaint_id
        ).status == 'accepted'


def test_schema_upgrader_adds_columns_and_backfills_legacy_data(tmp_path):
    database_path = tmp_path / 'legacy.db'
    connection = sqlite3.connect(database_path)
    connection.executescript(
        """
        CREATE TABLE user (
            id INTEGER PRIMARY KEY,
            username VARCHAR(64) NOT NULL UNIQUE,
            email VARCHAR(120) NOT NULL UNIQUE,
            password_hash VARCHAR(256),
            is_admin BOOLEAN,
            team_id INTEGER
        );
        CREATE TABLE quiz (
            id INTEGER PRIMARY KEY,
            title VARCHAR(128) NOT NULL,
            description TEXT,
            instant_feedback BOOLEAN,
            show_score_at_end BOOLEAN,
            show_correct_answers_at_end BOOLEAN
        );
        CREATE TABLE question_group (
            id INTEGER PRIMARY KEY,
            quiz_id INTEGER NOT NULL,
            name VARCHAR(128) NOT NULL,
            description TEXT,
            "order" INTEGER,
            allow_backtrack BOOLEAN
        );
        CREATE TABLE question (
            id INTEGER PRIMARY KEY,
            quiz_id INTEGER NOT NULL,
            group_id INTEGER,
            question_text TEXT NOT NULL,
            question_type VARCHAR(20),
            option_a VARCHAR(256),
            option_b VARCHAR(256),
            option_c VARCHAR(256),
            option_d VARCHAR(256),
            correct_answer TEXT,
            correct_answers TEXT,
            points INTEGER,
            "order" INTEGER,
            requires_review BOOLEAN
        );
        CREATE TABLE event (
            id INTEGER PRIMARY KEY,
            name VARCHAR(128) NOT NULL,
            description TEXT,
            start_time DATETIME NOT NULL,
            end_time DATETIME NOT NULL,
            is_active BOOLEAN,
            quiz_id INTEGER NOT NULL
        );
        CREATE TABLE quiz_attempt (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            event_id INTEGER NOT NULL,
            is_completed BOOLEAN,
            completed_at DATETIME,
            current_group_index INTEGER,
            highest_group_index INTEGER
        );
        CREATE TABLE answer (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            selected_answer TEXT,
            is_correct BOOLEAN,
            points_earned INTEGER,
            timestamp DATETIME,
            is_reviewed BOOLEAN,
            review_comment TEXT
        );
        """
    )
    connection.execute(
        "INSERT INTO user (id, username, email, is_admin) "
        "VALUES (1, 'csaba', 'csaba@legacy.local', 1)"
    )
    connection.execute(
        "INSERT INTO quiz (id, title, description, instant_feedback) "
        "VALUES (1, 'Legacy Quiz', 'Legacy quiz', 0)"
    )
    connection.execute(
        "INSERT INTO question_group (id, quiz_id, name, \"order\", allow_backtrack) "
        "VALUES (1, 1, 'Legacy Block', 0, 1)"
    )
    connection.execute(
        "INSERT INTO question (id, quiz_id, group_id, question_text, "
        "question_type, points, \"order\") "
        "VALUES (1, 1, 1, 'Legacy question', 'free_text', 1, 0)"
    )
    connection.execute(
        "INSERT INTO event (id, name, start_time, end_time, is_active, quiz_id) "
        "VALUES (1, 'Legacy Event', '2026-01-01 10:00:00', "
        "'2026-01-02 10:00:00', 0, 1)"
    )
    connection.execute(
        "INSERT INTO quiz_attempt (id, user_id, event_id, is_completed, "
        "completed_at, current_group_index, highest_group_index) "
        "VALUES (1, 1, 1, 1, '2026-01-01 11:00:00', 0, 0)"
    )
    connection.execute(
        "INSERT INTO answer (id, user_id, question_id, selected_answer, "
        "is_correct, points_earned, is_reviewed) "
        "VALUES (1, 1, 1, 'answer', 0, 0, 0)"
    )
    connection.commit()
    connection.close()

    class LegacyConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f'sqlite:///{database_path}'
        WTF_CSRF_ENABLED = False

    legacy_app = create_app(LegacyConfig)
    with legacy_app.app_context():
        inspector = inspect(db.engine)
        quiz_columns = {
            column['name'] for column in inspector.get_columns('quiz')
        }
        assert {
            'created_at', 'owner_id', 'team_mode', 'team_size',
            'time_limit_minutes', 'number_of_blocks', 'questions_per_block',
            'allow_breaks'
        }.issubset(quiz_columns)
        assert 'is_superadmin' in {
            column['name'] for column in inspector.get_columns('user')
        }
        assert 'break_after' in {
            column['name'] for column in inspector.get_columns('question_group')
        }
        assert 'image_filename' in {
            column['name'] for column in inspector.get_columns('question')
        }
        assert {'quiz_id', 'session_id', 'started_at'}.issubset({
            column['name'] for column in inspector.get_columns('quiz_attempt')
        })
        assert {'session_id', 'updated_at'}.issubset({
            column['name'] for column in inspector.get_columns('answer')
        })
        assert 'event_quizzes' in inspector.get_table_names()

        event = db.session.get(Event, 1)
        quiz = db.session.get(Quiz, 1)
        attempt = db.session.get(QuizAttempt, 1)

        assert [linked.id for linked in event.quiz_list] == [1]
        assert quiz.owner_id == 1
        assert quiz.created_at is not None
        assert quiz.team_mode == 'team'
        assert quiz.team_size == 4
        assert attempt.quiz_id == 1
        assert attempt.started_at is not None
        assert db.session.get(User, 1).is_superadmin is True
