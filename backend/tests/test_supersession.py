"""Memory supersession: one approved version of a fact, with history kept.

API tests use `any_client` and run on SQLite file, SQLite `:memory:` and the
in-memory repositories. Concurrency and atomicity tests drive MemoryService
directly with each backend's real repositories and transaction factory, because
the HTTP routes are `async def` and TestClient cannot run two of them at once.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
import threading
import time

from fastapi.testclient import TestClient
import pytest

from backend.app.api.deps import StorageBundle, build_storage_bundle
from backend.app.core.config import Settings
from backend.app.core.exceptions import ConflictError
from backend.app.main import create_app
from backend.app.models.memory import (
    MemoryBatchDecision,
    MemoryBatchReviewRequest,
    MemoryCandidateCreateRequest,
    MemoryCategory,
    MemoryCreateRequest,
    MemoryStatus,
    MemoryUpdateRequest,
)
from backend.app.services.memory_service import MemoryService

MEMORIES = "/api/v1/memories"
A = {"X-Dev-User-Id": "user_a"}
B = {"X-Dev-User-Id": "user_b"}


# --- helpers -----------------------------------------------------------------


def _manual(client: TestClient, headers: dict[str, str] = A, **overrides) -> str:
    body = {
        "category": "routine",
        "title": "காலை நடை",
        "content_ta": "தினமும் காலை 6 மணிக்கு நடைப்பயிற்சி.",
        **overrides,
    }
    resp = client.post(MEMORIES, headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()["memory_id"]


def _replacement(
    client: TestClient, old_id: str, headers: dict[str, str] = A, **overrides
) -> str:
    resp = _post_replacement(client, old_id, headers, **overrides)
    assert resp.status_code == 201, resp.text
    return resp.json()["memory_id"]


def _post_replacement(client: TestClient, old_id: str, headers: dict[str, str] = A, **overrides):
    body = {
        "category": "routine",
        "title": "மாலை நடை",
        "content_ta": "இப்போது மாலை 5 மணிக்கு நடைப்பயிற்சி.",
        "source_session_id": "sess_supersede",
        "source_quote": "இப்பல்லாம் சாயங்காலம் தான் நடக்கப் போறேன்",
        "extraction_confidence": 0.9,
        "supersedes_memory_id": old_id,
        **overrides,
    }
    return client.post(f"{MEMORIES}/candidates", headers=headers, json=body)


def _get(client: TestClient, memory_id: str, headers: dict[str, str] = A) -> dict:
    resp = client.get(f"{MEMORIES}/{memory_id}", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _approve(client: TestClient, memory_id: str, headers: dict[str, str] = A):
    return client.post(f"{MEMORIES}/{memory_id}/approve", headers=headers)


def _patch(client: TestClient, memory_id: str, body: dict, headers: dict[str, str] = A):
    return client.patch(f"{MEMORIES}/{memory_id}", headers=headers, json=body)


def _context_ids(client: TestClient, headers: dict[str, str] = A) -> list[str]:
    return [m["memory_id"] for m in client.get(f"{MEMORIES}/context", headers=headers).json()["items"]]


def _approved_ids(client: TestClient, headers: dict[str, str] = A) -> set[str]:
    items = client.get(MEMORIES, headers=headers, params={"status": "approved"}).json()["items"]
    return {m["memory_id"] for m in items}


def _error_code(resp) -> str:
    return resp.json()["error"]["code"]


# --- approving a replacement -------------------------------------------------


@pytest.mark.parametrize("route", ["approve", "patch", "batch"])
def test_approving_replacement_archives_old_memory_and_moves_pin(
    any_client: TestClient, route: str
) -> None:
    """Every approval route supersedes the same way."""
    old_id = _manual(any_client, is_pinned=True)
    old_before = _get(any_client, old_id)
    new_id = _replacement(any_client, old_id)

    if route == "approve":
        resp = _approve(any_client, new_id)
    elif route == "patch":
        resp = _patch(any_client, new_id, {"status": "approved"})
    else:
        resp = any_client.post(
            f"{MEMORIES}/batch-review",
            headers=A,
            json={"decisions": [{"memory_id": new_id, "action": "approve"}]},
        )
    assert resp.status_code == 200, resp.text

    old = _get(any_client, old_id)
    new = _get(any_client, new_id)
    assert (old["status"], old["is_pinned"]) == ("archived", False)
    assert (new["status"], new["is_pinned"]) == ("approved", True)
    assert new["supersedes_memory_id"] == old_id
    # The old memory is kept, with its content and provenance unchanged.
    for key in ("title", "content_ta", "content_en", "tags", "source_quote", "created_at"):
        assert old[key] == old_before[key]
    assert _context_ids(any_client) == [new_id]


def test_patch_approval_respects_explicit_unpin(any_client: TestClient) -> None:
    """The pin moves over unless the same request explicitly says is_pinned=false."""
    old_id = _manual(any_client, is_pinned=True)
    new_id = _replacement(any_client, old_id)

    resp = _patch(any_client, new_id, {"status": "approved", "is_pinned": False})

    assert resp.status_code == 200
    assert resp.json()["is_pinned"] is False
    assert _get(any_client, old_id)["status"] == "archived"


def test_unpinned_old_memory_does_not_pin_replacement(any_client: TestClient) -> None:
    old_id = _manual(any_client)
    new_id = _replacement(any_client, old_id)
    assert _approve(any_client, new_id).json()["is_pinned"] is False


def test_repeated_approval_is_a_no_op(any_client: TestClient) -> None:
    """Approving twice returns the same state and does not touch the old memory again."""
    old_id = _manual(any_client, is_pinned=True)
    new_id = _replacement(any_client, old_id)
    first = _approve(any_client, new_id)
    old_after_first = _get(any_client, old_id)

    second = _approve(any_client, new_id)
    patch_again = _patch(any_client, new_id, {"status": "approved"})
    batch_again = any_client.post(
        f"{MEMORIES}/batch-review",
        headers=A,
        json={"decisions": [{"memory_id": new_id, "action": "approve"}]},
    )

    assert [r.status_code for r in (first, second, patch_again, batch_again)] == [200] * 4
    assert second.json() == first.json()
    assert _get(any_client, old_id) == old_after_first
    assert _approved_ids(any_client) == {new_id}


# --- competing replacements ---------------------------------------------------


@pytest.mark.parametrize("route", ["approve", "patch", "batch"])
def test_second_competing_replacement_is_rejected(any_client: TestClient, route: str) -> None:
    old_id = _manual(any_client)
    first_id = _replacement(any_client, old_id, title="முதல் திருத்தம்")
    second_id = _replacement(any_client, old_id, title="இரண்டாம் திருத்தம்")
    assert _approve(any_client, first_id).status_code == 200
    first_before = _get(any_client, first_id)

    if route == "approve":
        resp = _approve(any_client, second_id)
    elif route == "patch":
        resp = _patch(any_client, second_id, {"status": "approved"})
    else:
        resp = any_client.post(
            f"{MEMORIES}/batch-review",
            headers=A,
            json={"decisions": [{"memory_id": second_id, "action": "approve"}]},
        )

    assert resp.status_code == 409
    assert _error_code(resp) == "SUPERSESSION_CONFLICT"
    assert resp.json()["error"]["details"]["approved_successor_id"] == first_id
    assert _get(any_client, second_id)["status"] == "pending_approval"
    assert _get(any_client, first_id) == first_before
    assert _approved_ids(any_client) == {first_id}


def test_competing_replacements_in_one_batch_write_nothing(any_client: TestClient) -> None:
    old_id = _manual(any_client, is_pinned=True)
    other_old = _manual(any_client, title="வேறு நினைவு")
    other_new = _replacement(any_client, other_old)
    first_id = _replacement(any_client, old_id)
    second_id = _replacement(any_client, old_id)

    resp = any_client.post(
        f"{MEMORIES}/batch-review",
        headers=A,
        json={
            "decisions": [
                {"memory_id": other_new, "action": "approve"},
                {"memory_id": first_id, "action": "approve"},
                {"memory_id": second_id, "action": "approve"},
            ]
        },
    )

    assert resp.status_code == 409
    assert _error_code(resp) == "SUPERSESSION_CONFLICT"
    for pending in (other_new, first_id, second_id):
        assert _get(any_client, pending)["status"] == "pending_approval"
    assert _get(any_client, old_id)["status"] == "approved"
    assert _get(any_client, old_id)["is_pinned"] is True
    assert _approved_ids(any_client) == {old_id, other_old}


# --- target state at creation and approval ----------------------------------


def test_replacement_target_must_be_approved_when_created(any_client: TestClient) -> None:
    archived_id = _manual(any_client)
    _patch(any_client, archived_id, {"status": "archived"})
    pending_id = _replacement(any_client, _manual(any_client, title="x"))

    for target in (archived_id, pending_id):
        resp = _post_replacement(any_client, target)
        assert resp.status_code == 409
        assert _error_code(resp) == "SUPERSEDE_TARGET_NOT_APPROVED"

    missing = _post_replacement(any_client, "mem_missing")
    assert missing.status_code == 404
    assert _error_code(missing) == "MEMORY_NOT_FOUND"


def test_target_deleted_before_approval(any_client: TestClient) -> None:
    """Deleting the old memory clears the link; the replacement is approved alone."""
    old_id = _manual(any_client)
    new_id = _replacement(any_client, old_id)

    assert any_client.delete(f"{MEMORIES}/{old_id}", headers=A).status_code == 204
    assert _get(any_client, new_id)["supersedes_memory_id"] is None

    resp = _approve(any_client, new_id)
    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"
    assert _context_ids(any_client) == [new_id]


def test_target_archived_by_user_before_approval(any_client: TestClient) -> None:
    """Approval still works; the old memory simply stays archived."""
    old_id = _manual(any_client)
    new_id = _replacement(any_client, old_id)
    _patch(any_client, old_id, {"status": "archived"})
    old_before = _get(any_client, old_id)

    resp = _approve(any_client, new_id)

    assert resp.status_code == 200
    assert _get(any_client, old_id) == old_before
    assert _context_ids(any_client) == [new_id]


# --- restoration and deletion ------------------------------------------------


def test_superseded_memory_cannot_be_restored_while_replacement_is_approved(
    any_client: TestClient,
) -> None:
    old_id = _manual(any_client)
    new_id = _replacement(any_client, old_id)
    _approve(any_client, new_id)

    resp = _patch(any_client, old_id, {"status": "approved"})

    assert resp.status_code == 409
    assert _error_code(resp) == "MEMORY_SUPERSEDED"
    assert resp.json()["error"]["details"]["approved_successor_id"] == new_id
    assert _get(any_client, old_id)["status"] == "archived"
    assert _context_ids(any_client) == [new_id]


def test_restore_after_replacement_archived_then_replacement_restored_again(
    any_client: TestClient,
) -> None:
    """Archiving the replacement allows the old one back; restoring the replacement
    supersedes it again, so the two are never approved together."""
    old_id = _manual(any_client)
    new_id = _replacement(any_client, old_id)
    _approve(any_client, new_id)

    assert _patch(any_client, new_id, {"status": "archived"}).status_code == 200
    assert _get(any_client, old_id)["status"] == "archived"  # not auto-restored
    assert _context_ids(any_client) == []

    assert _patch(any_client, old_id, {"status": "approved"}).status_code == 200
    assert _context_ids(any_client) == [old_id]

    assert _patch(any_client, new_id, {"status": "approved"}).status_code == 200
    assert _get(any_client, old_id)["status"] == "archived"
    assert _context_ids(any_client) == [new_id]
    assert _get(any_client, new_id)["supersedes_memory_id"] == old_id


def test_deleting_replacement_does_not_restore_old_memory(any_client: TestClient) -> None:
    old_id = _manual(any_client, is_pinned=True)
    new_id = _replacement(any_client, old_id)
    _approve(any_client, new_id)
    old_before = _get(any_client, old_id)

    assert any_client.delete(f"{MEMORIES}/{new_id}", headers=A).status_code == 204

    assert _get(any_client, old_id) == old_before
    assert old_before["status"] == "archived"
    assert _context_ids(any_client) == []

    restored = _patch(any_client, old_id, {"status": "approved"})
    assert restored.status_code == 200
    assert restored.json()["is_pinned"] is False  # the pin went with the replacement
    assert _context_ids(any_client) == [old_id]


def test_deleting_old_memory_clears_link_on_approved_replacement(any_client: TestClient) -> None:
    old_id = _manual(any_client)
    new_id = _replacement(any_client, old_id)
    _approve(any_client, new_id)

    assert any_client.delete(f"{MEMORIES}/{old_id}", headers=A).status_code == 204

    new = _get(any_client, new_id)
    assert (new["status"], new["supersedes_memory_id"]) == ("approved", None)
    assert _context_ids(any_client) == [new_id]


# --- multi-level history -----------------------------------------------------


def test_three_step_chain_keeps_only_newest_active_and_full_history(
    any_client: TestClient,
) -> None:
    """A -> B -> C: A and B archived, C the only approved version, history traceable."""
    a_id = _manual(any_client, title="A: காலை நடை", is_pinned=True)
    b_id = _replacement(any_client, a_id, title="B: மாலை நடை")
    assert _approve(any_client, b_id).status_code == 200
    c_id = _replacement(any_client, b_id, title="C: நடை நிறுத்தம்")
    assert _approve(any_client, c_id).status_code == 200

    a, b, c = (_get(any_client, mid) for mid in (a_id, b_id, c_id))
    assert (a["status"], b["status"], c["status"]) == ("archived", "archived", "approved")
    assert (a["is_pinned"], b["is_pinned"], c["is_pinned"]) == (False, False, True)
    assert _approved_ids(any_client) == {c_id}
    assert _context_ids(any_client) == [c_id]

    # Walk the history back from the newest version.
    chain, cursor = [], c_id
    while cursor is not None:
        record = _get(any_client, cursor)
        chain.append(record["title"])
        cursor = record["supersedes_memory_id"]
    assert chain == ["C: நடை நிறுத்தம்", "B: மாலை நடை", "A: காலை நடை"]

    # Neither older version can come back while a newer one is approved.
    assert _error_code(_patch(any_client, a_id, {"status": "approved"})) == "MEMORY_SUPERSEDED"
    assert _error_code(_patch(any_client, b_id, {"status": "approved"})) == "MEMORY_SUPERSEDED"
    # A new replacement must target the current version, not a superseded one.
    assert _error_code(_post_replacement(any_client, a_id)) == "SUPERSEDE_TARGET_NOT_APPROVED"


def test_chain_after_newest_is_deleted(any_client: TestClient) -> None:
    """Deleting C restores nothing; B can then be restored, A stays blocked by B."""
    a_id = _manual(any_client)
    b_id = _replacement(any_client, a_id)
    _approve(any_client, b_id)
    c_id = _replacement(any_client, b_id)
    _approve(any_client, c_id)

    assert any_client.delete(f"{MEMORIES}/{c_id}", headers=A).status_code == 204
    assert _approved_ids(any_client) == set()
    assert _get(any_client, b_id)["supersedes_memory_id"] == a_id

    assert _patch(any_client, b_id, {"status": "approved"}).status_code == 200
    assert _get(any_client, a_id)["status"] == "archived"
    blocked = _patch(any_client, a_id, {"status": "approved"})
    assert _error_code(blocked) == "MEMORY_SUPERSEDED"
    assert _approved_ids(any_client) == {b_id}


def test_restoring_older_and_newer_versions_never_leaves_two_approved(
    any_client: TestClient,
) -> None:
    """With A, B and C all archived: restore A, then restore C. C is newer, so A is
    archived again; B then cannot be restored past C."""
    a_id = _manual(any_client, is_pinned=True)
    b_id = _replacement(any_client, a_id)
    _approve(any_client, b_id)
    c_id = _replacement(any_client, b_id)
    _approve(any_client, c_id)
    _patch(any_client, c_id, {"status": "archived"})
    assert _approved_ids(any_client) == set()

    assert _patch(any_client, a_id, {"status": "approved"}).status_code == 200
    assert _approved_ids(any_client) == {a_id}

    restored_c = _patch(any_client, c_id, {"status": "approved"})
    assert restored_c.status_code == 200
    assert _approved_ids(any_client) == {c_id}
    assert _get(any_client, a_id)["status"] == "archived"
    assert _get(any_client, b_id)["status"] == "archived"
    assert _error_code(_patch(any_client, b_id, {"status": "approved"})) == "MEMORY_SUPERSEDED"
    assert (_get(any_client, c_id)["supersedes_memory_id"], _get(any_client, b_id)["supersedes_memory_id"]) == (b_id, a_id)


def test_competing_branch_deeper_in_history_is_rejected(any_client: TestClient) -> None:
    """A has two replacements B1 and B2. B1 is approved, then replaced by C.
    Approving B2 would put a second version of A's fact into context."""
    a_id = _manual(any_client)
    b1_id = _replacement(any_client, a_id, title="B1")
    b2_id = _replacement(any_client, a_id, title="B2")
    _approve(any_client, b1_id)
    c_id = _replacement(any_client, b1_id, title="C")
    _approve(any_client, c_id)

    resp = _approve(any_client, b2_id)

    assert resp.status_code == 409
    assert _error_code(resp) == "SUPERSESSION_CONFLICT"
    assert resp.json()["error"]["details"]["approved_successor_id"] == c_id
    assert _approved_ids(any_client) == {c_id}


# --- ownership ---------------------------------------------------------------


def test_other_user_cannot_supersede_approve_or_unblock(any_client: TestClient) -> None:
    a_old = _manual(any_client)
    a_new = _replacement(any_client, a_old)
    a_old_before = _get(any_client, a_old)

    cross_create = _post_replacement(any_client, a_old, headers=B)
    cross_approve = _approve(any_client, a_new, headers=B)
    cross_patch = _patch(any_client, a_new, {"status": "approved"}, headers=B)
    cross_batch = any_client.post(
        f"{MEMORIES}/batch-review",
        headers=B,
        json={"decisions": [{"memory_id": a_new, "action": "approve"}]},
    )

    assert [r.status_code for r in (cross_create, cross_approve, cross_patch, cross_batch)] == [403] * 4
    assert _get(any_client, a_old) == a_old_before
    assert _get(any_client, a_new)["status"] == "pending_approval"
    assert any_client.get(MEMORIES, headers=B).json()["total"] == 0

    # User B's own replacement chain does not affect user A.
    b_old = _manual(any_client, headers=B)
    b_new = _replacement(any_client, b_old, headers=B)
    assert _approve(any_client, b_new, headers=B).status_code == 200
    assert _approve(any_client, a_new).status_code == 200
    assert _approved_ids(any_client) == {a_new}
    assert _approved_ids(any_client, headers=B) == {b_new}


# --- persistence -------------------------------------------------------------


def test_supersession_history_survives_sqlite_restart(tmp_path: Path) -> None:
    settings = Settings(
        storage_backend="sqlite",
        database_url=f"sqlite:///{(tmp_path / 'chain.db').as_posix()}",
    )
    with TestClient(create_app(settings_override=settings)) as first:
        a_id = _manual(first, is_pinned=True)
        b_id = _replacement(first, a_id)
        _approve(first, b_id)
        c_id = _replacement(first, b_id)
        _approve(first, c_id)

    with TestClient(create_app(settings_override=settings)) as second:
        assert _context_ids(second) == [c_id]
        assert _get(second, c_id)["is_pinned"] is True
        assert _get(second, c_id)["supersedes_memory_id"] == b_id
        assert _get(second, b_id)["supersedes_memory_id"] == a_id
        assert {_get(second, m)["status"] for m in (a_id, b_id)} == {"archived"}


# --- service level: concurrency and atomicity on every backend -----------------


@pytest.fixture(params=["sqlite_file", "sqlite_memory", "in_memory"])
def bundle(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[StorageBundle]:
    """Each backend's real repositories and transaction factory, as the app builds them."""
    if request.param == "sqlite_file":
        settings = Settings(
            storage_backend="sqlite",
            database_url=f"sqlite:///{(tmp_path / 'svc.db').as_posix()}",
        )
    elif request.param == "sqlite_memory":
        settings = Settings(storage_backend="sqlite", database_url=":memory:")
    else:
        settings = Settings(storage_backend="in_memory")
    built = build_storage_bundle(settings)
    if built.db is not None:
        built.db.initialize()
    yield built
    if built.db is not None:
        built.db.close()


def _service(bundle: StorageBundle) -> MemoryService:
    return MemoryService(bundle.memory_repo, transaction_factory=bundle.transaction_factory)


def _seed_old(service: MemoryService, *, pinned: bool = True, title: str = "Old") -> str:
    return service.create_manual_memory(
        "user_a",
        MemoryCreateRequest(
            category=MemoryCategory.ROUTINE, title=title, content_ta="பழையது", is_pinned=pinned
        ),
    ).memory_id


def _seed_replacement(service: MemoryService, old_id: str, title: str = "New") -> str:
    return service.create_candidate(
        "user_a",
        MemoryCandidateCreateRequest(
            category=MemoryCategory.ROUTINE,
            title=title,
            content_ta="புதியது",
            source_session_id="sess_svc",
            source_quote="மேற்கோள்",
            extraction_confidence=0.9,
            supersedes_memory_id=old_id,
        ),
    ).memory_id


def _approved(bundle: StorageBundle) -> set[str]:
    items, _ = bundle.memory_repo.list_for_user("user_a", status=MemoryStatus.APPROVED, limit=50)
    return {item.memory_id for item in items}


@pytest.mark.parametrize("route", ["approve", "patch", "batch"])
def test_concurrent_competing_approvals_produce_one_successor(
    bundle: StorageBundle, route: str
) -> None:
    """Two threads approve competing replacements at the same moment.

    The successor check is slowed down so that, without transaction-level
    exclusion, both threads would pass it before either writes.
    """
    service = _service(bundle)
    old_id = _seed_old(service)
    first_id = _seed_replacement(service, old_id, "First")
    second_id = _seed_replacement(service, old_id, "Second")

    repo = bundle.memory_repo
    original = repo.list_successors

    def slow_list(owner_uid: str, memory_id: str):
        result = original(owner_uid, memory_id)
        time.sleep(0.1)
        return result

    repo.list_successors = slow_list  # type: ignore[method-assign]

    def approve(memory_id: str) -> None:
        if route == "approve":
            service.approve_memory("user_a", memory_id)
        elif route == "patch":
            service.update_memory(
                "user_a", memory_id, MemoryUpdateRequest(status=MemoryStatus.APPROVED)
            )
        else:
            service.batch_review(
                "user_a",
                MemoryBatchReviewRequest(
                    decisions=[MemoryBatchDecision(memory_id=memory_id, action="approve")]
                ),
            )

    start = threading.Barrier(2, timeout=10)
    outcomes: dict[str, str] = {}

    def worker(memory_id: str) -> None:
        start.wait()
        try:
            approve(memory_id)
            outcomes[memory_id] = "approved"
        except ConflictError as exc:
            outcomes[memory_id] = exc.code
        except Exception as exc:  # recorded so the assertion shows it
            outcomes[memory_id] = f"{type(exc).__name__}: {exc}"

    threads = [threading.Thread(target=worker, args=(mid,)) for mid in (first_id, second_id)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    del repo.list_successors  # restore the class method

    assert sorted(outcomes.values()) == ["SUPERSESSION_CONFLICT", "approved"], outcomes
    winner = next(mid for mid, result in outcomes.items() if result == "approved")
    loser = first_id if winner == second_id else second_id
    assert _approved(bundle) == {winner}
    assert repo.get_by_id(old_id).status == MemoryStatus.ARCHIVED
    assert repo.get_by_id(winner).is_pinned is True
    assert repo.get_by_id(loser).status == MemoryStatus.PENDING_APPROVAL


class _FailOn:
    """Make the repository's N-th `update` call raise, to simulate a mid-write crash."""

    def __init__(self, bundle: StorageBundle, fail_on_call: int) -> None:
        self.repo = bundle.memory_repo
        self.original = self.repo.update
        self.calls = 0
        self.fail_on_call = fail_on_call

    def __enter__(self) -> "_FailOn":
        def failing_update(memory):
            self.calls += 1
            if self.calls == self.fail_on_call:
                raise RuntimeError("simulated failure")
            return self.original(memory)

        self.repo.update = failing_update  # type: ignore[method-assign]
        return self

    def __exit__(self, *exc_info) -> None:
        del self.repo.update


@pytest.mark.parametrize("route", ["approve", "patch"])
def test_failed_approval_rolls_back_archive_and_pin(bundle: StorageBundle, route: str) -> None:
    """Archiving the old memory (write 1) is undone when approving the new one (write 2) fails."""
    service = _service(bundle)
    old_id = _seed_old(service)
    new_id = _seed_replacement(service, old_id)

    with _FailOn(bundle, fail_on_call=2), pytest.raises(RuntimeError, match="simulated"):
        if route == "approve":
            service.approve_memory("user_a", new_id)
        else:
            service.update_memory("user_a", new_id, MemoryUpdateRequest(status=MemoryStatus.APPROVED))

    old = bundle.memory_repo.get_by_id(old_id)
    new = bundle.memory_repo.get_by_id(new_id)
    assert (old.status, old.is_pinned) == (MemoryStatus.APPROVED, True)
    assert (new.status, new.is_pinned) == (MemoryStatus.PENDING_APPROVAL, False)


def test_failed_batch_leaves_no_partial_writes(bundle: StorageBundle) -> None:
    """Two supersessions and a delete in one batch; the last write fails; nothing persists."""
    service = _service(bundle)
    old_1 = _seed_old(service, title="Old 1")
    old_2 = _seed_old(service, title="Old 2")
    new_1 = _seed_replacement(service, old_1, "New 1")
    new_2 = _seed_replacement(service, old_2, "New 2")
    unwanted = _seed_replacement(service, _seed_old(service, title="Old 3"), "Unwanted")
    before = {mid: bundle.memory_repo.get_by_id(mid) for mid in (old_1, old_2, new_1, new_2, unwanted)}

    # Writes: archive old_1, approve new_1, archive old_2, approve new_2 (4th fails).
    with _FailOn(bundle, fail_on_call=4), pytest.raises(RuntimeError, match="simulated"):
        service.batch_review(
            "user_a",
            MemoryBatchReviewRequest(
                decisions=[
                    MemoryBatchDecision(memory_id=unwanted, action="delete"),
                    MemoryBatchDecision(memory_id=new_1, action="approve"),
                    MemoryBatchDecision(memory_id=new_2, action="approve"),
                ]
            ),
        )

    after = {mid: bundle.memory_repo.get_by_id(mid) for mid in before}
    assert after == before


def test_in_memory_transactions_are_reentrant_and_roll_back_users_too() -> None:
    """The in-memory transaction manager snapshots both stores, outermost only."""
    from backend.app.models.user import UserProfile

    built = build_storage_bundle(Settings(storage_backend="in_memory"))
    now = datetime.now(UTC)
    with pytest.raises(RuntimeError):
        with built.transaction_factory():
            built.user_repo.save(UserProfile(uid="u1", display_name="x", created_at=now, updated_at=now))
            with built.transaction_factory():
                built.user_repo.save(UserProfile(uid="u2", display_name="y", created_at=now, updated_at=now))
            raise RuntimeError("outer fails")
    assert built.user_repo.get_by_uid("u1") is None
    assert built.user_repo.get_by_uid("u2") is None

    with built.transaction_factory():
        built.user_repo.save(UserProfile(uid="u3", display_name="z", created_at=now, updated_at=now))
    assert built.user_repo.get_by_uid("u3") is not None
