import os

from sqlalchemy import create_engine, inspect, text

from .database import Application, Base, Job, engine


def copy_rows(source, target, query, table):
    count = 0
    rows = source.execution_options(yield_per=50).execute(text(query)).mappings()
    for batch in rows.partitions(50):
        target.execute(table.insert(), [dict(row) for row in batch])
        count += len(batch)
    return count


def migrate():
    legacy = create_engine(os.environ["LEGACY_DATABASE_URL"])
    with engine.begin() as target:
        target.execute(text("SELECT pg_advisory_xact_lock(89712031)"))
        Base.metadata.create_all(target)
        target.execute(text("CREATE TABLE IF NOT EXISTS completed_migrations (name text PRIMARY KEY)"))
        marker = "split_recruitment_v1"
        if target.scalar(text("SELECT 1 FROM completed_migrations WHERE name = :name"), {"name": marker}):
            return
        with legacy.connect().execution_options(isolation_level="REPEATABLE READ") as source:
            tables = set(inspect(source).get_table_names())
            if {"jobs", "applications"} & tables:
                jobs = copy_rows(source, target, """
                    SELECT j.*, COALESCE(u.company_name, u.name) AS company
                    FROM jobs j JOIN users u ON u.id = j.employer_id
                """, Job.__table__)
                applications = copy_rows(source, target, """
                    SELECT a.*, u.name AS candidate_name, u.email AS candidate_email
                    FROM applications a JOIN users u ON u.id = a.seeker_id
                """, Application.__table__)
                for table in ("jobs", "applications"):
                    target.execute(text(
                        f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                        f"COALESCE(max(id), 1), max(id) IS NOT NULL) FROM {table}"
                    ))
                print(f"Migrated {jobs} jobs and {applications} applications.")
        target.execute(text("INSERT INTO completed_migrations VALUES (:name)"), {"name": marker})


if __name__ == "__main__":
    migrate()
