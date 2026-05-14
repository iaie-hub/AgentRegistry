"""Logging configuration for Agent Registry."""

import atexit
import logging
import os
from logging.handlers import TimedRotatingFileHandler

import structlog

_cleanup_registered: bool = False


def setup_logging(log_dir: str = "logs", json_file_logging: bool = True) -> None:
    """Setup structured logging using structlog.

    Uses direct handlers on the root logger instead of QueueHandler/QueueListener
    to avoid the incompatibility between stdlib QueueHandler (which stringifies
    record.msg via prepare/getMessage) and structlog's ProcessorFormatter
    (which expects record.msg to remain a dict for structlog-originated entries).

    Args:
        log_dir: Directory to store log files.
        json_file_logging: If True, writes JSON structured logs to file.
    """
    global _cleanup_registered
    os.makedirs(log_dir, exist_ok=True)

    # Shared pre-chain for processing foreign (stdlib) log records
    foreign_pre_chain = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.CallsiteParameterAdder(
            [
                structlog.processors.CallsiteParameter.FILENAME,
                structlog.processors.CallsiteParameter.LINENO,
                structlog.processors.CallsiteParameter.FUNC_NAME,
            ]
        ),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    # 1. Console handler
    console_handler = logging.StreamHandler()
    console_formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.dev.ConsoleRenderer(colors=True),
        ],
        foreign_pre_chain=foreign_pre_chain,
    )
    console_handler.setFormatter(console_formatter)

    # 2. File handler
    log_file = os.path.join(log_dir, "registry.log")
    file_handler = TimedRotatingFileHandler(
        log_file,
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8"
    )

    if json_file_logging:
        file_formatter = structlog.stdlib.ProcessorFormatter(
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(),
            ],
            foreign_pre_chain=foreign_pre_chain,
        )
    else:
        file_formatter = structlog.stdlib.ProcessorFormatter(
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.dev.ConsoleRenderer(colors=False),
            ],
            foreign_pre_chain=foreign_pre_chain,
        )
    file_handler.setFormatter(file_formatter)

    # 3. Configure root logger with direct handlers
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # Silence noisy loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("nats").setLevel(logging.WARNING)

    # Register cleanup for file handler
    if not _cleanup_registered:
        atexit.register(file_handler.close)
        _cleanup_registered = True

    # 4. Configure structlog
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.CallsiteParameterAdder(
                [
                    structlog.processors.CallsiteParameter.FILENAME,
                    structlog.processors.CallsiteParameter.LINENO,
                    structlog.processors.CallsiteParameter.FUNC_NAME,
                ]
            ),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
