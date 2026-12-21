"""The daily limit on AI requests (A9), so a free provider quota is not used up by one user."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.db.models import AIRun



def check_quota(db: Session, user_id: uuid.UUID, limit: int) -> None:
    """Every AI request is one AIRun row, kept or not; refuse once a user has `limit` in 24 h."""
    if limit <= 0:
        return
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    used = db.scalar(select(func.count()).where(AIRun.user_id == user_id, AIRun.created_at >= since)) or 0
    if used >= limit:
        raise AppError(
            ErrorCode.AI_LIMIT_REACHED,
            f"You have used today's {limit} AI requests. The checks, rule-based suggestions and "
            "your own steps still work.",
            details={"limit": limit, "used": used},
        )
