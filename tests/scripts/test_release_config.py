"""Release Please updates every file that carries the version."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Final

import pytest

from rouvy_api import __version__

ROOT: Final = Path(__file__).resolve().parents[2]
MARKER: Final = "# x-release-please-version"
VERSION_MODULES: Final = (
    "src/rouvy_api/_version.py",
    "custom_components/rouvy/rouvy_api/_version.py",
)


@pytest.fixture
def updated_paths() -> set[str]:
    """Paths that Release Please updates besides pyproject.toml and the changelog."""
    config = json.loads((ROOT / "release-please-config.json").read_text(encoding="utf-8"))
    return {entry["path"] for entry in config["packages"]["."]["extra-files"]}


class TestReleaseConfig:
    """The release configuration covers the repository's version files."""

    def test_manifest_holds_current_version(self) -> None:
        """Release Please starts from the version in the source."""
        manifest = json.loads((ROOT / ".release-please-manifest.json").read_text(encoding="utf-8"))

        assert manifest == {".": __version__}

    def test_lockfile_holds_current_version(self) -> None:
        """The project's own lockfile entry has the released version."""
        lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))

        versions = [p["version"] for p in lock["package"] if p["name"] == "home-assistant-rouvy"]

        assert versions == [__version__]

    def test_every_version_file_is_updated(self, updated_paths: set[str]) -> None:
        """No file with the version is left out."""
        assert updated_paths == {
            "uv.lock",
            "custom_components/rouvy/manifest.json",
            *VERSION_MODULES,
        }

    @pytest.mark.parametrize("path", VERSION_MODULES)
    def test_version_line_is_marked(self, path: str) -> None:
        """The updater finds the version only on a marked line."""
        lines = (ROOT / path).read_text(encoding="utf-8").splitlines()

        assert [line for line in lines if MARKER in line] == [
            f'__version__: Final = "{__version__}"  {MARKER}'
        ]
