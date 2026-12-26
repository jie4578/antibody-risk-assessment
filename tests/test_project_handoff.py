"""Synthetic local handoff, revision conflicts, file checks and report provenance."""
from hashlib import sha256
import json

import pytest
from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QFileDialog, QMessageBox

from desktop.integrations import case_record
from test_desktop_research_workflow import isolated_settings
from test_v45_workspace import old_file, win


@pytest.mark.parametrize("change", ["deleted", "edited", "during-confirm"])
def test_conflicting_save_preserves_edits_and_allows_fork(win, tmp_path, monkeypatch, change):
    files = win.workspace.files
    path = old_file(tmp_path)
    saved_bytes = path.read_bytes()
    original_digest = sha256(saved_bytes).hexdigest()
    assert files.open_path(path)
    assert files.view.context.file_sha256 == original_digest
    assert original_digest in files.history.toPlainText()
    files.view.notes.setPlainText("edit from this window")
    edited = json.loads(saved_bytes)
    edited["notes"] = "another window"
    external = json.dumps(edited, ensure_ascii=False).encode()
    if change == "deleted":
        path.unlink()
    elif change == "edited":
        path.write_bytes(external)

    def confirm(*args):
        assert change == "during-confirm"
        path.write_bytes(external)
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "question", confirm)
    assert not files.save()
    assert "另存为" in files.view.status.text()
    assert files.dirty() and files.view.context.file_sha256 == original_digest
    assert files.view.notes.toPlainText() == "edit from this window"
    assert files.path == path
    if change == "deleted":
        assert not path.exists()
    else:
        assert path.read_bytes() == external
    assert not list(tmp_path.glob("*.lock")) and not list(tmp_path.glob(".biocase-*.tmp"))
    fork = tmp_path / "副本.biocase.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(fork), ""))
    assert files.save_as() and not files.dirty()
    assert files.view.context.file_sha256 == sha256(fork.read_bytes()).hexdigest()
    assert case_record.load_case(fork).notes == "edit from this window"
    assert "file_sha256" not in json.loads(fork.read_bytes())


def test_saved_bytes_lock_and_utf8_bom(win, tmp_path, monkeypatch):
    files = win.workspace.files
    path = old_file(tmp_path)
    raw = b"\xef\xbb\xbf" + path.read_bytes().replace(b"\n", b"\r\n")
    path.write_bytes(raw)
    assert files.open_path(path)
    assert files.view.context.file_sha256 == sha256(raw).hexdigest()
    files.view.notes.setPlainText("new notes")
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    lock = QLockFile(str(path) + ".lock")
    assert lock.tryLock(0)
    try:
        assert not files.save()
        assert files.dirty() and path.read_bytes() == raw
    finally:
        lock.unlock()
    assert files.save() and not files.dirty()
    assert files.view.context.file_sha256 == sha256(path.read_bytes()).hexdigest()
    assert files.view.context.file_sha256 != sha256(raw).hexdigest()
    assert files.new_case() and not files.view.context.file_sha256


def test_save_as_also_protects_other_destination_during_confirmation(win, tmp_path, monkeypatch):
    files = win.workspace.files
    first = old_file(tmp_path)
    second = old_file(tmp_path, "second.biocase.json")
    assert files.open_path(first)
    files.view.notes.setPlainText("draft")

    def write_before_confirmation(*args):
        second.write_bytes(b"external edit")
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "question", write_before_confirmation)
    assert not files._save_to(second)
    assert second.read_bytes() == b"external edit"
    assert files.dirty() and files.path == first
    assert case_record.load_case(first).notes == "Old"
