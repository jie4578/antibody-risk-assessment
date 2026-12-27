from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from PySide6.QtCore import QThreadPool, Signal, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFileDialog, QFrame, QTabWidget, QScrollArea, QSizePolicy, QAbstractItemView, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QPlainTextEdit

from antibody_bio import analyze_antibody_structure, assess_paired_v3
from core import analyze_sequence, normalize_sequence, validate_sequence
from scoring import compute_risk_score
from desktop.bio_v3_adapter import (
    build_v3_case_snapshot,
    category_zh,
    exposure_zh,
    flag_badge_zh,
    format_biophysics_summary,
    format_segmentation_line,
    format_structure_summary,
    run_v3_single_or_paired,
    severity_zh,
)
from desktop.integrations.case_context import CaseSource
from desktop.literature_context import single_risk_context
from desktop.ml_adapter import DesktopMLService, STATUS_READY, status_code, status_message
from desktop.ml_metadata import BENCHMARK_ID, BENCHMARK_SCOPE, DEVELOPABILITY_MODEL_ID, ESM_MODEL_NAME, ESM_MODEL_REVISION, HIC_MODEL_ID, LIMITATION, LOCAL_INFERENCE_NOTICE, NO_CATEGORICAL_DECISION_NOTICE, RESEARCH_SUPPORT_NOTICE, evidence_text
from desktop.research_summary import build_research_summary
from desktop.research_copilot import (
    ResearchCopilotContext,
    ResearchCopilotResponse,
    ResearchCopilotSession,
    build_copilot_context,
)
from desktop.settings import RuntimeLLMConfig, build_backend
from desktop.workers import Worker, sanitize_error
from desktop.zh_cn import display_value, evidence_zh, model_details_zh, notice_zh, privacy_zh, render_summary_zh


class SingleAnalysisPage(QWidget):
    case_sequence_invalidated = Signal()

    def __init__(self, parent=None, open_mutation=None, open_literature=None, ml_service=None, research_state_getter=None, config_getter=None):
        super().__init__(parent)
        self._open_mutation = open_mutation
        self._open_literature = open_literature
        self._ml_service = ml_service or DesktopMLService()
        self._ml_pool = QThreadPool.globalInstance()
        self._ml_worker = None
        self._ml_generation = 0
        self._ml_snapshot = None
        self._last_ml_status = {}
        self.ml_provenance = None
        self._analysis_ready = False
        self._analysis_result = None
        self._case_source = None
        self._rule_score = None
        self._ml_result = None
        self._research_state_getter = research_state_getter
        self._config_getter = config_getter
        self._research_summary = None
        self._copilot_context = None
        self._copilot_session = None
        self._copilot_worker = None
        self._copilot_generation = 0
        self._copilot_historical = False
        self._literature_evidence = []
        self.antibody_id = QLineEdit()
        self.sequence = QPlainTextEdit()
        self.sequence.setPlaceholderText("粘贴用于单链规则扫描的序列（配对 ML 时此框视为 VH）")
        self.sequence.setMaximumHeight(74)
        self.vh_sequence = self.sequence
        self.vl_sequence = QPlainTextEdit()
        self.vl_sequence.setPlaceholderText("粘贴 VL 氨基酸序列（实验性 ML 估计需要 VH + VL）")
        self.vl_sequence.setMaximumHeight(74)
        self.length = QLabel("-")
        self.score = QLabel("-")
        self.level = QLabel("-")
        self.message = QLabel()
        self.analyze_button = QPushButton("分析")
        self.clear_button = QPushButton("清空")
        self.send_mutation_button = QPushButton("发送至突变工作区")
        self.find_literature_button = QPushButton("查找文献")
        self.find_literature_button.setEnabled(False)
        self._build_v3_section()
        self._build_ml_section()
        self.analyze_button.clicked.connect(self.analyze)
        self.clear_button.clicked.connect(self.clear)
        self.send_mutation_button.clicked.connect(self.send_to_mutation)
        self.find_literature_button.clicked.connect(self.find_literature)
        self.ml_run_button.clicked.connect(self.run_ml_estimates)
        self.ml_details_button.clicked.connect(lambda: self.ml_details.setVisible(not self.ml_details.isVisible()))
        self._build_summary_section()
        self.sequence.textChanged.connect(self._input_changed)
        self.vl_sequence.textChanged.connect(self._input_changed)
        self.antibody_id.textChanged.connect(self._mark_summary_stale)
        self.antibody_id.textChanged.connect(self._invalidate_case_sequence)
        form = QFormLayout(); form.addRow("抗体 ID", self.antibody_id); form.addRow("VH 序列", self.sequence); form.addRow("VL 序列", self.vl_sequence)
        buttons = QHBoxLayout(); buttons.addWidget(self.analyze_button); buttons.addWidget(self.clear_button); buttons.addWidget(self.send_mutation_button); buttons.addWidget(self.find_literature_button); buttons.addStretch()
        metrics = QFrame()
        metrics.setObjectName("metrics")
        strip = QHBoxLayout(metrics)
        strip.setContentsMargins(14, 7, 14, 7)
        for text, value in (("序列长度", self.length), ("规则计算分数", self.score), ("规则风险等级", self.level)):
            value.setProperty("metric", True)
            strip.addWidget(QLabel(text))
            strip.addWidget(value)
            strip.addStretch()
        self.table = QTableWidget(0, 4); self.table.setHorizontalHeaderLabels(["位置", "基序", "类别", "区域"])
        self.table.itemSelectionChanged.connect(self._risk_selected)
        self.rule_scope_notice = QLabel("基线规则只扫描第一个序列输入框，按固定序列位置计算。第二个输入框中的 VL 不计入基线分数。下方“抗体生信分析 v3”单独展示 VH 和可选 VL 的分析结果。")
        self.rule_scope_notice.setWordWrap(True)
        self.rule_scope_notice.setObjectName("scopeNote")
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.result_tabs = QTabWidget()
        for page, label in ((self.table, "规则结果"), (self.v3_section, "扩展分析"),
                            (self.ml_section, "模型估计"), (self.summary_section, "科研摘要"),
                            (self.copilot_section, "AI 解读")):
            if page is not self.table:
                panel = QScrollArea()
                panel.setWidgetResizable(True)
                panel.setFrameShape(QFrame.NoFrame)
                panel.setWidget(page)
                page = panel
            self.result_tabs.addTab(page, label)
        self.result_tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.result_tabs.setMinimumHeight(210)
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.PlainText)
        for editor in (self.sequence, self.vl_sequence):
            editor.setMinimumHeight(60)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(9)
        layout.addLayout(form)
        layout.addWidget(self.rule_scope_notice)
        layout.addLayout(buttons)
        layout.addWidget(self.message)
        layout.addWidget(metrics)
        layout.addWidget(self.result_tabs, 1)
        self._update_ml_controls()
        self._update_copilot_controls()

    def _build_v3_section(self):
        self._struct_worker = None
        self._struct_generation = 0
        self.v3_section = QGroupBox("抗体生信分析 v3（IMGT 切分 + MW/ε₂₈₀ + Jain 137 临床红绿灯 + 3D PDB 过滤）")
        self.v3_segmentation = QLabel("点击“分析”后自动识别 VH/VL 链型并切分 FR1–CDR3–FR4。")
        self.v3_segmentation.setWordWrap(True)
        self.v3_biophysics = QLabel("尚未运行抗体生信 v3 分析。")
        self.v3_biophysics.setWordWrap(True)

        self.v3_clinical_table = QTableWidget(0, 5)
        self.v3_clinical_table.setHorizontalHeaderLabels(["临床参照指标 (Jain 137)", "当前值", "临床百分位", "红绿灯", "参照范围与意义"])
        self.v3_clinical_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.v3_clinical_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.v3_clinical_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.v3_clinical_table.horizontalHeader().setStretchLastSection(True)
        self.v3_clinical_table.setMinimumHeight(145)

        self.v3_table = QTableWidget(0, 7)
        self.v3_table.setHorizontalHeaderLabels(["链", "位置", "基序", "类别", "区域", "严重度", "说明"])
        self.v3_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.v3_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.v3_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.v3_table.horizontalHeader().setStretchLastSection(True)
        self.v3_table.setMinimumHeight(160)

        # 3D Structure (PDB / mmCIF) rSASA & Spatial SAP sub-box
        self.struct_box = QGroupBox("3D 结构暴露度（rSASA）过滤与空间表面斑块（SAP）")
        s_row = QHBoxLayout()
        self.struct_import_button = QPushButton("导入 PDB / mmCIF 结构…")
        self.struct_clear_button = QPushButton("清除结构")
        self.struct_clear_button.setEnabled(False)
        self.struct_import_button.clicked.connect(self.import_structure_file)
        self.struct_clear_button.clicked.connect(self._clear_structure_output)
        s_row.addWidget(self.struct_import_button)
        s_row.addWidget(self.struct_clear_button)
        s_row.addStretch()
        self.struct_summary = QLabel("可选导入抗体晶体结构或 AlphaFold / ABodyBuilder2 预测结构（.pdb / .cif），自动计算 rSASA 过滤内部埋藏假阳性并计算 3D SAP 疏水/电荷斑块。")
        self.struct_summary.setWordWrap(True)
        self.struct_table = QTableWidget(0, 8)
        self.struct_table.setHorizontalHeaderLabels(["链", "PDB位点", "基序", "类别", "区域", "rSASA", "暴露状态", "3D 优先级"])
        self.struct_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.struct_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.struct_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.struct_table.horizontalHeader().setStretchLastSection(True)
        self.struct_table.setMinimumHeight(140)
        s_layout = QVBoxLayout(self.struct_box)
        s_layout.addLayout(s_row)
        s_layout.addWidget(self.struct_summary)
        s_layout.addWidget(self.struct_table)

        layout = QVBoxLayout(self.v3_section)
        layout.addWidget(self.v3_segmentation)
        layout.addWidget(self.v3_biophysics)
        layout.addWidget(QLabel("Jain 2017 临床抗体参照红绿灯（配对 VH + VL 时自动生成）"))
        layout.addWidget(self.v3_clinical_table)
        layout.addWidget(QLabel("双链扩展化学/PTM 风险清单（已自动排除结构保守 C23/C104 与 W41/W118）"))
        layout.addWidget(self.v3_table)
        layout.addWidget(self.struct_box)

    def _clear_structure_output(self):
        self._struct_generation += 1
        self.struct_summary.setText("可选导入抗体晶体结构或 AlphaFold / ABodyBuilder2 预测结构（.pdb / .cif），自动计算 rSASA 过滤内部埋藏假阳性并计算 3D SAP 疏水/电荷斑块。")
        self.struct_table.setRowCount(0)
        self.struct_clear_button.setEnabled(False)

    def import_structure_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择抗体 3D 结构文件", "", "结构文件 (*.pdb *.ent *.cif *.mmcif)")
        if path:
            self.load_structure_path(path)

    def load_structure_path(self, path: str):
        if self._struct_worker is not None:
            return
        self._struct_generation += 1
        token = self._struct_generation
        self.struct_import_button.setEnabled(False)
        self.struct_summary.setText("正在解析 3D 坐标并运行 Shrake–Rupley rSASA 与空间 SAP 计算…")
        worker = Worker(analyze_antibody_structure, path)
        self._struct_worker = worker
        worker.signals.finished.connect(lambda res, t=token: self._structure_done(res, t))
        worker.signals.error.connect(lambda msg, t=token: self._structure_error(msg, t))
        self._ml_pool.start(worker)

    def _structure_done(self, result, token):
        self._struct_worker = None
        self.struct_import_button.setEnabled(True)
        if token != self._struct_generation:
            return
        self.struct_summary.setText(format_structure_summary(result))
        self.struct_clear_button.setEnabled(True)
        self.struct_table.setRowCount(0)
        for item in result.liabilities_3d:
            row = self.struct_table.rowCount()
            self.struct_table.insertRow(row)
            h = item.liability
            vals = (
                f"{h.chain}({item.pdb_chain})",
                item.pdb_resnum,
                h.motif,
                category_zh(h.category),
                h.region,
                f"{item.rsasa:.1%}",
                exposure_zh(item.exposure),
                item.priority_3d,
            )
            bg = (
                QColor(255, 238, 232) if item.exposure == "exposed" and h.in_cdr
                else (QColor(238, 245, 238) if item.exposure == "buried" else None)
            )
            for col, val in enumerate(vals):
                cell = QTableWidgetItem(str(val))
                if bg is not None:
                    cell.setBackground(bg)
                self.struct_table.setItem(row, col, cell)

    def _structure_error(self, message: str, token):
        self._struct_worker = None
        self.struct_import_button.setEnabled(True)
        if token != self._struct_generation:
            return
        self.struct_summary.setText("3D 结构分析失败：" + sanitize_error(str(message)))

    def _clear_v3_output(self):
        self.v3_segmentation.setText("点击“分析”后自动识别 VH/VL 链型并切分 FR1–CDR3–FR4。")
        self.v3_biophysics.setText("尚未运行抗体生信 v3 分析。")
        self.v3_clinical_table.setRowCount(0)
        self.v3_table.setRowCount(0)

    def _update_v3_output(self, vh_seq: str, vl_seq: str):
        vl_valid, _ = self._valid_chain(vl_seq)
        vh_an, paired, hits = run_v3_single_or_paired(vh_seq, vl_seq if vl_valid else "")
        if vh_an is None:
            self._clear_v3_output()
            return None
        lines = [format_segmentation_line("VH", vh_an)]
        if paired is not None:
            lines.append(format_segmentation_line("VL", paired.vl))
        self.v3_segmentation.setText("\n".join(lines))
        self.v3_biophysics.setText(format_biophysics_summary(vh_an, paired))
        self.v3_clinical_table.setRowCount(0)
        if paired is not None:
            assess = assess_paired_v3(paired)
            for m in assess.metrics:
                row = self.v3_clinical_table.rowCount()
                self.v3_clinical_table.insertRow(row)
                val_txt = f"{m.value:.3g} {m.unit}".strip() if m.value == m.value else "-"
                vals = (m.label_zh, val_txt, f"P{m.percentile_approx}", flag_badge_zh(m.flag), f"{m.clinical_range} | {m.note}")
                bg = (
                    QColor(235, 248, 238) if m.flag == "GREEN"
                    else (QColor(255, 248, 225) if m.flag == "AMBER" else QColor(255, 232, 230))
                )
                for col, v in enumerate(vals):
                    cell = QTableWidgetItem(str(v))
                    cell.setBackground(bg)
                    self.v3_clinical_table.setItem(row, col, cell)
        self.v3_table.setRowCount(0)
        for hit in hits:
            row = self.v3_table.rowCount()
            self.v3_table.insertRow(row)
            pos = f"{hit.start}-{hit.end}" if hit.end != hit.start else str(hit.start)
            values = (
                hit.chain,
                pos,
                hit.motif,
                category_zh(hit.category),
                hit.region,
                severity_zh(hit.severity),
                hit.description,
            )
            for col, value in enumerate(values):
                self.v3_table.setItem(row, col, QTableWidgetItem(str(value)))
        return build_v3_case_snapshot(vh_an, paired, hits)

    def _build_summary_section(self):
        self.summary_section = QGroupBox("科研决策摘要")
        self.build_summary_button = QPushButton("生成科研摘要")
        self.summary_status = QLabel("仅在您点击按钮后生成摘要。")
        self.summary_status.setWordWrap(True)
        self.summary_view = QPlainTextEdit()
        self.summary_view.setReadOnly(True)
        self.summary_view.setVisible(False)
        self.build_summary_button.clicked.connect(self.build_research_summary)
        layout = QVBoxLayout(self.summary_section)
        layout.addWidget(QLabel("以确定性方式汇总证据供人工审阅，不调用大语言模型或网络。"))
        layout.addWidget(self.summary_status)
        layout.addWidget(self.build_summary_button)
        layout.addWidget(self.summary_view)
        self._build_copilot_section()

    def _build_copilot_section(self):
        self.copilot_section = QGroupBox("AI 科研解读")
        self.copilot_privacy = QLabel()
        self.copilot_privacy.setWordWrap(True)
        self.copilot_status = QLabel("请先生成当前科研摘要，再请求 AI 解读。")
        self.copilot_status.setWordWrap(True)
        self.copilot_explain_button = QPushButton("使用 AI 解读")
        self.copilot_context_button = QPushButton("查看 AI 上下文（原始字段）")
        self.copilot_context_button.setEnabled(False)
        self.copilot_context_view = QPlainTextEdit()
        self.copilot_context_view.setReadOnly(True)
        self.copilot_context_view.setVisible(False)
        self.copilot_answer = QPlainTextEdit()
        self.copilot_answer.setReadOnly(True)
        self.copilot_answer.setPlaceholderText("点击 AI 解读后，回答将显示在这里。")
        self.copilot_explain_button.clicked.connect(self.explain_with_ai)
        self.copilot_context_button.clicked.connect(self._toggle_copilot_context)
        actions = QHBoxLayout()
        actions.addWidget(self.copilot_explain_button)
        actions.addWidget(self.copilot_context_button)
        actions.addStretch()
        layout = QVBoxLayout(self.copilot_section)
        layout.addWidget(QLabel("可选调用已配置的 AI 服务解读确定性科研摘要，不生成最终结论或建议。"))
        layout.addWidget(self.copilot_privacy)
        layout.addWidget(self.copilot_status)
        layout.addLayout(actions)
        layout.addWidget(self.copilot_context_view)
        layout.addWidget(self.copilot_answer)

    def _toggle_copilot_context(self):
        self.copilot_context_view.setVisible(not self.copilot_context_view.isVisible())

    def _runtime_config(self):
        try:
            config = self._config_getter() if callable(self._config_getter) else None
        except Exception:
            config = None
        return config if isinstance(config, RuntimeLLMConfig) else RuntimeLLMConfig()

    def _update_copilot_controls(self):
        config = self._runtime_config()
        self.copilot_privacy.setText(privacy_zh(config.provider))
        if self._copilot_worker is not None:
            self.copilot_explain_button.setEnabled(False)
            self.copilot_context_button.setEnabled(self._copilot_context is not None)
            self.copilot_status.setText("正在解读当前科研摘要…")
            return
        current = self._research_summary is not None and not self._research_summary.is_stale
        self.copilot_explain_button.setEnabled(current)
        self.copilot_context_button.setEnabled(self._copilot_context is not None and current)
        if self._research_summary is None:
            self.copilot_status.setText("请先生成当前科研摘要，再请求 AI 解读。")
        elif not current:
            self.copilot_status.setText("科研摘要已过期，请重新生成后再请求 AI 解读。")
        elif self._copilot_session is None:
            if self._copilot_historical and self.copilot_answer.toPlainText().strip():
                self.copilot_status.setText("历史解读：基于旧版科研摘要。")
            else:
                self.copilot_status.setText("已就绪，点击按钮请求 AI 解读。")

    def _mark_copilot_historical(self):
        if self._copilot_session is not None and self.copilot_answer.toPlainText().strip():
            self._copilot_historical = True
            self.copilot_status.setText("历史解读：基于旧版科研摘要。")

    def _mark_summary_stale(self):
        if self._research_summary is not None:
            self._research_summary = self._research_summary.mark_stale()
            self.summary_status.setText("摘要已过期：证据已变化，请重新生成。")
            self._copilot_generation += 1
            self._mark_copilot_historical()
            self._update_copilot_controls()

    def _research_summary_state(self):
        external = self._research_state_getter() if callable(self._research_state_getter) else {}
        if not isinstance(external, dict):
            external = {}
        return {
            "antibody_id": self.antibody_id.text(),
            "sequence_analysis": {
                "antibody_id": self.antibody_id.text(),
                "vh": self.sequence.toPlainText(),
                "vl": self.vl_sequence.toPlainText(),
                "analysis": self._analysis_result,
                "risk_score": self._rule_score,
                "sequence_length": getattr(self._analysis_result, "sequence_length", None),
                "chain_context": "Rule screening: first input only; interpreted as VH for paired ML. VL partner is not rule-scanned.",
                "rule_version": getattr(self._analysis_result, "metadata", {}).get("rule_version"),
            },
            "ml_estimates": self._ml_result,
            "mutation_analysis": external.get("mutation_analysis"),
            "mutation_ml": external.get("mutation_ml"),
            "literature_evidence": list(self._literature_evidence) + list(external.get("literature_evidence", []) or []),
            "provenance": external.get("provenance", {}),
        }

    def build_research_summary(self):
        self._research_summary = build_research_summary(self._research_summary_state())
        self.summary_view.setPlainText(render_summary_zh(self._research_summary))
        self.summary_view.setVisible(True)
        self.summary_status.setText("已基于当前证据快照生成摘要。")
        had_previous_explanation = bool(self.copilot_answer.toPlainText().strip())
        self._copilot_context = build_copilot_context(self._research_summary)
        self._copilot_session = None
        self._copilot_historical = had_previous_explanation
        self.copilot_context_view.setPlainText(self._copilot_context.to_json())
        if self.copilot_answer.toPlainText().strip():
            self.copilot_status.setText("新摘要已就绪；重新请求解读前，上次回答仅作为历史记录。")
        self._update_copilot_controls()
        return self._research_summary

    @staticmethod
    def _run_copilot(config: RuntimeLLMConfig, context: ResearchCopilotContext) -> ResearchCopilotResponse:
        backend = build_backend(config)
        session = ResearchCopilotSession(context)
        return session.explain(backend, question="请用简体中文解读，保留原始数值、基序、位置、模型 ID、引用标识及 DIRECT/GENERAL/IRRELEVANT 标签；所有证据边界和科学限制仍然适用。")

    def explain_with_ai(self):
        if self._copilot_worker is not None or self._research_summary is None or self._research_summary.is_stale:
            self._update_copilot_controls()
            return
        try:
            if self._research_summary.stale_for(self._research_summary_state()):
                self._mark_summary_stale()
                return
        except Exception as error:
            self.copilot_status.setText("AI 解读不可用：" + sanitize_error(str(error)))
            return
        try:
            context = self._copilot_context or build_copilot_context(self._research_summary)
            config = self._runtime_config()
        except Exception as error:
            self.copilot_status.setText("AI 解读不可用：" + sanitize_error(str(error)))
            return
        self._copilot_context = context
        self.copilot_context_view.setPlainText(context.to_json())
        self.copilot_privacy.setText(privacy_zh(config.provider))
        token = self._copilot_generation
        worker = Worker(self._run_copilot, config, context, secrets=[config.api_key])
        self._copilot_worker = worker
        worker.signals.finished.connect(lambda result, t=token: self._copilot_done(result, t))
        worker.signals.error.connect(lambda message, t=token: self._copilot_error(message, t))
        self._update_copilot_controls()
        QThreadPool.globalInstance().start(worker)

    def _copilot_done(self, result, token):
        self._copilot_worker = None
        if token != self._copilot_generation or self._research_summary is None or self._research_summary.is_stale:
            self._update_copilot_controls()
            return
        if not isinstance(result, ResearchCopilotResponse) or not result.validation.allowed:
            self.copilot_status.setText("AI 回答超出证据边界，已被拦截。")
            self._update_copilot_controls()
            return
        if result.summary_fingerprint != self._research_summary.fingerprint:
            self.copilot_status.setText("科研摘要已变化，已丢弃旧 AI 回答。")
            self._update_copilot_controls()
            return
        self._copilot_session = ResearchCopilotSession(self._copilot_context)
        self._copilot_session.last_response = result
        self._copilot_historical = False
        self.copilot_answer.setPlainText(result.text)
        self.copilot_status.setText("AI 解读已完成，仅限于当前科研摘要中的证据。")
        self._update_copilot_controls()

    def _copilot_error(self, message: str, token):
        self._copilot_worker = None
        if token != self._copilot_generation:
            self._update_copilot_controls()
            return
        if "Response blocked:" in str(message):
            self.copilot_status.setText("AI 回答超出证据边界，已被拦截。")
        else:
            self.copilot_status.setText("AI 解读失败，请查看下方服务错误。")
        self.copilot_context_view.setPlainText(sanitize_error(message))
        self._update_copilot_controls()

    def attach_literature_evidence(self, evidence):
        if evidence is not None:
            self._literature_evidence = [evidence]
            self._mark_summary_stale()

    def notify_external_evidence_changed(self):
        """Mark the snapshot stale when Mutation/Literature state changes elsewhere."""

        self._mark_summary_stale()

    def notify_config_changed(self):
        """Refresh provider disclosure after Settings applies a new config."""

        self._update_copilot_controls()

    @property
    def research_summary(self):
        return self._research_summary

    def _build_ml_section(self):
        self.ml_section = QGroupBox("实验性 ML 估计")
        self.ml_status = QLabel()
        self.ml_status.setWordWrap(True)
        self.ml_local_notice = QLabel(notice_zh(LOCAL_INFERENCE_NOTICE))
        self.ml_local_notice.setWordWrap(True)
        self.ml_hic_value = QLabel("-")
        self.ml_probability_value = QLabel("-")
        self.ml_probability_value.setToolTip(
            "P(NOT_DEVELOPABLE) 是模型对基准所定义“不可开发”类别的概率估计，不是临床失败概率。"
        )
        self.ml_hic = self.ml_hic_value
        self.ml_probability = self.ml_probability_value
        self.ml_not_developable_probability = self.ml_probability_value
        self.ml_run_button = QPushButton("运行实验性 ML 估计")
        self.ml_button = self.ml_run_button
        self.ml_details_button = QPushButton("详情")
        self.ml_details_button.setEnabled(False)
        self.ml_details = QPlainTextEdit()
        self.ml_details.setReadOnly(True)
        self.ml_details.setVisible(False)
        form = QFormLayout()
        form.addRow("HIC 估计值", self.ml_hic_value)
        form.addRow("不可开发类别概率 P(NOT_DEVELOPABLE)", self.ml_probability_value)
        actions = QHBoxLayout()
        actions.addWidget(self.ml_run_button)
        actions.addWidget(self.ml_details_button)
        actions.addStretch()
        layout = QVBoxLayout(self.ml_section)
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        for text in ("由冻结的序列 ML 模型生成本地科研辅助估计。",
                     "基于序列表征的模型估计，未设置分类决策阈值。",
                     "模型：HIC ESM2 + 岭回归；复合终点 ESM2 + 逻辑回归",
                     "内部基准：" + evidence_zh("hic") + " " + evidence_zh("developability")):
            label = QLabel(text)
            label.setWordWrap(True)
            layout.addWidget(label)
        layout.addLayout(form)
        from desktop.ml_deployment import deployment_notice
        self.ml_deployment_notice = QLabel(deployment_notice())
        self.ml_deployment_notice.setWordWrap(True)
        layout.addWidget(self.ml_deployment_notice)
        layout.addWidget(self.ml_status)
        layout.addWidget(self.ml_local_notice)
        layout.addWidget(QLabel(notice_zh(RESEARCH_SUPPORT_NOTICE)))
        layout.addLayout(actions)
        layout.addWidget(self.ml_details)

    def notify_deployment_changed(self):
        from desktop.ml_deployment import deployment_notice
        self.ml_deployment_notice.setText(deployment_notice())
        self._ml_generation += 1
        self._ml_result = None
        self._ml_snapshot = None
        self._clear_ml_output()
        self.notify_external_evidence_changed()

    @staticmethod
    def _valid_chain(value: str) -> tuple[bool, str]:
        sequence = normalize_sequence(value)
        if not sequence:
            return False, "empty"
        valid, error = validate_sequence(sequence)
        return bool(valid), str(error or "invalid")

    def _current_chains(self):
        return normalize_sequence(self.sequence.toPlainText()), normalize_sequence(self.vl_sequence.toPlainText())

    def _input_changed(self):
        self._invalidate_case_sequence()
        self._mark_summary_stale()
        self._analysis_ready = False
        self._analysis_result = None
        self._rule_score = None
        self._ml_result = None
        self._ml_generation += 1
        self._ml_snapshot = None
        self._clear_v3_output()
        self._clear_ml_output()
        self.find_literature_button.setEnabled(False)
        self._update_ml_controls()

    def _clear_ml_output(self):
        self.ml_hic_value.setText("-")
        self.ml_probability_value.setText("-")
        self.ml_details.clear()
        self.ml_details.setVisible(False)
        self.ml_details_button.setEnabled(False)
        self.ml_status.setText(self._ml_requirement_message())

    def _ml_requirement_message(self):
        vh_valid, _ = self._valid_chain(self.sequence.toPlainText())
        vl_valid, _ = self._valid_chain(self.vl_sequence.toPlainText())
        if not vh_valid or not vl_valid:
            return "实验性 ML 估计需要同时提供 VH 和 VL 序列。"
        if not self._analysis_ready:
            return "请先完成当前输入的分析，再运行配对 ML 估计。"
        return "已就绪，点击按钮运行本地 ML 推理。"

    def _update_ml_controls(self):
        if self._ml_worker is not None:
            self.ml_run_button.setEnabled(False)
            self.ml_status.setText("正在加载本地序列模型并生成科研辅助估计…")
            return
        vh_valid, _ = self._valid_chain(self.sequence.toPlainText())
        vl_valid, _ = self._valid_chain(self.vl_sequence.toPlainText())
        enabled = bool(self._analysis_ready and vh_valid and vl_valid)
        self.ml_run_button.setEnabled(enabled)
        if not enabled and not self.ml_details_button.isEnabled():
            self.ml_status.setText(self._ml_requirement_message())

    def analyze(self):
        self.result_tabs.setCurrentIndex(0)
        self._invalidate_case_sequence()
        self._mark_summary_stale()
        self._analysis_ready = False
        self._analysis_result = None
        self._rule_score = None
        self._ml_result = None
        self._ml_generation += 1
        self._ml_snapshot = None
        self._clear_ml_output()
        result = analyze_sequence(self.sequence.toPlainText(), 31, 35, 50, 65, 99, 110)
        self.table.setRowCount(0); self.length.setText(str(result.sequence_length) if not result.errors else "-")
        if result.errors:
            self.score.setText("-"); self.level.setText("-"); self.message.setText("错误：" + "; ".join(result.errors)); self.send_mutation_button.setEnabled(False); self._clear_v3_output(); self._update_ml_controls(); return
        risk = compute_risk_score([(self.antibody_id.text() or "sequence", result)])
        self._analysis_result = result
        self._rule_score = risk
        v3_snapshot = self._update_v3_output(result.sequence, self.vl_sequence.toPlainText())
        snapshot_payload = dict(
            rule_version=result.metadata.get("rule_version"),
            score=risk.overall_score,
            risk_level=risk.risk_level,
            sequence_length=result.sequence_length,
            risks=[dict(position=item.position, motif=item.motif, category=item.category,
                        region=item.region) for item in result.risks],
        )
        if v3_snapshot is not None:
            snapshot_payload["bio_v3"] = v3_snapshot
        self._case_source = CaseSource(
            self.antibody_id.text().strip() or "sequence",
            hashlib.sha256(result.sequence.encode("ascii")).hexdigest(),
            f"{result.sequence_length} aa · {len(result.risks)} 条规则记录 · "
            f"{risk.overall_score:.2f}（{display_value(risk.risk_level)}）",
            f"单条分析 · 规则版本 {result.metadata.get('rule_version', '未提供')}",
            json.dumps(snapshot_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False),
        )
        self.score.setText(f"{risk.overall_score:.2f}"); self.level.setText(display_value(risk.risk_level)); self.message.setText(""); self.send_mutation_button.setEnabled(bool(self._open_mutation and result.sequence))
        for item in result.risks:
            row = self.table.rowCount(); self.table.insertRow(row)
            for col, value in enumerate((item.position, item.motif, item.category, item.region)):
                self.table.setItem(row, col, QTableWidgetItem(display_value(value) if col == 3 else str(value)))
            self.table.item(row, 0).setData(32, item)
        self._analysis_ready = True
        self._risk_selected()
        self._update_ml_controls()

    def run_ml_estimates(self):
        if self._ml_worker is not None:
            return
        vh, vl = self._current_chains()
        if not self._analysis_ready or not self._valid_chain(vh)[0] or not self._valid_chain(vl)[0]:
            self._update_ml_controls()
            return
        try:
            status = self._ml_service.status()
        except Exception as error:
            self._show_ml_error(sanitize_error(str(error)))
            return
        if status_code(status) != STATUS_READY:
            self.ml_status.setText(notice_zh(status_message(status)))
            self.ml_details.setPlainText(str(status.get("error", "")) if isinstance(status, dict) else "")
            self.ml_details_button.setEnabled(bool(self.ml_details.toPlainText()))
            return
        self._last_ml_status = dict(status) if isinstance(status, dict) else {}
        token = self._ml_generation
        self._ml_snapshot = (vh, vl)
        worker = Worker(self._ml_service.predict, vh, vl)
        self._ml_worker = worker
        worker.signals.finished.connect(lambda result, t=token, s=(vh, vl): self._ml_done(result, t, s))
        worker.signals.error.connect(lambda message, t=token: self._ml_error(message, t))
        self._update_ml_controls()
        self._ml_pool.start(worker)

    def _same_current_input(self, snapshot):
        return self._current_chains() == snapshot

    @staticmethod
    def _prediction_value(payload: Any, *keys: str):
        if isinstance(payload, dict):
            for key in keys:
                if key in payload:
                    return payload[key]
        return None

    @staticmethod
    def _short_sequence_hash(sequence: str) -> str:
        return hashlib.sha256(sequence.encode("utf-8")).hexdigest()[:16]

    def _ml_done(self, result, token, snapshot):
        self._ml_worker = None
        if token != self._ml_generation or not self._same_current_input(snapshot):
            self._update_ml_controls()
            return
        try:
            hic_payload = result.get("hic")
            composite_payload = result.get("developability")
            hic = self._prediction_value(hic_payload, "predicted_hic", "predicted_value")
            probability = self._prediction_value(composite_payload, "probability_not_developable")
            if hic is None or probability is None:
                raise ValueError("Local ML runtime returned incomplete task results")
            self.ml_hic_value.setText(f"{float(hic):.2f} min")
            self.ml_probability_value.setText(f"{float(probability):.2%}")
            self.ml_provenance = {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "benchmark": (hic_payload or {}).get("benchmark", BENCHMARK_ID),
                "esm_model": ESM_MODEL_NAME,
                "esm_revision": ESM_MODEL_REVISION,
                "hic_model_id": (hic_payload or {}).get("model_id", HIC_MODEL_ID),
                "hic_model_version": (hic_payload or {}).get("model_version", "phase5-frozen-v1"),
                "developability_model_id": (composite_payload or {}).get("model_id", DEVELOPABILITY_MODEL_ID),
                "developability_model_version": (composite_payload or {}).get("model_version", "phase5-frozen-v1"),
                "vh_sha256_prefix": self._short_sequence_hash(snapshot[0]),
                "vl_sha256_prefix": self._short_sequence_hash(snapshot[1]),
                "device": self._last_ml_status.get("device", "unknown"),
            }
            self._ml_result = {"result": result, "provenance": dict(self.ml_provenance)}
            self._mark_summary_stale()
            self.ml_details.setPlainText(model_details_zh(
                "HIC model: ESM2 + Ridge\n"
                f"HIC model ID: {self.ml_provenance['hic_model_id']} ({self.ml_provenance['hic_model_version']})\n"
                "HIC: " + evidence_text("hic") + "\n"
                "Composite model: ESM2 + Logistic Regression\n"
                f"Composite model ID: {self.ml_provenance['developability_model_id']} ({self.ml_provenance['developability_model_version']})\n"
                "Composite: " + evidence_text("developability") + "\n"
                f"Benchmark scope: {BENCHMARK_SCOPE}.\n"
                f"Benchmark: {self.ml_provenance['benchmark']}\n"
                f"ESM2: {ESM_MODEL_NAME}, revision {ESM_MODEL_REVISION}\n"
                f"Device: {self.ml_provenance['device']}\n"
                f"Run UTC: {self.ml_provenance['timestamp_utc']}\n"
                f"VH input hash prefix: {self.ml_provenance['vh_sha256_prefix']}\n"
                f"VL input hash prefix: {self.ml_provenance['vl_sha256_prefix']}\n"
                f"{LIMITATION}\n"
                f"{NO_CATEGORICAL_DECISION_NOTICE}\n"
                f"{RESEARCH_SUPPORT_NOTICE}"
            ))
            self.ml_details_button.setEnabled(True)
            self.ml_status.setText("本地 ML 估计已完成，仍需实验验证。")
        except Exception as error:
            self._show_ml_error(str(error))
            return
        self._update_ml_controls()

    def _ml_error(self, message: str, token: int):
        self._ml_worker = None
        if token != self._ml_generation:
            self._update_ml_controls()
            return
        self._show_ml_error(message)

    def _show_ml_error(self, message: str):
        self.ml_status.setText("本地 ML 估计失败，请在“详情”中查看诊断。")
        self.ml_details.setPlainText(sanitize_error(message))
        self.ml_details_button.setEnabled(True)
        self._update_ml_controls()

    def _risk_selected(self):
        self.find_literature_button.setEnabled(bool(self._open_literature and self.table.currentRow() >= 0))

    def find_literature(self):
        item = self.table.item(self.table.currentRow(), 0) if self.table.currentRow() >= 0 else None
        risk = item.data(32) if item else None
        if risk and self._open_literature:
            self._open_literature(single_risk_context(risk))

    def set_input(self, antibody_id, sequence, analyze=True, vl_sequence=None):
        self.antibody_id.setText(str(antibody_id or ""))
        self.sequence.setPlainText(str(sequence or ""))
        self.vl_sequence.setPlainText(str(vl_sequence or ""))
        if analyze:
            self.analyze()
        else:
            self._update_ml_controls()

    def analyze_current_input(self):
        self.analyze()

    def case_sequence_snapshot(self) -> CaseSource | None:
        """Explicit handoff of the last valid rule calculation, without raw sequence text."""
        return self._case_source

    def _invalidate_case_sequence(self, *_):
        self._case_source = None
        self.case_sequence_invalidated.emit()

    def clear(self):
        self.result_tabs.setCurrentIndex(0)
        self._invalidate_case_sequence()
        self._mark_summary_stale()
        self.antibody_id.clear(); self.sequence.clear(); self.vl_sequence.clear(); self.length.setText("-"); self.score.setText("-"); self.level.setText("-"); self.message.clear(); self.table.setRowCount(0); self.send_mutation_button.setEnabled(False); self.find_literature_button.setEnabled(False)
        self._analysis_ready = False
        self._analysis_result = None; self._rule_score = None; self._ml_result = None
        self._clear_v3_output()
        self._clear_ml_output()
        self._update_ml_controls()

    def send_to_mutation(self):
        if self._open_mutation and self.sequence.toPlainText().strip():
            vl = self.vl_sequence.toPlainText().strip()
            if vl:
                try:
                    self._open_mutation(self.antibody_id.text(), self.sequence.toPlainText(), "VH", vl)
                    return
                except TypeError:
                    pass
            self._open_mutation(self.antibody_id.text(), self.sequence.toPlainText(), "Unspecified")
