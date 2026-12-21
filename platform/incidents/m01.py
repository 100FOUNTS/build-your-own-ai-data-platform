"""Spoilers: this module builds and verifies the incident, including its cause."""

import hashlib
import os
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

DATABASE = "incident_m01"
SYMPTOM = (
    "Maintenance: one asset's work-order history times out in the morning dashboard. "
    "Some orders in the overnight export also show impossible dates or costs."
)
WHERE = "Database: incident_m01. Save SQL migrations under .incidents/m01/migrations/."
SERVICES = ("postgres",)
HISTORY_QUERY = """
    SELECT * FROM public.work_orders
    WHERE asset_id = 'P101' AND opened_at >= '2025-02-01 00:00+00'
      AND opened_at < '2025-02-02 00:00+00'
"""
VALID_ORDERS = """
    SELECT g AS wo_id, 'P' || (101 + g % 20)::text AS asset_id,
           timestamptz '2025-01-01 00:00+00' + g * interval '1 minute' AS opened_at,
           timestamptz '2025-01-01 01:00+00' + g * interval '1 minute' AS closed_at,
           g % 1000 AS cost_usd
    FROM generate_series(1, 120000) AS g
"""
BAD_ORDERS = (
    (120001, "P101", "2025-03-01 08:00+00", "2025-03-01 07:00+00", 50),
    (120002, "P102", "2025-03-01 08:00+00", None, -12),
)
COLUMNS = "wo_id, asset_id, opened_at, closed_at, cost_usd"
METADATA = "incident_admin.state"


def connect(database: str, *, autocommit=False):
    dsn = os.environ.get("INCIDENT_DATABASE_URL") or os.environ.get(
        "DATABASE_URL", "postgresql://plant:plant@localhost:5433/plant"
    )
    try:
        return psycopg.connect(make_conninfo(dsn, dbname=database, connect_timeout=3), autocommit=autocommit)
    except psycopg.OperationalError as exc:
        if database == "postgres":
            raise ConnectionError(
                "Cannot connect to Postgres. Run make up-db or set INCIDENT_DATABASE_URL."
            ) from exc
        raise


@contextmanager
def postgres_errors():
    try:
        yield
    except psycopg.Error as exc:
        # Connection errors can include machine-specific details.
        raise ValueError(
            f"Postgres {type(exc).__name__}. Check the incident database and migrations."
        ) from exc


@postgres_errors()
def start(folder: Path, database: str = DATABASE) -> dict:
    token = uuid4().hex
    (folder / "migrations").mkdir()
    with connect("postgres", autocommit=True) as admin:
        try:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        except psycopg.errors.DuplicateDatabase as exc:
            raise ValueError(
                f"Database {database} already exists. Existing databases are left alone."
            ) from exc
        try:
            with connect(database) as conn:
                conn.execute("""
                    CREATE SCHEMA incident_admin;
                    CREATE TABLE public.assets (asset_id text PRIMARY KEY);
                    CREATE TABLE public.work_orders (
                        wo_id integer PRIMARY KEY,
                        asset_id text NOT NULL REFERENCES public.assets,
                        opened_at timestamptz NOT NULL,
                        closed_at timestamptz,
                        cost_usd integer NOT NULL
                    );
                    INSERT INTO public.assets SELECT 'P' || g FROM generate_series(101, 120) AS g;
                    CREATE TABLE incident_admin.state (
                        token text PRIMARY KEY, orders_oid oid NOT NULL, assets_oid oid NOT NULL,
                        applied jsonb NOT NULL DEFAULT '{}'
                    );
                """)
                conn.execute(
                    f"INSERT INTO {METADATA} (token, orders_oid, assets_oid) "
                    "VALUES (%s, 'public.work_orders'::regclass, 'public.assets'::regclass)",
                    (token,),
                )
                conn.execute("INSERT INTO public.work_orders " + VALID_ORDERS)
                for row in BAD_ORDERS:
                    conn.execute("INSERT INTO public.work_orders VALUES (%s, %s, %s, %s, %s)", row)
                conn.execute("ANALYZE public.work_orders")
        except BaseException:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))
            raise
    return {"token": token}


def metadata(conn, state):
    try:
        data = conn.execute(
            f"SELECT orders_oid, assets_oid, applied FROM {METADATA} WHERE token = %s FOR UPDATE",
            (state["token"],),
        ).fetchone()
    except psycopg.errors.UndefinedTable as exc:
        raise ValueError("This database is missing its incident marker. No changes applied.") from exc
    if data is None:
        raise ValueError("The database belongs to a different incident folder. No changes applied.")
    return data


@postgres_errors()
def reset(state: dict, database: str = DATABASE) -> None:
    if state:
        with connect("postgres", autocommit=True) as admin:
            if not admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (database,)).fetchone():
                return
            with connect(database) as conn:
                metadata(conn, state)
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))


def plan_nodes(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from plan_nodes(child)


def check_behavior(conn, orders_oid, assets_oid):
    actual_oids = conn.execute(
        "SELECT to_regclass('public.work_orders')::oid, to_regclass('public.assets')::oid"
    ).fetchone()
    if actual_oids != (orders_oid, assets_oid):
        raise ValueError("Keep the original work_orders and assets tables in place.")
    if conn.execute("SELECT asset_id FROM public.assets ORDER BY asset_id").fetchall() != [
        (f"P{n}",) for n in range(101, 121)
    ]:
        raise ValueError("The original asset rows must be preserved.")
    if conn.execute(
        f"SELECT EXISTS ( ({VALID_ORDERS}) EXCEPT SELECT {COLUMNS} FROM public.work_orders ), "
        " (SELECT count(*) FROM public.work_orders)"
    ).fetchone() != (False, 120000):
        raise ValueError("Preserve every valid work order and move the invalid orders into quarantine.")
    try:
        quarantine = conn.execute(
            f"SELECT {COLUMNS} FROM public.work_orders_quarantine ORDER BY wo_id"
        ).fetchall()
    except psycopg.errors.UndefinedTable as exc:
        raise ValueError("Keep the original invalid rows in public.work_orders_quarantine.") from exc
    expected = [
        conn.execute("SELECT %s::int, %s::text, %s::timestamptz, %s::timestamptz, %s::int", row).fetchone()
        for row in BAD_ORDERS
    ]
    if quarantine != expected:
        raise ValueError("Quarantine must contain the original invalid rows with all values intact.")

    probe_insert = (
        "INSERT INTO public.work_orders (wo_id, asset_id, opened_at, closed_at, cost_usd) "
        "VALUES (%s, %s, %s, %s, %s)"
    )
    try:
        with conn.transaction(force_rollback=True):
            conn.execute(probe_insert, (999999, "P101", "2025-03-01 08:00+00", None, 50))
    except psycopg.IntegrityError as exc:
        raise ValueError("A new valid work order must still be accepted.") from exc

    for _, _, opened, closed, cost in BAD_ORDERS:
        try:
            with conn.transaction():
                conn.execute(
                    probe_insert,
                    (999999, "P101", opened, closed, cost),
                )
        except psycopg.errors.CheckViolation as exc:
            validated = conn.execute(
                "SELECT convalidated FROM pg_constraint WHERE conrelid = %s::oid AND conname = %s",
                (orders_oid, exc.diag.constraint_name),
            ).fetchone()
            if validated == (True,):
                continue
        raise ValueError("The database must reject invalid dates and costs with validated constraints.")
    conn.execute("SET LOCAL enable_seqscan = on")
    conn.execute("ANALYZE public.work_orders")
    plan = conn.execute("EXPLAIN (FORMAT JSON) " + HISTORY_QUERY).fetchone()[0][0]["Plan"]
    nodes = list(plan_nodes(plan))
    if not any("Index" in node["Node Type"] for node in nodes) or any(
        node["Node Type"] == "Seq Scan" for node in nodes
    ):
        raise ValueError("The asset-history query still needs an index-backed plan.")


@postgres_errors()
def check(folder: Path, state: dict, note: dict[str, str], database: str = DATABASE) -> None:
    paths = sorted(p for p in (folder / "migrations").glob("*.sql") if p.is_file() and not p.is_symlink())
    if not paths:
        raise ValueError("Save your repair as SQL in migrations/ before checking the incident.")
    with connect(database) as conn:
        orders_oid, assets_oid, applied = metadata(conn, state)
        files = {path.name: path.read_bytes() for path in paths}
        hashes = {name: hashlib.sha256(content).hexdigest() for name, content in files.items()}
        if any(hashes.get(name) != digest for name, digest in applied.items()):
            raise ValueError(
                "An applied migration was changed or removed. Reset to replay edited migrations."
            )
        if applied and any(name <= max(applied) for name in files.keys() - applied.keys()):
            raise ValueError("Give new migrations names that sort after the applied migrations.")
        # A PostgreSQL function executes SQL inside the check's transaction, with no transaction control.
        conn.execute("""
            CREATE FUNCTION pg_temp.apply_migration(text) RETURNS void LANGUAGE plpgsql
            AS $$ BEGIN EXECUTE $1; END; $$
        """)
        for name, content in files.items():
            if name not in applied:
                try:
                    conn.execute("SELECT pg_temp.apply_migration(%s)", (content.decode("utf-8"),))
                except psycopg.Error as exc:
                    raise ValueError(f"{name}: {exc.diag.message_primary}") from exc
        check_behavior(conn, orders_oid, assets_oid)
        conn.execute(
            f"UPDATE {METADATA} SET applied = %s WHERE token = %s",
            (psycopg.types.json.Jsonb(hashes), state["token"]),
        )
