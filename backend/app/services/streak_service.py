"""Streak reward: one credited quiz day at a time; N days = one free month.

Server rules (never taken from the client):
- a day is credited once, on the Asia/Kolkata day the quiz was completed;
- a quiz qualifies only when the stored attempt belongs to the student, has
  at least STREAK_MIN_QUESTIONS questions, every one answered, and every
  question resolves to a real row in quiz_questions;
- day STREAK_REQUIRED_DAYS grants STREAK_REWARD_DAYS days of Premium in
  `streak_rewards`, separate from paid billing;
- the whole feature is OFF unless STREAK_REWARD_ENABLED=true. While off,
  nothing is written, no reward is granted and no day is credited.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.quiz import QuizAttempt, QuizQuestion
from app.models.streak import QuizDayCredit, StreakReward
from app.models.user import User
from app.services import usage_service
from app.utils.time import utcnow

logger = logging.getLogger(__name__)
settings = get_settings()

# India has no daylight saving, so a fixed offset is always correct. It is
# only a fallback for a machine without the tz database.
_IST_FALLBACK = timezone(timedelta(hours=5, minutes=30), name="IST")


def _tz():
    try:
        return ZoneInfo(settings.streak_timezone)
    except Exception:  # noqa: BLE001 — missing tzdata must not break the app
        return _IST_FALLBACK


def _now() -> datetime:
    return utcnow()


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _local_date(dt: datetime | None) -> date | None:
    dt = _aware(dt)
    return dt.astimezone(_tz()).date() if dt else None


def local_today(now: datetime | None = None) -> date:
    """Server-side calendar day in Asia/Kolkata. Device time is never used."""
    now = _aware(now or _now())
    return now.astimezone(_tz()).date()


# --------------------------------------------------------------- read helpers

def _latest_reward(db: Session, student_id: str) -> StreakReward | None:
    return (
        db.query(StreakReward)
        .filter(StreakReward.student_id == student_id)
        .order_by(StreakReward.cycle_index.desc())
        .first()
    )


def _last_credit_day(db: Session, student_id: str) -> date | None:
    row = (
        db.query(QuizDayCredit.credited_date)
        .filter(QuizDayCredit.student_id == student_id)
        .order_by(QuizDayCredit.credited_date.desc())
        .first()
    )
    return row[0] if row else None


def _credited_on(db: Session, student_id: str, day: date) -> bool:
    return (
        db.query(QuizDayCredit.id)
        .filter(QuizDayCredit.student_id == student_id,
                QuizDayCredit.credited_date == day)
        .first()
        is not None
    )


def current_streak(db: Session, student_id: str) -> int:
    """Consecutive credited days, counted back from the last credited day.

    A missed day breaks the run, so the value is 0. With
    STREAK_RESTART_AFTER_REWARD on (default), days already paid out by a
    reward do not count towards the next cycle.
    """
    latest = _latest_reward(db, student_id)
    since = latest.covered_through if (latest and settings.streak_restart_after_reward) else None

    query = db.query(QuizDayCredit.credited_date).filter(
        QuizDayCredit.student_id == student_id
    )
    if since:
        query = query.filter(QuizDayCredit.credited_date > since)
    days = [d for (d,) in query.order_by(QuizDayCredit.credited_date.desc()).limit(400).all()]
    if not days:
        return 0

    today = local_today()
    last = days[0]
    if last < today - timedelta(days=1):
        return 0  # a day was missed

    run = 1
    cursor = last
    for day in days[1:]:
        if day == cursor - timedelta(days=1):
            run += 1
            cursor = day
        else:
            break
    return run


# ------------------------------------------------------------- write helpers

def _qualifies(db: Session, attempt: QuizAttempt) -> bool:
    """Server check of one stored attempt. Client counts are never trusted."""
    need = max(1, settings.streak_min_questions)
    answers = attempt.answers or []
    total = attempt.total_questions or 0

    if not attempt.completed_at or total < need:
        return False
    if len(answers) != total:
        return False  # every question must be answered

    ids: list[str] = []
    for a in answers:
        if not isinstance(a, dict):
            return False
        if not (a.get("selected") or "").strip():
            return False  # an empty answer is not a completed answer
        qid = a.get("question_id")
        if not qid:
            return False
        ids.append(qid)

    if len(set(ids)) != len(ids):
        return False  # the same question repeated cannot inflate the count

    real = db.query(QuizQuestion.id).filter(QuizQuestion.id.in_(ids)).count()
    return real == len(ids)


def _credit(db: Session, student_id: str, day: date,
            attempt_id: str | None) -> tuple[QuizDayCredit | None, bool]:
    """Idempotent day credit. The unique key is the last line of defence."""
    row = (
        db.query(QuizDayCredit)
        .filter(QuizDayCredit.student_id == student_id,
                QuizDayCredit.credited_date == day)
        .first()
    )
    if row:
        return row, False
    row = QuizDayCredit(student_id=student_id, credited_date=day,
                        attempt_id=attempt_id, streak_after=0)
    db.add(row)
    db.flush()
    return row, True


def _reward_due(run: int) -> bool:
    required = max(1, settings.streak_required_days)
    if run <= 0 or run % required != 0:
        return False
    return run == required if settings.streak_restart_after_reward else True


def _grant_reward(db: Session, student_id: str, run: int,
                  last_day: date | None) -> StreakReward | None:
    """Create the reward exactly once. A retry finds the row and returns it."""
    if not _reward_due(run):
        return None

    latest = _latest_reward(db, student_id)
    required = max(1, settings.streak_required_days)
    if settings.streak_restart_after_reward:
        cycle = (latest.cycle_index if latest else 0) + 1
    else:
        cycle = run // required
    if cycle <= 0:
        return None

    existing = (
        db.query(StreakReward)
        .filter(StreakReward.student_id == student_id,
                StreakReward.cycle_index == cycle)
        .first()
    )
    if existing:
        return existing

    now = _aware(_now())
    # Never shorten paid Premium: start after paid and after any earlier reward.
    starts = max(
        d for d in (now, usage_service.paid_premium_until(db, student_id),
                    usage_service.reward_until(db, student_id))
        if d is not None
    )
    days = max(1, settings.streak_reward_days)
    reward = StreakReward(
        student_id=student_id,
        cycle_index=cycle,
        streak_days=run,
        reward_days=days,
        starts_at=starts,
        ends_at=starts + timedelta(days=days),
        granted_at=now,
        covered_through=last_day,
        status="active",
        source="streak",
    )
    db.add(reward)
    db.flush()
    logger.info("Streak reward granted to %s: cycle %d, %d days", student_id, cycle, days)
    return reward


def _sync_user(db: Session, student_id: str, run: int, day: date) -> None:
    user = db.query(User).filter(User.id == student_id).first()
    if user is None:
        return
    user.streak_days = run
    user.last_active_date = day


# ------------------------------------------------------------------- public

def _view(db: Session, student_id: str) -> dict:
    enabled = settings.streak_reward_enabled
    if not enabled:
        return {
            "enabled": False,
            "current_streak": 0,
            "required_days": settings.streak_required_days,
            "min_questions": settings.streak_min_questions,
            "cycle": 0,
            "credited_today": False,
            "today_status": "pending",
            "reward": None,
            "premium_until": None,
            "credited": False,
        }

    today = local_today()
    run = current_streak(db, student_id)
    credited_today = _credited_on(db, student_id, today)
    reward = _latest_reward(db, student_id)
    until = usage_service.premium_until(db, student_id)
    return {
        "enabled": True,
        "current_streak": run,
        "required_days": settings.streak_required_days,
        "min_questions": settings.streak_min_questions,
        "cycle": reward.cycle_index if reward else 0,
        "credited_today": credited_today,
        "today_status": "done" if credited_today else "pending",
        "reward": {
            "cycle": reward.cycle_index,
            "days": reward.reward_days,
            "started_at": _aware(reward.starts_at).isoformat() if reward.starts_at else None,
            "ends_at": _aware(reward.ends_at).isoformat() if reward.ends_at else None,
            "expires_on": (_local_date(reward.ends_at).isoformat()
                           if reward.ends_at else None),
            "granted_today": _local_date(reward.granted_at) == today,
            "active": reward.is_active(),
        } if reward else None,
        "premium_until": _aware(until).isoformat() if until else None,
        "credited": False,
    }


def snapshot(db: Session, student_id: str) -> dict:
    """Read-only state for the UI. Safe to call when the feature is off."""
    return _view(db, student_id)


def on_quiz_submit(db: Session, student_id: str, attempt_id: str) -> dict:
    """Credit the day of a completed quiz, then grant a due reward.

    Called after the attempt is committed, in its own transaction, and never
    raises to the student: a failed write is repaired by the next
    `reconcile()` call instead of losing progress.
    """
    if not settings.streak_reward_enabled:
        return _view(db, student_id)

    try:
        attempt = (
            db.query(QuizAttempt)
            .filter(QuizAttempt.id == attempt_id,
                    QuizAttempt.student_id == student_id)
            .first()
        )
        if attempt is None:
            return _view(db, student_id)
        if not _qualifies(db, attempt):
            return _view(db, student_id)

        day = local_today(attempt.completed_at)
        today = local_today()
        # Credit the completion day, including a quiz finished just before
        # IST midnight. Never backfill an older result and never accept a
        # future date.
        if day > today or day < today - timedelta(days=1):
            return _view(db, student_id)

        credit, created = _credit(db, student_id, day, attempt.id)
        run = current_streak(db, student_id)
        if credit is not None:
            credit.streak_after = run
        _grant_reward(db, student_id, run, _last_credit_day(db, student_id))
        # After a grant the cycle is closed, so recalculate: the stored
        # counter must show the next cycle's streak (0), not the old 30.
        _sync_user(db, student_id, current_streak(db, student_id), day)
        db.commit()

        view = _view(db, student_id)
        view["credited"] = created
        return view
    except IntegrityError:
        # Another request won the race. Its rows are the only ones kept.
        db.rollback()
        logger.info("Streak credit raced for student %s; keeping the first", student_id)
        try:
            view = _view(db, student_id)
            view["credited"] = False
            return view
        except Exception:  # noqa: BLE001
            return {"enabled": True, "pending": True}
    except Exception:  # noqa: BLE001 — a streak must never break quiz submit
        db.rollback()
        logger.exception("Streak credit failed for student %s (attempt %s)",
                         student_id, attempt_id)
        return {"enabled": True, "pending": True}


def reconcile(db: Session, student_id: str) -> dict:
    """Repair today's missing credit and any due reward, then report state.

    Only today's completed attempts are considered, so an old result is never
    backfilled. Every step is idempotent, which makes a retry safe.
    """
    if settings.streak_reward_enabled:
        try:
            today = local_today()
            if not _credited_on(db, student_id, today):
                attempts = (
                    db.query(QuizAttempt)
                    .filter(QuizAttempt.student_id == student_id,
                            QuizAttempt.completed_at.isnot(None),
                            QuizAttempt.total_questions >= max(1, settings.streak_min_questions))
                    .order_by(QuizAttempt.completed_at.desc())
                    .limit(10)
                    .all()
                )
                for attempt in attempts:
                    if local_today(attempt.completed_at) != today:
                        continue
                    if not _qualifies(db, attempt):
                        continue
                    _credit(db, student_id, today, attempt.id)
                    break

            run = current_streak(db, student_id)
            _grant_reward(db, student_id, run, _last_credit_day(db, student_id))
            _sync_user(db, student_id, current_streak(db, student_id),
                       _last_credit_day(db, student_id) or today)
            db.commit()
        except IntegrityError:
            db.rollback()
        except Exception:  # noqa: BLE001 — reads must still work
            db.rollback()
            logger.exception("Streak reconcile failed for student %s", student_id)
    return _view(db, student_id)
