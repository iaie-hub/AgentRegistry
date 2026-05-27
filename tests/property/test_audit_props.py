"""Property-based tests for audit logging.

Uses hypothesis to verify correctness properties of the audit logging system
across many randomly generated inputs.
"""

import inspect

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from agent_registry.audit.logger import ActionType, AuditLogger
from agent_registry.audit.models import AuditEntry
from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository


# --- Strategies ---

# Valid action types from the ActionType enum
action_type_st = st.sampled_from(list(ActionType))

# Random user IDs (UUID-like strings)
user_id_st = st.uuids().map(str)

# Optional target user IDs (sometimes None)
optional_user_id_st = st.one_of(st.none(), user_id_st)

# Random action detail strings (optional)
action_detail_st = st.one_of(
    st.none(),
    st.text(min_size=1, max_size=200),
)

# Random source IP addresses (optional)
source_ip_st = st.one_of(
    st.none(),
    st.ip_addresses().map(str),
)


# --- Property 21: 审计日志完整性与不可变性 ---
# Feature: user-auth-rbac, Property 21: 审计日志完整性与不可变性
# Generate security events, verify audit entries created with all required fields,
# verify no update/delete API exists
# **Validates: Requirements 15.1, 15.2, 15.3, 15.4, 15.7**


class TestAuditLogIntegrityAndImmutability:
    """Property 21: For any security-related event, the system creates an audit
    log entry with all required fields (id, timestamp, actor_user_id,
    target_user_id, action_type, action_detail, source_ip), and no update/delete
    API exists on the repository class."""

    @settings(max_examples=100)
    @given(
        actor_id=user_id_st,
        target_id=optional_user_id_st,
        action_type=action_type_st,
        detail=action_detail_st,
        ip=source_ip_st,
    )
    async def test_audit_entry_has_all_required_fields(
        self, actor_id, target_id, action_type, detail, ip, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 21: 审计日志完整性与不可变性
        # **Validates: Requirements 15.1, 15.2, 15.3, 15.4, 15.7**
        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "audit_test.db")
        repo = SqliteAuditLogRepository(db_path)
        await repo.initialize()

        logger = AuditLogger(repo)

        # Log the event
        await logger.log(
            actor_user_id=actor_id,
            target_user_id=target_id,
            action_type=action_type,
            action_detail=detail,
            source_ip=ip,
        )

        # Retrieve entries for the actor
        entries, total = await repo.list_by_user(actor_id)

        assert total >= 1
        assert len(entries) >= 1

        # Find the entry we just created
        entry = entries[0]

        # Verify all required fields are present and non-None where required
        assert entry.id is not None and len(entry.id) > 0
        assert entry.timestamp is not None
        assert entry.actor_user_id == actor_id
        assert entry.target_user_id == target_id
        assert entry.action_type == str(action_type)
        assert entry.action_detail == detail
        assert entry.source_ip == ip

    @settings(max_examples=100)
    @given(
        actor_id=user_id_st,
        action_type=action_type_st,
    )
    async def test_repository_has_no_update_or_delete_methods(
        self, actor_id, action_type, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 21: 审计日志完整性与不可变性
        # **Validates: Requirements 15.7**
        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "audit_test.db")
        repo = SqliteAuditLogRepository(db_path)
        await repo.initialize()

        # Verify the SqliteAuditLogRepository class has no update() or delete() methods
        public_methods = [
            name
            for name, _ in inspect.getmembers(repo, predicate=inspect.ismethod)
            if not name.startswith("_")
        ]

        assert "update" not in public_methods, (
            "SqliteAuditLogRepository must not expose an update() method"
        )
        assert "delete" not in public_methods, (
            "SqliteAuditLogRepository must not expose a delete() method"
        )

        # Also verify no method containing 'update' or 'delete' in its name
        for method_name in public_methods:
            assert "update" not in method_name.lower(), (
                f"SqliteAuditLogRepository must not expose method '{method_name}' "
                f"(contains 'update')"
            )
            assert "delete" not in method_name.lower(), (
                f"SqliteAuditLogRepository must not expose method '{method_name}' "
                f"(contains 'delete')"
            )


# --- Property 22: 审计日志按用户查询正确性 ---
# Feature: user-auth-rbac, Property 22: 审计日志按用户查询正确性
# Generate entries for multiple users, verify query returns exactly matching entries
# (actor or target)
# **Validates: Requirements 15.6**


class TestAuditLogQueryByUser:
    """Property 22: For any user U, querying audit logs by U returns exactly
    the entries where actor_user_id == U or target_user_id == U. No extra
    entries, no missing entries."""

    @settings(max_examples=100)
    @given(data=st.data())
    async def test_query_returns_exactly_matching_entries(
        self, data, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 22: 审计日志按用户查询正确性
        # **Validates: Requirements 15.6**
        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "audit_test.db")
        repo = SqliteAuditLogRepository(db_path)
        await repo.initialize()

        logger = AuditLogger(repo)

        # Generate 3-6 distinct user IDs
        num_users = data.draw(st.integers(min_value=3, max_value=6))
        user_ids = [data.draw(user_id_st) for _ in range(num_users)]

        # Generate 5-15 audit entries with random actor/target from user pool
        num_entries = data.draw(st.integers(min_value=5, max_value=15))
        logged_entries: list[dict] = []

        for _ in range(num_entries):
            actor = data.draw(st.sampled_from(user_ids))
            # Target can be None or one of the users
            target = data.draw(
                st.one_of(st.none(), st.sampled_from(user_ids))
            )
            action = data.draw(action_type_st)
            detail = data.draw(action_detail_st)
            ip = data.draw(source_ip_st)

            await logger.log(
                actor_user_id=actor,
                target_user_id=target,
                action_type=action,
                action_detail=detail,
                source_ip=ip,
            )

            logged_entries.append(
                {"actor": actor, "target": target}
            )

        # Pick a random user to query
        query_user = data.draw(st.sampled_from(user_ids))

        # Calculate expected entries for this user
        expected_count = sum(
            1
            for e in logged_entries
            if e["actor"] == query_user or e["target"] == query_user
        )

        # Query with a large enough limit to get all entries
        results, total = await repo.list_by_user(query_user, offset=0, limit=100)

        # Verify total count matches expected
        assert total == expected_count, (
            f"Expected {expected_count} entries for user {query_user}, "
            f"got total={total}"
        )

        # Verify returned entries count matches total
        assert len(results) == expected_count

        # Verify every returned entry actually references the query user
        for entry in results:
            assert (
                entry.actor_user_id == query_user
                or entry.target_user_id == query_user
            ), (
                f"Entry {entry.id} does not reference query user {query_user}: "
                f"actor={entry.actor_user_id}, target={entry.target_user_id}"
            )
