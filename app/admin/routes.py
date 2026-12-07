from datetime import datetime
from functools import wraps
from pathlib import Path
from uuid import uuid4

from flask import current_app, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from flask_babel import _
from sqlalchemy import or_

from app.admin import bp
from app.models import (
    Quiz, Question, QuestionGroup, Event, Team, User, Answer, Complaint,
    QuizAttempt, QuizSession, EventRegistration
)
from app.admin.forms import (
    QuizForm, QuestionForm, QuestionGroupForm, EventForm, TeamForm, AdminForm
)
from app import db


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash(_('Admin access required'))
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function


def superadmin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.can_manage_admins:
            flash(_('Only the first administrator can manage administrators'))
            return redirect(url_for('admin.dashboard'))
        return f(*args, **kwargs)
    return decorated_function


def _quiz_choices():
    quizzes = Quiz.query.order_by(Quiz.created_at.desc().nullslast(), Quiz.title).all()
    return [(q.id, f"{q.title} ({q.created_at.strftime('%Y-%m-%d') if q.created_at else '-'})") for q in quizzes]


def _set_event_quizzes(event, quiz_ids):
    quizzes = Quiz.query.filter(Quiz.id.in_(quiz_ids)).all() if quiz_ids else []
    event.quizzes = quizzes
    event.quiz_id = quizzes[0].id if quizzes else event.quiz_id


def _can_manage_quiz(quiz):
    return current_user.can_manage_admins or quiz.owner_id in (None, current_user.id)


def _save_question_image(upload):
    if not upload or not upload.filename:
        return None

    extension = Path(upload.filename).suffix.lower()
    signatures = {
        '.png': lambda data: data.startswith(b'\x89PNG\r\n\x1a\n'),
        '.jpg': lambda data: data.startswith(b'\xff\xd8\xff'),
        '.jpeg': lambda data: data.startswith(b'\xff\xd8\xff'),
        '.gif': lambda data: data.startswith((b'GIF87a', b'GIF89a')),
        '.webp': lambda data: data.startswith(b'RIFF') and data[8:12] == b'WEBP',
    }
    data = upload.stream.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024 or extension not in signatures or not signatures[extension](data):
        raise ValueError(_('Please upload a valid PNG, JPEG, GIF, or WebP image smaller than 5 MB.'))

    filename = f'{uuid4().hex}{extension}'
    folder = Path(current_app.static_folder) / 'uploads' / 'questions'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / filename).write_bytes(data)
    return filename


def _delete_question_image(filename):
    if not filename or Path(filename).name != filename:
        return
    image_path = Path(current_app.static_folder) / 'uploads' / 'questions' / filename
    image_path.unlink(missing_ok=True)


@bp.route('/dashboard')
@login_required
@admin_required
def dashboard():
    quizzes = Quiz.query.order_by(Quiz.created_at.desc().nullslast(), Quiz.id.desc()).all()
    events = Event.query.order_by(Event.start_time.desc()).all()
    teams = Team.query.all()

    if current_user.can_manage_admins:
        complaints = Complaint.query.order_by(Complaint.created_at.desc()).all()
    else:
        owned_quiz_ids = [q.id for q in quizzes if _can_manage_quiz(q)]
        complaints = Complaint.query.filter(Complaint.quiz_id.in_(owned_quiz_ids)).order_by(Complaint.created_at.desc()).all() if owned_quiz_ids else []

    admin_users = User.query.filter_by(is_admin=True).order_by(User.id).all() if current_user.can_manage_admins else []
    return render_template(
        'admin/dashboard.html', quizzes=quizzes, events=events, teams=teams,
        complaints=complaints, admin_users=admin_users,
        can_manage_admins=current_user.can_manage_admins
    )


@bp.route('/quiz/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create_quiz():
    form = QuizForm()
    if form.validate_on_submit():
        quiz = Quiz(
            title=form.title.data,
            description=form.description.data,
            owner_id=current_user.id,
            instant_feedback=form.instant_feedback.data,
            show_score_at_end=form.show_score_at_end.data,
            show_correct_answers_at_end=form.show_correct_answers_at_end.data,
            team_mode=form.team_mode.data or 'team',
            team_size=form.team_size.data or 4,
            time_limit_minutes=form.time_limit_minutes.data,
            number_of_blocks=form.number_of_blocks.data or 0,
            questions_per_block=form.questions_per_block.data or 0,
            allow_breaks=form.allow_breaks.data,
            created_at=datetime.now()
        )
        db.session.add(quiz)
        db.session.commit()
        flash(_('Quiz created successfully'))
        return redirect(url_for('admin.edit_quiz', quiz_id=quiz.id))
    return render_template('admin/create_quiz.html', form=form)


@bp.route('/quiz/<int:quiz_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_quiz(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not _can_manage_quiz(quiz):
        flash(_('You can only edit quizzes that you created'))
        return redirect(url_for('admin.dashboard'))

    form = QuizForm(obj=quiz)
    if form.validate_on_submit():
        quiz.title = form.title.data
        quiz.description = form.description.data
        quiz.instant_feedback = form.instant_feedback.data
        quiz.show_score_at_end = form.show_score_at_end.data
        quiz.show_correct_answers_at_end = form.show_correct_answers_at_end.data
        quiz.team_mode = form.team_mode.data or 'team'
        quiz.team_size = form.team_size.data or 4
        quiz.time_limit_minutes = form.time_limit_minutes.data
        quiz.number_of_blocks = form.number_of_blocks.data or 0
        quiz.questions_per_block = form.questions_per_block.data or 0
        quiz.allow_breaks = form.allow_breaks.data
        db.session.commit()
        flash(_('Quiz updated successfully'))
        return redirect(url_for('admin.edit_quiz', quiz_id=quiz.id))

    groups = QuestionGroup.query.filter_by(quiz_id=quiz_id).order_by(QuestionGroup.order).all()
    questions = Question.query.filter_by(quiz_id=quiz_id).order_by(Question.order).all()
    requested_group_id = request.args.get('group_id')
    group_ids = {group.id for group in groups}
    if requested_group_id == 'none':
        selected_group_id = None
    elif requested_group_id is not None:
        selected_group_id = request.args.get('group_id', type=int)
        if selected_group_id not in group_ids:
            selected_group_id = groups[0].id if groups else None
    else:
        selected_group_id = groups[0].id if groups else None
    return render_template(
        'admin/edit_quiz.html', quiz=quiz, questions=questions, groups=groups,
        form=form, selected_group_id=selected_group_id
    )


@bp.route('/quiz/<int:quiz_id>/generate', methods=['POST'])
@login_required
@admin_required
def generate_quiz_structure(quiz_id):
    """Generate the configured number of blocks and blank questions.

    Existing content is kept; only missing blocks/questions are added so the
    administrator can freely edit the generated questions afterwards.
    """
    quiz = Quiz.query.get_or_404(quiz_id)
    if not _can_manage_quiz(quiz):
        flash(_('You can only edit quizzes that you created'))
        return redirect(url_for('admin.dashboard'))

    block_count = int(request.form.get('number_of_blocks') or quiz.number_of_blocks or 0)
    per_block = int(request.form.get('questions_per_block') or quiz.questions_per_block or 0)
    if block_count <= 0 or per_block <= 0:
        flash(_('Set the number of blocks and questions per block first'))
        return redirect(url_for('admin.edit_quiz', quiz_id=quiz.id))

    quiz.number_of_blocks = block_count
    quiz.questions_per_block = per_block

    groups = QuestionGroup.query.filter_by(quiz_id=quiz.id).order_by(QuestionGroup.order).all()
    while len(groups) < block_count:
        index = len(groups)
        group = QuestionGroup(
            quiz_id=quiz.id,
            name=_('Block %(number)s', number=index + 1),
            description='',
            allow_backtrack=False,
            break_after=quiz.allow_breaks and index < block_count - 1,
            order=index
        )
        db.session.add(group)
        db.session.flush()
        groups.append(group)

    for index, group in enumerate(groups[:block_count]):
        # Keep generated breaks consistent with the quiz setting, also when
        # the administrator increases the number of blocks later.
        group.break_after = bool(quiz.allow_breaks and index < block_count - 1)
        existing = Question.query.filter_by(quiz_id=quiz.id, group_id=group.id).count()
        for _i in range(max(0, per_block - existing)):
            order = Question.query.filter_by(quiz_id=quiz.id).count()
            db.session.add(Question(
                quiz_id=quiz.id,
                group_id=group.id,
                question_text=_('New question'),
                question_type='free_text',
                points=1,
                order=order
            ))

    db.session.commit()
    flash(_('Blocks and questions generated. You can edit them below.'))
    return redirect(url_for('admin.edit_quiz', quiz_id=quiz.id))


@bp.route('/quiz/<int:quiz_id>/group/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_group(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not _can_manage_quiz(quiz):
        flash(_('You can only edit quizzes that you created'))
        return redirect(url_for('admin.dashboard'))
    form = QuestionGroupForm()
    if form.validate_on_submit():
        group_count = QuestionGroup.query.filter_by(quiz_id=quiz_id).count()
        group = QuestionGroup(
            quiz_id=quiz_id,
            name=form.name.data,
            description=form.description.data,
            allow_backtrack=form.allow_backtrack.data,
            break_after=form.break_after.data,
            order=group_count
        )
        db.session.add(group)
        db.session.commit()
        flash(_('Question block added successfully'))
        return redirect(url_for('admin.edit_quiz', quiz_id=quiz_id))
    return render_template('admin/add_group.html', form=form, quiz=quiz)


@bp.route('/group/<int:group_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_group(group_id):
    group = QuestionGroup.query.get_or_404(group_id)
    if not _can_manage_quiz(group.quiz):
        flash(_('You can only edit quizzes that you created'))
        return redirect(url_for('admin.dashboard'))
    form = QuestionGroupForm(obj=group)
    if form.validate_on_submit():
        group.name = form.name.data
        group.description = form.description.data
        group.allow_backtrack = form.allow_backtrack.data
        group.break_after = form.break_after.data
        db.session.commit()
        flash(_('Question block updated successfully'))
        return redirect(url_for('admin.edit_quiz', quiz_id=group.quiz_id))
    return render_template('admin/edit_group.html', form=form, group=group)


@bp.route('/group/<int:group_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_group(group_id):
    group = QuestionGroup.query.get_or_404(group_id)
    quiz_id = group.quiz_id
    if not _can_manage_quiz(group.quiz):
        flash(_('You can only edit quizzes that you created'))
        return redirect(url_for('admin.dashboard'))
    # Unset group_id on associated questions so they are not lost
    Question.query.filter_by(group_id=group_id).update({'group_id': None})
    db.session.delete(group)
    db.session.commit()
    flash(_('Question block deleted'))
    return redirect(url_for('admin.edit_quiz', quiz_id=quiz_id))


@bp.route('/quiz/<int:quiz_id>/question/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_question(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not _can_manage_quiz(quiz):
        flash(_('You can only edit quizzes that you created'))
        return redirect(url_for('admin.dashboard'))
    form = QuestionForm()
    groups = QuestionGroup.query.filter_by(quiz_id=quiz_id).order_by(QuestionGroup.order).all()
    form.group_id.choices = [(0, _('-- No Block (Default) --'))] + [(g.id, g.name) for g in groups]
    if request.method == 'GET':
        requested_group_id = request.args.get('group_id', type=int)
        if requested_group_id in {group.id for group in groups}:
            form.group_id.data = requested_group_id

    if form.validate_on_submit():
        question_count = Question.query.filter_by(quiz_id=quiz_id).count()
        selected_group = form.group_id.data if form.group_id.data and form.group_id.data > 0 else None
        try:
            image_filename = _save_question_image(form.question_image.data)
        except ValueError as exc:
            flash(str(exc))
            return render_template(
                'admin/add_question.html', form=form, quiz=quiz,
                selected_group_id=selected_group
            )
        question = Question(
            quiz_id=quiz_id,
            group_id=selected_group,
            question_text=form.question_text.data,
            image_filename=image_filename,
            question_type=form.question_type.data or 'free_text',
            option_a=form.option_a.data,
            option_b=form.option_b.data,
            option_c=form.option_c.data,
            option_d=form.option_d.data,
            correct_answer=form.correct_answer.data,
            correct_answers=form.correct_answers.data,
            points=form.points.data if form.points.data is not None else 1,
            requires_review=form.requires_review.data,
            order=question_count
        )
        db.session.add(question)
        db.session.commit()
        flash(_('Question added successfully'))
        return redirect(url_for(
            'admin.edit_quiz', quiz_id=quiz_id,
            group_id=selected_group if selected_group is not None else 'none'
        ))
    selected_group_id = form.group_id.data if form.group_id.data and form.group_id.data > 0 else None
    return render_template(
        'admin/add_question.html', form=form, quiz=quiz,
        selected_group_id=selected_group_id
    )


@bp.route('/question/<int:question_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_question(question_id):
    question = Question.query.get_or_404(question_id)
    quiz_id = question.quiz_id
    if not _can_manage_quiz(question.quiz):
        flash(_('You can only edit quizzes that you created'))
        return redirect(url_for('admin.dashboard'))
    image_filename = question.image_filename
    group_id = question.group_id
    db.session.delete(question)
    db.session.commit()
    _delete_question_image(image_filename)
    flash(_('Question deleted'))
    return redirect(url_for(
        'admin.edit_quiz', quiz_id=quiz_id,
        group_id=group_id if group_id is not None else 'none'
    ))


@bp.route('/question/<int:question_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_question(question_id):
    question = Question.query.get_or_404(question_id)
    if not _can_manage_quiz(question.quiz):
        flash(_('You can only edit quizzes that you created'))
        return redirect(url_for('admin.dashboard'))
    form = QuestionForm()
    groups = QuestionGroup.query.filter_by(quiz_id=question.quiz_id).order_by(QuestionGroup.order).all()
    form.group_id.choices = [(0, _('-- No Block (Default) --'))] + [(g.id, g.name) for g in groups]

    if form.validate_on_submit():
        old_image_filename = question.image_filename
        try:
            new_image_filename = _save_question_image(form.question_image.data)
        except ValueError as exc:
            flash(str(exc))
            return render_template('admin/edit_question.html', form=form, question=question)

        question.group_id = form.group_id.data if form.group_id.data and form.group_id.data > 0 else None
        question.question_text = form.question_text.data
        if new_image_filename:
            question.image_filename = new_image_filename
        elif form.remove_image.data:
            question.image_filename = None
        question.question_type = form.question_type.data or 'free_text'
        question.option_a = form.option_a.data
        question.option_b = form.option_b.data
        question.option_c = form.option_c.data
        question.option_d = form.option_d.data
        question.correct_answer = form.correct_answer.data
        question.correct_answers = form.correct_answers.data
        question.points = form.points.data if form.points.data is not None else 1
        question.requires_review = form.requires_review.data
        db.session.commit()
        if old_image_filename != question.image_filename:
            _delete_question_image(old_image_filename)
        flash(_('Question updated successfully'))
        return redirect(url_for(
            'admin.edit_quiz', quiz_id=question.quiz_id,
            group_id=question.group_id if question.group_id is not None else 'none'
        ))

    if request.method == 'GET':
        form.group_id.data = question.group_id or 0
        form.question_text.data = question.question_text
        form.question_type.data = question.question_type
        form.option_a.data = question.option_a
        form.option_b.data = question.option_b
        form.option_c.data = question.option_c
        form.option_d.data = question.option_d
        form.correct_answer.data = question.correct_answer
        form.correct_answers.data = question.correct_answers
        form.points.data = question.points
        form.requires_review.data = question.requires_review

    return render_template('admin/edit_question.html', form=form, question=question)


@bp.route('/quiz/<int:quiz_id>/reorder', methods=['POST'])
@login_required
@admin_required
def reorder_questions(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not _can_manage_quiz(quiz):
        return {'error': _('You can only edit quizzes that you created')}, 403
    data = request.get_json() or {}
    question_ids = data.get('question_ids', [])
    raw_group_id = data.get('group_id')
    try:
        group_id = None if raw_group_id in (None, 'none', '') else int(raw_group_id)
        ordered_ids = [int(question_id) for question_id in question_ids]
    except (TypeError, ValueError):
        return {'error': _('Invalid question order')}, 400

    if group_id is not None and not QuestionGroup.query.filter_by(
        id=group_id, quiz_id=quiz_id
    ).first():
        return {'error': _('Invalid question block')}, 400

    questions = Question.query.filter_by(quiz_id=quiz_id, group_id=group_id).all()
    questions_by_id = {question.id: question for question in questions}
    if len(ordered_ids) != len(questions_by_id) or set(ordered_ids) != set(questions_by_id):
        return {'error': _('Question order does not match this block')}, 400

    for index, question_id in enumerate(ordered_ids):
        questions_by_id[question_id].order = index

    db.session.commit()
    return {'success': True}


@bp.route('/event/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create_event():
    form = EventForm()
    form.quiz_ids.choices = _quiz_choices()
    if form.validate_on_submit():
        event = Event(
            name=form.name.data,
            description=form.description.data,
            start_time=form.start_time.data,
            end_time=form.end_time.data,
            is_active=form.is_active.data,
            quiz_id=form.quiz_ids.data[0]
        )
        db.session.add(event)
        db.session.flush()
        _set_event_quizzes(event, form.quiz_ids.data)
        db.session.commit()
        flash(_('Event created successfully'))
        return redirect(url_for('admin.dashboard'))
    return render_template('admin/create_event.html', form=form)


@bp.route('/event/<int:event_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_event(event_id):
    event = Event.query.get_or_404(event_id)
    form = EventForm(obj=event)
    form.quiz_ids.choices = _quiz_choices()
    if request.method == 'GET':
        form.quiz_ids.data = [q.id for q in event.quiz_list]
        form.is_active.data = event.is_active

    if form.validate_on_submit():
        event.name = form.name.data
        event.description = form.description.data
        event.start_time = form.start_time.data
        event.end_time = form.end_time.data
        event.is_active = form.is_active.data
        if form.quiz_ids.data:
            event.quiz_id = form.quiz_ids.data[0]
            _set_event_quizzes(event, form.quiz_ids.data)
        db.session.commit()
        flash(_('Event updated successfully'))
        return redirect(url_for('admin.dashboard'))
    return render_template('admin/create_event.html', form=form, event=event)


@bp.route('/event/<int:event_id>/toggle', methods=['POST'])
@login_required
@admin_required
def toggle_event(event_id):
    event = Event.query.get_or_404(event_id)
    event.is_active = not event.is_active
    db.session.commit()
    if event.is_active:
        flash(_('Event activated'))
    else:
        flash(_('Event deactivated'))
    return redirect(url_for('admin.dashboard'))


@bp.route('/event/<int:event_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_event(event_id):
    event = Event.query.get_or_404(event_id)
    team_ids = [team.id for team in event.teams]
    if team_ids:
        User.query.filter(User.team_id.in_(team_ids)).update({'team_id': None}, synchronize_session=False)
    QuizAttempt.query.filter_by(event_id=event.id).delete(synchronize_session=False)
    QuizSession.query.filter_by(event_id=event.id).delete(synchronize_session=False)
    EventRegistration.query.filter_by(event_id=event.id).delete(synchronize_session=False)
    Team.query.filter_by(event_id=event.id).delete(synchronize_session=False)
    db.session.delete(event)
    db.session.commit()
    flash(_('Event deleted'))
    return redirect(url_for('admin.dashboard'))


@bp.route('/team/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create_team():
    form = TeamForm()
    form.event_id.choices = [(e.id, e.name) for e in Event.query.all()]
    if form.validate_on_submit():
        team = Team(
            name=form.name.data,
            max_size=min(form.max_size.data or 4, 4),
            event_id=form.event_id.data
        )
        db.session.add(team)
        db.session.commit()
        flash(_('Team created successfully'))
        return redirect(url_for('admin.dashboard'))
    return render_template('admin/create_team.html', form=form)


@bp.route('/team/<int:team_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_team(team_id):
    team = Team.query.get_or_404(team_id)
    User.query.filter_by(team_id=team.id).update({'team_id': None}, synchronize_session=False)
    db.session.delete(team)
    db.session.commit()
    flash(_('Team deleted'))
    return redirect(url_for('admin.dashboard'))


@bp.route('/admins', methods=['GET', 'POST'])
@login_required
@superadmin_required
def manage_admins():
    form = AdminForm()
    if form.validate_on_submit():
        if User.query.filter(or_(User.username == form.username.data, User.email == form.email.data)).first():
            flash(_('Username or email is already in use'))
        else:
            admin = User(
                username=form.username.data,
                email=form.email.data,
                is_admin=True,
                is_superadmin=False
            )
            admin.set_password(form.password.data)
            db.session.add(admin)
            db.session.commit()
            flash(_('Administrator created successfully'))
            return redirect(url_for('admin.manage_admins'))
    admins = User.query.filter_by(is_admin=True).order_by(User.id).all()
    return render_template('admin/admins.html', form=form, admins=admins)


@bp.route('/admins/<int:user_id>/revoke', methods=['POST'])
@login_required
@superadmin_required
def revoke_admin(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id or user.is_superadmin:
        flash(_('This administrator cannot be removed'))
    else:
        user.is_admin = False
        db.session.commit()
        flash(_('Administrator rights removed'))
    return redirect(url_for('admin.manage_admins'))


@bp.route('/complaints')
@login_required
@admin_required
def complaints():
    if current_user.can_manage_admins:
        complaint_list = Complaint.query.order_by(Complaint.created_at.desc()).all()
    else:
        owned_quiz_ids = [q.id for q in Quiz.query.filter_by(owner_id=current_user.id).all()]
        complaint_list = Complaint.query.filter(Complaint.quiz_id.in_(owned_quiz_ids)).order_by(Complaint.created_at.desc()).all() if owned_quiz_ids else []
    return render_template('admin/complaints.html', complaints=complaint_list)


@bp.route('/complaints/<int:complaint_id>/resolve', methods=['POST'])
@login_required
@admin_required
def resolve_complaint(complaint_id):
    complaint = Complaint.query.get_or_404(complaint_id)
    quiz = complaint.quiz
    if not _can_manage_quiz(quiz):
        flash(_('You can only handle complaints for your own quizzes'))
        return redirect(url_for('admin.complaints'))

    action = request.form.get('action')
    admin_comment = (request.form.get('admin_comment') or '').strip()
    answer = complaint.answer

    if action == 'accept':
        if answer and not answer.is_correct:
            points = answer.question.points or 0
            answer.is_correct = True
            answer.points_earned = points
            team = answer.session.team if answer.session and answer.session.team else None
            if team is None and quiz.team_mode == 'team' and answer.user:
                event_ids = {e.id for e in quiz.linked_events}
                if quiz.events:
                    event_ids.update(e.id for e in quiz.events)
                registration = EventRegistration.query.filter_by(
                    user_id=answer.user_id, quiz_id=quiz.id
                ).first()
                candidate = registration.team if registration and registration.team else answer.user.team
                if candidate is not None and candidate.event_id in event_ids:
                    team = candidate
            if team is not None:
                team.score = (team.score or 0) + points
        if answer:
            answer.is_reviewed = True
            answer.review_comment = admin_comment
        complaint.status = 'accepted'
        flash(_('Complaint accepted and points awarded'))
    else:
        if answer:
            answer.is_reviewed = True
            answer.review_comment = admin_comment
        complaint.status = 'rejected'
        flash(_('Complaint rejected'))

    complaint.admin_comment = admin_comment
    complaint.resolved_at = datetime.now()
    complaint.resolved_by_id = current_user.id
    db.session.commit()
    return redirect(url_for('admin.complaints'))
