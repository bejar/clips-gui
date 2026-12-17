"""Tests for project metadata and version management."""

from __future__ import annotations

import unittest
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python 3.10
    tomllib = None

import clips_gui

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


@unittest.skipIf(tomllib is None, "tomllib requires Python 3.11+")
class VersionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.metadata = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))

    def test_package_version_matches_bumpver(self):
        self.assertEqual(
            clips_gui.__version__,
            self.metadata["tool"]["bumpver"]["current_version"],
        )

    def test_version_is_single_sourced(self):
        project = self.metadata["project"]
        self.assertIn("version", project["dynamic"])
        self.assertNotIn("version", project)
        attr = self.metadata["tool"]["setuptools"]["dynamic"]["version"]["attr"]
        self.assertEqual(attr, "clips_gui.__version__")

    def test_bumpver_updates_the_package(self):
        patterns = self.metadata["tool"]["bumpver"]["file_patterns"]
        self.assertIn("src/clips_gui/__init__.py", patterns)


if __name__ == "__main__":
    unittest.main()
