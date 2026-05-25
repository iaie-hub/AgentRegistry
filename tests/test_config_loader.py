"""Unit tests for configuration loader."""

import os
import tempfile

import pytest

from agent_registry.config.loader import load_config
from agent_registry.models.config import AppConfig


VALID_YAML = """\
registry:
  id: test-registry
  heartbeat:
    ttl: 15000
    check_interval: 5000
    cleanup_delay: 900000
  api:
    enabled: true
    host: 127.0.0.1
    port: 9000
    prefix: /api/v1
    cors_origins:
      - "http://localhost:3000"
  egress:
    enabled: false
    max_retries: 2
    retry_backoff: [1, 3]
    request_timeout: 5

mq:
  type: nats
  url: nats://localhost:4222
  stream:
    name: TEST_STREAM
    subjects:
      - "registry.>"
    retention: limits
    max_age: 3600000000000
"""


class TestLoadConfig:
    """Tests for load_config function."""

    def test_successful_loading(self):
        """Valid YAML is loaded and parsed into AppConfig."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(VALID_YAML)
            f.flush()
            config = load_config(f.name)

        assert isinstance(config, AppConfig)
        assert config.registry.id == "test-registry"
        assert config.registry.heartbeat.ttl == 15000
        assert config.registry.api.port == 9000
        assert config.mq.stream.name == "TEST_STREAM"
        os.unlink(f.name)

    def test_env_var_substitution(self):
        """${VAR_NAME} patterns are replaced with environment variable values."""
        yaml_with_env = """\
registry:
  id: registry-01
mq:
  type: nats
  url: nats://localhost:4222
  credentials:
    token: ${TEST_NATS_TOKEN}
"""
        os.environ["TEST_NATS_TOKEN"] = "my-secret-token"
        # Temporarily remove any pre-existing environment override to prevent test interference
        old_token = os.environ.pop("AGENT_REGISTRY_NATS_TOKEN", None)
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
                f.write(yaml_with_env)
                f.flush()
                config = load_config(f.name)

            assert config.mq.credentials.token == "my-secret-token"
            os.unlink(f.name)
        finally:
            del os.environ["TEST_NATS_TOKEN"]
            if old_token is not None:
                os.environ["AGENT_REGISTRY_NATS_TOKEN"] = old_token

    def test_env_var_override_nats_url_and_token(self):
        """AGENT_REGISTRY_NATS_URL and AGENT_REGISTRY_NATS_TOKEN override config values."""
        yaml_base = """\
registry:
  id: registry-01
mq:
  type: nats
  url: nats://localhost:4222
  credentials:
    token: config-token
"""
        os.environ["AGENT_REGISTRY_NATS_URL"] = "nats://env-host:9999"
        os.environ["AGENT_REGISTRY_NATS_TOKEN"] = "env-secret-token"
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
                f.write(yaml_base)
                f.flush()
                config = load_config(f.name)

            assert config.mq.url == "nats://env-host:9999"
            assert config.mq.credentials.token == "env-secret-token"
            os.unlink(f.name)
        finally:
            del os.environ["AGENT_REGISTRY_NATS_URL"]
            del os.environ["AGENT_REGISTRY_NATS_TOKEN"]

    def test_env_var_missing_replaced_with_empty(self):
        """Missing env vars are replaced with empty string."""
        yaml_with_env = """\
registry:
  id: registry-01
mq:
  type: nats
  url: nats://localhost:4222
  credentials:
    token: ${NONEXISTENT_VAR_XYZ}
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(yaml_with_env)
            f.flush()
            config = load_config(f.name)

        assert config.mq.credentials.token == ""
        os.unlink(f.name)

    def test_file_not_found(self):
        """Missing file raises FileNotFoundError."""
        with pytest.raises(FileNotFoundError, match="not found"):
            load_config("/nonexistent/path/config.yaml")

    def test_malformed_yaml(self):
        """Malformed YAML raises ValueError."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("{{invalid yaml: [")
            f.flush()
            with pytest.raises(ValueError, match="Malformed YAML"):
                load_config(f.name)
        os.unlink(f.name)

    def test_empty_file(self):
        """Empty YAML file raises ValueError."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("")
            f.flush()
            with pytest.raises(ValueError, match="empty"):
                load_config(f.name)
        os.unlink(f.name)

    def test_non_mapping_yaml(self):
        """YAML that is not a mapping raises ValueError."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("- item1\n- item2\n")
            f.flush()
            with pytest.raises(ValueError, match="mapping"):
                load_config(f.name)
        os.unlink(f.name)

    def test_validation_error_on_invalid_config(self):
        """Invalid config values raise ValueError with validation details."""
        yaml_invalid = """\
registry:
  id: registry-01
mq:
  type: invalid_mq_type
  url: nats://localhost:4222
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(yaml_invalid)
            f.flush()
            with pytest.raises(ValueError, match="validation failed"):
                load_config(f.name)
        os.unlink(f.name)
