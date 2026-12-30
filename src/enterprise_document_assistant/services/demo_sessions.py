import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import Generator, Literal
from uuid import UUID, uuid4

SESSION_LIFETIME_SECONDS = 2 * 60 * 60
MAX_UPLOADS_PER_SESSION = 5
MAX_PAGES_PER_FILE = 25
MAX_PAGES_PER_SESSION = 75
MAX_QUESTIONS_PER_SESSION = 20

QuotaName = Literal["uploads", "pages_per_file", "uploaded_pages", "questions"]


@dataclass(frozen=True)
class DemoSession:
    session_id: UUID
    created_at: int
    expires_at: int
    upload_count: int
    uploaded_pages: int
    question_count: int


@dataclass(frozen=True)
class CreatedDemoSession:
    token: str
    session: DemoSession


@dataclass(frozen=True)
class DemoStoredDocument:
    document_id: UUID
    session_id: UUID | None
    filename: str
    page_count: int | None
    chunk_count: int
    uploaded_at: int | None
    source: Literal["sample", "upload"]


class DemoSessionError(Exception):
    """Base class for session-store errors."""


class InvalidDemoSession(DemoSessionError):
    pass


class ExpiredDemoSession(DemoSessionError):
    pass


class DemoQuotaExceeded(DemoSessionError):
    def __init__(self, quota: QuotaName) -> None:
        super().__init__(f"The demo session exceeded its {quota} quota.")
        self.quota = quota


class InvalidUploadReservation(DemoSessionError):
    pass


class InvalidDemoDocumentRegistration(DemoSessionError):
    pass


class DemoSessionStore:
    def __init__(
        self,
        database_path: str | Path,
        *,
        busy_timeout_seconds: float = 5.0,
    ) -> None:
        if busy_timeout_seconds < 0:
            raise ValueError("busy_timeout_seconds must not be negative.")
        if str(database_path) == ":memory:":
            raise ValueError("A filesystem path is required for the session database.")

        self._database_path = Path(database_path)
        self._busy_timeout_seconds = busy_timeout_seconds
        self._database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def create_session(self, *, now: int | None = None) -> CreatedDemoSession:
        session_id = uuid4()
        token = secrets.token_urlsafe(32)
        token_hash = _hash_token(token)

        with self._transaction() as connection:
            created_at = _current_timestamp(now)
            expires_at = created_at + SESSION_LIFETIME_SECONDS
            connection.execute(
                """
                INSERT INTO demo_sessions (
                    session_id,
                    token_hash,
                    created_at,
                    expires_at,
                    upload_count,
                    uploaded_pages,
                    question_count
                ) VALUES (?, ?, ?, ?, 0, 0, 0)
                """,
                (str(session_id), token_hash, created_at, expires_at),
            )

        return CreatedDemoSession(
            token=token,
            session=DemoSession(
                session_id=session_id,
                created_at=created_at,
                expires_at=expires_at,
                upload_count=0,
                uploaded_pages=0,
                question_count=0,
            ),
        )

    def get_session(
        self,
        token: str,
        *,
        now: int | None = None,
    ) -> DemoSession:
        if not token:
            raise InvalidDemoSession("The demo session token is invalid.")

        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT session_id, created_at, expires_at, upload_count,
                       uploaded_pages, question_count
                FROM demo_sessions
                WHERE token_hash = ?
                """,
                (_hash_token(token),),
            ).fetchone()

        if row is None:
            raise InvalidDemoSession("The demo session token is invalid.")

        session = _session_from_row(row)
        if session.expires_at <= _current_timestamp(now):
            raise ExpiredDemoSession("The demo session has expired.")
        return session

    def get_session_by_id(
        self,
        session_id: UUID,
        *,
        now: int | None = None,
    ) -> DemoSession:
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT session_id, created_at, expires_at, upload_count,
                       uploaded_pages, question_count
                FROM demo_sessions
                WHERE session_id = ?
                """,
                (str(session_id),),
            ).fetchone()

        if row is None:
            raise InvalidDemoSession("The demo session does not exist.")

        session = _session_from_row(row)
        if session.expires_at <= _current_timestamp(now):
            raise ExpiredDemoSession("The demo session has expired.")
        return session

    def list_expired_sessions(self, *, now: int | None = None) -> list[DemoSession]:
        timestamp = _current_timestamp(now)
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT session_id, created_at, expires_at, upload_count,
                       uploaded_pages, question_count
                FROM demo_sessions
                WHERE expires_at <= ?
                ORDER BY expires_at
                """,
                (timestamp,),
            ).fetchall()
        return [_session_from_row(row) for row in rows]

    def delete_expired_session(
        self,
        session_id: UUID,
        *,
        now: int | None = None,
    ) -> bool:
        timestamp = _current_timestamp(now)
        with self._transaction() as connection:
            session = connection.execute(
                "SELECT expires_at FROM demo_sessions WHERE session_id = ?",
                (str(session_id),),
            ).fetchone()
            if session is None or session["expires_at"] > timestamp:
                return False
            connection.execute(
                "DELETE FROM demo_sessions WHERE session_id = ?",
                (str(session_id),),
            )
        return True

    def reserve_upload(
        self,
        session_id: UUID,
        page_count: int,
        *,
        now: int | None = None,
    ) -> UUID:
        if not isinstance(page_count, int) or isinstance(page_count, bool):
            raise ValueError("page_count must be an integer.")
        if page_count < 1:
            raise ValueError("page_count must be positive.")
        if page_count > MAX_PAGES_PER_FILE:
            raise DemoQuotaExceeded("pages_per_file")

        reservation_id = uuid4()
        with self._transaction() as connection:
            timestamp = _current_timestamp(now)
            session = connection.execute(
                """
                SELECT expires_at, upload_count, uploaded_pages
                FROM demo_sessions
                WHERE session_id = ?
                """,
                (str(session_id),),
            ).fetchone()
            if session is None:
                raise InvalidDemoSession("The demo session does not exist.")
            if session["expires_at"] <= timestamp:
                raise ExpiredDemoSession("The demo session has expired.")
            if session["upload_count"] >= MAX_UPLOADS_PER_SESSION:
                raise DemoQuotaExceeded("uploads")
            if session["uploaded_pages"] + page_count > MAX_PAGES_PER_SESSION:
                raise DemoQuotaExceeded("uploaded_pages")

            connection.execute(
                """
                INSERT INTO demo_upload_reservations (
                    reservation_id, session_id, page_count, state, created_at
                ) VALUES (?, ?, ?, 'reserved', ?)
                """,
                (str(reservation_id), str(session_id), page_count, timestamp),
            )
            connection.execute(
                """
                UPDATE demo_sessions
                SET upload_count = upload_count + 1,
                    uploaded_pages = uploaded_pages + ?
                WHERE session_id = ?
                """,
                (page_count, str(session_id)),
            )

        return reservation_id

    def commit_upload(
        self,
        reservation_id: UUID,
        *,
        document_id: UUID | None = None,
        filename: str | None = None,
        chunk_count: int | None = None,
        now: int | None = None,
    ) -> None:
        document_metadata = (document_id, filename, chunk_count)
        if any(value is not None for value in document_metadata) and not all(
            value is not None for value in document_metadata
        ):
            raise ValueError("All document metadata fields must be provided together.")
        if chunk_count is not None and (
            not isinstance(chunk_count, int)
            or isinstance(chunk_count, bool)
            or chunk_count < 0
        ):
            raise ValueError("chunk_count must be a non-negative integer.")
        if filename is not None and not filename.strip():
            raise ValueError("filename must not be empty.")

        with self._transaction() as connection:
            timestamp = _current_timestamp(now)
            reservation = connection.execute(
                """
                SELECT session_id, page_count, state
                FROM demo_upload_reservations
                WHERE reservation_id = ?
                """,
                (str(reservation_id),),
            ).fetchone()
            if reservation is None:
                raise InvalidUploadReservation(
                    "The upload reservation does not exist."
                )
            if reservation["state"] == "committed":
                return

            session = connection.execute(
                "SELECT expires_at FROM demo_sessions WHERE session_id = ?",
                (reservation["session_id"],),
            ).fetchone()
            if session is None:
                raise InvalidDemoSession("The demo session does not exist.")
            if session["expires_at"] <= timestamp:
                raise ExpiredDemoSession("The demo session has expired.")

            if document_id is not None and filename is not None and chunk_count is not None:
                connection.execute(
                    """
                    INSERT INTO demo_documents (
                        document_id, session_id, filename, page_count,
                        chunk_count, uploaded_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(document_id),
                        reservation["session_id"],
                        filename,
                        reservation["page_count"],
                        chunk_count,
                        timestamp,
                    ),
                )
            connection.execute(
                """
                UPDATE demo_upload_reservations
                SET state = 'committed'
                WHERE reservation_id = ? AND state = 'reserved'
                """,
                (str(reservation_id),),
            )

    def register_shared_document(
        self,
        document_id: UUID,
        filename: str,
        chunk_count: int,
    ) -> None:
        if not filename.strip():
            raise ValueError("filename must not be empty.")
        if (
            not isinstance(chunk_count, int)
            or isinstance(chunk_count, bool)
            or chunk_count < 0
        ):
            raise ValueError("chunk_count must be a non-negative integer.")

        with self._transaction() as connection:
            result = connection.execute(
                """
                INSERT INTO demo_documents (
                    document_id, session_id, filename, page_count,
                    chunk_count, uploaded_at
                ) VALUES (?, NULL, ?, NULL, ?, NULL)
                ON CONFLICT(document_id) DO UPDATE SET
                    filename = excluded.filename,
                    page_count = NULL,
                    chunk_count = excluded.chunk_count,
                    uploaded_at = NULL
                WHERE demo_documents.session_id IS NULL
                """,
                (str(document_id), filename, chunk_count),
            )
            if result.rowcount != 1:
                raise InvalidDemoDocumentRegistration(
                    "The document ID is already registered to a visitor session."
                )

    def list_documents(self, session_id: UUID) -> list[DemoStoredDocument]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT document_id, session_id, filename, page_count,
                       chunk_count, uploaded_at
                FROM demo_documents
                WHERE session_id IS NULL OR session_id = ?
                ORDER BY
                    CASE WHEN session_id IS NULL THEN 0 ELSE 1 END,
                    uploaded_at DESC,
                    filename COLLATE NOCASE
                """,
                (str(session_id),),
            ).fetchall()
        return [
            DemoStoredDocument(
                document_id=UUID(row["document_id"]),
                session_id=UUID(row["session_id"]) if row["session_id"] else None,
                filename=row["filename"],
                page_count=row["page_count"],
                chunk_count=row["chunk_count"],
                uploaded_at=row["uploaded_at"],
                source="sample" if row["session_id"] is None else "upload",
            )
            for row in rows
        ]

    def rollback_upload(self, reservation_id: UUID) -> bool:
        with self._transaction() as connection:
            reservation = connection.execute(
                """
                SELECT session_id, page_count, state
                FROM demo_upload_reservations
                WHERE reservation_id = ?
                """,
                (str(reservation_id),),
            ).fetchone()
            if reservation is None or reservation["state"] != "reserved":
                return False

            connection.execute(
                """
                UPDATE demo_sessions
                SET upload_count = upload_count - 1,
                    uploaded_pages = uploaded_pages - ?
                WHERE session_id = ?
                  AND upload_count > 0
                  AND uploaded_pages >= ?
                """,
                (
                    reservation["page_count"],
                    reservation["session_id"],
                    reservation["page_count"],
                ),
            )
            connection.execute(
                """
                DELETE FROM demo_upload_reservations
                WHERE reservation_id = ? AND state = 'reserved'
                """,
                (str(reservation_id),),
            )
        return True

    def reserve_question(
        self,
        session_id: UUID,
        *,
        now: int | None = None,
    ) -> int:
        with self._transaction() as connection:
            timestamp = _current_timestamp(now)
            session = connection.execute(
                """
                SELECT expires_at, question_count
                FROM demo_sessions
                WHERE session_id = ?
                """,
                (str(session_id),),
            ).fetchone()
            if session is None:
                raise InvalidDemoSession("The demo session does not exist.")
            if session["expires_at"] <= timestamp:
                raise ExpiredDemoSession("The demo session has expired.")
            if session["question_count"] >= MAX_QUESTIONS_PER_SESSION:
                raise DemoQuotaExceeded("questions")

            connection.execute(
                """
                UPDATE demo_sessions
                SET question_count = question_count + 1
                WHERE session_id = ?
                """,
                (str(session_id),),
            )
            return session["question_count"] + 1

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = NORMAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS demo_sessions (
                    session_id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    upload_count INTEGER NOT NULL DEFAULT 0
                        CHECK (upload_count >= 0),
                    uploaded_pages INTEGER NOT NULL DEFAULT 0
                        CHECK (uploaded_pages >= 0),
                    question_count INTEGER NOT NULL DEFAULT 0
                        CHECK (question_count >= 0)
                );

                CREATE TABLE IF NOT EXISTS demo_upload_reservations (
                    reservation_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL
                        REFERENCES demo_sessions(session_id) ON DELETE CASCADE,
                    page_count INTEGER NOT NULL CHECK (page_count > 0),
                    state TEXT NOT NULL CHECK (state IN ('reserved', 'committed')),
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS demo_documents (
                    document_id TEXT PRIMARY KEY,
                    session_id TEXT
                        REFERENCES demo_sessions(session_id) ON DELETE CASCADE,
                    filename TEXT NOT NULL,
                    page_count INTEGER
                        CHECK (page_count IS NULL OR page_count > 0),
                    chunk_count INTEGER NOT NULL CHECK (chunk_count >= 0),
                    uploaded_at INTEGER
                );

                CREATE INDEX IF NOT EXISTS idx_demo_sessions_expiry
                    ON demo_sessions(expires_at);
                CREATE INDEX IF NOT EXISTS idx_demo_reservations_session
                    ON demo_upload_reservations(session_id);
                CREATE INDEX IF NOT EXISTS idx_demo_documents_session
                    ON demo_documents(session_id);
                """
            )

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection, None, None]:
        connection = sqlite3.connect(
            self._database_path,
            timeout=self._busy_timeout_seconds,
            isolation_level=None,
        )
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(
                f"PRAGMA busy_timeout = {int(self._busy_timeout_seconds * 1000)}"
            )
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection, None, None]:
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise


def _current_timestamp(now: int | None) -> int:
    if now is not None:
        if not isinstance(now, int) or isinstance(now, bool):
            raise ValueError("now must be an integer Unix timestamp.")
        return now
    return int(time())


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _session_from_row(row: sqlite3.Row) -> DemoSession:
    return DemoSession(
        session_id=UUID(row["session_id"]),
        created_at=row["created_at"],
        expires_at=row["expires_at"],
        upload_count=row["upload_count"],
        uploaded_pages=row["uploaded_pages"],
        question_count=row["question_count"],
    )
