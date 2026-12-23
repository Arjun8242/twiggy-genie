"""Enforce catalog invariants on direct database writes."""

from alembic import op

revision = "0002_catalog_constraints"
down_revision = "0001_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_restaurants_id_format", "restaurants", "id ~ '^R[0-9]{3}$'"
    )
    op.create_check_constraint(
        "ck_restaurants_name", "restaurants", "name ~ '[^[:space:]]'"
    )
    op.create_check_constraint(
        "ck_restaurants_cuisine", "restaurants", "cuisine ~ '[^[:space:]]'"
    )
    op.create_check_constraint(
        "ck_restaurants_city",
        "restaurants",
        "city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Pune', 'Chennai')",
    )
    op.create_check_constraint(
        "ck_restaurants_open_hours",
        "restaurants",
        "open_hours ~ '^(?:[01][0-9]|2[0-3]):[0-5][0-9]-(?:[01][0-9]|2[0-3]):[0-5][0-9]$'",
    )
    op.create_check_constraint("ck_dishes_id_format", "dishes", "id ~ '^D[0-9]{4}$'")
    op.create_check_constraint("ck_dishes_name", "dishes", "name ~ '[^[:space:]]'")
    op.create_check_constraint(
        "ck_dishes_unique_allergens",
        "dishes",
        "cardinality(allergens) = (('peanut' = ANY(allergens))::integer "
        "+ ('tree_nut' = ANY(allergens))::integer + ('dairy' = ANY(allergens))::integer "
        "+ ('soy' = ANY(allergens))::integer + ('gluten' = ANY(allergens))::integer "
        "+ ('egg' = ANY(allergens))::integer + ('shellfish' = ANY(allergens))::integer)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_dishes_unique_allergens", "dishes", type_="check")
    op.drop_constraint("ck_dishes_name", "dishes", type_="check")
    op.drop_constraint("ck_dishes_id_format", "dishes", type_="check")
    op.drop_constraint("ck_restaurants_open_hours", "restaurants", type_="check")
    op.drop_constraint("ck_restaurants_city", "restaurants", type_="check")
    op.drop_constraint("ck_restaurants_cuisine", "restaurants", type_="check")
    op.drop_constraint("ck_restaurants_name", "restaurants", type_="check")
    op.drop_constraint("ck_restaurants_id_format", "restaurants", type_="check")
