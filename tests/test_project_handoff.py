"""Synthetic local handoff, revision conflicts, file checks and report provenance."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import shutil
from threading import Event

import pytest
from PySide6.QtCore import QLockFile, QThreadPool, QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFileDialog, QLineEdit, QMessageBox, QPlainTextEdit

from desktop.integrations import case_record
from desktop.integrations.adapters import inspect_literature_evidence
from desktop.integrations.case_context import CaseContext
from desktop.integrations.case_report import export_report, report_sections
from desktop.integrations.project_index import Entry, ai_payload, answer, local_pdf, merge, paper_entries, traces
from desktop.integrations.project_reports import quote_refs
from desktop.integrations.source_check import compare_original
from desktop.widgets.project import read_selected
from test_desktop_research_workflow import isolated_settings
from test_research_case_persistence import pump
from test_v45_workspace import old_file, win


DEMO = Path(__file__).resolve().parents[1] / "docs/product/demo"
BATCH = DEMO / "literature/batch_manifest.json"
BIO = DEMO / "biolab/report_manifest.json"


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


def report_text(path):
    if path.suffix == ".docx":
        docx = pytest.importorskip("docx")
        return "\n".join(p.text for p in docx.Document(path).paragraphs)
    if path.suffix == ".xlsx":
        from openpyxl import load_workbook
        book = load_workbook(path)
        try:
            return "\n".join(str(cell.value) for sheet in book for row in sheet for cell in row)
        finally:
            book.close()
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("fmt", ["md", "docx", "xlsx", "html"])
def test_desktop_reports_distinguish_saved_draft_and_conflict(win, tmp_path, monkeypatch, fmt):
    if fmt == "docx":
        pytest.importorskip("docx")
    files = win.workspace.files
    source = old_file(tmp_path)
    assert files.open_path(source)
    digest = sha256(source.read_bytes()).hexdigest()
    for state in ("已保存版本", "版本冲突", "草稿"):
        if state == "版本冲突":
            source.write_bytes(source.read_bytes() + b"\n")
        if state == "草稿":
            files.view.notes.setPlainText("Unsaved text")
        dest = tmp_path / (state + "." + fmt)
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(dest), ""))
        assert files.export(fmt)
        text = report_text(dest)
        assert state in text and "交接核对" in text
        assert (digest in text) == (state == "已保存版本")
        assert str(tmp_path) not in text and source.name not in text
        assert files.dirty() == (state == "草稿")


def test_quote_links_require_the_exact_manifest_document_and_digest(tmp_path):
    from openpyxl import load_workbook
    summary = inspect_literature_evidence(BATCH)
    ctx = CaseContext(case_id="SYNTHETIC", material="合成演示")
    ctx.set_source("literature", case_record.external_source("literature", summary))
    q = summary.evidence[0]
    main = next(e for e in paper_entries(summary) if e.origin_id == q.document_id)
    other = [replace(main, manifest="1"*64), replace(main, origin_id="wrong-doc"),
             replace(main, digest="2"*64), Entry("pdf", "independent copy", main.digest)]
    merge(ctx, [*other, main])
    refs = quote_refs(q, traces(ctx))
    assert q.batch_manifest_sha256 == sha256(BATCH.read_bytes()).hexdigest()
    assert refs.startswith(main.ref + ", BATCH-") and all(e.ref not in refs for e in other)
    assert quote_refs(replace(q, batch_manifest_sha256=None), traces(ctx)) == "未匹配"
    sections = dict(report_sections(ctx, "5", [q]))
    assert sections["项目资料与证据索引"][-1].endswith(refs)
    dest = tmp_path / "quotes.xlsx"
    export_report(dest, "xlsx", ctx, "5", [q])
    book = load_workbook(dest)
    assert book["选定引文"]["A2"].value == refs
    book.close()
    for stale in (replace(q, batch_manifest_sha256="0"*64), replace(q, batch_id="different"),
                  replace(q, document_id="wrong-doc"), replace(q, source_content_sha256="2"*64)):
        with pytest.raises(ValueError, match="引文"):
            export_report(tmp_path / "bad.md", "md", ctx, "5", [stale])
    ctx.set_source("literature", None)
    with pytest.raises(ValueError, match="引文"):
        export_report(tmp_path / "bad.md", "md", ctx, "5", [q])
    assert not (tmp_path / "bad.md").exists()


def pdf_pair(tmp_path):
    a, b = tmp_path / "演示.pdf", tmp_path / "移交" / "演示.pdf"
    b.parent.mkdir()
    a.write_bytes(b"%PDF-1.4\nX\n%%EOF")
    b.write_bytes(b"%PDF-1.4\nY\n%%EOF")
    return a, b


def test_check_manifest_identity_locator_and_artifact_corruption(tmp_path):
    entries, errors = read_selected([BIO, BATCH])
    assert not errors
    bio, first, _ = entries
    assert compare_original(bio, BIO).matched and compare_original(first, BATCH).matched
    assert not compare_original(replace(first, origin_id="other"), BATCH).matched
    assert not compare_original(replace(first, locator="edited location"), BATCH).matched
    assert not compare_original(replace(first, manifest="0"*64), BATCH).matched
    assert not compare_original(replace(bio, digest="0"*64), BIO).matched
    assert not compare_original(first, BIO).matched
    clone = shutil.copytree(BIO.parent, tmp_path / "demo")
    assert compare_original(bio, clone / BIO.name).matched
    (clone / "report.xlsx").write_bytes(b"synthetic change")
    conflict = compare_original(bio, clone / BIO.name)
    assert conflict.outcome == "different" and not conflict.matched
    assert str(clone) not in conflict.detail()
    ctx = CaseContext()
    merge(ctx, entries)
    before = dict(ctx.library)
    with pytest.raises(ValueError, match="本批未写入"):
        merge(ctx, [Entry("pdf", "unrelated", "f"*64), replace(bio, locator="changed")])
    assert ctx.library == before


def test_batch_and_pdf_have_independent_checks_and_no_false_clear(tmp_path):
    original, other = pdf_pair(tmp_path)
    entry = local_pdf(original)
    paper = Entry("paper", "Synthetic", entry.digest, "doc-1", "a"*64)
    ctx = CaseContext(library={paper.ref: paper})
    result = compare_original(paper, original)
    ctx.source_checks[paper.ref] = {"PDF": result}
    row, = traces(ctx)
    assert row.pending and result.matched and "清单待复核" in row.status
    ctx.source_checks[paper.ref]["批次清单"] = replace(result, scope="批次清单")
    assert not traces(ctx)[0].pending
    wrong = compare_original(paper, other)
    ctx.source_checks[paper.ref]["PDF"] = wrong
    assert traces(ctx)[0].pending and "不一致" in traces(ctx)[0].status
    assert compare_original(paper, tmp_path / "missing.pdf").outcome == "unavailable"
    other.write_bytes(b"wrong header")
    assert compare_original(entry, other).outcome == "unavailable"
    assert wrong.observed not in ai_payload("复核", traces(ctx))
    assert wrong.when not in ai_payload("复核", traces(ctx))


def prepared(win, tmp_path):
    original, other = pdf_pair(tmp_path)
    pdf = replace(local_pdf(original), title="Edited", note="Existing note", tags="tag")
    ctx = CaseContext(case_id="SYNTHETIC", material="合成演示")
    merge(ctx, [pdf, *paper_entries(inspect_literature_evidence(BATCH))])
    path = tmp_path / "交接前.biocase.json"
    case_record.save_case(path, ctx, "5.0.0rc1")
    panel = win.research_workflow.project
    assert panel.case.files.open_path(path)
    win.workspace.show_tab(panel)
    QApplication.processEvents()
    assert panel.current().item == pdf
    return panel, path, original, other


def compare_click(panel, monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    assert panel.check_original.isEnabled()
    panel.check_original.click()
    pump(QApplication.instance(), lambda: panel.loader is None)


def record_click(panel, *, cancel=False):
    completed = []

    def type_record():
        editor = QApplication.activeModalWidget()
        try:
            buttons = editor.findChild(QDialogButtonBox)
            save = buttons.button(QDialogButtonBox.Save)
            assert not save.isEnabled()
            editor.findChild(QLineEdit).setText("QA-07")
            comment = editor.findChild(QPlainTextEdit)
            comment.setPlainText("x"*2000)
            assert not save.isEnabled()
            comment.setPlainText("请找回初版。")
            assert save.isEnabled()
            buttons.button(QDialogButtonBox.Cancel if cancel else QDialogButtonBox.Save).click()
            completed.append(True)
        finally:
            if editor.isVisible():
                editor.reject()

    QTimer.singleShot(0, type_record)
    panel.record_check.click()
    assert completed


def test_manual_note_cancel_reopen_filter_and_recheck(win, tmp_path, monkeypatch):
    panel, path, original, other = prepared(win, tmp_path)
    files = panel.case.files
    registered = panel.current().item
    before = path.read_bytes()
    assert not panel.record_check.isEnabled()
    compare_click(panel, monkeypatch, "")
    assert not panel.current().checks
    compare_click(panel, monkeypatch, other)
    assert panel.current().item == registered and "不一致" in panel.current().status
    assert not files.dirty() and len(panel.context.library) == 3
    assert "不一致" in panel.details.toPlainText() and str(tmp_path) not in panel.details.toPlainText()
    for query in ("哪些资料待复核？", "待复核"):
        assert len(answer(query, traces(panel.context), panel.context)[1]) == 3
    assert panel.record_check.isEnabled()
    record_click(panel, cancel=True)
    assert not files.dirty()
    record_click(panel)
    note = panel.current().item.note
    assert files.dirty() and note.startswith("Existing note")
    assert "QA-07" in note and "请找回初版" in note and "不一致" in note
    assert sha256(other.read_bytes()).hexdigest() in note
    assert "QA-07" not in ai_payload("复核", traces(panel.context))
    assert str(tmp_path) not in note and other.name not in note
    fork = tmp_path / "已记录.biocase.json"
    assert files._save_to(fork) and files.open_path(fork)
    assert path.read_bytes() == before
    assert json.loads(fork.read_bytes())["schema_version"] == "1.1"
    assert panel.current().item.note == note and not panel.record_check.isEnabled()
    assert panel.current().pending and not panel.context.source_checks
    panel.only_pending.setChecked(True)
    moved = tmp_path / "renamed.pdf"
    moved.write_bytes(original.read_bytes())
    compare_click(panel, monkeypatch, moved)
    assert panel.current().item.ref == registered.ref and not panel.current().pending
    assert panel.current().item.note == note and not files.dirty()
    panel.only_pending.setChecked(True)
    assert panel.table.rowCount() == 2
    assert all(row.pending for row in panel.rows.values())
    panel.only_pending.setChecked(False)
    panel.table.selectRow(0)
    compare_click(panel, monkeypatch, tmp_path / "moved-again.pdf")
    assert panel.current().pending and "读取失败" in panel.current().status
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    panel.remove()
    assert not panel.context.source_checks and registered.ref not in panel.context.library


@pytest.mark.parametrize("fmt", ["md", "docx", "xlsx", "html"])
def test_reports_surface_exceptions_and_reopen_demotes_checks(win, tmp_path, monkeypatch, fmt):
    if fmt == "docx":
        pytest.importorskip("docx")
    panel, path, _, other = prepared(win, tmp_path)
    compare_click(panel, monkeypatch, other)
    ref = panel.current().item.ref
    dest = tmp_path / ("report." + fmt)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(dest), ""))
    assert panel.case.files.export(fmt)
    text = report_text(dest)
    assert "异常 1 条" in text and ref in text and "PDF 不一致" in text
    assert sha256(other.read_bytes()).hexdigest() in text
    assert str(tmp_path) not in text and other.name not in text
    assert panel.case.files.open_path(path)
    sections = dict(report_sections(panel.context, "5"))
    assert "异常 0 条" in " ".join(sections["交接核对"])
    assert sha256(other.read_bytes()).hexdigest() not in str(sections)


@pytest.mark.parametrize("action", ["switch", "remove", "edit"])
def test_check_result_cannot_land_after_switch_or_replacement(win, tmp_path, monkeypatch, action):
    panel, _, original, _ = prepared(win, tmp_path)
    gate = Event()
    ref = panel.current().item.ref

    def paused(item, path):
        gate.wait(3)
        return compare_original(item, path)

    monkeypatch.setattr("desktop.widgets.project.compare_original", paused)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(original), ""))
    panel.check_original.click()
    try:
        assert panel.loader and not panel.add.isEnabled()
        if action == "switch":
            panel.case.files.new_case()
        elif action == "remove":
            monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
            panel.remove()
        else:
            panel.context.library[ref] = replace(panel.current().item, title="New title")
            panel.case.files.refresh()
    finally:
        gate.set()
    assert QThreadPool.globalInstance().waitForDone(4500)
    pump(QApplication.instance(), lambda: panel.loader is None)
    assert panel.add.isEnabled() and not panel.context.source_checks
    assert not panel.record_check.isEnabled()


def test_practice_case_report_and_actual_pdf_copies_match(win, tmp_path, monkeypatch):
    folder = DEMO.parent / "handoff"
    # Use a copy, never change the packaged fixture when trying the UI.
    root = shutil.copytree(folder, tmp_path / "交接练习")
    case = root / "交接练习.biocase.json"
    digest = sha256(case.read_bytes()).hexdigest()
    assert digest in (root / "交接报告.md").read_text(encoding="utf8")
    assert digest[:12] in (root / "先读我.txt").read_text(encoding="utf-8-sig")
    panel = win.research_workflow.project
    assert panel.case.files.open_path(case)
    win.workspace.show_tab(panel)
    QApplication.processEvents()
    assert panel.current().pending and len(panel.rows) == 1
    assert digest[:12] in panel.version_label.text()
    compare_click(panel, monkeypatch, root / "副本甲/附件01.pdf")
    assert panel.current().checks[-1].outcome == "different"
    record_click(panel)
    compare_click(panel, monkeypatch, root / "副本乙/组会材料.pdf")
    assert panel.current().checks[-1].matched
    assert "QA-07" in panel.current().item.note and len(panel.rows) == 1
    assert sha256(case.read_bytes()).hexdigest() == digest
