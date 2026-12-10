"""Student progress API."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.chapter import Chapter
from app.models.conversation import Message
from app.models.progress import StudentProgress
from app.models.quiz import QuizAttempt
from app.models.subject import Subject
from app.models.user import User
from app.services import streak_service
from app.utils.time import utcnow

router = APIRouter(prefix="/api", tags=["progress"])

_IST_FALLBACK = timezone(timedelta(hours=5, minutes=30), name="IST")
LEADERBOARD_SIZE = 10
LEADERBOARD_MIN_QUESTIONS = 10
MEDALS = {1: "diamond", 2: "gold", 3: "silver"}


def _week_bounds(now: datetime | None = None):
    """Monday 00:00 (Asia/Kolkata) of the current week, as UTC bounds."""
    try:
        tz = ZoneInfo(get_settings().streak_timezone)
    except Exception:  # noqa: BLE001 — missing tzdata must not break the app
        tz = _IST_FALLBACK
    local = (now or utcnow()).astimezone(tz)
    monday = (local - timedelta(days=local.weekday())).date()
    start = datetime.combine(monday, time.min, tzinfo=tz)
    end = start + timedelta(days=7)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc), monday, end.date()


@router.get("/leaderboard")
def get_leaderboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Weekly leaderboard: top 10 students by correct quiz answers this week.

    Only completed quiz attempts inside the current Monday-Sunday week count,
    and only quizzes with at least 10 questions (the streak quiz size).
    Counting happens in the database; the client never sends a score.
    """
    start, end, week_start, week_end = _week_bounds()
    query = (
        db.query(
            User.id.label("student_id"),
            User.full_name.label("name"),
            User.standard.label("standard"),
            func.count(QuizAttempt.id).label("quizzes"),
            func.coalesce(func.sum(QuizAttempt.correct_count), 0).label("correct"),
            func.coalesce(func.sum(QuizAttempt.total_questions), 0).label("answered"),
        )
        .join(QuizAttempt, QuizAttempt.student_id == User.id)
        .filter(
            QuizAttempt.completed_at.isnot(None),
            QuizAttempt.completed_at >= start,
            QuizAttempt.completed_at < end,
            QuizAttempt.total_questions >= LEADERBOARD_MIN_QUESTIONS,
            User.role == "student",
            User.is_active.is_(True),
        )
    )
    # Same-standard race: a Std 9 student is not ranked against Std 10.
    if user.standard:
        query = query.filter(User.standard == user.standard)
    rows = query.group_by(User.id, User.full_name, User.standard).all()

    entries = []
    for r in rows:
        correct = int(r.correct or 0)
        answered = int(r.answered or 0)
        entries.append({
            "student_id": r.student_id,
            "name": (r.name or "").strip() or "વિદ્યાર્થી",
            "standard": r.standard,
            "points": correct,
            "correct": correct,
            "answered": answered,
            "quizzes": int(r.quizzes or 0),
            "accuracy": round(correct * 100 / answered, 1) if answered else 0.0,
        })
    entries.sort(key=lambda e: (-e["points"], -e["accuracy"], -e["quizzes"], e["name"]))

    for i, e in enumerate(entries, start=1):
        e["rank"] = i
        e["medal"] = MEDALS.get(i)

    top = entries[:LEADERBOARD_SIZE]
    me = next((e for e in entries if e["student_id"] == user.id), None)
    return {
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "standard": user.standard,
        "min_questions": LEADERBOARD_MIN_QUESTIONS,
        "top": top,
        "me": me,
        "total_students": len(entries),
    }


@router.get("/progress")
def get_progress(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    questions_asked = (
        db.query(func.count(Message.id))
        .join(__import__("app.models.conversation", fromlist=["Conversation"]).Conversation)
        .filter(Message.role == "user")
        .filter(__import__("app.models.conversation", fromlist=["Conversation"]).Conversation.student_id == user.id)
        .scalar() or 0
    )
    attempts = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.student_id == user.id)
        .order_by(QuizAttempt.completed_at.desc())
        .limit(10)
        .all()
    )
    progress_rows = (
        db.query(StudentProgress, Chapter, Subject)
        .join(Chapter, Chapter.id == StudentProgress.chapter_id)
        .join(Subject, Subject.id == Chapter.subject_id, isouter=True)
        .filter(StudentProgress.student_id == user.id)
        .order_by(StudentProgress.last_studied_at.desc())
        .limit(30)
        .all()
    )
    by_subject: dict = {}
    for prog, chap, subj in progress_rows:
        key = subj.id if subj else "unknown"
        entry = by_subject.setdefault(key, {
            "subject_id": subj.id if subj else None,
            "name_gu": subj.name_gu if subj else "અન્ય",
            "icon": subj.icon if subj else "📚",
            "chapters": 0,
            "avg_completion": 0,
        })
        entry["chapters"] += 1
        entry["avg_completion"] += prog.completion_percent or 0
    subjects_out = []
    for e in by_subject.values():
        if e["chapters"]:
            e["avg_completion"] = round(e["avg_completion"] / e["chapters"], 1)
        subjects_out.append(e)

    # Read-only unless the streak reward is enabled; then it also repairs a
    # credit or reward write that failed earlier today.
    streak = streak_service.reconcile(db, user.id)

    return {
        "questions_asked": questions_asked,
        "quiz_attempts": len(attempts),
        "chapters_studied": len(progress_rows),
        "streak_days": streak["current_streak"] if streak["enabled"] else (user.streak_days or 0),
        "streak": streak,
        "recent_quiz": [a.to_dict() for a in attempts[:5]],
        "subjects": subjects_out,
        "chapters": [
            {**p.to_dict(), "chapter_name": c.name_gu, "chapter_number": c.number,
             "subject_name": s.name_gu if s else "", "subject_icon": s.icon if s else "📚"}
            for p, c, s in progress_rows
        ],
    }
