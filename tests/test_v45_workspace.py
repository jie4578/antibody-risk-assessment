"""Synthetic desktop interactions for the V4.5 shell and local case controls."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from desktop.integrations import case_record
from desktop.integrations.case_context import CaseContext
from desktop.main_window import MainWindow
from test_desktop_research_workflow import isolated_settings


@pytest.fixture
def win(qt_application, isolated_settings, monkeypatch):
    w = MainWindow()
    w.resize(1100, 720)
    w.show()
    w.activateWindow()
    qt_application.processEvents()
    yield w
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Discard)
    w.close()
    w.deleteLater()
    qt_application.processEvents()


def old_file(tmp_path, name="历史.biocase.json"):
    file = tmp_path / name
    case_record.save_case(file, CaseContext(case_id="Demo", material="合成演示", notes="Old"), "4.2.0rc1")
    return file


def test_keys_case_navigation_and_tabs(win, qt_application):
    win.single.antibody_id.setText("Draft")
    for i in range(8):
        QTest.keyClick(win, Qt.Key_1 + i, Qt.ControlModifier)
        qt_application.processEvents()
        assert win.stack.currentIndex() == i
        assert win.workspace.title.text() == win.nav.item(i).text()
    QTest.keyClick(win, Qt.Key_K, Qt.ControlModifier)
    assert win.research_workflow.tabs.currentWidget() is win.research_workflow.case
    assert win.single.antibody_id.text() == "Draft"
    win.nav.setCurrentRow(0)
    assert win.single.result_tabs.count() == 5
    for i in range(5):
        win.single.result_tabs.setCurrentIndex(i)
        qt_application.processEvents()
        assert win.single.result_tabs.currentWidget().isVisible()
        assert win.workspace.save_button.isVisible()
    assert win.content_scroll.verticalScrollBar().maximum() < 350


def test_dirty_save_and_cancel_open(win, monkeypatch, tmp_path):
    ui = win.workspace
    view = ui.files.view
    view.case_id.setText("Draft")
    view.material.setCurrentIndex(1)
    assert "未保存" in ui.state.text()
    path = old_file(tmp_path)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Cancel)
    ui.open_button.click()
    assert not ui.files.recent and view.case_id.text() == "Draft"
    assert win.nav.currentRow() == 0
    draft = tmp_path / "draft.biocase.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(draft), ""))
    QTest.keyClick(win, Qt.Key_S, Qt.ControlModifier)
    assert draft.is_file() and not ui.files.dirty() and "已保存" in ui.state.text()
    ui.open_button.click()
    assert ui.files.recent == [path, draft]
    assert win.stack.currentWidget() is win.research_workflow
    assert view.notes.toPlainText() == "Old"
    ui.populate_menu()
    recent = next(a.menu() for a in ui.menu.actions() if a.menu())
    recent.actions()[1].trigger()
    assert ui.files.path == draft and ui.files.recent == [draft, path]
    recent.actions()[-1].trigger()
    assert not ui.files.recent and path.is_file() and draft.is_file()


def test_backup_keeps_bytes_and_reopens_current_data(win, monkeypatch, tmp_path):
    ui = win.workspace
    path = old_file(tmp_path)
    before = path.read_bytes()
    assert not ui.files.keep_previous
    ui.populate_menu()
    ui.menu.actions()[-1].trigger()
    assert ui.files.keep_previous
    ui.open_recent(path)
    ui.files.view.notes.setPlainText("New notes")
    def yes(parent, title, *args):
        return QMessageBox.StandardButton.Save if "未保存" in title else QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", yes)
    assert ui.files.open_path(path)
    backup, = tmp_path.glob("*.backup-*.biocase.json")
    assert backup.read_bytes() == before
    assert case_record.load_case(backup).notes == "Old"
    assert ui.files.view.notes.toPlainText() == "New notes"
    assert ui.files.recent == [path]


def test_failed_backup_blocks_overwrite(win, monkeypatch, tmp_path):
    files = win.workspace.files
    path = old_file(tmp_path)
    original = path.read_bytes()
    assert files.open_path(path)
    files.view.notes.setPlainText("Unsaved")
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    def fail(path):
        raise OSError("simulated")
    monkeypatch.setattr("desktop.widgets.case_files.backup_case", fail)
    files.keep_previous = True
    assert not files.save()
    assert files.dirty() and path.read_bytes() == original
    assert "未覆盖" in files.view.status.text()
    assert not files.open_path(tmp_path / "missing.biocase.json")
    assert files.view.notes.toPlainText() == "Unsaved"
    assert files.recent == [path]


def test_session_history_is_bounded_and_private(win, tmp_path):
    files = win.workspace.files
    paths = [old_file(tmp_path, f"{i}.biocase.json") for i in range(7)]
    for p in paths:
        assert files.open_path(p)
    assert files.recent == paths[:0:-1]
    other = MainWindow()
    assert other.workspace.files.recent == []
    other.deleteLater()


def test_save_shortcut_shows_required_field_before_dialog(win, monkeypatch):
    ui = win.workspace
    view = ui.files.view
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: pytest.fail("premature file dialog"))
    ui.save_button.click()
    assert win.research_workflow.tabs.currentWidget() is view
    assert "案例编号" in view.status.text()
    view.case_id.setText("Draft")
    ui.save_button.click()
    assert "材料类型" in view.status.text()
    assert not ui.files.recent
