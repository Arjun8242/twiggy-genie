"""Enforce canonical usernames and nonblank profile addresses."""

from alembic import op

revision = "0004_identity_constraints"
down_revision = "0003_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_users_canonical_username",
        "users",
        """username COLLATE "C" ~ '^[a-z0-9][a-z0-9_.-]{2,63}$'""",
    )
    op.create_check_constraint(
        "ck_profiles_address_label",
        "profiles",
        r"""address_label COLLATE "C" ~ U&'[^\0009-\000D\001C-\0020\0085\00A0"""
        r"""\1680\2000-\200A\2028\2029\202F\205F\3000]'""",
    )


def downgrade() -> None:
    op.drop_constraint("ck_profiles_address_label", "profiles", type_="check")
    op.drop_constraint("ck_users_canonical_username", "users", type_="check")
