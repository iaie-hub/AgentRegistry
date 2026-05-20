"""Application entry point for the Agent Registry.

Initializes all components (MQ adapter, storage, services, API, egress)
and runs the event loop until a shutdown signal is received.
"""

import asyncio
import logging
import signal
import sys

import uvicorn

from agent_registry.api.app import create_app
from agent_registry.config.loader import load_config
from agent_registry.core.collaboration import CollaborationManager
from agent_registry.core.heartbeat_manager import HeartbeatManager
from agent_registry.core.registry_service import RegistryService
from agent_registry.core.storage import InMemoryStorage
from agent_registry.core.topic_allocator import TopicAllocator
from agent_registry.egress.webhook import WebhookEgress
from agent_registry.mq.nats_adapter import NatsJetStreamAdapter

logger = logging.getLogger("registry")

DEFAULT_CONFIG_PATH = "config/registry.yaml"


async def main(config_path: str = DEFAULT_CONFIG_PATH, port: int | None = None) -> None:
    """Main entry point for the Agent Registry.

    Loads configuration, connects to MQ, initializes all services,
    and runs until a shutdown signal (SIGINT/SIGTERM) is received.

    Args:
        config_path: Path to the YAML configuration file.
        port: Optional API port override.
    """
    # Configure logging
    from agent_registry.config.logger import setup_logging
    setup_logging()

    # Load configuration
    logger.info("Loading configuration from %s", config_path)
    config = load_config(config_path)

    # Override port if passed as a CLI parameter
    if port is not None:
        logger.info("Overriding API port from configuration with command line parameter: %d", port)
        config.registry.api.port = port

    # Initialize MQ adapter and connect
    mq = NatsJetStreamAdapter()
    try:
        await mq.connect(config.mq)
        logger.info("Connected to NATS at %s", config.mq.url)
    except Exception as e:
        logger.error("Failed to connect to MQ: %s", e)
        sys.exit(1)

    # Initialize storage and core services
    storage = InMemoryStorage()
    topic_allocator = TopicAllocator()

    # Initialize egress if enabled
    egress: WebhookEgress | None = None
    if config.registry.egress.enabled:
        egress = WebhookEgress(
            mq=mq, storage=storage, config=config.registry.egress
        )
        await egress.start()
        logger.info("WebhookEgress started")

    heartbeat_manager = HeartbeatManager(
        mq=mq, storage=storage, config=config.registry.heartbeat,
        egress=egress, topics=config.registry.topics
    )
    collaboration_manager = CollaborationManager(
        mq=mq, storage=storage, topics=config.registry.topics
    )
    registry_service = RegistryService(
        mq=mq, storage=storage, topic_allocator=topic_allocator,
        egress=egress, topics=config.registry.topics,
        message_max_age=config.registry.heartbeat.message_max_age,
    )

    # Start core services (subscribe to MQ subjects)
    await registry_service.start()
    await heartbeat_manager.start()
    await collaboration_manager.start()
    logger.info("All core services started")

    # Set up shutdown signal handling
    shutdown_event = asyncio.Event()

    def _signal_handler() -> None:
        shutdown_event.set()

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _signal_handler)

    # Start API server if enabled
    if config.registry.api.enabled:
        api_config = config.registry.api
        app = create_app(api_config, mq=mq, storage=storage, topics=config.registry.topics, collaboration=collaboration_manager)

        server_config = uvicorn.Config(
            app,
            host=api_config.host,
            port=api_config.port,
            log_level="info",
        )
        server = uvicorn.Server(server_config)

        # Run server in background task
        server_task = asyncio.create_task(server.serve())

        # Wait for shutdown signal
        await shutdown_event.wait()

        # Graceful server shutdown
        server.should_exit = True
        await server_task
    else:
        # No API server — just wait for shutdown signal
        await shutdown_event.wait()

    # Graceful cleanup
    logger.info("Shutting down...")
    await heartbeat_manager.stop()
    if egress:
        await egress.stop()
    await mq.disconnect()
    logger.info("Shutdown complete")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Agent Registry Service")
    parser.add_argument(
        "--config", "-c",
        type=str,
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to YAML configuration file (default: {DEFAULT_CONFIG_PATH})"
    )
    parser.add_argument(
        "--port", "-p",
        type=int,
        help="Override the API server port"
    )
    args = parser.parse_args()

    asyncio.run(main(config_path=args.config, port=args.port))
