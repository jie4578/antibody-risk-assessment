"""Project archive and source-bound Q&A for the existing research workflow."""
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPlainTextEdit, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from desktop.integrations.adapters import inspect_biolab, inspect_literature_evidence
from desktop.integrations.project_index import (
    KINDS, ai_payload, answer, biolab_entry, classify, describe, local_pdf, merge,
    paper_entries, traces,
)
from desktop.integrations.source_check import compare_original
from desktop.settings import build_backend
from desktop.workers import Worker


def read_selected(paths):
    entries, errors = [], []
    for path in paths:
        path = Path(path)
        try:
            if path.name in {"report_manifest.json", "run_manifest.json"}:
                entries.append(biolab_entry(inspect_biolab(path)))
            elif path.name == "batch_manifest.json":
                batch = inspect_literature_evidence(path)
                items = list(paper_entries(batch))
                if len(items) < len(batch.documents):
                    errors.append("部分文献缺少文件摘要，未收录")
                entries.extend(items)
            else:
                entries.append(local_pdf(path))
        except (OSError, ValueError) as exc:
            errors.append(f"{path.name} · {str(exc)[:100]}")
    return entries, errors


def ask_model(config, payload):
    return classify(payload, build_backend(config))


def button(row, text, callback):
    widget = QPushButton(text)
    widget.clicked.connect(callback)
    row.addWidget(widget)
    return widget


def reader():
    widget = QPlainTextEdit()
    widget.setReadOnly(True)
    return widget


class ProjectPanel(QWidget):
    def __init__(self, flow):
        super().__init__()
        self.flow = flow
        self.case = flow.case
        self.config = lambda: None
        self.context = self.case.context
        self.loader = self.request = self.comparing = None
        self.rows = {}
        self.selected_refs = []
        layout = QVBoxLayout(self)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.add = button(actions, "导入 PDF 或清单", self.choose)
        self.add.setObjectName("primary")
        self.add.setToolTip("选择 PDF，或 BioLab 的 run_manifest.json、report_manifest.json 及文献 batch_manifest.json。每批上限 50 个文件。")
        button(actions, "收录当前成果", self.collect)
        button(actions, "编辑条目", self.edit)
        button(actions, "移出资料库", self.remove)
        actions.addStretch()
        for kind, name in (("docx", "Word"), ("xlsx", "Excel"), ("html", "组会演示")):
            button(actions, name, lambda checked=False, k=kind: self.case.files.export(k))
        self.notice = QLabel("导入用于新增登记。核对已有资料时，选中一行再点“核对原件”。保存案例不复制原件。")
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setAccessibleName("项目资料导入状态")
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("按题名、编号、标签、DOI、页码或笔记查找")
        self.category = QComboBox()
        self.category.addItem("全部资料", "")
        for k, text in KINDS.items():
            self.category.addItem(text, k)
        self.count = QLabel()
        self.only_pending = QCheckBox("仅待复核")
        filters.addWidget(self.search, 1)
        filters.addWidget(self.category)
        filters.addWidget(self.only_pending)
        filters.addWidget(self.count)
        layout.addLayout(filters)
        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["类别", "题名 / 成果", "来源状态"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 97)
        self.table.setColumnWidth(2, 178)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setAccessibleName("项目资料库")
        side = QWidget()
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        self.version_label = QLabel()
        self.version_label.setTextFormat(Qt.PlainText)
        self.version_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        column.addWidget(self.version_label)
        review = QHBoxLayout()
        self.check_original = button(review, "核对原件…", self.check_selected)
        self.check_original.setObjectName("primary")
        self.record_check = button(review, "记入笔记…", self.record_selected)
        self.record_check.setToolTip("手动记录本条最近一次核对的结果、复核人和处理说明。保存案例后保留。")
        column.addLayout(review)
        self.details = reader()
        self.details.setPlaceholderText("选择一条资料，查看编号、SHA256、定位与人工笔记。")
        split.addWidget(self.table)
        column.addWidget(self.details, 1)
        split.addWidget(side)
        split.setSizes([640, 340])
        layout.addWidget(split, 1)
        self.table.itemSelectionChanged.connect(self.detail)
        self.table.cellDoubleClicked.connect(self.edit)
        self.category.currentIndexChanged.connect(self.refresh)
        self.only_pending.toggled.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        self.build_questions()
        self.case.files.state_changed.connect(self.changed)
        self.refresh()

    def build_questions(self):
        self.questions = QWidget()
        layout = QVBoxLayout(self.questions)
        layout.addWidget(QLabel("按项目索引回答，点击右侧编号回看来源。AI 可协助筛选题名和标签，不生成实验结论。"))
        examples = QHBoxLayout()
        for question in ("项目有哪些资料？", "哪些资料待复核？", "有哪些 BioLab 成果？", "收录了哪些文献？"):
            button(examples, question, lambda checked=False, q=question: self.example(q))
        examples.addStretch()
        layout.addLayout(examples)
        form = QHBoxLayout()
        self.question = QLineEdit()
        self.question.setMaxLength(500)
        self.question.setPlaceholderText('输入问题，或用引号检索关键词，如 “综述”')
        form.addWidget(self.question, 1)
        button(form, "本地问答", self.ask).setObjectName("primary")
        self.ai = button(form, "AI 筛选…", self.ask_ai)
        layout.addLayout(form)
        self.question.returnPressed.connect(self.ask)
        self.question.textChanged.connect(self.invalidate_answer)
        self.qa_notice = QLabel("本地问答不联网。调用 AI 前会显示待发送内容。")
        self.qa_notice.setWordWrap(True)
        self.qa_notice.setTextFormat(Qt.PlainText)
        layout.addWidget(self.qa_notice)
        split = QSplitter(Qt.Horizontal)
        self.response = reader()
        self.response.setStyleSheet("QPlainTextEdit {padding: 12px; font-size: 14px;}")
        self.response.setPlaceholderText("先收录资料，或打开已有项目。按回车进行本地检索。")
        self.links = QListWidget()
        self.links.setObjectName("sourceLinks")
        self.links.setAccessibleName("点击来源编号回看证据")
        self.links.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.links.setTextElideMode(Qt.ElideRight)
        self.links.setStyleSheet("""
            #sourceLinks::item {padding: 10px 6px; border-bottom: 1px solid #e4ebf2;}
            #sourceLinks::item:hover {background: #e2f4f2; color: #0b5354;}
        """)
        self.links.itemClicked.connect(self.follow)
        self.links.itemActivated.connect(self.follow)
        split.addWidget(self.response)
        split.addWidget(self.links)
        split.setSizes([650, 300])
        layout.addWidget(split, 1)

    def changed(self, *_):
        if self.context is not self.case.context:
            self.context = self.case.context
            if self.loader:
                self.loader.cancel()
                self.loader = None
            self.comparing = None
            self.add.setEnabled(True)
            self.only_pending.setChecked(False)
            self.search.clear()
            self.category.setCurrentIndex(0)
            self.question.clear()
            self.rows.clear()
            self.table.setRowCount(0)
            self.details.clear()
            self.notice.setText("历史资料需要重新核对。选一行，点“核对原件”选择本机副本。需要交接时请记入笔记并保存案例。")
        self.invalidate_answer()
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def current(self):
        item = self.table.item(self.table.currentRow(), 0)
        return self.rows.get(item.data(Qt.UserRole)) if item else None

    def refresh(self, *_):
        selected = self.current()
        query = self.search.text().strip().casefold()
        kind = self.category.currentData()
        items = traces(self.context)
        self.only_pending.setText(f"仅待复核 ({sum(r.pending for r in items)})")
        digest = self.context.file_sha256
        self.version_label.setText(("上次案例版本  " + digest[:12]) if digest else "尚未保存案例")
        self.version_label.setToolTip("案例文件 SHA256  " + digest if digest else "请先保存案例以核对版本")
        self.rows = {r.item.ref: r for r in items if (not kind or r.item.kind == kind)
                     and (not self.only_pending.isChecked() or r.pending)
                     and (not query or query in r.search_text())}
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.rows))
        active = 0
        for i, (ref, row) in enumerate(self.rows.items()):
            if selected and selected.item.ref == ref:
                active = i
            for j, value in enumerate((KINDS[row.item.kind], row.item.title, row.status)):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.UserRole, ref)
                if j == 2 and row.checks:
                    cell.setToolTip("\n".join(c.detail() for c in row.checks))
                    cell.setForeground(QColor("#975112" if row.pending else "#006758"))
                self.table.setItem(i, j, cell)
        if self.rows:
            self.table.selectRow(active)
        self.count.setText(f"显示 {len(self.rows)} / {len(items)} 条")
        self.detail()

    def detail(self):
        row = self.current()
        can_check = bool(row and row.stored and self.loader is None)
        self.check_original.setEnabled(can_check)
        self.record_check.setEnabled(bool(can_check and row.checks))
        self.check_original.setToolTip("选择一份文件，仅核对当前条目，不改登记。清单将只读检查所在结果目录。"
                                      if row and row.stored else "请选择已收录条目。当前案例来源请回对应页面重新接入。")
        text = describe(row) if row else ""
        if row:
            if row.stored:
                text += "\n\n已收录 · 可编辑题名与笔记"
                if row.item.kind == "paper":
                    text += "\n可分别选择批次清单和 PDF 核对本条资料。"
            else:
                page = {"batch": "论文与证据", "bio": "实验结果", "sequence": "案例概览"}
                text += f"\n\n案例来源 · 请到“{page[row.item.kind]}”页重新接入。"
            matches = [r.item.ref for r in traces(self.context)
                       if r.item.digest == row.item.digest and r.item.ref != row.item.ref]
            if matches:
                text += "\n相同文件指纹  " + "、".join(matches)
        self.details.setPlainText(text)

    def choose(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "选择 PDF、BioLab 或文献清单（只读检查清单所在结果目录）",
            "", "项目资料 (*.pdf run_manifest.json report_manifest.json batch_manifest.json)")
        if paths:
            self.start_read(paths)

    def start_read(self, paths):
        if len(paths) > 50 or self.loader:
            self.notice.setText("每批限 50 个文件，请等当前任务完成。")
            return
        self.notice.setText("正在只读检查所选资料…")
        self.start_worker(Worker(read_selected, tuple(paths)))

    def check_selected(self):
        item = self.editable()
        if self.loader or not item:
            return
        filters = {"pdf": "PDF (*.pdf)", "bio": "BioLab 清单 (run_manifest.json report_manifest.json)",
                   "paper": "文献原件或批次清单 (*.pdf batch_manifest.json)"}
        text = "核对 " + item.ref + "（只读，选择清单时会检查同目录产物）"
        path, _ = QFileDialog.getOpenFileName(self, text, "", filters[item.kind])
        if not path or self.context.library.get(item.ref) is not item or self.loader:
            return
        self.comparing = item
        self.notice.setText("正在核对 " + item.ref + "，不会新增或替换登记。")
        self.start_worker(Worker(compare_original, item, path))

    def start_worker(self, worker):
        self.loader = worker
        self.add.setEnabled(False)
        self.detail()
        self.loader.signals.finished.connect(self.received)
        self.loader.signals.error.connect(self.read_failed)
        QThreadPool.globalInstance().start(self.loader)

    @Slot(object)
    def received(self, result):
        if self.loader is None or self.sender() is not self.loader.signals:
            return
        self.loader = None
        self.add.setEnabled(True)
        item, self.comparing = self.comparing, None
        if item is None:
            self.accept_entries(*result)
        elif self.context.library.get(item.ref) is not item:
            self.notice.setText("核对期间条目已变化，已忽略这次结果。请重新选择。")
        else:
            checks = self.context.source_checks.setdefault(item.ref, {})
            checks.pop(result.scope, None)
            checks[result.scope] = result
            if self.current() and self.current().item is item and self.only_pending.isChecked():
                if not next(r for r in traces(self.context) if r.item.ref == item.ref).pending:
                    self.only_pending.setChecked(False)
            self.case.files.refresh()
            self.notice.setText(f"{item.ref} · {result.status}。{result.reason} 核对结果随报告导出。需随案例保留请记入笔记。")
        self.detail()

    @Slot(str)
    def read_failed(self, _):
        if self.loader is not None and self.sender() is self.loader.signals:
            self.loader = self.comparing = None
            self.add.setEnabled(True)
            self.detail()
            self.notice.setText("读取失败，原资料仍然保留。")

    def collect(self):
        entries = []
        try:
            if self.flow.biolab.summary:
                entries.append(biolab_entry(self.flow.biolab.summary))
            if self.flow.literature.summary:
                entries.extend(paper_entries(self.flow.literature.summary))
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        if not entries:
            self.notice.setText("请先在“实验结果”或“论文与证据”页接入结果，或直接选择清单。")
            return
        self.accept_entries(entries, [])

    def accept_entries(self, entries, errors):
        try:
            count = merge(self.context, entries)
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        if entries:
            self.search.clear()
            self.category.setCurrentIndex(0)
            self.only_pending.setChecked(False)
            self.case.files.refresh()
            self.refresh()
        text = f"新增 {count} 条，重复登记 {len(entries)-count} 条。请保存案例。核对版本请使用“核对原件”。"
        if errors:
            text += f"  {len(errors)} 条提示，首条为 " + errors[0][:160]
        self.notice.setText(text)

    def editable(self):
        row = self.current()
        if not row or not row.stored:
            self.notice.setText("请选择已收录条目。案例来源由相应页面管理，可先点“收录当前成果”。")
            return None
        return row.item

    def record_selected(self):
        row = self.current()
        if not row or not row.checks or self.loader:
            return
        item, check = row.item, row.checks[-1]
        dialog = QDialog(self)
        dialog.setWindowTitle("记入人工笔记 · " + item.ref)
        dialog.resize(510, 330)
        form = QFormLayout(dialog)
        summary = QLabel(check.detail())
        summary.setTextFormat(Qt.PlainText)
        summary.setWordWrap(True)
        summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        form.addRow(summary)
        reviewer = QLineEdit()
        reviewer.setMaxLength(60)
        reviewer.setPlaceholderText("可填写代号")
        form.addRow("复核人", reviewer)
        comment = QPlainTextEdit()
        comment.setPlaceholderText("请说明你核对了什么、仍存的疑点或交给下一位同事的事项。")
        form.addRow("处理说明", comment)
        hint = QLabel()
        hint.setWordWrap(True)
        form.addRow(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        save = buttons.button(QDialogButtonBox.Save)
        save.setText("记入笔记")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        form.addRow(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        def note():
            body = (f"【人工复核 · {reviewer.text().strip()}】\n{check.detail()}\n"
                    f"处理说明  {comment.toPlainText().strip()}")
            return item.note + ("\n\n" if item.note else "") + body

        def validate():
            length = len(note())
            ready = reviewer.text().strip() and comment.toPlainText().strip() and length <= 2000
            save.setEnabled(bool(ready))
            hint.setText(f"合计 {length} / 2000 字。请填写复核人和处理说明。"
                         "人工笔记可编辑，会随案例和 Word、Excel、Markdown 导出。"
                         if length <= 2000 else "笔记将超过 2000 字，请缩短说明或先整理已有笔记。")

        reviewer.textChanged.connect(validate)
        comment.textChanged.connect(validate)
        validate()
        accepted = dialog.exec() and save.isEnabled()
        dialog.deleteLater()
        if accepted:
            if (self.context.library.get(item.ref) is not item
                    or self.context.source_checks.get(item.ref, {}).get(check.scope) is not check):
                self.notice.setText("资料或核对结果已变化，请重新确认。")
                return
            try:
                updated = replace(item, note=note()).checked()
            except ValueError:
                self.notice.setText("笔记含无效字符或过长，已有内容保持不变。")
                return
            self.context.library[item.ref] = updated
            self.case.files.refresh()
            self.notice.setText("已追加人工笔记。按 Ctrl+Shift+S 另存交接副本，重开后请重新核对原件。")

    def edit(self, *_):
        item = self.editable()
        if not item:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("编辑项目资料 · 原文件保持不变")
        dialog.resize(520, 340)
        form = QFormLayout(dialog)
        fields = {}
        for key, label, limit in (("title", "题名", 500), ("doi", "DOI", 300), ("tags", "标签", 300)):
            field = QLineEdit(getattr(item, key))
            field.setMaxLength(limit)
            form.addRow(label, field)
            fields[key] = field
        note = QPlainTextEdit()
        note.setPlainText(item.note)
        note.setPlaceholderText("最多 2,000 字。笔记将随案例和 Word、Excel 报告保存。")
        form.addRow("人工笔记", note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        accepted = dialog.exec()
        dialog.deleteLater()
        if accepted:
            try:
                updated = replace(item, note=note.toPlainText(),
                                  **{k: field.text().strip() for k, field in fields.items()}).checked()
            except ValueError:
                self.notice.setText("请填写题名并将笔记限制在 2,000 字内。")
                return
            self.context.library[item.ref] = updated
            self.case.files.refresh()
            self.notice.setText("条目已修改。保存案例后保留修改。")

    def remove(self):
        item = self.editable()
        if item and QMessageBox.question(self, "移出资料库", "仅移除索引和笔记，原文件与当前接入保持不变。",
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            del self.context.library[item.ref]
            self.context.checked_refs.discard(item.ref)
            self.context.source_checks.pop(item.ref, None)
            self.case.files.refresh()

    def example(self, question):
        self.question.setText(question)
        self.ask()

    def invalidate_answer(self, *_):
        if self.request:
            self.request.cancel()
            self.request = None
        self.ai.setEnabled(True)
        self.links.clear()
        self.response.clear()
        self.selected_refs = []
        self.qa_notice.setText("项目或问题变更后需重新提问。本地问答不联网。")

    def ask(self, *_):
        self.invalidate_answer()
        self.display_answer()

    def display_answer(self, intent=None, refs=()):
        try:
            result, rows = answer(self.question.text(), traces(self.context), self.context, intent, refs)
        except ValueError as exc:
            self.qa_notice.setText(str(exc))
            return
        self.response.setPlainText(result)
        self.links.clear()
        self.selected_refs = [r.item.ref for r in rows]
        for row in rows:
            self.links.addItem(row.item.ref + "  ·  " + KINDS[row.item.kind] + "\n" + row.item.title[:80])
        self.qa_notice.setText("AI 选择索引，本地展示记录。请逐条核对来源。" if intent else
                               "本地检索结果 · 历史记录和人工笔记仅供核对。")

    def follow(self, item):
        ref = self.selected_refs[self.links.row(item)]
        self.only_pending.setChecked(False)
        self.category.setCurrentIndex(0)
        self.search.setText(ref)
        self.flow.tabs.setCurrentWidget(self)

    def ask_ai(self):
        config = self.config()
        if not config or config.provider in ("", "mock"):
            self.qa_notice.setText("请先在设置中选择 AI 服务，或使用本地问答。")
            return
        rows = traces(self.context)
        if not self.question.text().strip() or not rows:
            self.qa_notice.setText("请先收录资料并填写问题。")
            return
        active = self.context
        payload = ai_payload(self.question.text(), rows)
        box = QMessageBox(self)
        box.setWindowTitle("确认本次 AI 请求")
        box.setTextFormat(Qt.PlainText)
        box.setText(f"将向 {config.provider}（{config.base_url or '服务默认地址'}）发送问题及前 60 条索引的编号、类别、题名、标签和状态。"
                    "可能产生费用。请展开详情核对，不要发送敏感资料。")
        box.setDetailedText(payload)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        if box.exec() != QMessageBox.Yes:
            return
        if active is not self.context or payload != ai_payload(self.question.text(), traces(self.context)):
            self.qa_notice.setText("索引已变化，请重新确认。")
            return
        self.invalidate_answer()
        self.ai.setEnabled(False)
        self.qa_notice.setText("正在筛选项目资料…")
        self.request = Worker(ask_model, config, payload, secrets=[config.api_key])
        self.request.signals.finished.connect(self.answered)
        self.request.signals.error.connect(self.failed)
        QThreadPool.globalInstance().start(self.request)

    @Slot(object)
    def answered(self, value):
        if self.request and self.sender() is self.request.signals:
            self.request = None
            self.ai.setEnabled(True)
            self.display_answer(*value)

    @Slot(str)
    def failed(self, _):
        if self.request and self.sender() is self.request.signals:
            self.invalidate_answer()
            self.qa_notice.setText("AI 服务不可用或返回了无效编号，请改用本地问答。")
