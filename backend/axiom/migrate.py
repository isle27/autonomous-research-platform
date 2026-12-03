from langgraph.checkpoint.postgres import PostgresSaver

from .db import checkpoint_connection


if __name__ == "__main__":
    with checkpoint_connection() as conn:
        PostgresSaver(conn).setup()

