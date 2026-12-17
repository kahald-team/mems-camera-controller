"""FastAPI backend for the MEMS Camera Controller."""

import pathlib
import sys

if sys.version_info < (3, 9):  # JetPack 5 ships Python 3.8.
    def _is_relative_to(self, *other):
        try:
            self.relative_to(*other)
        except ValueError:
            return False
        return True

    pathlib.PurePath.is_relative_to = _is_relative_to
