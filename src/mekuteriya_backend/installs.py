"""Counting the phones that use the app, signed in or not (for the admin's Overview).

Each phone counts once: its first POST /app-opens adds it, later ones only
move its last_seen (which gives "active today"). Signed in, it is a phone
with an account.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mekuteriya_backend import rate_limit
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import get_optional_user
from mekuteriya_backend.models import AppInstall, User
from mekuteriya_backend.schemas import AppOpenIn

router = APIRouter(tags=["app opens"])


@router.post("/app-opens", status_code=status.HTTP_204_NO_CONTENT)
def app_opened(
    body: AppOpenIn,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> None:
    install = db.get(AppInstall, body.install_id)
    if install is None:
        rate_limit.limit(
            db, f"new-install-ip:{rate_limit.client_ip(request)}", rate_limit.NEW_INSTALLS_PER_IP
        )
    now = datetime.now(UTC)
    values = {"app_version": body.app_version, "platform": body.platform, "last_seen": now}
    if user is not None:
        values["user_id"] = user.id  # a guest's open keeps the account it had
    statement = insert(AppInstall).values(id=body.install_id, first_seen=now, **values)
    # Two opens arriving together: the second only updates the first's row.
    db.execute(statement.on_conflict_do_update(index_elements=[AppInstall.id], set_=values))
    db.commit()
