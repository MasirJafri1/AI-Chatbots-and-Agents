"""Track and clean up temporary files owned by one analysis run."""

import logging
import os
from pathlib import Path
from typing import Iterable, Union

logger = logging.getLogger(__name__)
PathLike = Union[str, os.PathLike]


class TemporaryFiles:
    """A per-run collection of temporary files, safe to clean more than once."""

    def __init__(self):
        self._paths = set()

    def track(self, path: PathLike):
        """Register a file created by this run and return its original path."""
        self._paths.add(os.fspath(path))
        return path

    def track_many(self, paths: Iterable[PathLike]):
        for path in paths:
            self.track(path)

    def cleanup(self):
        paths, self._paths = tuple(self._paths), set()
        for path in paths:
            try:
                os.remove(path)
            except FileNotFoundError:
                continue
            except OSError:
                logger.warning("Could not remove temporary file %s", path, exc_info=True)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.cleanup()
        return False
