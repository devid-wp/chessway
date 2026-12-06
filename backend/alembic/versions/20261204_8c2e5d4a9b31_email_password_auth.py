"""Email + password sign-in: password identities and single-use email tokens.

- `auth_identities.provider` accepts `password`; such identities carry an
  Argon2id `password_hash`, and their `subject` is the normalized email.
- `auth_tokens` stores SHA-256 hashes of email verification / password reset
  tokens.

Downgrade deletes every password identity and every token (users created by
email registration keep their profile and ratings but can no longer sign in).

Revision ID: 8c2e5d4a9b31
Revises: 3f9a1c2b7d10
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8c2e5d4a9b31"
down_revision: str | None = "3f9a1c2b7d10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)
# Plain string here; wrapped in op.f() (final name, no naming-convention prefix)
# only inside upgrade()/downgrade(), where the Alembic op proxy exists.
PROVIDER_CHECK = "ck_auth_identities_auth_provider"


def upgrade() -> None:
    # Batch mode: PostgreSQL alters in place; SQLite (tests) rebuilds the table.
    with op.batch_alter_table("auth_identities") as batch:
        batch.drop_constraint(op.f(PROVIDER_CHECK), type_="check")
        batch.create_check_constraint(op.f(PROVIDER_CHECK), "provider IN ('google', 'password')")
        batch.add_column(sa.Column("password_hash", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("password_changed_at", TS, nullable=True))
        batch.create_check_constraint(
            op.f("ck_auth_identities_password_hash_matches_provider"),
            "(provider = 'password' AND password_hash IS NOT NULL) OR "
            "(provider <> 'password' AND password_hash IS NULL)",
        )
        batch.create_check_constraint(
            op.f("ck_auth_identities_password_subject_is_email"),
            "provider <> 'password' OR (email IS NOT NULL AND subject = email)",
        )
    op.create_index("ix_auth_identities_email_lower", "auth_identities", [sa.text("lower(email)")])

    op.create_table(
        "auth_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("identity_id", sa.Uuid(), nullable=False),
        sa.Column(
            "purpose",
            sa.Enum(
                "verify_email",
                "reset_password",
                name="token_purpose",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("consumed_at", TS, nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_auth_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["identity_id"],
            ["auth_identities.id"],
            name=op.f("fk_auth_tokens_identity_id_auth_identities"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_auth_tokens_token_hash")),
    )
    op.create_index(op.f("ix_auth_tokens_user_id"), "auth_tokens", ["user_id"], unique=False)
    op.create_index(
        "ix_auth_tokens_identity_purpose", "auth_tokens", ["identity_id", "purpose"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_auth_tokens_identity_purpose", table_name="auth_tokens")
    op.drop_index(op.f("ix_auth_tokens_user_id"), table_name="auth_tokens")
    op.drop_table("auth_tokens")

    op.execute("DELETE FROM auth_identities WHERE provider = 'password'")
    op.drop_index("ix_auth_identities_email_lower", table_name="auth_identities")
    with op.batch_alter_table("auth_identities") as batch:
        batch.drop_constraint(op.f("ck_auth_identities_password_subject_is_email"), type_="check")
        batch.drop_constraint(
            op.f("ck_auth_identities_password_hash_matches_provider"), type_="check"
        )
        batch.drop_column("password_changed_at")
        batch.drop_column("password_hash")
        batch.drop_constraint(op.f(PROVIDER_CHECK), type_="check")
        batch.create_check_constraint(op.f(PROVIDER_CHECK), "provider IN ('google')")
