"""create trips, trip_members, payments tables

Revision ID: a1b2c3d4e5f6
Revises: 6c7c15b012ab
Create Date: 2026-11-30 02:50:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "6c7c15b012ab"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trips",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("join_code", sa.String(length=16), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(op.f("ix_trips_owner_id"), "trips", ["owner_id"])
    op.create_index(op.f("ix_trips_join_code"), "trips", ["join_code"], unique=True)

    op.create_table(
        "trip_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("trip_id", sa.Integer(), sa.ForeignKey("trips.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("trip_id", "user_id", name="uq_trip_member"),
    )
    op.create_index(op.f("ix_trip_members_trip_id"), "trip_members", ["trip_id"])
    op.create_index(op.f("ix_trip_members_user_id"), "trip_members", ["user_id"])

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("trip_id", sa.Integer(), sa.ForeignKey("trips.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("to_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(op.f("ix_payments_trip_id"), "payments", ["trip_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_payments_trip_id"), table_name="payments")
    op.drop_table("payments")
    op.drop_index(op.f("ix_trip_members_user_id"), table_name="trip_members")
    op.drop_index(op.f("ix_trip_members_trip_id"), table_name="trip_members")
    op.drop_table("trip_members")
    op.drop_index(op.f("ix_trips_join_code"), table_name="trips")
    op.drop_index(op.f("ix_trips_owner_id"), table_name="trips")
    op.drop_table("trips")
