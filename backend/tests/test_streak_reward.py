"""Streak-reward tests: isolated students, a controlled clock, mocked billing.

No real payment is made and no shared database is touched: every test builds
its own in-memory SQLite database and its own student.
"""
import os
import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models.streak as streak_model
import app.models.subscription as subscription_model
from app.core.database import Base
from app.models.chapter import Chapter
from app.models.quiz import QuizAttempt, QuizQuestion
from app.models.streak import QuizDayCredit, StreakReward
from app.models.subject import Subject
from app.models.subscription import Plan, Subscription
from app.models.user import User
from app.services import streak_service, usage_service

IST = timezone(timedelta(hours=5, minutes=30))
# A fixed, future day so the app's real clock can never overlap the tests.
DAY0 = date(2027, 3, 1)


def _tables():
    return [
        User.__table__, Subject.__table__, Chapter.__table__, Plan.__table__,
        Subscription.__table__, QuizQuestion.__table__, QuizAttempt.__table__,
        QuizDayCredit.__table__, StreakReward.__table__,
    ]


@pytest.fixture()
def db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=_tables())
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False,
                           expire_on_commit=False)
    session = Session()
    monkeypatch.setattr(streak_service.settings, "streak_reward_enabled", True)
    monkeypatch.setattr(streak_service.settings, "streak_restart_after_reward", True)
    yield session
    session.close()
    engine.dispose()


def ist(day: date, hour: int = 12, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=IST)


def clock(monkeypatch, moment: datetime) -> datetime:
    """Freeze every clock the feature reads, at one instant."""
    fixed = moment.astimezone(timezone.utc)
    stamp = lambda: fixed  # noqa: E731
    monkeypatch.setattr(streak_service, "_now", stamp)
    monkeypatch.setattr(usage_service, "utcnow", stamp)
    monkeypatch.setattr(streak_model, "utcnow", stamp)
    monkeypatch.setattr(subscription_model, "utcnow", stamp)
    return fixed


def utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def make_user(db) -> User:
    user = User(id=str(uuid.uuid4()), email=f"{uuid.uuid4().hex}@test.in",
                full_name="Test Student", standard=10, onboarded=True)
    db.add(user)
    db.commit()
    return user


def make_attempt(db, user: User, when: datetime, n: int = 10,
                 answered: int | None = None,
                 empty_index: int | None = None) -> QuizAttempt:
    questions = []
    for i in range(n):
        q = QuizQuestion(standard=10, question_text=f"Q{i}", options=["A", "B"],
                         correct_answer="A", source="test")
        db.add(q)
        questions.append(q)
    db.flush()

    count = n if answered is None else answered
    answers = [
        {
            "question_id": questions[i].id,
            "question_index": i,
            "selected": "" if i == empty_index else "A",
            "correct": "A",
            "is_right": True,  # must be ignored by the server check
        }
        for i in range(count)
    ]
    attempt = QuizAttempt(student_id=user.id, standard=10, total_questions=n,
                          correct_count=n, score_percent=100.0, answers=answers,
                          completed_at=when.astimezone(timezone.utc))
    db.add(attempt)
    db.commit()
    return attempt


def seed_credits(db, user: User, days: int, last: date, skip: int = 0) -> None:
    for i in range(skip, days):
        db.add(QuizDayCredit(student_id=user.id, credited_date=last - timedelta(days=i)))
    db.commit()


# ------------------------------------------------------------------ day rules

def test_nine_questions_do_not_credit(db, monkeypatch):
    user = make_user(db)
    clock(monkeypatch, ist(DAY0, 10))
    attempt = make_attempt(db, user, ist(DAY0, 10), n=9)

    res = streak_service.on_quiz_submit(db, user.id, attempt.id)

    assert res["enabled"] is True
    assert res["credited"] is False
    assert db.query(QuizDayCredit).count() == 0
    assert res["current_streak"] == 0


def test_ten_answered_questions_credit_the_day(db, monkeypatch):
    user = make_user(db)
    clock(monkeypatch, ist(DAY0, 10))
    attempt = make_attempt(db, user, ist(DAY0, 10), n=10)

    res = streak_service.on_quiz_submit(db, user.id, attempt.id)

    assert res["credited"] is True
    assert res["current_streak"] == 1
    assert res["today_status"] == "done"
    assert res["credited_today"] is True
    assert db.query(QuizDayCredit).count() == 1


@pytest.mark.parametrize("kwargs", [{"answered": 9}, {"empty_index": 3}])
def test_incomplete_attempt_does_not_credit(db, monkeypatch, kwargs):
    user = make_user(db)
    clock(monkeypatch, ist(DAY0, 10))
    attempt = make_attempt(db, user, ist(DAY0, 10), n=10, **kwargs)

    res = streak_service.on_quiz_submit(db, user.id, attempt.id)

    assert res["credited"] is False
    assert db.query(QuizDayCredit).count() == 0


def test_unknown_question_id_does_not_credit(db, monkeypatch):
    """A client-invented question id cannot buy a day credit."""
    user = make_user(db)
    clock(monkeypatch, ist(DAY0, 10))
    attempt = make_attempt(db, user, ist(DAY0, 10), n=10)
    tampered = [dict(a, question_id=str(uuid.uuid4())) for a in attempt.answers]
    attempt.answers = tampered
    db.commit()

    res = streak_service.on_quiz_submit(db, user.id, attempt.id)

    assert res["credited"] is False
    assert db.query(QuizDayCredit).count() == 0


def test_duplicate_submit_credits_once(db, monkeypatch):
    user = make_user(db)
    clock(monkeypatch, ist(DAY0, 10))
    attempt = make_attempt(db, user, ist(DAY0, 10), n=10)

    first = streak_service.on_quiz_submit(db, user.id, attempt.id)
    second = streak_service.on_quiz_submit(db, user.id, attempt.id)

    assert first["credited"] is True
    assert second["credited"] is False
    assert db.query(QuizDayCredit).count() == 1


def test_attempt_from_another_student_is_ignored(db, monkeypatch):
    owner = make_user(db)
    other = make_user(db)
    clock(monkeypatch, ist(DAY0, 10))
    attempt = make_attempt(db, owner, ist(DAY0, 10), n=10)

    res = streak_service.on_quiz_submit(db, other.id, attempt.id)

    assert res["credited"] is False
    assert db.query(QuizDayCredit).count() == 0


def test_old_attempt_is_not_backfilled(db, monkeypatch):
    user = make_user(db)
    clock(monkeypatch, ist(DAY0 + timedelta(days=5), 10))
    attempt = make_attempt(db, user, ist(DAY0, 10), n=10)

    res = streak_service.on_quiz_submit(db, user.id, attempt.id)

    assert res["credited"] is False
    assert db.query(QuizDayCredit).count() == 0


def test_midnight_crossing_credits_two_days(db, monkeypatch):
    user = make_user(db)
    day2 = DAY0 + timedelta(days=1)
    first = make_attempt(db, user, ist(DAY0, 23, 59), n=10)
    second = make_attempt(db, user, ist(day2, 0, 1), n=10)
    clock(monkeypatch, ist(day2, 0, 2))

    streak_service.on_quiz_submit(db, user.id, first.id)
    res = streak_service.on_quiz_submit(db, user.id, second.id)

    assert db.query(QuizDayCredit).count() == 2
    assert res["current_streak"] == 2


def test_missed_day_resets_streak(db, monkeypatch):
    user = make_user(db)
    day1, day3 = DAY0, DAY0 + timedelta(days=2)
    a1 = make_attempt(db, user, ist(day1, 10), n=10)
    a3 = make_attempt(db, user, ist(day3, 10), n=10)

    clock(monkeypatch, ist(day1, 10))
    streak_service.on_quiz_submit(db, user.id, a1.id)
    clock(monkeypatch, ist(day3, 10))
    res = streak_service.on_quiz_submit(db, user.id, a3.id)

    assert res["current_streak"] == 1


# -------------------------------------------------------------------- reward

def test_day_30_grants_one_month_exactly_and_restarts(db, monkeypatch):
    user = make_user(db)
    clock(monkeypatch, ist(DAY0, 12))
    seed_credits(db, user, days=29, last=DAY0 - timedelta(days=1))
    attempt = make_attempt(db, user, ist(DAY0, 12), n=10)

    res = streak_service.on_quiz_submit(db, user.id, attempt.id)

    reward = db.query(StreakReward).one()
    assert reward.cycle_index == 1
    assert reward.streak_days == 30
    assert utc(reward.ends_at) - utc(reward.starts_at) == timedelta(days=30)
    assert res["reward"]["granted_today"] is True
    assert res["reward"]["expires_on"] == (DAY0 + timedelta(days=30)).isoformat()
    # Streak restarts at 0 for the next cycle.
    assert res["current_streak"] == 0
    assert user.streak_days == 0

    # The next day starts a new cycle at Day 1, not Day 31.
    clock(monkeypatch, ist(DAY0 + timedelta(days=1), 12))
    next_attempt = make_attempt(db, user, ist(DAY0 + timedelta(days=1), 12), n=10)
    nxt = streak_service.on_quiz_submit(db, user.id, next_attempt.id)
    assert nxt["current_streak"] == 1
    assert nxt["cycle"] == 1
    assert db.query(StreakReward).count() == 1


def test_reward_retry_never_duplicates(db, monkeypatch):
    user = make_user(db)
    clock(monkeypatch, ist(DAY0, 12))
    seed_credits(db, user, days=30, last=DAY0)

    streak_service.reconcile(db, user.id)
    streak_service.reconcile(db, user.id)
    streak_service.reconcile(db, user.id)

    assert db.query(StreakReward).count() == 1


def test_reward_expiry_returns_to_free_with_work_intact(db, monkeypatch):
    user = make_user(db)
    clock(monkeypatch, ist(DAY0, 12))
    seed_credits(db, user, days=30, last=DAY0)
    streak_service.reconcile(db, user.id)
    reward = db.query(StreakReward).one()
    credits_before = db.query(QuizDayCredit).count()

    assert usage_service.is_premium(db, user.id) is True

    clock(monkeypatch, utc(reward.ends_at) + timedelta(seconds=1))

    assert usage_service.is_premium(db, user.id) is False
    assert usage_service.upload_limit_for(db, user.id) == 10
    assert db.query(QuizDayCredit).count() == credits_before


def test_reward_starts_after_paid_premium(db, monkeypatch):
    user = make_user(db)
    now = ist(DAY0, 12)
    clock(monkeypatch, now)

    plan = Plan(code="premium", name_gu="Premium", price_inr=10,
                duration_days=365, upload_limit=500)
    db.add(plan)
    db.flush()
    paid_end = (now + timedelta(days=100)).astimezone(timezone.utc)
    sub = Subscription(student_id=user.id, plan_id=plan.id, status="active",
                       started_at=now.astimezone(timezone.utc), expires_at=paid_end)
    db.add(sub)
    db.commit()

    seed_credits(db, user, days=30, last=DAY0)
    streak_service.reconcile(db, user.id)

    reward = db.query(StreakReward).one()
    db.refresh(sub)
    assert utc(reward.starts_at) == utc(paid_end)
    assert utc(reward.ends_at) == utc(paid_end) + timedelta(days=30)
    # The paid row is untouched: same expiry, still active.
    assert utc(sub.expires_at) == utc(paid_end)
    assert sub.status == "active"


def test_disabled_feature_writes_nothing(db, monkeypatch):
    user = make_user(db)
    clock(monkeypatch, ist(DAY0, 12))
    monkeypatch.setattr(streak_service.settings, "streak_reward_enabled", False)
    seed_credits(db, user, days=30, last=DAY0)
    attempt = make_attempt(db, user, ist(DAY0, 12), n=10)

    res = streak_service.on_quiz_submit(db, user.id, attempt.id)
    view = streak_service.reconcile(db, user.id)

    assert res["enabled"] is False
    assert view["enabled"] is False
    assert db.query(StreakReward).count() == 0
