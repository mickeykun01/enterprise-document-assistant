import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID

import pytest

from enterprise_document_assistant.services.demo_sessions import (
    MAX_PAGES_PER_FILE,
    MAX_QUESTIONS_PER_SESSION,
    MAX_UPLOADS_PER_SESSION,
    SESSION_LIFETIME_SECONDS,
    CreatedDemoSession,
    DemoQuotaExceeded,
    DemoSessionStore,
    ExpiredDemoSession,
    InvalidDemoSession,
    InvalidUploadReservation,
)


@pytest.fixture
def store(tmp_path: Path) -> DemoSessionStore:
    return DemoSessionStore(tmp_path / "demo-sessions.sqlite3")


def test_session_token_is_hashed_and_session_has_fixed_lifetime(
    store: DemoSessionStore,
    tmp_path: Path,
) -> None:
    created = store.create_session(now=1_000)

    assert isinstance(created, CreatedDemoSession)
    assert created.session.created_at == 1_000
    assert created.session.expires_at == 1_000 + SESSION_LIFETIME_SECONDS
    assert created.session.upload_count == 0
    assert created.session.uploaded_pages == 0
    assert created.session.question_count == 0
    assert store.get_session(created.token, now=1_001) == created.session

    with sqlite3.connect(tmp_path / "demo-sessions.sqlite3") as connection:
        (stored_hash,) = connection.execute(
            "SELECT token_hash FROM demo_sessions"
        ).fetchone()
        stored_values = repr(
            connection.execute("SELECT * FROM demo_sessions").fetchone()
        )

    assert stored_hash == hashlib.sha256(created.token.encode()).hexdigest()
    assert created.token not in stored_values


def test_session_lookup_rejects_invalid_and_expired_tokens(
    store: DemoSessionStore,
) -> None:
    created = store.create_session(now=1_000)

    with pytest.raises(InvalidDemoSession):
        store.get_session("not-a-session-token", now=1_001)
    with pytest.raises(InvalidDemoSession):
        store.get_session("", now=1_001)
    with pytest.raises(ExpiredDemoSession):
        store.get_session(
            created.token,
            now=created.session.expires_at,
        )


def test_expired_sessions_can_be_enumerated_and_removed_after_external_cleanup(
    store: DemoSessionStore,
) -> None:
    expired = store.create_session(now=1_000).session
    active = store.create_session(now=1_001).session

    assert store.list_expired_sessions(now=expired.expires_at) == [expired]
    assert not store.delete_expired_session(
        active.session_id,
        now=expired.expires_at,
    )
    assert store.delete_expired_session(
        expired.session_id,
        now=expired.expires_at,
    )
    assert store.list_expired_sessions(now=expired.expires_at) == []
    with pytest.raises(InvalidDemoSession):
        store.get_session_by_id(expired.session_id, now=expired.expires_at)


def test_database_initialization_is_repeatable(store: DemoSessionStore) -> None:
    created = store.create_session(now=1_000)

    DemoSessionStore(store._database_path)

    assert store.get_session(created.token, now=1_001) == created.session
    with sqlite3.connect(store._database_path) as connection:
        (journal_mode,) = connection.execute("PRAGMA journal_mode").fetchone()
    assert journal_mode.lower() == "wal"


def test_upload_quotas_enforce_file_page_and_total_page_boundaries(
    store: DemoSessionStore,
) -> None:
    session = store.create_session(now=1_000).session
    for _ in range(MAX_UPLOADS_PER_SESSION):
        store.reserve_upload(session.session_id, 1, now=1_001)

    with pytest.raises(DemoQuotaExceeded) as upload_error:
        store.reserve_upload(session.session_id, 1, now=1_001)
    assert upload_error.value.quota == "uploads"

    with pytest.raises(DemoQuotaExceeded) as page_error:
        store.reserve_upload(session.session_id, MAX_PAGES_PER_FILE + 1, now=1_001)
    assert page_error.value.quota == "pages_per_file"

    another_session = store.create_session(now=1_000).session
    for _ in range(3):
        store.reserve_upload(another_session.session_id, 25, now=1_001)

    with pytest.raises(DemoQuotaExceeded) as total_pages_error:
        store.reserve_upload(another_session.session_id, 1, now=1_001)
    assert total_pages_error.value.quota == "uploaded_pages"
    assert (
        store.get_session_by_id(
            another_session.session_id,
            now=1_001,
        ).uploaded_pages
        == 75
    )
    assert another_session.session_id != session.session_id


def test_upload_reservation_can_be_rolled_back_only_before_commit(
    store: DemoSessionStore,
) -> None:
    session = store.create_session(now=1_000).session
    reservation_id = store.reserve_upload(session.session_id, 4, now=1_001)
    assert isinstance(reservation_id, UUID)

    assert store.rollback_upload(reservation_id)
    assert not store.rollback_upload(reservation_id)

    reservation_id = store.reserve_upload(session.session_id, 4, now=1_001)
    store.commit_upload(reservation_id, now=1_002)
    assert not store.rollback_upload(reservation_id)

    with pytest.raises(InvalidUploadReservation):
        store.commit_upload(UUID(int=0), now=1_002)
    saved = store.get_session_by_id(session.session_id, now=1_003)
    assert saved.upload_count == 1
    assert saved.uploaded_pages == 4


def test_question_quota_allows_exactly_twenty_questions(
    store: DemoSessionStore,
) -> None:
    session = store.create_session(now=1_000).session

    for question_number in range(1, MAX_QUESTIONS_PER_SESSION + 1):
        assert (
            store.reserve_question(session.session_id, now=1_001)
            == question_number
        )

    with pytest.raises(DemoQuotaExceeded) as error:
        store.reserve_question(session.session_id, now=1_001)
    assert error.value.quota == "questions"
    assert (
        store.get_session_by_id(session.session_id, now=1_001).question_count == 20
    )


def test_concurrent_upload_reservations_cannot_exceed_file_quota(
    store: DemoSessionStore,
) -> None:
    session = store.create_session(now=1_000).session

    def reserve_one(_: int) -> bool:
        try:
            store.reserve_upload(session.session_id, 1, now=1_001)
            return True
        except DemoQuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=12) as executor:
        results = list(executor.map(reserve_one, range(24)))

    assert sum(results) == MAX_UPLOADS_PER_SESSION
    saved = store.get_session_by_id(session.session_id, now=1_001)
    assert saved.upload_count == MAX_UPLOADS_PER_SESSION
    assert saved.uploaded_pages == MAX_UPLOADS_PER_SESSION


def test_concurrent_upload_reservations_cannot_exceed_page_quota(
    store: DemoSessionStore,
) -> None:
    session = store.create_session(now=1_000).session

    def reserve_pages(_: int) -> bool:
        try:
            store.reserve_upload(session.session_id, 20, now=1_001)
            return True
        except DemoQuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(reserve_pages, range(8)))

    assert sum(results) == 3
    saved = store.get_session_by_id(session.session_id, now=1_001)
    assert saved.upload_count == 3
    assert saved.uploaded_pages == 60


def test_concurrent_question_reservations_cannot_exceed_question_quota(
    store: DemoSessionStore,
) -> None:
    session = store.create_session(now=1_000).session

    def reserve_question(_: int) -> bool:
        try:
            store.reserve_question(session.session_id, now=1_001)
            return True
        except DemoQuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=12) as executor:
        results = list(executor.map(reserve_question, range(32)))

    assert sum(results) == MAX_QUESTIONS_PER_SESSION
    assert (
        store.get_session_by_id(
            session.session_id,
            now=1_001,
        ).question_count
        == MAX_QUESTIONS_PER_SESSION
    )


def test_expired_sessions_cannot_reserve_quota(store: DemoSessionStore) -> None:
    session = store.create_session(now=1_000).session

    with pytest.raises(ExpiredDemoSession):
        store.reserve_upload(
            session.session_id,
            1,
            now=session.expires_at,
        )
    with pytest.raises(ExpiredDemoSession):
        store.reserve_question(
            session.session_id,
            now=session.expires_at,
        )
