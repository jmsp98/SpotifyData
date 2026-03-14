"""Minimal core abstractions for pipeline orchestration.

This module is intentionally lightweight and does not alter existing runtime
behavior. It introduces a shared context object and a step protocol that future
refactors can adopt incrementally.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .config import PipelineConfig


@dataclass
class PipelineContext:
    """Shared state container for pipeline steps.

    Attributes are intentionally generic at this stage to avoid forcing behavior
    changes in existing modules. Values can be introduced gradually as pipeline
    steps are extracted.
    """

    config: PipelineConfig = field(default_factory=PipelineConfig)
    save_dir: Path | None = None
    artifacts: dict[str, Any] = field(default_factory=dict)


class PipelineStep(Protocol):
    """Protocol for a single pipeline step."""

    name: str

    def run(self, context: PipelineContext) -> PipelineContext:
        """Run the step and return the updated context."""
        ...
