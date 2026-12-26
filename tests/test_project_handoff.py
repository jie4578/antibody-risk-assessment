"""Synthetic local handoff, revision conflicts, file checks and report provenance."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import pytest
from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QFileDialog, QMessageBox

from desktop.integrations import case_record
from desktop.integrations.adapters import inspect_literature_evidence
from desktop.integrations.case_context import CaseContext
from desktop.integrations.case_report import export_report, report_sections
from desktop.integrations.project_index import Entry, merge, paper_entries, traces
from desktop.integrations.project_reports import quote_refs
from test_desktop_research_workflow import isolated_settings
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
