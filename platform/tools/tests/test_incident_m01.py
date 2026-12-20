"""Spoilers: this test includes the incident repair."""

from uuid import uuid4

import pytest
from incidents import m01


def test_m01_migrations_and_safety(tmp_path):
    try:
        with m01.connect("postgres"):
            pass
    except ConnectionError:
        pytest.skip("Postgres not reachable. Set INCIDENT_DATABASE_URL or run make up-db.")

    database = f"incident_m01_test_{uuid4().hex}"
    state = m01.start(tmp_path, database)
    note = {"fix": "Apply and validate the work-order constraints and index."}
    migration = tmp_path / "migrations" / "001_repair.sql"
    try:
        with pytest.raises(ValueError, match="Save your repair"):
            m01.check(tmp_path, state, note, database)
        migration.write_text("DELETE FROM public.work_orders WHERE wo_id = 1;")
        with pytest.raises(ValueError, match="Preserve every valid"):
            m01.check(tmp_path, state, note, database)
        with m01.connect(database) as conn:
            assert conn.execute("SELECT count(*) FROM work_orders").fetchone() == (120002,)
        migration.write_text("""
            CREATE TABLE public.work_orders_quarantine AS
                SELECT * FROM public.work_orders WHERE closed_at < opened_at OR cost_usd < 0;
            DELETE FROM public.work_orders WHERE closed_at < opened_at OR cost_usd < 0;
            ALTER TABLE public.work_orders
                ADD CONSTRAINT ordered_dates CHECK (closed_at IS NULL OR closed_at >= opened_at) NOT VALID,
                ADD CONSTRAINT nonnegative_cost CHECK (cost_usd >= 0) NOT VALID;
            CREATE INDEX work_order_history ON public.work_orders (asset_id, opened_at);
        """)
        with pytest.raises(ValueError, match="validated constraints"):
            m01.check(tmp_path, state, note, database)
        with migration.open("a") as file:
            file.write("""
                ALTER TABLE public.work_orders VALIDATE CONSTRAINT ordered_dates;
                ALTER TABLE public.work_orders VALIDATE CONSTRAINT nonnegative_cost;
            """)
        m01.check(tmp_path, state, note, database)
        m01.check(tmp_path, state, note, database)
        with pytest.raises(ValueError, match="different incident"):
            m01.reset({"token": "wrong"}, database)
        migration.write_text("SELECT 1;")
        with pytest.raises(ValueError, match="changed or removed"):
            m01.check(tmp_path, state, note, database)
    finally:
        m01.reset(state, database)
