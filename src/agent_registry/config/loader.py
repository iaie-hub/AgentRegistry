"""YAML configuration loading with environment variable substitution."""

import os
import re
from pathlib import Path

import yaml
from pydantic import ValidationError

from agent_registry.models.config import AppConfig

ENV_VAR_PATTERN = re.compile(r"\$\{([^}]+)\}")


def _substitute_env_vars(value):
    """Recursively substitute ${VAR_NAME} patterns in string values.

    Walks through dicts, lists, and strings replacing any ${VAR_NAME}
    occurrence with the corresponding environment variable value.
    If the variable is not set, it is replaced with an empty string.
    """
    if isinstance(value, str):
        return ENV_VAR_PATTERN.sub(
            lambda m: os.environ.get(m.group(1), ""), value
        )
    elif isinstance(value, dict):
        return {k: _substitute_env_vars(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [_substitute_env_vars(item) for item in value]
    return value


def load_config(path: str) -> AppConfig:
    """Load and validate configuration from a YAML file.

    Args:
        path: File system path to the YAML configuration file.

    Returns:
        A validated AppConfig instance.

    Raises:
        FileNotFoundError: If the configuration file does not exist.
        ValueError: If the YAML is malformed or fails Pydantic validation.
    """
    config_path = Path(path)

    if not config_path.exists():
        raise FileNotFoundError(
            f"Configuration file not found: {path}"
        )

    try:
        raw_text = config_path.read_text(encoding="utf-8")
    except OSError as e:
        raise ValueError(
            f"Failed to read configuration file '{path}': {e}"
        ) from e

    try:
        raw_data = yaml.safe_load(raw_text)
    except yaml.YAMLError as e:
        raise ValueError(
            f"Malformed YAML in configuration file '{path}': {e}"
        ) from e

    if raw_data is None:
        raise ValueError(
            f"Configuration file '{path}' is empty"
        )

    if not isinstance(raw_data, dict):
        raise ValueError(
            f"Configuration file '{path}' must contain a YAML mapping at the top level"
        )

    # Substitute environment variables in all string values
    substituted_data = _substitute_env_vars(raw_data)

    # Override NATS URL and Token using AGENT_REGISTRY_NATS_URL and AGENT_REGISTRY_NATS_TOKEN if set in the environment
    env_url = os.environ.get("AGENT_REGISTRY_NATS_URL")
    if env_url:
        if "mq" not in substituted_data or not isinstance(substituted_data["mq"], dict):
            substituted_data["mq"] = {}
        substituted_data["mq"]["url"] = env_url

    env_token = os.environ.get("AGENT_REGISTRY_NATS_TOKEN")
    if env_token:
        if "mq" not in substituted_data or not isinstance(substituted_data["mq"], dict):
            substituted_data["mq"] = {}
        if "credentials" not in substituted_data["mq"] or not isinstance(substituted_data["mq"]["credentials"], dict):
            substituted_data["mq"]["credentials"] = {}
        substituted_data["mq"]["credentials"]["token"] = env_token

    try:
        return AppConfig(**substituted_data)
    except ValidationError as e:
        raise ValueError(
            f"Configuration validation failed for '{path}': {e}"
        ) from e
