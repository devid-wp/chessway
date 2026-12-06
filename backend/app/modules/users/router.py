"""Profile endpoints for the signed-in user."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.modules.auth.dependencies import CsrfProtectedSession, CurrentUser, DbSession
from app.modules.users.schemas import UsernameAvailability, UserRead, UserUpdate
from app.modules.users.service import UsernameTakenError, check_username, update_profile

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserRead)
async def read_me(user: CurrentUser) -> UserRead:
    return UserRead.from_user(user)


@router.patch(
    "/me",
    response_model=UserRead,
    responses={
        status.HTTP_403_FORBIDDEN: {"description": "CSRF check failed"},
        status.HTTP_409_CONFLICT: {"description": "Username taken"},
    },
)
async def update_me(payload: UserUpdate, db: DbSession, session: CsrfProtectedSession) -> UserRead:
    try:
        user = await update_profile(
            db,
            session.user,
            username=payload.username,
            display_name=payload.display_name,
            avatar=payload.avatar,
        )
    except UsernameTakenError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Username is already taken") from None
    return UserRead.from_user(user)


@router.get("/username-availability", response_model=UsernameAvailability)
async def username_availability(
    db: DbSession,
    user: CurrentUser,
    username: Annotated[str, Query(min_length=1, max_length=64)],
) -> UsernameAvailability:
    """Whether `username` could be taken by the current user (case-insensitive)."""
    candidate = username.strip()
    problem = await check_username(db, candidate, exclude_user_id=user.id)
    return UsernameAvailability(username=candidate, available=problem is None, reason=problem)
