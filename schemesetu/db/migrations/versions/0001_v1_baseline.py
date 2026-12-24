"""v1 baseline"""

import sqlalchemy as sa
from alembic import op

from schemesetu.db.models import Embedding

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "eligibility_audit",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheme_id", sa.String(length=64), nullable=False),
        sa.Column("verdict", sa.String(length=24), nullable=False),
        sa.Column("rule_digest", sa.String(length=32), nullable=False),
        sa.Column("certificate_id", sa.String(length=64), nullable=False),
        sa.Column("facts_hash", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_scheme_created", "eligibility_audit", ["scheme_id", "created_at"], unique=False)
    op.create_index(op.f("ix_eligibility_audit_certificate_id"), "eligibility_audit", ["certificate_id"], unique=False)
    op.create_table(
        "guideline_chunks",
        sa.Column("chunk_id", sa.String(length=96), nullable=False),
        sa.Column("scheme_id", sa.String(length=64), nullable=False),
        sa.Column("section", sa.String(length=16), nullable=False),
        sa.Column("heading", sa.String(length=128), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Embedding(128), nullable=False),
        sa.PrimaryKeyConstraint("chunk_id"),
    )
    op.create_index(op.f("ix_guideline_chunks_scheme_id"), "guideline_chunks", ["scheme_id"], unique=False)
    op.create_table(
        "interview_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("facts", sa.JSON(), nullable=False),
        sa.Column("asked", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "rule_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scheme_id", sa.String(length=64), nullable=False),
        sa.Column("digest", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=True),
        sa.Column("min_confidence", sa.Float(), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_rule_versions_digest"), "rule_versions", ["digest"], unique=False)
    op.create_index(op.f("ix_rule_versions_scheme_id"), "rule_versions", ["scheme_id"], unique=False)
    op.create_index(op.f("ix_rule_versions_status"), "rule_versions", ["status"], unique=False)
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_chunks_embedding_hnsw ON guideline_chunks "
            "USING hnsw (embedding vector_cosine_ops)"
        )


def downgrade() -> None:
    op.drop_index(op.f("ix_rule_versions_status"), table_name="rule_versions")
    op.drop_index(op.f("ix_rule_versions_scheme_id"), table_name="rule_versions")
    op.drop_index(op.f("ix_rule_versions_digest"), table_name="rule_versions")
    op.drop_table("rule_versions")
    op.drop_table("interview_sessions")
    op.drop_index(op.f("ix_guideline_chunks_scheme_id"), table_name="guideline_chunks")
    op.drop_table("guideline_chunks")
    op.drop_index(op.f("ix_eligibility_audit_certificate_id"), table_name="eligibility_audit")
    op.drop_index("ix_audit_scheme_created", table_name="eligibility_audit")
    op.drop_table("eligibility_audit")
