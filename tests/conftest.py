"""Shared test setup: import from ./src, headless Qt, and an ffmpeg fixture."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: end-to-end tests that encode and process real video (needs ffmpeg)")
    config.addinivalue_line("markers", "gui: tests that need PySide6")


@pytest.fixture(scope="session")
def tools():
    from open_dubbing.engine import Tools, ToolsMissing
    try:
        return Tools.discover()
    except ToolsMissing:
        pytest.skip("ffmpeg/ffprobe not found (run scripts/get_ffmpeg.ps1 or install ffmpeg)")


@pytest.fixture(scope="session")
def qapp():
    pytest.importorskip("PySide6")
    from open_dubbing.gui.app import _create_app
    return _create_app([sys.argv[0]])
