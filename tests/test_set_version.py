"""tools/_set_version.py — semantic-release stamps the new version into
both apps. Formalizator ships from the same tag; when only OIK was
stamped, its installer kept writing 0.1.0 to the registry and OIK's
Алати page showed that as the installed version."""

from __future__ import annotations

import pytest

import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _fake_repo(tmp_path: Path) -> Path:
    (tmp_path / "tools").mkdir()
    shutil.copy(REPO / "tools" / "_set_version.py", tmp_path / "tools")
    for pkg in ("biracki_odbor", "formalizator"):
        (tmp_path / pkg).mkdir()
        (tmp_path / pkg / "__init__.py").write_text('"""doc"""\n\n__version__ = "0.1.0"\n', encoding="utf-8")
    return tmp_path


def test_both_apps_get_the_released_version(tmp_path: Path) -> None:
    root = _fake_repo(tmp_path)
    subprocess.run([sys.executable, str(root / "tools" / "_set_version.py"), "1.2.3"], check=True)
    for pkg in ("biracki_odbor", "formalizator"):
        assert '__version__ = "1.2.3"' in (root / pkg / "__init__.py").read_text(encoding="utf-8")


def test_both_version_files_are_committed_by_the_release() -> None:
    if not (REPO / ".releaserc.json").exists():
        pytest.skip("release config is private, not in the public repo")
    import json
    plugins = json.loads((REPO / ".releaserc.json").read_text(encoding="utf-8"))["plugins"]
    git = next(p[1] for p in plugins if isinstance(p, list) and p[0] == "@semantic-release/git")
    assert {"biracki_odbor/__init__.py", "formalizator/__init__.py"} <= set(git["assets"])


def test_the_two_apps_are_on_the_same_version() -> None:
    import biracki_odbor
    import formalizator
    assert formalizator.__version__ == biracki_odbor.__version__
