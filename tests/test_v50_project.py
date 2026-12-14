"""Offline project archive, provenance, AI boundary and export checks."""
from dataclasses import replace
from pathlib import Path
from hashlib import sha256
import json

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from desktop.integrations import case_record
from desktop.integrations.adapters import inspect_literature_evidence
from desktop.integrations.case_context import CaseContext
from desktop.integrations.case_report import export_report
from desktop.integrations.project_index import (
    ai_payload, answer, classify, local_pdf, merge, paper_entries, traces,
)
from desktop.widgets.project import read_selected
from test_desktop_research_workflow import isolated_settings
from test_research_case_persistence import pump
from test_v45_workspace import win

DEMO = Path(__file__).resolve().parents[1] / "docs/product/demo"
BATCH = DEMO / "literature/batch_manifest.json"
BIO = DEMO / "biolab/report_manifest.json"


def sample():
    return CaseContext(case_id="SYNTHETIC", material="合成演示", topic="Example")


def pdf(tmp_path):
    path = tmp_path / "test.pdf"
    path.write_bytes(b"%PDF-1.4\nsynthetic header only\n%%EOF")
    return path


def test_archive_roundtrip_and_duplicate_metadata(tmp_path):
    case = sample()
    assert case_record.document(case, "4.5.0rc1")["schema_version"] == "1.0"
    path = pdf(tmp_path)
    item = local_pdf(path)
    assert item.digest == sha256(path.read_bytes()).hexdigest()
    assert merge(case, [replace(item, title="Edited", tags="tag", note="private")]) == 1
    assert not merge(case, [item])
    saved = tmp_path / "case.biocase.json"
    assert case_record.save_case(saved, case, "5.0.0rc1")["schema_version"] == "1.1"
    path.unlink()
    loaded = case_record.load_case(saved)
    assert loaded.library[item.ref].title == "Edited"
    assert loaded.library[item.ref].tags == "tag"
    assert not loaded.checked_refs and "待复核" in traces(loaded)[0].status
    assert str(tmp_path) not in saved.read_text(encoding="utf8")
    merge(loaded, [item])
    assert "本次" in traces(loaded)[0].status


@pytest.mark.parametrize("corrupt", ["kind", "digest", "unknown", "dupe", "version"])
def test_reject_forged_index_fields(corrupt, tmp_path):
    case = sample()
    merge(case, [local_pdf(pdf(tmp_path))])
    data = case_record.document(case, "5.0.0rc1")
    if corrupt == "version":
        data["schema_version"] = "1.0"
    elif corrupt == "dupe":
        data["library"] *= 2
    else:
        data["library"][0][corrupt] = "invalid"
    with pytest.raises(ValueError):
        case_record.restore(data)


def test_manifests_and_failed_pdf_do_not_mix(tmp_path):
    bad = tmp_path / "oops.pdf"
    bad.write_bytes(b"not a pdf")
    entries, errors = read_selected([BIO, bad, BATCH])
    assert len(entries) == 3 and len(errors) == 1
    assert sum(e.kind == "paper" for e in entries) == 2
    assert any("p." in e.locator for e in entries)
    assert all(e.manifest for e in entries)
    assert entries[0].manifest == sha256(BIO.read_bytes()).hexdigest()


def test_only_explicit_exact_sidecar_and_digest(tmp_path):
    from desktop.integrations.adapters import _result_artifact
    from desktop.integrations.common import ResultDirectory
    name = "report.xlsx.inspect.ndjson"
    data = b'{"synthetic":true}'
    (tmp_path / name).write_bytes(data)
    manifest = tmp_path / "report_manifest.json"
    manifest.write_text("{}", encoding="utf8")
    d = ResultDirectory(manifest)
    result = _result_artifact(d, name, "report.xlsx.inspect", sha256(data).hexdigest(), len(data))
    assert result.hash_status == "CONTENT_HASH_MATCH"
    for file, role, digest in [(name, "report", "0"*64), ("other.ndjson", "report.xlsx.inspect", "0"*64),
                               (name, "report.xlsx.inspect", "0"*64)]:
        with pytest.raises(ValueError):
            _result_artifact(d, file, role, digest, len(data))


def test_model_can_only_route_to_visible_records(tmp_path):
    case = sample()
    item = replace(local_pdf(pdf(tmp_path)), note="NEVER_SENT", tags="综述")
    merge(case, [item])
    rows = traces(case)
    payload = ai_payload("哪些是综述", rows)
    assert "NEVER_SENT" not in payload and item.digest not in payload
    class Model:
        ref = item.ref
        def complete(self, prompt, system_prompt=None):
            assert prompt == payload
            return json.dumps({"intent": "search", "refs": [self.ref]})
    model = Model()
    text, selected = answer("哪些是综述", rows, case, *classify(payload, model))
    assert item.ref in text and selected == rows
    model.ref = "INVENTED"
    with pytest.raises(ValueError):
        classify(payload, model)
    assert not answer("“does-not-exist”", rows, case)[1]


def test_multiformat_reference_integrity_and_literal_cells(tmp_path):
    case = sample()
    summary = inspect_literature_evidence(BATCH)
    entry = replace(local_pdf(pdf(tmp_path)), title="=2+3", tags="<script>alert(1)</script>",
                    note="Keep D:/excluded/private/file.txt out")
    merge(case, [entry, *paper_entries(summary)])
    case.set_source("literature", case_record.external_source("literature", summary))
    quotes = summary.evidence[:1]
    for fmt in ("xlsx", "html", "md"):
        export_report(tmp_path / ("test." + fmt), fmt, case, "5.0.0rc1", quotes)
    book = load_workbook(tmp_path / "test.xlsx")
    assert book.sheetnames == ["项目概览", "证据索引", "选定引文"]
    evidence = book["证据索引"]
    assert evidence["C2"].value == "=2+3" and evidence["C2"].data_type == "s"
    assert "excluded" not in evidence["K2"].value
    assert book["选定引文"].max_row == 2
    assert "PAPER-" in book["选定引文"]["A2"].value
    assert all(c.data_type != "f" for sheet in book for row in sheet for c in row)
    book.close()
    html = (tmp_path / "test.html").read_text(encoding="utf8")
    md = (tmp_path / "test.md").read_text(encoding="utf8")
    for ref in case.library:
        assert ref in html and ref in md
    assert "<script>" not in html and "default-src 'none'" in html and "excluded" not in md


def test_archive_ui_background_reads_and_navigation(win, qt_application, tmp_path):
    project = win.research_workflow.project
    QTest.keyClick(win, Qt.Key_L, Qt.ControlModifier)
    assert project.isVisible()
    project.start_read([BIO, BATCH, pdf(tmp_path)])
    pump(qt_application, lambda: project.loader is None)
    assert project.table.rowCount() == 4 and project.case.files.dirty()
    QTest.keyClick(win, Qt.Key_J, Qt.ControlModifier)
    assert project.questions.isVisible()
    project.example("有哪些 BioLab 成果？")
    assert project.links.count() == 1
    project.follow(project.links.item(0))
    assert project.table.rowCount() == 1 and "BIO-" in project.details.toPlainText()
    project.case.files._activate(sample(), None)
    assert not project.context.library and project.response.toPlainText() == ""
    assert project.links.count() == 0 and not project.search.text()


def test_ai_request_cancel_and_outdated_response(win, monkeypatch, qt_application, tmp_path):
    from desktop.settings import RuntimeLLMConfig
    from threading import Event
    from PySide6.QtCore import QThreadPool
    project = win.research_workflow.project
    win.workspace.show_tab(project.questions)
    project.config = lambda: RuntimeLLMConfig(provider="ollama")
    project.accept_entries([local_pdf(pdf(tmp_path))], [])
    project.question.setText("文献有哪些")
    gate = Event()
    monkeypatch.setattr("desktop.widgets.project.ask_model", lambda *args: (gate.wait(2) and ("papers", [])))
    monkeypatch.setattr(QMessageBox, "exec", lambda *a: QMessageBox.Cancel)
    project.ask_ai()
    assert project.request is None
    monkeypatch.setattr(QMessageBox, "exec", lambda *a: QMessageBox.Yes)
    project.ask_ai()
    assert project.request
    project.case.files._activate(sample(), None)
    gate.set()
    assert QThreadPool.globalInstance().waitForDone(4000)
    qt_application.processEvents()
    assert project.request is None and not project.response.toPlainText()
