"""Feedback from the app: an idea, a problem or anything else, from guests too."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from mekuteriya_backend import rate_limit
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import get_optional_user
from mekuteriya_backend.models import Feedback, User
from mekuteriya_backend.schemas import FeedbackIn, FeedbackOut

router = APIRouter(tags=["feedback"])


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def send_feedback(
    body: FeedbackIn,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> FeedbackOut:
    """Saved for an admin to read. A signed-in user's account says who sent it,
    so only a guest's email is kept."""
    if user is None:
        key = f"feedback-ip:{rate_limit.client_ip(request)}"
        rate_limit.limit(db, key, rate_limit.FEEDBACK_PER_IP)
    else:
        rate_limit.limit(db, f"feedback:{user.id}", rate_limit.FEEDBACK)
    values = body.model_dump()
    if user is not None:
        values["email"] = None
    feedback = Feedback(user_id=user.id if user else None, **values)
    db.add(feedback)
    db.commit()
    return FeedbackOut(id=feedback.id)
