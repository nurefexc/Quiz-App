// Quiz Application - Custom Standalone JavaScript (No External Dependencies)
(function() {
    'use strict';

    document.addEventListener('DOMContentLoaded', function() {
        initNavbar();
        initDropdowns();
        initAlerts();
        initQuizOptions();
        initQuizProgress();
        initDynamicQuizEngine();
    });

    // 1. Mobile Navbar Toggle
    function initNavbar() {
        const togglers = document.querySelectorAll('.navbar-toggler, [data-bs-toggle="collapse"]');
        togglers.forEach(function(toggler) {
            toggler.addEventListener('click', function(e) {
                e.preventDefault();
                const targetSelector = toggler.getAttribute('data-bs-target') || '#navbarNav';
                const target = document.querySelector(targetSelector);
                if (target) {
                    const isExpanded = target.classList.toggle('show');
                    toggler.setAttribute('aria-expanded', isExpanded ? 'true' : 'false');
                }
            });
        });

        window.addEventListener('resize', function() {
            if (window.innerWidth >= 992) {
                document.querySelectorAll('.navbar-collapse.show').forEach(function(nav) {
                    nav.classList.remove('show');
                });
            }
        });
    }

    // 2. Dropdown Menus (e.g. Language Selector)
    function initDropdowns() {
        const dropdownToggles = document.querySelectorAll('.dropdown-toggle, [data-bs-toggle="dropdown"]');
        dropdownToggles.forEach(function(toggle) {
            toggle.addEventListener('click', function(e) {
                e.preventDefault();
                e.stopPropagation();

                const parent = toggle.closest('.dropdown');
                const menu = parent ? parent.querySelector('.dropdown-menu') : null;

                document.querySelectorAll('.dropdown-menu.show').forEach(function(openMenu) {
                    if (openMenu !== menu) openMenu.classList.remove('show');
                });

                if (menu) menu.classList.toggle('show');
            });
        });

        document.addEventListener('click', function(e) {
            if (!e.target.closest('.dropdown')) {
                document.querySelectorAll('.dropdown-menu.show').forEach(function(menu) {
                    menu.classList.remove('show');
                });
            }
        });
    }

    // 3. Dismissible Alerts
    function initAlerts() {
        const alertCloseButtons = document.querySelectorAll('.alert .btn-close, [data-bs-dismiss="alert"]');
        alertCloseButtons.forEach(function(btn) {
            btn.addEventListener('click', function(e) {
                e.preventDefault();
                const alert = btn.closest('.alert');
                if (alert) {
                    alert.style.transition = 'opacity 0.25s ease, transform 0.25s ease, max-height 0.25s ease, margin 0.25s ease, padding 0.25s ease';
                    alert.style.opacity = '0';
                    alert.style.transform = 'translateY(-8px)';
                    setTimeout(function() { alert.remove(); }, 250);
                }
            });
        });
    }

    // 4. Quiz Options (Radio & Checkbox selections)
    function initQuizOptions() {
        const quizOptions = document.querySelectorAll('.quiz-option');
        if (!quizOptions.length) return;

        quizOptions.forEach(function(option) {
            bindOptionEvents(option);
        });

        document.querySelectorAll('.question-card textarea').forEach(function(textarea) {
            textarea.addEventListener('input', updateProgressBar);
        });
    }

    function bindOptionEvents(option) {
        const input = option.querySelector('input');
        if (!input) return;

        if (input.checked) option.classList.add('selected');

        option.addEventListener('click', function(e) {
            if (e.target !== input) {
                input.checked = input.type === 'radio' ? true : !input.checked;
                input.dispatchEvent(new Event('change', { bubbles: true }));
            }
        });

        input.addEventListener('change', function() {
            const card = option.closest('.question-card');
            if (card && input.type === 'radio') {
                card.querySelectorAll('.quiz-option').forEach(function(opt) {
                    opt.classList.remove('selected');
                });
            }
            if (input.checked) option.classList.add('selected');
            else option.classList.remove('selected');
            updateProgressBar();
        });
    }

    // 5. Quiz Progress Tracker
    function initQuizProgress() {
        if (document.querySelector('.quiz-progress-container')) updateProgressBar();
    }

    function updateProgressBar() {
        const questionCards = document.querySelectorAll('.question-card');
        if (!questionCards.length) return;

        let answeredCount = 0;
        questionCards.forEach(function(card) {
            const isSaved = card.classList.contains('is-answered');
            const checkedInputs = card.querySelectorAll('input:checked');
            const textarea = card.querySelector('textarea');
            const hasAnswer = isSaved || (checkedInputs.length > 0) || (textarea && textarea.value.trim().length > 0);
            if (hasAnswer) answeredCount++;
        });

        const progressBar = document.getElementById('quiz-progress-bar');
        const progressText = document.getElementById('quiz-progress-text');
        if (progressBar && progressText) {
            const percent = Math.round((answeredCount / questionCards.length) * 100);
            progressBar.style.width = percent + '%';
            const i18nAnswered = (window.QUIZ_CONFIG && window.QUIZ_CONFIG.i18n && window.QUIZ_CONFIG.i18n.answered) ? window.QUIZ_CONFIG.i18n.answered : 'answered';
            progressText.textContent = answeredCount + '/' + questionCards.length + ' ' + i18nAnswered;
        }
    }

    // 6. Dynamic API-Driven Quiz Engine with Group/Page Navigation
    function initDynamicQuizEngine() {
        const container = document.getElementById('quiz-app-container');
        if (!container || !window.QUIZ_CONFIG) return;

        const eventId = window.QUIZ_CONFIG.eventId;
        const quizId = window.QUIZ_CONFIG.quizId;
        const i18n = window.QUIZ_CONFIG.i18n || {};

        let quizState = {
            quiz: {},
            event: {},
            team: {},
            groups: [],
            currentGroupIndex: 0,
            highestGroupIndex: 0,
            allQuestions: [],
            userAnswers: {},
            isCompleted: false,
            canWrite: window.QUIZ_CONFIG.canWrite !== false,
            currentUserId: window.QUIZ_CONFIG.currentUserId || null,
            sessionId: window.QUIZ_CONFIG.sessionId,
            members: [],
            activeWriterId: null,
            activeWriterName: '',
            remainingSeconds: window.QUIZ_CONFIG.timerRemaining,
            pendingIndex: null,
            complaintAnswerId: null,
            saveTimers: {},
            lastSignature: '',
            finishing: false
        };

        const apiBase = '/api/events/' + eventId;

        fetch(apiBase + '/quiz?quiz_id=' + quizId)
            .then(function(res) {
                if (!res.ok) {
                    return res.json().then(function(err) { throw new Error(err.error || 'Failed to load quiz'); });
                }
                return res.json();
            })
            .then(function(data) {
                const spinner = document.getElementById('quiz-loading-spinner');
                if (spinner) spinner.style.display = 'none';

                quizState.quiz = data.quiz;
                quizState.event = data.event;
                quizState.team = data.team;
                quizState.groups = data.groups;
                quizState.isCompleted = data.attempt.is_completed;
                quizState.currentGroupIndex = data.attempt.current_group_index || 0;
                quizState.highestGroupIndex = data.attempt.highest_group_index || 0;
                quizState.canWrite = data.quiz.can_write !== false;
                if (data.current_user_id) quizState.currentUserId = data.current_user_id;
                quizState.sessionId = data.session ? data.session.id : null;
                quizState.members = data.session ? (data.session.members || []) : [];
                quizState.activeWriterId = data.session ? data.session.active_writer_id : null;
                quizState.activeWriterName = data.session ? (data.session.active_writer_name || '') : '';
                quizState.remainingSeconds = data.timer ? data.timer.remaining_seconds : null;

                data.groups.forEach(function(g) {
                    g.questions.forEach(function(q) {
                        quizState.allQuestions.push(q);
                        if (q.answered) {
                            quizState.userAnswers[q.id] = {
                                selected_answer: q.user_answer,
                                is_correct: q.is_correct,
                                points_earned: q.points_earned,
                                is_reviewed: q.is_reviewed,
                                answer_id: q.answer_id,
                                complaint_allowed: q.complaint_allowed,
                                complaint_status: q.complaint_status
                            };
                        }
                    });
                });

                if (quizState.isCompleted) {
                    window.location.href = window.QUIZ_CONFIG.resultsUrl;
                    return;
                }

                if (quizState.currentGroupIndex >= quizState.groups.length) {
                    quizState.currentGroupIndex = Math.max(0, quizState.groups.length - 1);
                }
                if (quizState.currentGroupIndex < 0) quizState.currentGroupIndex = 0;

                renderQuizView();
                updateWriterPanel();
                startTimer();
                startSessionPolling();
                bindNavigation();
                bindWriterControls();
                bindComplaintModal();
            })
            .catch(function(err) {
                console.error(err);
                const spinner = document.getElementById('quiz-loading-spinner');
                if (spinner) spinner.innerHTML = '<div class="alert alert-danger">' + escapeHtml(err.message) + '</div>';
            });

        function renderQuizView() {
            const navControls = document.getElementById('quiz-nav-controls');
            if (navControls) navControls.style.display = 'flex';
            renderCurrentGroup();
            updateNavigationButtons();
            updateHeaderAndProgress();
        }

        function renderCurrentGroup() {
            const groupListEl = document.getElementById('group-questions-list');
            if (!groupListEl) return;
            groupListEl.innerHTML = '';

            const currentGroup = quizState.groups[quizState.currentGroupIndex];
            if (!currentGroup) return;

            if (currentGroup.description) {
                const descEl = document.createElement('div');
                descEl.className = 'alert alert-info mb-4 bg-black bg-opacity-25 border-info border-opacity-50 text-secondary';
                descEl.innerHTML = '<p class="mb-0">' + escapeHtml(currentGroup.description) + '</p>';
                groupListEl.appendChild(descEl);
            }

            currentGroup.questions.forEach(function(q, idx) {
                groupListEl.appendChild(buildQuestionCard(q, idx));
            });

            groupListEl.querySelectorAll('.quiz-option').forEach(function(opt) {
                bindOptionEvents(opt);
            });

            groupListEl.querySelectorAll('.auto-save-input').forEach(function(input) {
                bindAutoSave(input);
            });

            groupListEl.querySelectorAll('.complaint-btn').forEach(function(btn) {
                btn.addEventListener('click', function() {
                    openComplaintModal(parseInt(btn.dataset.answerId, 10));
                });
            });

            updateHeaderAndProgress();
        }

        function buildQuestionCard(q, idx) {
            const card = document.createElement('div');
            card.className = 'card question-card mb-4' + (q.answered ? ' is-answered' : '');
            card.dataset.questionId = q.id;

            let typeBadge = '';
            if (q.question_type === 'free_text') {
                typeBadge = '<span class="badge bg-info">' + escapeHtml(i18n.freeText || 'Free Text') + '</span>';
            } else if (q.question_type === 'multiple_select') {
                typeBadge = '<span class="badge bg-warning text-dark">' + escapeHtml(i18n.multipleSelect || 'Multiple Select') + '</span>';
            }

            let statusBadge = '';
            if (q.answered) {
                if (quizState.quiz.instant_feedback) {
                    if (!q.is_reviewed && !q.complaint_status) {
                        statusBadge = '<span class="badge bg-warning text-dark">' + escapeHtml(i18n.underReview || 'Under Review') + '</span>';
                    } else if (q.is_correct) {
                        statusBadge = '<span class="badge bg-success">' + escapeHtml(i18n.correct || 'Correct') + ' (+' + (q.points_earned || 0) + ' pts)</span>';
                    } else {
                        statusBadge = '<span class="badge bg-danger">' + escapeHtml(i18n.incorrect || 'Incorrect') + ' (0 pts)</span>';
                    }
                } else {
                    statusBadge = '<span class="badge bg-primary">' + escapeHtml(i18n.answerSaved || 'Answer saved') + '</span>';
                }
                if (q.complaint_status === 'pending') {
                    statusBadge += ' <span class="badge bg-warning text-dark">' + escapeHtml(i18n.underReview || 'Under Review') + '</span>';
                } else if (q.complaint_status === 'accepted') {
                    statusBadge += ' <span class="badge bg-success">Complaint OK</span>';
                }
            }

            const disabled = quizState.canWrite ? '' : ' disabled';
            const complaintBtn = (q.answered && q.complaint_allowed && !q.complaint_status)
                ? '<button type="button" class="btn btn-sm btn-outline-warning complaint-btn mt-2" data-answer-id="' + q.answer_id + '">' + escapeHtml(i18n.complaint || 'Complaint') + '</button>'
                : '';

            const body = buildQuestionInputHTML(q, disabled) + `
                <div class="d-flex align-items-center gap-2 mt-3 flex-wrap">
                    <span class="auto-save-status small text-secondary"></span>
                    ${complaintBtn}
                </div>
            `;
            const image = q.image_url
                ? `<img class="question-image" src="${escapeHtml(q.image_url)}" alt="${escapeHtml(q.question_text)}">`
                : '';

            card.innerHTML = `
                <div class="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
                    <div class="d-flex align-items-center gap-2 flex-wrap">
                        <span class="question-number fw-bold text-light">${escapeHtml(i18n.question || 'Question')} ${idx + 1}</span>
                        <span class="points-badge">${q.points} ${escapeHtml(i18n.points || 'points')}</span>
                        ${typeBadge}
                    </div>
                    <div class="status-badge-container">${statusBadge}</div>
                </div>
                <div class="card-body">
                    <p class="fs-5 mb-4 text-light fw-medium">${escapeHtml(q.question_text)}</p>
                    ${image}
                    <div class="question-body-dynamic">${body}</div>
                </div>
            `;

            return card;
        }

        function buildQuestionInputHTML(q, disabled) {
            if (q.question_type === 'free_text') {
                return `
                    <div class="mb-1">
                        <textarea name="answer" class="form-control auto-save-input" rows="3"${disabled} placeholder="${escapeHtml(i18n.enterAnswerHere || 'Enter your answer here...')}">${escapeHtml(q.user_answer || '')}</textarea>
                        ${q.requires_review ? `<small class="text-warning mt-2 d-block">ℹ️ ${escapeHtml(i18n.reviewNotice || 'This answer will be reviewed manually.')}</small>` : ''}
                    </div>
                `;
            }

            if (q.question_type === 'multiple_select') {
                const chosen = (q.user_answer || '').split(',').map(function(v) { return v.trim(); });
                let optionsHtml = '';
                ['a', 'b', 'c', 'd'].forEach(function(optKey) {
                    const optVal = q['option_' + optKey];
                    if (optVal) {
                        optionsHtml += `
                            <label class="quiz-option">
                                <input type="checkbox" name="answer" class="auto-save-input" value="${optKey}" ${chosen.indexOf(optKey) >= 0 ? 'checked' : ''}${disabled}>
                                <span><strong>${optKey.toUpperCase()}.</strong> ${escapeHtml(optVal)}</span>
                            </label>
                        `;
                    }
                });
                return `<div class="mb-1">${optionsHtml}<small class="text-secondary mt-2 d-block">${escapeHtml(i18n.selectAllCorrect || 'Select all correct answers')}</small></div>`;
            }

            let optionsHtml = '';
            ['a', 'b', 'c', 'd'].forEach(function(optKey) {
                const optVal = q['option_' + optKey];
                if (optVal) {
                    optionsHtml += `
                        <label class="quiz-option">
                            <input type="radio" name="answer_${q.id}" class="auto-save-input" value="${optKey}" ${q.user_answer === optKey ? 'checked' : ''}${disabled}>
                            <span><strong>${optKey.toUpperCase()}.</strong> ${escapeHtml(optVal)}</span>
                        </label>
                    `;
                }
            });
            return `<div class="mb-1">${optionsHtml}</div>`;
        }

        function bindAutoSave(input) {
            if (!quizState.canWrite) return;
            const card = input.closest('.question-card');
            if (!card) return;
            const qid = parseInt(card.dataset.questionId, 10);

            if (input.type === 'radio' || input.type === 'checkbox') {
                input.addEventListener('change', function() {
                    card.dataset.dirty = '1';
                    const checked = card.querySelectorAll('input:checked');
                    const values = Array.from(checked).map(function(i) { return i.value; });
                    saveAnswer(qid, values.join(','), card);
                });
            } else {
                input.addEventListener('input', function() {
                    card.dataset.dirty = '1';
                    const status = card.querySelector('.auto-save-status');
                    if (status) status.textContent = i18n.saving || 'Saving...';
                    clearTimeout(quizState.saveTimers[qid]);
                    quizState.saveTimers[qid] = setTimeout(function() {
                        saveAnswer(qid, input.value.trim(), card);
                    }, 700);
                });
                input.addEventListener('blur', function() {
                    card.dataset.dirty = '1';
                    clearTimeout(quizState.saveTimers[qid]);
                    saveAnswer(qid, input.value.trim(), card);
                });
            }
        }

        function saveAnswer(questionId, answerValue, card) {
            const status = card ? card.querySelector('.auto-save-status') : null;
            if (status) status.textContent = i18n.saving || 'Saving...';

            return fetch('/api/quiz/save_answer', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ question_id: questionId, answer: answerValue, quiz_id: quizId, event_id: eventId })
            })
            .then(function(res) {
                return res.json().then(function(body) {
                    if (!res.ok) throw new Error(body.error || 'Save failed');
                    return body;
                });
            })
            .then(function(resData) {
                const q = findQuestion(questionId);
                if (q) {
                    q.answered = true;
                    q.user_answer = resData.user_answer;
                    q.answer_id = resData.answer_id;
                    q.is_correct = resData.is_correct;
                    q.points_earned = resData.points_earned;
                    q.is_reviewed = !resData.requires_review;
                    q.complaint_allowed = !!resData.complaint_allowed;
                    q.complaint_status = resData.complaint_status || null;
                }
                if (card) {
                    card.classList.add('is-answered');
                    card.dataset.dirty = '';
                    updateCardStatus(card, q);
                }
                const teamScoreEl = document.getElementById('team-score-display');
                if (teamScoreEl && resData.team_score !== undefined) teamScoreEl.textContent = resData.team_score;
                if (status) status.textContent = i18n.saved || 'Saved';
                updateHeaderAndProgress();
            })
            .catch(function(err) {
                console.error(err);
                if (status) {
                    status.className = 'auto-save-status small text-danger';
                    status.textContent = err.message;
                }
                if (err.message && err.message.indexOf('Time is up') >= 0) {
                    window.location.href = window.QUIZ_CONFIG.resultsUrl;
                }
            });
        }

        function updateCardStatus(card, q) {
            const badgeContainer = card.querySelector('.status-badge-container');
            if (!badgeContainer || !q) return;
            let html = '';
            if (quizState.quiz.instant_feedback) {
                if (q.complaint_status === 'pending') {
                    html = '<span class="badge bg-warning text-dark">' + escapeHtml(i18n.underReview || 'Under Review') + '</span>';
                } else if (q.is_correct) {
                    html = '<span class="badge bg-success">' + escapeHtml(i18n.correct || 'Correct') + ' (+' + (q.points_earned || 0) + ' pts)</span>';
                } else {
                    html = '<span class="badge bg-danger">' + escapeHtml(i18n.incorrect || 'Incorrect') + ' (0 pts)</span>';
                }
            } else {
                html = '<span class="badge bg-primary">' + escapeHtml(i18n.answerSaved || 'Answer saved') + '</span>';
            }
            badgeContainer.innerHTML = html;

            const bodyDynamic = card.querySelector('.question-body-dynamic');
            const existingComplaintBtn = bodyDynamic ? bodyDynamic.querySelector('.complaint-btn') : null;
            const canComplain = !!(bodyDynamic && q.complaint_allowed && !q.complaint_status && q.answer_id);
            if (existingComplaintBtn && !canComplain) existingComplaintBtn.remove();
            if (canComplain && !existingComplaintBtn) {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'btn btn-sm btn-outline-warning complaint-btn mt-2';
                button.dataset.answerId = q.answer_id;
                button.textContent = i18n.complaint || 'Complaint';
                button.addEventListener('click', function() { openComplaintModal(q.answer_id); });
                bodyDynamic.appendChild(button);
            }
        }

        function findQuestion(questionId) {
            for (let i = 0; i < quizState.allQuestions.length; i++) {
                if (quizState.allQuestions[i].id === questionId) return quizState.allQuestions[i];
            }
            return null;
        }

        function updateNavigationButtons() {
            const btnPrev = document.getElementById('btn-prev-group');
            const btnNext = document.getElementById('btn-next-group');
            const btnFinish = document.getElementById('btn-finish-quiz');
            if (!btnPrev || !btnNext || !btnFinish) return;

            const isFirst = quizState.currentGroupIndex === 0;
            const isLast = quizState.currentGroupIndex === quizState.groups.length - 1;

            if (isFirst) {
                btnPrev.style.display = 'none';
            } else {
                btnPrev.style.display = 'inline-block';
                const prevGroup = quizState.groups[quizState.currentGroupIndex - 1];
                if (prevGroup && prevGroup.allow_backtrack === false) {
                    btnPrev.disabled = true;
                    btnPrev.title = i18n.prevDisabledNotice || 'Backtracking disabled';
                    btnPrev.classList.add('opacity-50');
                } else {
                    btnPrev.disabled = false;
                    btnPrev.removeAttribute('title');
                    btnPrev.classList.remove('opacity-50');
                }
            }

            if (isLast) {
                btnNext.style.display = 'none';
                btnFinish.style.display = 'inline-block';
            } else {
                btnNext.style.display = 'inline-block';
                btnFinish.style.display = 'none';
            }
        }

        function updateHeaderAndProgress() {
            const groupStepEl = document.getElementById('group-step-indicator');
            const groupNameEl = document.getElementById('group-name-indicator');
            const progressText = document.getElementById('quiz-progress-text');
            const progressBar = document.getElementById('quiz-progress-bar');

            const currentGroup = quizState.groups[quizState.currentGroupIndex];
            if (groupStepEl && currentGroup) {
                groupStepEl.textContent = (i18n.group || 'Block') + ' ' + (quizState.currentGroupIndex + 1) + ' ' + (i18n.of || 'of') + ' ' + quizState.groups.length;
            }
            if (groupNameEl && currentGroup) groupNameEl.textContent = currentGroup.name || '';

            let totalAnswered = 0;
            quizState.groups.forEach(function(g) {
                g.questions.forEach(function(q) {
                    if (q.answered) totalAnswered++;
                });
            });

            const totalQuestions = quizState.allQuestions.length;
            if (progressText) progressText.textContent = totalAnswered + '/' + totalQuestions + ' ' + (i18n.answered || 'answered');
            if (progressBar && totalQuestions > 0) {
                progressBar.style.width = Math.round((totalAnswered / totalQuestions) * 100) + '%';
            }
        }

        function bindNavigation() {
            const btnPrev = document.getElementById('btn-prev-group');
            const btnNext = document.getElementById('btn-next-group');
            const btnFinish = document.getElementById('btn-finish-quiz');

            if (btnPrev) {
                btnPrev.addEventListener('click', function() {
                    if (quizState.currentGroupIndex > 0) {
                        const prevGroup = quizState.groups[quizState.currentGroupIndex - 1];
                        if (prevGroup && prevGroup.allow_backtrack === false) return;
                        quizState.currentGroupIndex--;
                        saveProgressAndRender();
                    }
                });
            }

            if (btnNext) {
                btnNext.addEventListener('click', function() {
                    if (quizState.currentGroupIndex >= quizState.groups.length - 1) return;
                    const currentGroup = quizState.groups[quizState.currentGroupIndex];
                    if (currentGroup && currentGroup.break_after) {
                        quizState.pendingIndex = quizState.currentGroupIndex + 1;
                        showBreak();
                        return;
                    }
                    moveNext();
                });
            }

            const resumeBtn = document.getElementById('btn-resume-quiz');
            if (resumeBtn) {
                resumeBtn.addEventListener('click', function() {
                    hideBreak();
                    if (quizState.pendingIndex !== null) {
                        quizState.currentGroupIndex = quizState.pendingIndex;
                        quizState.pendingIndex = null;
                        if (quizState.currentGroupIndex > quizState.highestGroupIndex) {
                            quizState.highestGroupIndex = quizState.currentGroupIndex;
                        }
                        saveProgressAndRender();
                    }
                });
            }

            if (btnFinish) {
                btnFinish.addEventListener('click', function() {
                    if (confirm(i18n.confirmFinish || 'Finish quiz?')) finishQuiz(false);
                });
            }
        }

        function moveNext() {
            if (quizState.currentGroupIndex < quizState.groups.length - 1) {
                quizState.currentGroupIndex++;
                if (quizState.currentGroupIndex > quizState.highestGroupIndex) {
                    quizState.highestGroupIndex = quizState.currentGroupIndex;
                }
                saveProgressAndRender();
            }
        }

        function showBreak() {
            const overlay = document.getElementById('break-overlay');
            const questions = document.getElementById('quiz-questions-view');
            const nav = document.getElementById('quiz-nav-controls');
            if (overlay) overlay.style.display = 'block';
            if (questions) questions.style.display = 'none';
            if (nav) nav.style.display = 'none';
        }

        function hideBreak() {
            const overlay = document.getElementById('break-overlay');
            const questions = document.getElementById('quiz-questions-view');
            const nav = document.getElementById('quiz-nav-controls');
            if (overlay) overlay.style.display = 'none';
            if (questions) questions.style.display = 'block';
            if (nav) nav.style.display = 'flex';
        }

        function saveProgressAndRender() {
            flushCurrentGroup();
            fetch(apiBase + '/update_progress', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ group_index: quizState.currentGroupIndex, quiz_id: quizId })
            }).catch(function(err) { console.error('Error saving progress:', err); });

            hideBreak();
            renderCurrentGroup();
            updateNavigationButtons();
            window.scrollTo({ top: 0, behavior: 'smooth' });
        }

        function finishQuiz(auto) {
            if (quizState.finishing) return;
            quizState.finishing = true;
            const btnFinish = document.getElementById('btn-finish-quiz');
            if (btnFinish) btnFinish.disabled = true;

            // Make sure the latest keystrokes/selections reach the server before
            // the quiz is completed (feedback point 16).
            flushCurrentGroup().then(function() {
                return fetch(apiBase + '/complete', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ quiz_id: quizId })
                });
            })
            .then(function(res) { return res.json(); })
            .then(function() {
                if (auto && i18n.timeUp) {
                    alert(i18n.timeUp);
                }
                window.location.href = window.QUIZ_CONFIG.resultsUrl;
            })
            .catch(function(err) {
                console.error('Error finishing quiz:', err);
                window.location.href = window.QUIZ_CONFIG.resultsUrl;
            });
        }

        function flushCurrentGroup() {
            const list = document.getElementById('group-questions-list');
            if (!list) return Promise.resolve();
            const promises = [];
            list.querySelectorAll('.question-card').forEach(function(card) {
                if (card.dataset.dirty !== '1') return;
                const qid = parseInt(card.dataset.questionId, 10);
                const textarea = card.querySelector('textarea.auto-save-input');
                if (textarea) {
                    promises.push(saveAnswer(qid, textarea.value.trim(), card));
                    return;
                }
                const checked = card.querySelectorAll('input.auto-save-input:checked');
                if (checked.length) {
                    const values = Array.from(checked).map(function(i) { return i.value; });
                    promises.push(saveAnswer(qid, values.join(','), card));
                }
            });
            return Promise.allSettled(promises);
        }

        // Timer (feedback point 7)
        function startTimer() {
            const timerEl = document.getElementById('quiz-timer');
            if (!timerEl) return;

            function tick() {
                if (quizState.remainingSeconds === null || quizState.remainingSeconds === undefined) return;
                if (quizState.remainingSeconds <= 0) {
                    timerEl.textContent = '00:00';
                    if (!quizState.finishing) finishQuiz(true);
                    return;
                }
                quizState.remainingSeconds -= 1;
                const mins = Math.floor(quizState.remainingSeconds / 60);
                const secs = quizState.remainingSeconds % 60;
                timerEl.textContent = String(mins).padStart(2, '0') + ':' + String(secs).padStart(2, '0');
                if (quizState.remainingSeconds <= 60) timerEl.classList.add('text-danger');
            }

            tick();
            setInterval(tick, 1000);
        }

        // Live session sync & passing writing rights (feedback point 8)
        function startSessionPolling() {
            if (!quizState.sessionId) return;
            setInterval(fetchSessionState, 6000);
        }

        function fetchSessionState() {
            fetch(apiBase + '/session?quiz_id=' + quizId)
                .then(function(res) { return res.ok ? res.json() : null; })
                .then(function(state) {
                    if (!state) return;
                    if (state.is_completed) {
                        window.location.href = window.QUIZ_CONFIG.resultsUrl;
                        return;
                    }

                    const writerChanged = state.active_writer_id !== quizState.activeWriterId;
                    const groupChanged = state.current_group_index !== quizState.currentGroupIndex;
                    const canWriteChanged = state.can_write !== quizState.canWrite;
                    quizState.activeWriterId = state.active_writer_id;
                    quizState.activeWriterName = state.active_writer_name || '';
                    quizState.members = state.members || quizState.members;
                    quizState.canWrite = state.can_write;
                    quizState.remainingSeconds = state.remaining_seconds;
                    quizState.currentGroupIndex = state.current_group_index;
                    quizState.lastSignature = JSON.stringify(state.answers || []);

                    (state.answers || []).forEach(function(saved) {
                        const q = findQuestion(saved.question_id);
                        if (q) {
                            q.answered = true;
                            q.user_answer = saved.selected_answer;
                            q.answer_id = saved.answer_id;
                            q.is_correct = saved.is_correct;
                            q.points_earned = saved.points_earned;
                        }
                    });

                    updateWriterPanel();
                    const editing = document.activeElement && document.activeElement.closest && document.activeElement.closest('.question-card');
                    if (writerChanged || groupChanged || canWriteChanged) {
                        renderCurrentGroup();
                        updateNavigationButtons();
                    } else if (!editing) {
                        flushCurrentGroup();
                        renderCurrentGroup();
                    }
                    updateHeaderAndProgress();
                })
                .catch(function(err) { console.error('Session sync failed:', err); });
        }

        function updateWriterPanel() {
            const writerName = document.getElementById('active-writer-name');
            const readonly = document.getElementById('readonly-notice');
            const controls = document.getElementById('pass-writing-controls');
            const writerSelect = document.getElementById('writer-select');

            if (writerName) writerName.textContent = quizState.activeWriterName || '';
            if (readonly) readonly.style.display = quizState.canWrite ? 'none' : 'block';
            if (controls) controls.style.display = quizState.canWrite ? 'flex' : 'none';

            if (writerSelect && quizState.members.length) {
                writerSelect.innerHTML = '';
                quizState.members.forEach(function(member) {
                    const option = document.createElement('option');
                    option.value = member.id;
                    option.textContent = member.username;
                    if (member.id === quizState.activeWriterId) option.selected = true;
                    writerSelect.appendChild(option);
                });
            }
        }

        function bindWriterControls() {
            const passBtn = document.getElementById('pass-writing-btn');
            if (!passBtn) return;
            passBtn.addEventListener('click', function() {
                const select = document.getElementById('writer-select');
                if (!select || !quizState.sessionId) return;
                passBtn.disabled = true;
                fetch(apiBase + '/session/pass_writing', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ quiz_id: quizId, user_id: parseInt(select.value, 10) })
                })
                .then(function(res) { return res.json().then(function(body) { if (!res.ok) throw new Error(body.error || 'Failed'); return body; }); })
                .then(function(data) {
                    quizState.activeWriterId = data.active_writer_id;
                    quizState.activeWriterName = data.active_writer_name;
                    quizState.canWrite = data.active_writer_id === quizState.currentUserId;
                    updateWriterPanel();
                    renderCurrentGroup();
                    updateNavigationButtons();
                })
                .catch(function(err) { alert(err.message); })
                .finally(function() { passBtn.disabled = false; });
            });
        }

        // Complaints (feedback point 10)
        function bindComplaintModal() {
            const submit = document.getElementById('complaint-submit');
            const cancel = document.getElementById('complaint-cancel');
            if (cancel) cancel.addEventListener('click', closeComplaintModal);
            if (submit) submit.addEventListener('click', function() {
                if (!quizState.complaintAnswerId) return;
                const reasonEl = document.getElementById('complaint-reason');
                const noteEl = document.getElementById('complaint-note');
                submit.disabled = true;
                fetch('/api/answers/' + quizState.complaintAnswerId + '/complaint', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ reason: reasonEl.value, note: noteEl.value })
                })
                .then(function(res) { return res.json().then(function(body) { if (!res.ok) throw new Error(body.error || 'Failed'); return body; }); })
                .then(function() {
                    const q = quizState.allQuestions.find(function(item) { return item.answer_id === quizState.complaintAnswerId; });
                    if (q) q.complaint_status = 'pending';
                    closeComplaintModal();
                    renderCurrentGroup();
                    alert(i18n.complaintSubmitted || 'Complaint submitted');
                })
                .catch(function(err) { alert(err.message || i18n.complaintError || 'Could not submit complaint'); })
                .finally(function() { submit.disabled = false; });
            });
        }

        function openComplaintModal(answerId) {
            quizState.complaintAnswerId = answerId;
            const modal = document.getElementById('complaint-modal');
            const note = document.getElementById('complaint-note');
            if (note) note.value = '';
            if (modal) {
                modal.style.display = 'block';
                modal.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        }

        function closeComplaintModal() {
            const modal = document.getElementById('complaint-modal');
            if (modal) modal.style.display = 'none';
            quizState.complaintAnswerId = null;
        }
    }

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    window.QuizApp = {
        updateProgressBar: updateProgressBar
    };
})();
