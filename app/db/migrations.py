from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine

from app.db.models import Base

FTS_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS source_fts USING fts5(
    source_id UNINDEXED,
    job_id UNINDEXED,
    title,
    cleaned_text,
    summary
);
"""

SOURCE_TABLE_SQL = """
CREATE TABLE sources (
    job_id VARCHAR(64) NOT NULL,
    source_id VARCHAR(64) NOT NULL,
    platform VARCHAR(16) NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    source_kind VARCHAR(32) NOT NULL,
    text_path TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    cleaned_text TEXT NOT NULL DEFAULT '',
    quality_score FLOAT NOT NULL DEFAULT 0.0,
    language VARCHAR(16) NOT NULL DEFAULT 'en',
    content_hash VARCHAR(128) NOT NULL,
    last_updated_at DATETIME,
    retrieved_at DATETIME NOT NULL,
    metadata_json JSON NOT NULL DEFAULT '{}',
    PRIMARY KEY (job_id, source_id),
    FOREIGN KEY(job_id) REFERENCES jobs (id)
);
"""

CLAIM_TABLE_SQL = """
CREATE TABLE claims (
    job_id VARCHAR(64) NOT NULL,
    claim_id VARCHAR(64) NOT NULL,
    claim_text TEXT NOT NULL,
    subtopic TEXT NOT NULL,
    supporting_source_ids JSON NOT NULL DEFAULT '[]',
    confidence FLOAT NOT NULL DEFAULT 0.0,
    contradictions JSON NOT NULL DEFAULT '[]',
    status VARCHAR(16) NOT NULL,
    support_reason TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (job_id, claim_id),
    FOREIGN KEY(job_id) REFERENCES jobs (id)
);
"""

AUDIO_SEGMENT_TABLE_SQL = """
CREATE TABLE audio_segments (
    job_id VARCHAR(64) NOT NULL,
    segment_id VARCHAR(64) NOT NULL,
    turn_id INTEGER NOT NULL,
    speaker VARCHAR(32) NOT NULL,
    voice_id VARCHAR(64) NOT NULL,
    wav_path TEXT NOT NULL,
    duration_seconds FLOAT NOT NULL DEFAULT 0.0,
    cache_key VARCHAR(128) NOT NULL DEFAULT '',
    PRIMARY KEY (job_id, segment_id),
    FOREIGN KEY(job_id) REFERENCES jobs (id)
);
"""

SOURCE_INDEX_SQL = "CREATE INDEX IF NOT EXISTS ix_sources_job_id ON sources (job_id);"
CLAIM_INDEX_SQL = "CREATE INDEX IF NOT EXISTS ix_claims_job_id ON claims (job_id);"
AUDIO_SEGMENT_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS ix_audio_segments_job_id ON audio_segments (job_id);"
)


def _primary_key_columns(conn: Connection, table_name: str) -> tuple[str, ...]:
    rows = conn.execute(text(f'PRAGMA table_info("{table_name}")')).mappings().all()
    keyed_rows = sorted(
        (row for row in rows if row["pk"]),
        key=lambda row: int(row["pk"]),
    )
    return tuple(str(row["name"]) for row in keyed_rows)


def _rebuild_table_if_needed(
    conn: Connection,
    *,
    table_name: str,
    expected_pk: tuple[str, ...],
    create_sql: str,
    copy_columns: tuple[str, ...],
    index_sql: str | None = None,
) -> None:
    inspector = inspect(conn)
    if not inspector.has_table(table_name):
        return
    if _primary_key_columns(conn, table_name) == expected_pk:
        return

    legacy_table_name = f"{table_name}__legacy"
    conn.execute(text(f'DROP TABLE IF EXISTS "{legacy_table_name}"'))
    conn.execute(text(f'ALTER TABLE "{table_name}" RENAME TO "{legacy_table_name}"'))
    conn.execute(text(create_sql))
    columns_csv = ", ".join(copy_columns)
    conn.execute(
        text(
            f'INSERT INTO "{table_name}" ({columns_csv}) '
            f'SELECT {columns_csv} FROM "{legacy_table_name}"'
        )
    )
    conn.execute(text(f'DROP TABLE "{legacy_table_name}"'))
    if index_sql is not None:
        conn.execute(text(index_sql))


def _rebuild_source_fts(conn: Connection) -> None:
    conn.execute(text("DROP TABLE IF EXISTS source_fts"))
    conn.execute(text(FTS_SQL))
    conn.execute(
        text(
            "INSERT INTO source_fts (source_id, job_id, title, cleaned_text, summary) "
            "SELECT source_id, job_id, title, cleaned_text, summary FROM sources"
        )
    )


def run_migrations(engine: Engine) -> None:
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        _rebuild_table_if_needed(
            conn,
            table_name="sources",
            expected_pk=("job_id", "source_id"),
            create_sql=SOURCE_TABLE_SQL,
            copy_columns=(
                "job_id",
                "source_id",
                "platform",
                "title",
                "url",
                "source_kind",
                "text_path",
                "summary",
                "cleaned_text",
                "quality_score",
                "language",
                "content_hash",
                "last_updated_at",
                "retrieved_at",
                "metadata_json",
            ),
            index_sql=SOURCE_INDEX_SQL,
        )
        _rebuild_table_if_needed(
            conn,
            table_name="claims",
            expected_pk=("job_id", "claim_id"),
            create_sql=CLAIM_TABLE_SQL,
            copy_columns=(
                "job_id",
                "claim_id",
                "claim_text",
                "subtopic",
                "supporting_source_ids",
                "confidence",
                "contradictions",
                "status",
                "support_reason",
            ),
            index_sql=CLAIM_INDEX_SQL,
        )
        _rebuild_table_if_needed(
            conn,
            table_name="audio_segments",
            expected_pk=("job_id", "segment_id"),
            create_sql=AUDIO_SEGMENT_TABLE_SQL,
            copy_columns=(
                "job_id",
                "segment_id",
                "turn_id",
                "speaker",
                "voice_id",
                "wav_path",
                "duration_seconds",
                "cache_key",
            ),
            index_sql=AUDIO_SEGMENT_INDEX_SQL,
        )
        _rebuild_source_fts(conn)
