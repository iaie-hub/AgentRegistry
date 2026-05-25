"""Unit tests for HeartbeatFilter."""

import logging
from agent_registry.config.logger import HeartbeatFilter


def test_heartbeat_filter_normal_logs():
    filter_inst = HeartbeatFilter()
    
    # Normal info log should be allowed
    record = logging.LogRecord(
        name="registry.main",
        level=logging.INFO,
        pathname="main.py",
        lineno=10,
        msg="Loading configuration from config/registry.yaml",
        args=(),
        exc_info=None
    )
    assert filter_inst.filter(record) is True


def test_heartbeat_filter_manager_started():
    filter_inst = HeartbeatFilter()
    
    # HeartbeatManager started should be allowed
    record = logging.LogRecord(
        name="agent_registry.core.heartbeat_manager",
        level=logging.INFO,
        pathname="heartbeat_manager.py",
        lineno=50,
        msg="HeartbeatManager started (check_interval=10000ms, ttl=30000ms)",
        args=(),
        exc_info=None
    )
    assert filter_inst.filter(record) is True


def test_heartbeat_filter_manager_heartbeat_details():
    filter_inst = HeartbeatFilter()
    
    # Debug heartbeat processed details should be blocked
    record = logging.LogRecord(
        name="agent_registry.core.heartbeat_manager",
        level=logging.DEBUG,
        pathname="heartbeat_manager.py",
        lineno=134,
        msg="Heartbeat processed for agent agent-1",
        args=(),
        exc_info=None
    )
    assert filter_inst.filter(record) is False


def test_heartbeat_filter_mq_heartbeat_subject():
    filter_inst = HeartbeatFilter()
    
    # MQ received on heartbeat subject should be blocked
    record = logging.LogRecord(
        name="registry.mq",
        level=logging.INFO,
        pathname="nats_adapter.py",
        lineno=192,
        msg={"event": "mq_received", "subject": "registry.agent.heartbeat"},
        args=(),
        exc_info=None
    )
    assert filter_inst.filter(record) is False


def test_heartbeat_filter_mq_normal_subject():
    filter_inst = HeartbeatFilter()
    
    # MQ received on normal register subject should be allowed
    record = logging.LogRecord(
        name="registry.mq",
        level=logging.INFO,
        pathname="nats_adapter.py",
        lineno=192,
        msg={"event": "mq_received", "subject": "registry.agent.register"},
        args=(),
        exc_info=None
    )
    assert filter_inst.filter(record) is True
