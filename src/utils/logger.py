"""
Centralized logging setup for the project.

Writes structured logs both to the console and to a rotating log file under
the project's `logs/` directory so beginners can easily inspect runtime behavior.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config.settings import LOGS_DIR, LOG_LEVEL


def get_logger(name: str, log_filename: str = "application.log") -> logging.Logger:
    """
    Create or retrieve a configured logger with console and file handlers.

    Args:
        name: Usually `__name__` of the calling module.
        log_filename: File name inside the project's `logs/` directory.

    Returns:
        Configured `logging.Logger` instance.
    """
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    level = getattr(logging, LOG_LEVEL, logging.INFO)
    logger.setLevel(level)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler so terminal runs show progress immediately
    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File handler so logs are saved persistently for debugging
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    file_path: Path = LOGS_DIR / log_filename
    file_handler = RotatingFileHandler(
        file_path,
        maxBytes=5 * 1024 * 1024,  # 5 MB per log file
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    logger.propagate = False
    return logger
