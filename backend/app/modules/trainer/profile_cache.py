"""Persisted weakness profile: recomputed only when the user's analysed games change.

The signature covers the rules version, the number of imported games and every completed
analysis (id, depth, completion time) of the user. Computing it reads no positions, so a
cache hit is cheap.
"""

from __future__ import annotations

import hashlib
import uuid

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.types import utcnow
from app.modules.analysis.models import AnalysisStatus, GameAnalysis
from app.modules.games.models import ImportedGame
from app.modules.trainer.models import TrainerProfileCache
from app.modules.trainer.schemas import WeaknessProfile
from app.modules.trainer.weakness import PROFILE_VERSION, weakness_profile


async def evidence_signature(db: AsyncSession, user_id: uuid.UUID) -> str:
    total = int(
        await db.scalar(
            select(func.count()).select_from(ImportedGame).where(ImportedGame.user_id == user_id)
        )
        or 0
    )
    rows = (
        await db.execute(
            select(GameAnalysis.id, GameAnalysis.depth, GameAnalysis.completed_at)
            .join(ImportedGame, ImportedGame.id == GameAnalysis.game_id)
            .where(ImportedGame.user_id == user_id, GameAnalysis.status == AnalysisStatus.COMPLETED)
        )
    ).all()
    parts = sorted(f"{i}:{d}:{c.isoformat() if c else ''}" for i, d, c in rows)
    digest = hashlib.sha256(f"v{PROFILE_VERSION}|{total}|{'|'.join(parts)}".encode())
    return digest.hexdigest()


async def cached_weakness_profile(db: AsyncSession, user_id: uuid.UUID) -> WeaknessProfile:
    signature = await evidence_signature(db, user_id)
    row = await db.get(TrainerProfileCache, user_id)
    if row is not None and row.signature == signature:
        try:
            return WeaknessProfile.model_validate(row.profile)
        except ValidationError:
            pass  # stored under an older schema: recompute
    profile = await weakness_profile(db, user_id)
    payload = profile.model_dump(mode="json")
    if row is None:
        db.add(
            TrainerProfileCache(
                user_id=user_id, signature=signature, profile=payload, computed_at=utcnow()
            )
        )
    else:
        row.signature, row.profile, row.computed_at = signature, payload, utcnow()
    try:
        await db.commit()
    except IntegrityError:
        # A concurrent request stored it first; ours is equally valid.
        await db.rollback()
    return profile
