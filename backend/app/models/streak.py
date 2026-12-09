"""Streak: one credit per quiz day, and the free-Premium reward.

Both tables are separate from billing. A reward never touches `payments` or
the paid `subscriptions` rows, so a paid plan is never shortened or replaced.
"""
import uuid
from datetime import timezone

from sqlalchemy import (
    Column, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
)

from app.core.database import Base
from app.utils.time import utcnow


def _aware(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class QuizDayCredit(Base):
    """One row = one credited day for one student (Asia/Kolkata date).

    The unique (student_id, credited_date) pair is what makes a day count
    once only, under refreshes, duplicate submits, parallel requests and
    several devices. There is no bulk backfill: rows are added one day at a
    time, when that day's quiz is completed.
    """

    __tablename__ = "quiz_day_credits"
    __table_args__ = (
        UniqueConstraint("student_id", "credited_date", name="uq_quiz_day_credit"),
        Index("ix_quiz_day_credits_student_date", "student_id", "credited_date"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    student_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    credited_date = Column(Date, nullable=False)
    attempt_id = Column(String(36), ForeignKey("quiz_attempts.id", ondelete="SET NULL"), nullable=True)
    streak_after = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    def to_dict(self) -> dict:
        return {
            "credited_date": self.credited_date.isoformat() if self.credited_date else None,
            "attempt_id": self.attempt_id,
            "streak_after": self.streak_after or 0,
        }


class StreakReward(Base):
    """One granted free-Premium period, stored apart from paid billing.

    `cycle_index` is unique per student, so a retry can never grant the same
    reward twice. `covered_through` is the last credited day that produced
    this cycle; the next streak starts after it.
    """

    __tablename__ = "streak_rewards"
    __table_args__ = (
        UniqueConstraint("student_id", "cycle_index", name="uq_streak_reward_cycle"),
        Index("ix_streak_rewards_student_ends", "student_id", "ends_at"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    student_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    cycle_index = Column(Integer, nullable=False, default=1)
    streak_days = Column(Integer, default=30)
    reward_days = Column(Integer, default=30)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=False)
    granted_at = Column(DateTime(timezone=True), default=utcnow)
    covered_through = Column(Date, nullable=True)
    status = Column(String(20), default="active")  # active | cancelled
    source = Column(String(20), default="streak")
    created_at = Column(DateTime(timezone=True), default=utcnow)

    def is_active(self, at=None) -> bool:
        if self.status != "active":
            return False
        ends = _aware(self.ends_at)
        if ends is None:
            return False
        at = _aware(at or utcnow())
        return ends > at

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "cycle": self.cycle_index,
            "streak_days": self.streak_days,
            "reward_days": self.reward_days,
            "starts_at": _aware(self.starts_at).isoformat() if self.starts_at else None,
            "ends_at": _aware(self.ends_at).isoformat() if self.ends_at else None,
            "status": self.status,
            "source": self.source,
        }
