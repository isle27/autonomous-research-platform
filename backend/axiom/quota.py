import time
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from .db import inference_quota
from .openrouter import InferencePaused

DAY = 86400
COOLDOWN = "provider-cooldown"


def daily_windows(config, user_id):
    return (("global", config.openrouter_global_daily_limit, "Shared"),
            ("user:" + user_id, config.openrouter_user_daily_limit, "Your"))


def reserve(conn, config, user_id, now=None):
    now = int(time.time()) if now is None else now
    day = now // DAY
    cooldown = conn.scalar(select(inference_quota.c.used).where(
        inference_quota.c.scope == COOLDOWN, inference_quota.c.day == 0))
    if cooldown and cooldown > now:
        raise InferencePaused(f"OpenRouter's free quota or rate limit was reached. Retry after {timestamp(cooldown)} UTC.")
    # Both reservations use the same transaction. A rejected user reservation rolls back the shared one.
    for scope, limit, label in daily_windows(config, user_id):
        statement = insert(inference_quota).values(scope=scope, day=day, used=1)
        charged = conn.scalar(statement.on_conflict_do_update(
            index_elements=[inference_quota.c.scope, inference_quota.c.day],
            set_={"used": inference_quota.c.used + 1},
            where=inference_quota.c.used < limit,
        ).returning(inference_quota.c.used))
        if charged is None:
            reset = timestamp((day + 1) * DAY)
            prefix = "The shared" if label == "Shared" else "Your"
            raise InferencePaused(f"{prefix} free inference quota is exhausted. Resume after {reset} UTC.")


def cooldown_until(conn, seconds):
    expires = int(time.time()) + seconds
    statement = insert(inference_quota).values(scope=COOLDOWN, day=0, used=expires)
    conn.execute(statement.on_conflict_do_update(
        index_elements=[inference_quota.c.scope, inference_quota.c.day],
        set_={"used": func.greatest(inference_quota.c.used, expires)},
    ))
    return expires


def snapshot(conn, config, user_id, now=None):
    now = int(time.time()) if now is None else now
    day = now // DAY
    windows = daily_windows(config, user_id)
    counts = dict(conn.execute(select(inference_quota.c.scope, inference_quota.c.used).where(
        inference_quota.c.day == day,
        inference_quota.c.scope.in_([window[0] for window in windows]),
    )).all())
    result = {name: {"used": counts.get(scope, 0), "limit": limit}
              for name, (scope, limit, _) in zip(("global", "user"), windows)}
    return {**result, "reset_at": datetime.fromtimestamp((day + 1) * DAY, timezone.utc).isoformat()}


def timestamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%d %H:%M")

