r"""Exercise the desktop module with only synthetic files, offline, in a new profile.

Run from the checkout root with .venv\Scripts\python.exe -E -s -X utf8 tests\desktop_handoff_probe.py.
Add --baseline for the 8456129 desktop code only. Each run creates a new dist/handoff-qa directory.
No contact with providers. File chooser results are simulated, not the import, save or export code.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import statistics
import sys
import tempfile
import time
import traceback
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def offline_profile():
    if Path.cwd().resolve() != ROOT:
        raise SystemExit("Run from the project root")
    parent = ROOT / "dist" / "handoff-qa"
    parent.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(dir=parent, prefix="run-"))
    allowed = {"SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "PATH",
               "PROGRAMFILES", "PROGRAMFILES(X86)", "NUMBER_OF_PROCESSORS", "OS", "PROCESSOR_ARCHITECTURE"}
    for key in list(os.environ):
        if key.upper() not in allowed:
            del os.environ[key]
    for name in ("HOME", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "TEMP", "TMP"):
        folder = out / name
        folder.mkdir()
        os.environ[name] = str(folder)
    tempfile.tempdir = str(out / "TEMP")
    os.environ.update(QT_QPA_PLATFORM="offscreen", PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
                      GRADIO_ANALYTICS_ENABLED="False", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")

    def guard(event, args):
        if event in ("socket.connect", "socket.getaddrinfo"):
            raise AssertionError("offline check attempted network access")
        if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
            if Path(os.fsdecode(args[0])).name == ".env":
                raise AssertionError("offline check attempted to open .env")

    sys.addaudithook(guard)
    sys.path.insert(0, str(ROOT))
    import config
    config._DOTENV_PATHS = []
    config._loaded = True
    return out


def exercise(window, app, out):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialogButtonBox, QFileDialog, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton
    from desktop.version import project_version

    def wait_until(done):
        end = time.monotonic() + 10
        while not done() and time.monotonic() < end:
            app.processEvents()
        app.processEvents()
        assert done(), "Qt action did not complete"

    def key(letter, modifier=Qt.ControlModifier):
        # Let Qt restore focus to the main window after closing an offscreen modal.
        app.processEvents()
        window.activateWindow()
        app.processEvents()
        assert app.activeWindow() is window
        QTest.keyClick(window, getattr(Qt, "Key_" + letter), modifier)
        app.processEvents()

    def button(label):
        return next(b for b in flow.tabs.currentWidget().findChildren(QPushButton)
                    if b.text() == label and b.isVisible())

    def select_pdf():
        index = next(i for i, row in enumerate(panel.rows.values()) if row.item.kind == "pdf")
        panel.table.selectRow(index)
        assert panel.current().item.kind == "pdf"

    def add_pdf(path):
        with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(path)], "")):
            panel.add.click()
        wait_until(lambda: panel.loader is None)

    def compare(path):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            panel.check_original.click()
        wait_until(lambda: panel.loader is None)

    def record(text):
        def fill():
            dialog = app.activeModalWidget()
            try:
                dialog.findChild(QLineEdit).setText("QA-07")
                dialog.findChild(QPlainTextEdit).setPlainText(text)
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save).click()
            finally:
                if dialog.isVisible():
                    dialog.reject()
        QTimer.singleShot(0, fill)
        panel.record_check.click()
        assert files.dirty() and text in panel.current().item.note

    def open_case(path):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            key("O")
        assert files.path == path and not files.dirty()
        key("L")
        assert panel.isVisible()

    def save_as(path):
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            key("S", Qt.ControlModifier | Qt.ShiftModifier)
        assert path.is_file() and not files.dirty(), case.status.text()

    def reports(name):
        for fmt, label in (("docx", "Word"), ("xlsx", "Excel"), ("html", "组会演示"), ("md", "Markdown")):
            dest = out / (name + "." + fmt)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
                if fmt == "md":
                    window.workspace.populate_menu()
                    next(a for a in window.workspace.menu.actions() if label in a.text()).trigger()
                else:
                    button(label).click()
            assert dest.is_file() and dest.stat().st_size > 0, case.status.text()

    window.activateWindow()
    window.resize(1280, 800)
    app.processEvents()
    flow = window.research_workflow
    panel, case, files = flow.project, flow.case, flow.case.files
    demo = ROOT / "docs" / "product" / "demo"
    original = out / "记录.pdf"
    moved = out / "改名后.pdf"
    wrong = out / "交接" / original.name
    wrong.parent.mkdir()
    # Header-only payloads are enough for a fingerprint test. No document content is interpreted.
    original.write_bytes(b"%PDF-1.4\nsynthetic-only-v1\n%%EOF")
    moved.write_bytes(original.read_bytes())
    wrong.write_bytes(original.read_bytes().replace(b"v1", b"v2"))
    path = out / "交接前.biocase.json"
    result = {"version": project_version(), "profile": out.name}
    start = time.perf_counter()
    key("K")
    assert flow.tabs.currentWidget() is case
    case.case_id.setText("HANDOFF-SYN-01")
    case.material.setCurrentIndex(1)
    case.topic.setText("附件版本与引用复核（合成演示）")
    case.notes.setPlainText("演示记录，移交时请核对原文件。")
    for tab, manifest in ((flow.biolab, demo / "biolab/report_manifest.json"),
                          (flow.literature, demo / "literature/batch_manifest.json")):
        bar = flow.tabs.tabBar()
        QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(flow.tabs.indexOf(tab)).center())
        assert flow.tabs.currentWidget() is tab
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(manifest), "")):
            tab.select_button.click()
        wait_until(lambda: not tab._busy)
        assert tab.summary is not None, tab.status.text()
    key("K")
    files.quote_list.item(0).setCheckState(Qt.Checked)
    key("L")
    button("收录当前成果").click()
    add_pdf(original)
    assert len(case.context.library) == 4
    save_as(path)
    reports("初稿")
    result["intake_to_four_reports_ms"] = round((time.perf_counter() - start) * 1000, 1)
    result["initial_case_sha256"] = sha256(path.read_bytes()).hexdigest()
    original_bytes = path.read_bytes()
    enhanced = hasattr(panel, "check_original")
    assert enhanced == ("--baseline" not in sys.argv), "unexpected version of desktop module"
    result["explicit_check"] = enhanced
    timings = []
    for _ in range(7):
        open_case(path)
        assert not case.context.checked_refs and not case.context.sources and not files._quotes
        select_pdf()
        ref = panel.current().item.ref
        started = time.perf_counter()
        if enhanced:
            compare(wrong)
            assert "不一致" in panel.current().status
            assert not files.dirty() and len(case.context.library) == 4
            result["wrong_file_notice"] = panel.notice.text()
            compare(moved)
            assert "一致" in panel.current().status and "不一致" not in panel.current().status
        else:
            add_pdf(wrong)
            assert len(case.context.library) == 5 and files.dirty()
            result["wrong_file_notice"] = panel.notice.text()
            extra = next(i for i, r in enumerate(panel.rows.values()) if r.item.kind == "pdf" and r.item.ref != ref)
            panel.table.selectRow(extra)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                button("移出资料库").click()
            select_pdf()
            add_pdf(moved)
            assert ref in case.context.checked_refs
        assert not files.dirty() and len(case.context.library) == 4
        assert panel.current().item.ref == ref
        timings.append(round((time.perf_counter() - started) * 1000, 2))
    result["compare_ms"] = timings
    result["median_ms"] = statistics.median(timings)
    assert path.read_bytes() == original_bytes
    assert wrong.read_bytes() != moved.read_bytes() == original.read_bytes()
    assert window.grab().save(str(out / "library.png"))
    if enhanced:
        transfer = out / "异常待处理.biocase.json"
        resolved = out / "收件复核.biocase.json"
        compare(wrong)
        record("同名副本指纹不同，请找回原版。")
        save_as(transfer)
        reports("异常待处理")
        exported = (out / "异常待处理.md").read_text(encoding="utf8")
        assert sha256(transfer.read_bytes()).hexdigest() in exported
        assert "异常 1 条" in exported and "请找回原版" in exported
        key("L")
        select_pdf()
        QTest.qWait(50)
        assert window.grab().save(str(out / "exception.png"))
        open_case(transfer)
        select_pdf()
        assert panel.current().pending and not panel.current().checks
        assert "请找回原版" in panel.current().item.note
        key("J")
        button("哪些资料待复核？").click()
        assert ref in panel.selected_refs
        link = panel.links.item(panel.selected_refs.index(ref))
        QTest.mouseClick(panel.links.viewport(), Qt.LeftButton, pos=panel.links.visualItemRect(link).center())
        assert panel.isVisible() and panel.current().item.ref == ref
        compare(moved)
        assert not panel.current().pending
        record("已收到改名后的初版，指纹相同。")
        save_as(resolved)
        reports("收件复核")
        open_case(resolved)
        select_pdf()
        assert panel.current().pending and panel.current().item.note.count("QA-07") == 2
        assert "已收到改名后的初版" in panel.current().item.note
        assert path.read_bytes() == original_bytes
        result["exception_handoff_reopen"] = "PASS"
        result["reports"] = 12
    # Two edits to the same saved case, simulated without opening any other project.
    path = out / "并发保存.biocase.json"
    path.write_bytes(original_bytes)
    open_case(path)
    case.notes.setPlainText("local-edit")
    other = json.loads(original_bytes)
    other["notes"] = "other-edit"
    path.write_text(json.dumps(other, ensure_ascii=False), encoding="utf-8")
    with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
        key("S")
    result["preserved_other_edit"] = json.loads(path.read_bytes())["notes"] == "other-edit"
    result["preserved_local_dirty"] = files.dirty()
    assert result["preserved_other_edit"] == result["preserved_local_dirty"] == enhanced
    if files.dirty():
        save_as(out / "分支副本.biocase.json")
        assert json.loads((out / "分支副本.biocase.json").read_bytes())["notes"] == "local-edit"
    return result


def baseline_modules(out):
    """Import only the historical tracked desktop .py files and version in the isolated run."""
    from io import BytesIO
    import subprocess
    from zipfile import ZipFile

    raw = subprocess.check_output(["git", "-c", "safe.directory=" + ROOT.as_posix(), "archive",
                                   "--format=zip", "8456129d2f737c4c1b9adfb096ba84b3ca00f253",
                                   "desktop", "pyproject.toml"], cwd=ROOT)
    location = out / "baseline"
    with ZipFile(BytesIO(raw)) as archive:
        for name in archive.namelist():
            if name == "pyproject.toml" or (name.startswith("desktop/") and name.endswith(".py")):
                dest = (location / name).resolve()
                assert dest.is_relative_to(location)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(archive.read(name))
    sys.path.insert(0, str(location))


def main():
    out = offline_profile()
    print("QA_OUTPUT", out, flush=True)
    if "--baseline" in sys.argv:
        baseline_modules(out)
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication
    from desktop.main_window import MainWindow
    app = QApplication([])
    if os.name == "nt":
        # Qt offscreen may otherwise lack the installed Windows CJK font.
        for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "seguisb.ttf"):
            font = Path(os.environ["WINDIR"]) / "Fonts" / name
            if font.is_file():
                QFontDatabase.addApplicationFont(str(font))
    success = False

    def on_ready():
        nonlocal success
        try:
            window = next(w for w in app.topLevelWidgets() if isinstance(w, MainWindow) and w.isVisible())
            result = exercise(window, app, out)
            assert window.close() and not window.isVisible()
            data = json.dumps(result, ensure_ascii=False, indent=2)
            print(data, flush=True)
            (out / "result.json").write_text(data + "\n", encoding="utf-8")
            success = True
            app.exit(0)
        except BaseException:
            traceback.print_exc()
            app.exit(2)

    QTimer.singleShot(100, on_ready)
    QTimer.singleShot(60000, lambda: app.exit(3))
    with patch("desktop.credentials.CredentialStore.get", return_value=""):
        try:
            runpy.run_module("desktop.main", run_name="__main__")
        except SystemExit as exc:
            if exc.code or not success:
                raise SystemExit(exc.code or 4) from exc


if __name__ == "__main__":
    main()
