"""Store inference request accounting independently of authentication rate limits."""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.create_table(
        "inference_quota",
        sa.Column("scope", sa.String(64), primary_key=True),
        sa.Column("day", sa.BigInteger(), primary_key=True),
        sa.Column("used", sa.BigInteger(), nullable=False),
        schema="axiom_research",
    )


def downgrade():
    op.drop_table("inference_quota", schema="axiom_research")

