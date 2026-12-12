"""The window, its widgets and a real job through the UI (headless)."""
import os
import time

import pytest

pytestmark = pytest.mark.gui
pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop  # noqa: E402


def pump(app, cond=lambda: False, timeout=0.3):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not cond():
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        time.sleep(0.005)
    return cond()


@pytest.fixture
def window(qapp, tools):
    from open_dubbing.gui.main_window import MainWindow
    w = MainWindow(tools=tools)
    w.resize(1000, 720)
    w.show()
    yield w
    w.close()


def test_window_starts_empty_and_disabled(qapp, window):
    pump(qapp)
    assert not window.button.isEnabled()
    assert window.progress.state == "idle"
    assert "original" in window.progress.message.lower()
    assert not window.grab().isNull()


def test_every_progress_state_paints(qapp, window):
    p = window.progress
    p.start()
    for f in (0.0, 0.01, 0.5, 0.999):
        p.set_progress(f, "Scanning both videos", 2, 6, 600)
        pump(qapp, timeout=0.1)
        window.grab()
    p.finish("Saved as  x.mkv")
    pump(qapp, timeout=0.2)
    assert p.state == "done"
    window.grab()
    p.fail("Bad", cancelled=False)
    window.grab()
    p.fail("Stopped", cancelled=True)
    window.grab()
    p.reset()
    assert p.state == "idle" and p.percent == 0


def test_format_eta():
    from open_dubbing.gui.widgets import format_eta
    assert format_eta(None).startswith("Estimating")
    assert format_eta(20) == "Less than a minute left"
    assert format_eta(14 * 60) == "About 14 min left"
    assert format_eta(2 * 3600 + 5 * 60) == "About 2 h 05 min left"


def test_step_indicator_follows_the_files(qapp, window):
    assert window._step_levels() == [1, 0, 0]
    window.orig_zone.set_file("a.mkv")
    window.orig_zone.set_meta("ok")
    assert window._step_levels() == [2, 1, 0]
    window.dub_zone.set_file("b.mkv")
    window.dub_zone.set_meta("ok")
    assert window._step_levels() == [2, 2, 1]
    window.header.steps.set_levels(window._step_levels())
    window.grab()


def test_result_buttons_and_done_button_paint(qapp, window):
    window.button.set_mode("done", "Show in folder")
    window._set_result_actions(True)
    pump(qapp, timeout=0.1)
    assert window.button.isEnabled()
    assert window.play_btn.width() == window.new_btn.width()
    window.grab()
    window._set_result_actions(False)
    window.button.set_mode("cancel", "Cancel")
    window.grab()
    window.button.set_mode("start", "Start")
    window.grab()


def test_swap_with_no_files_is_harmless(qapp, window):
    window._swap()
    assert not window.orig_zone.path and not window.dub_zone.path
    window.swap_btn.set_interactive(False)
    window.grab()


def test_bad_and_same_files_are_rejected(qapp, window, tmp_path):
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"x" * 1000)
    window._choose("orig", str(junk))
    assert pump(qapp, lambda: not window.orig_zone.busy, 15)
    assert window.orig_zone.error
    window._choose("dub", str(junk))
    assert "same file" in window.dub_zone.error
    assert not window.button.isEnabled()


@pytest.mark.slow
def test_full_job_through_the_window(qapp, window, tools, tmp_path):
    from open_dubbing.selftest import check_output, make_media
    media = make_media(tools, str(tmp_path / "m"), duration=120, section=20)
    window._choose("orig", media.original)
    window._choose("dub", media.dub)
    assert pump(qapp, lambda: window.button.isEnabled(), 20)
    assert window.save_bar.folder == os.path.dirname(media.original)
    window.save_bar.set_folder(str(tmp_path))
    window._folder_picked(str(tmp_path))
    window._start()
    assert window.running and not window.orig_zone._enabled
    assert pump(qapp, lambda: not window.running, 300)
    assert window.progress.state == "done", window.progress.message
    assert os.path.dirname(window.last_output) == str(tmp_path)
    total, wrong, _ = check_output(tools, media, window.last_output)
    assert total > 30 and wrong == 0
    assert window.button.isEnabled()


@pytest.mark.slow
def test_cancel_through_the_window(qapp, window, tools, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from open_dubbing.selftest import make_media
    media = make_media(tools, str(tmp_path / "m"), duration=120, section=20)
    out = tmp_path / "out"
    out.mkdir()
    window._choose("orig", media.original)
    window._choose("dub", media.dub)
    assert pump(qapp, lambda: window.button.isEnabled(), 20)
    window.save_bar.set_folder(str(out))
    window._folder_picked(str(out))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    window._start()
    pump(qapp, timeout=0.3)
    window._on_button()                          # Cancel -> confirm "Stop"
    assert pump(qapp, lambda: not window.running, 60)
    assert window.progress.state == "cancelled"
    assert os.listdir(out) == []
