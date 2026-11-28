"""Source adapter interface for harness inputs."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict


class BaseAdapter(ABC):
    source_type = "unknown"

    @abstractmethod
    def normalize(self, source_uri: str) -> Dict[str, str]:
        raise NotImplementedError
