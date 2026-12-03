import os
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest

from axiom import openrouter, quota
from axiom.db import engine


@pytest.mark.skipif(not os.getenv("AXIOM_NEON_INTEGRATION"), reason="Requires migrated Neon")
def test_per_user_and_shared_quota_reservations_rollback_and_reset():
    config = SimpleNamespace(openrouter_user_daily_limit=1, openrouter_global_daily_limit=2)
    future = int(time.time()) + 730 * quota.DAY
    first, second, third = (str(uuid4()) for _ in range(3))
    with engine().connect() as conn:
        transaction = conn.begin()
        try:
            with conn.begin_nested():
                quota.reserve(conn, config, first, future)
            with pytest.raises(openrouter.InferencePaused, match="Your free inference quota"):
                with conn.begin_nested():
                    quota.reserve(conn, config, first, future)
            assert quota.snapshot(conn, config, first, future)["global"]["used"] == 1
            with conn.begin_nested():
                quota.reserve(conn, config, second, future)
            with pytest.raises(openrouter.InferencePaused, match="shared free inference quota"):
                with conn.begin_nested():
                    quota.reserve(conn, config, third, future)
            assert quota.snapshot(conn, config, third, future)["user"]["used"] == 0
            with conn.begin_nested():
                quota.reserve(conn, config, first, future + quota.DAY)
            assert quota.snapshot(conn, config, first, future + quota.DAY)["global"]["used"] == 1
        finally:
            transaction.rollback()

