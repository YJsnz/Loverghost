from __future__ import annotations

from app.autonomy.preferences import (
    AutonomyProfile,
    AutonomyProfileUpdate,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.autonomy.worker import AutonomyWorker
from app.clock import Clock
from app.settings import load_settings
from app.storage.db import open_database


def configured_worker(path, clock: Clock, **options) -> AutonomyWorker:
    categories = tuple(options.get("allowed_categories", ()))
    enabled = bool(options.get("enabled", False))
    base = load_settings()
    settings = base.model_copy(
        update={
            "autonomy": base.autonomy.model_copy(
                update={"enabled": True, "allowed_categories": list(categories)}
            )
        }
    )
    connection = open_database(path)
    try:
        fingerprint = get_autonomy_profile(connection, settings=settings).ceiling_fingerprint
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0,
                ceiling_fingerprint=fingerprint,
                profile=AutonomyProfile(
                    autonomy_enabled=enabled,
                    allowed_categories=list(categories),
                    max_nonessential_messages_daily=2,
                    minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
                ),
            ),
            settings=settings,
            now=clock.now(),
        )
    finally:
        connection.close()
    return AutonomyWorker(path, clock, settings=settings, **options)
