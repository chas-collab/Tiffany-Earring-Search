"""Source adapter contract."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod

import requests

from ..config import Config, SourceConfig
from ..models import Listing

log = logging.getLogger(__name__)


class SourceError(RuntimeError):
    """Raised when a source cannot produce results at all.

    The runner catches these per-source so one broken adapter never takes down
    the whole daily run.
    """


class Source(ABC):
    """Base class for every marketplace adapter."""

    name: str = "base"
    #: Set False for adapters that need credentials or a browser to be useful.
    zero_config: bool = False

    def __init__(self, config: Config, source_config: SourceConfig):
        self.config = config
        self.options = source_config.options
        self._session: requests.Session | None = None

    @property
    def session(self) -> requests.Session:
        if self._session is None:
            self._session = requests.Session()
            self._session.headers.update(
                {
                    "User-Agent": self.config.user_agent,
                    "Accept-Language": "en-US,en;q=0.9",
                }
            )
        return self._session

    def polite_sleep(self) -> None:
        """Space out requests. Every adapter calls this between queries."""
        delay = self.config.request_delay_seconds
        if delay > 0:
            time.sleep(delay)

    @abstractmethod
    def fetch(self, queries: list[str]) -> list[Listing]:
        """Run the given queries and return raw (unscored) listings."""

    def close(self) -> None:
        if self._session is not None:
            self._session.close()
            self._session = None
