from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import sys

from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from antibody_bio import (
    ESM2MutationScorer,
    analyze_chain_v3,
    evaluate_combo_mutation,
    export_synthesis_fasta,
    export_synthesis_xlsx,
)
from core import CURRENT_RULE_VERSION, normalize_sequence, validate_sequence
from desktop.bio_v3_adapter import actionable_liabilities, flag_badge_zh, format_liability_choice, tier_zh
from desktop.mutation_adapter import MutationComparison, compare_mutation
from desktop.literature_context import mutation_risk_context
from desktop.ml_adapter import DesktopMLService, STATUS_READY, build_mutation_pairs, compare_mutation_ml, sequence_hash, status_code, status_message
from desktop.ml_metadata import BENCHMARK_SCOPE, LIMITATION, NO_CATEGORICAL_DECISION_NOTICE, RESEARCH_SUPPORT_NOTICE, evidence_text
from desktop.workers import Worker, sanitize_error
from desktop.zh_cn import display_value, model_details_zh, notice_zh


class MutationPage(QWidget):
    RISK_COLUMNS = ["链", "位置", "基序", "类别", "区域"]
    CANDIDATE_COLUMNS = ["突变", "链", "基线分数", "突变体分数", "分数差 Δ", "移除位点数", "新增位点数"]
    DERISK_COLUMNS = ["突变", "区域", "ESM2 LLR", "进化耐受度", "消除原风险", "新增风险陷阱", "Δ电荷(pH7.4)", "ΔGRAVY"]

    def __init__(self, parent=None, open_literature=None, ml_service=None, on_state_changed=None, esm_scorer=None):
        super().__init__(parent)
        self._on_state_changed = on_state_changed
        self._rule_generation = 0
        self._esm_scorer = esm_scorer
        self._llr_worker = None
        self._llr_generation = 0
        self._v3_liabilities = []
        self._derisk_candidates = []
        self.pool = QThreadPool.globalInstance(); self._worker = None; self._ml_worker = None; self._comparison = None; self._ml_comparison = None; self._selected_candidate = None; self._candidates = []; self._open_literature = open_literature; self._ml_service = ml_service or DesktopMLService(); self._ml_generation = 0; self._ml_snapshot = None; self.ml_provenance = None; self._last_ml_status = {}
        self.antibody_id = QLineEdit(); self.chain = QComboBox()
        for label, value in (("VH", "VH"), ("VL", "VL"), ("未指定", "Unspecified")):
            self.chain.addItem(label, value)
        self.sequence = QPlainTextEdit(); self.sequence.setPlaceholderText("粘贴 VH 序列"); self.vh_sequence = self.sequence; self.vl_sequence = QPlainTextEdit(); self.vl_sequence.setPlaceholderText("粘贴 VL 序列（ML 比较必需）")
        self.mutation = QLineEdit(); self.mutation.setPlaceholderText("N55Q")
        self.simulate_button = QPushButton("模拟突变"); self.clear_button = QPushButton("清空"); self.add_candidate_button = QPushButton("添加候选")
        self.simulate_button.clicked.connect(self.simulate); self.clear_button.clicked.connect(self.clear); self.add_candidate_button.clicked.connect(self.add_candidate)
        self.sequence.textChanged.connect(self._baseline_edited); self.vl_sequence.textChanged.connect(self._baseline_edited); self.antibody_id.textChanged.connect(self._baseline_edited); self.chain.currentTextChanged.connect(self._chain_changed); self.mutation.textChanged.connect(self._mutation_edited)
        self.message = QLabel(); self.warning = QLabel(f"科学规则版本：{CURRENT_RULE_VERSION}。这是基于规则的计算机突变模拟；分数或风险的变化不能证明结合、亲和力、结构、表达或可开发性得到保留，也不能证明实验成功。")
        self.warning.setWordWrap(True)
        self.original_summary = QLabel("长度：- | 规则计算分数：- | 规则风险等级：- | 总位点数：- | CDR 位点数：-")
        self.mutant_summary = QLabel("突变：- | 长度：- | 规则计算分数：- | 规则风险等级：- | 总位点数：- | CDR 位点数：-")
        self.comparison = QLabel("规则计算分数：- → - (Δ -) | 总位点数：- → - (Δ -) | CDR 位点数：- → - (Δ -)")
        for label in (self.original_summary, self.mutant_summary, self.comparison):
            label.setWordWrap(True)
        self.removed_table = self._risk_table(); self.added_table = self._risk_table(); self.unchanged_table = self._risk_table()
        self.find_removed_button = QPushButton("查找已移除风险的文献"); self.find_added_button = QPushButton("查找新增风险的文献"); self.find_removed_button.setEnabled(False); self.find_added_button.setEnabled(False)
        self.removed_table.itemSelectionChanged.connect(lambda: self._risk_table_selected(self.removed_table, self.find_removed_button)); self.added_table.itemSelectionChanged.connect(lambda: self._risk_table_selected(self.added_table, self.find_added_button)); self.find_removed_button.clicked.connect(lambda: self.find_literature(self.removed_table, "removed")); self.find_added_button.clicked.connect(lambda: self.find_literature(self.added_table, "added"))
        self.candidates = QTableWidget(0, len(self.CANDIDATE_COLUMNS)); self.candidates.setHorizontalHeaderLabels(self.CANDIDATE_COLUMNS)
        self.candidates.itemSelectionChanged.connect(self._candidate_selected)
        self._build_esm_llr_section()
        self._build_combo_order_section()
        self._build_ml_section()
        form = QFormLayout(); form.addRow("抗体 ID", self.antibody_id); form.addRow("链", self.chain); form.addRow("VH 序列", self.vh_sequence); form.addRow("VL 序列", self.vl_sequence); form.addRow("突变", self.mutation)
        buttons = QHBoxLayout(); buttons.addWidget(self.simulate_button); buttons.addWidget(self.clear_button); buttons.addWidget(self.add_candidate_button)
        layout = QVBoxLayout(self); layout.addLayout(form); layout.addLayout(buttons); layout.addWidget(self.message); layout.addWidget(QLabel("基线")); layout.addWidget(self.original_summary); layout.addWidget(QLabel("突变体")); layout.addWidget(self.mutant_summary); layout.addWidget(QLabel("比较")); layout.addWidget(self.comparison); layout.addWidget(self.warning); layout.addWidget(QLabel("已移除风险")); layout.addWidget(self.removed_table); layout.addWidget(self.find_removed_button); layout.addWidget(QLabel("新增风险")); layout.addWidget(self.added_table); layout.addWidget(self.find_added_button); layout.addWidget(QLabel("未变化风险")); layout.addWidget(self.unchanged_table); layout.addWidget(self.esm_llr_section); layout.addWidget(self.combo_order_section); layout.addWidget(self.ml_section); layout.addWidget(QLabel("候选列表")); layout.addWidget(self.candidates)
        self._set_result_controls(False); self._reset_ml_result(); self._refresh_v3_liability_choices()

    def _build_combo_order_section(self):
        self._combo_orders = []
        self._last_combo = None
        self.combo_order_section = QGroupBox("多点组合突变与基因合成下单表（v3 核对 + FASTA / Excel 导出）")
        row_in = QHBoxLayout()
        self.combo_input = QLineEdit()
        self.combo_input.setPlaceholderText("支持多点组合，逗号或加号分隔，例如：N55S, D102E 或 N55S+M83L")
        self.combo_eval_button = QPushButton("评估组合突变")
        self.combo_add_button = QPushButton("加入合成下单清单")
        self.combo_add_button.setEnabled(False)
        self.export_fasta_button = QPushButton("导出合成 FASTA")
        self.export_xlsx_button = QPushButton("导出合成核对表 (XLSX)")
        self.export_fasta_button.setEnabled(False)
        self.export_xlsx_button.setEnabled(False)
        row_in.addWidget(self.combo_input, 1)
        row_in.addWidget(self.combo_eval_button)
        row_in.addWidget(self.combo_add_button)
        row_in.addWidget(self.export_fasta_button)
        row_in.addWidget(self.export_xlsx_button)

        self.combo_status = QLabel("输入单点或多点组合突变，自动核对突变前后差异、v3 风险消长、MW/ε₂₈₀ 与临床红绿灯，避免送合成公司时手改错位。")
        self.combo_status.setWordWrap(True)

        self.combo_table = QTableWidget(0, 9)
        self.combo_table.setHorizontalHeaderLabels([
            "克隆名", "链", "突变组合", "逐位差异核对", "MW(Da)", "A280(0.1%)", "临床红绿灯", "移除/新增风险", "ΔpI / ΔQ",
        ])
        self.combo_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.combo_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.combo_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.combo_table.horizontalHeader().setStretchLastSection(True)
        self.combo_table.setMinimumHeight(120)

        self.combo_eval_button.clicked.connect(self.evaluate_combo)
        self.combo_add_button.clicked.connect(self.add_combo_order)
        self.export_fasta_button.clicked.connect(self.export_combo_fasta)
        self.export_xlsx_button.clicked.connect(self.export_combo_xlsx)

        lay = QVBoxLayout(self.combo_order_section)
        lay.addLayout(row_in)
        lay.addWidget(self.combo_status)
        lay.addWidget(self.combo_table)

    def _clear_combo_orders(self):
        self._combo_orders = []
        self._last_combo = None
        if hasattr(self, "combo_table"):
            self.combo_table.setRowCount(0)
            self.combo_add_button.setEnabled(False)
            self.export_fasta_button.setEnabled(False)
            self.export_xlsx_button.setEnabled(False)
            self.combo_status.setText("输入单点或多点组合突变，自动核对突变前后差异、v3 风险消长、MW/ε₂₈₀ 与临床红绿灯，避免送合成公司时手改错位。")

    def evaluate_combo(self):
        seq = normalize_sequence(self.sequence.toPlainText())
        valid, err = validate_sequence(seq)
        if not valid:
            self.combo_status.setText(f"无法评估：当前链序列无效（{err}）")
            return
        spec = self.combo_input.text().strip().upper()
        if not spec:
            self.combo_status.setText("请输入组合突变（如 N55S, D102E）。")
            return
        chain = self.chain.currentData() if self.chain.currentData() in {"VH", "VL"} else "VH"
        partner_raw = self.vl_sequence.toPlainText() if chain == "VH" else self.vh_sequence.toPlainText()
        partner_norm = normalize_sequence(partner_raw)
        partner = partner_norm if validate_sequence(partner_norm)[0] else ""
        try:
            res = evaluate_combo_mutation(seq, spec, chain=chain, partner_sequence=partner)
        except ValueError as exc:
            self._last_combo = None
            self.combo_add_button.setEnabled(False)
            self.combo_status.setText(f"组合突变无效：{exc}")
            return
        self._last_combo = res
        self.combo_add_button.setEnabled(True)
        flag_txt = f"{flag_badge_zh(res.clinical_flag_before)} → {flag_badge_zh(res.clinical_flag_after)}" if res.clinical_flag_after != "N/A" else "单链（填入配对链可看红绿灯）"
        self.combo_status.setText(
            f"核对通过 [{res.diff_verification}] | 移除风险 {len(res.removed_liabilities)} 项，新增 {len(res.added_liabilities)} 项 | "
            f"MW={res.mutant_mw_da:.1f} Da, A280(0.1%)={res.mutant_abs_01:.3f} | ΔpI={res.delta_pi:+.2f}, ΔQ={res.delta_net_charge_ph74:+.2f} | 临床红绿灯：{flag_txt}"
        )

    def add_combo_order(self):
        if self._last_combo is None:
            return
        res = self._last_combo
        if any(c.diff_verification == res.diff_verification and c.chain == res.chain for c in self._combo_orders):
            self.combo_status.setText("该组合突变已在合成下单清单中。")
            return
        self._combo_orders.append(res)
        row = self.combo_table.rowCount()
        self.combo_table.insertRow(row)
        ab_id = self.antibody_id.text().strip() or "Antibody"
        vals = (
            f"{ab_id}_{'+'.join(res.mutations)}",
            res.chain,
            ", ".join(res.mutations),
            res.diff_verification,
            f"{res.mutant_mw_da:.1f}",
            f"{res.mutant_abs_01:.3f}",
            flag_badge_zh(res.clinical_flag_after),
            f"-{len(res.removed_liabilities)} / +{len(res.added_liabilities)}",
            f"{res.delta_pi:+.2f} / {res.delta_net_charge_ph74:+.2f}",
        )
        for col, v in enumerate(vals):
            self.combo_table.setItem(row, col, QTableWidgetItem(v))
        self.export_fasta_button.setEnabled(True)
        self.export_xlsx_button.setEnabled(True)

    def export_combo_fasta(self):
        if not self._combo_orders:
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出基因合成 FASTA", "synthesis_order.fasta", "FASTA 文件 (*.fasta *.fa)")
        if path:
            export_synthesis_fasta(self.antibody_id.text().strip() or "Antibody", self._combo_orders, path)
            self.combo_status.setText(f"已导出合成 FASTA（含 WT 与 {len(self._combo_orders)} 条突变体）：{path}")

    def export_combo_xlsx(self):
        if not self._combo_orders:
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出基因合成核对表", "synthesis_order.xlsx", "Excel 文件 (*.xlsx)")
        if path:
            export_synthesis_xlsx(self.antibody_id.text().strip() or "Antibody", self._combo_orders, path)
            self.combo_status.setText(f"已导出零差错合成核对表（含 WT 基准与逐位差异核对）：{path}")

    def _build_esm_llr_section(self):
        self.esm_llr_section = QGroupBox("ESM2 零样本突变耐受度（LLR）与去风险饱和扫描（v3）")
        missing_dl = self._missing_esm_dependencies()
        base_notice = (
            "使用本地 ESM2-150M Masked Marginal 计算单点突变进化/折叠耐受度（无需训练）；"
            "不直接预测抗原结合亲和力（ΔΔG），湿实验验证仍必需。"
        )
        if missing_dl:
            base_notice += f"\n提示：当前 Python 环境缺少 {', '.join(missing_dl)}，无法运行本地 ESM2 推理；请改用含 PyTorch 的环境启动或安装可选依赖 \".[dl]\"。"
        self.esm_llr_notice = QLabel(base_notice)
        self.esm_llr_notice.setWordWrap(True)
        self.esm_llr_button = QPushButton("评估当前突变 LLR")
        self.esm_llr_result = QLabel("当前突变 LLR：尚未计算（点击按钮触发本地推理）")
        self.esm_llr_result.setWordWrap(True)

        self.derisk_target_combo = QComboBox()
        self.derisk_scan_button = QPushButton("一键去风险饱和扫描（19 种替代）")
        self.derisk_apply_button = QPushButton("填入所选突变")
        self.derisk_apply_button.setEnabled(False)
        self.derisk_status = QLabel("输入有效序列后，将自动列出 v3 检出的中高危风险位点供扫描。")
        self.derisk_status.setWordWrap(True)
        self.derisk_table = QTableWidget(0, len(self.DERISK_COLUMNS))
        self.derisk_table.setHorizontalHeaderLabels(self.DERISK_COLUMNS)
        self.derisk_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.derisk_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.derisk_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.derisk_table.horizontalHeader().setStretchLastSection(True)
        self.derisk_table.setMinimumHeight(190)

        self.esm_llr_button.clicked.connect(self.score_current_mutation_llr)
        self.derisk_scan_button.clicked.connect(self.run_derisking_scan)
        self.derisk_apply_button.clicked.connect(self._apply_selected_derisk)
        self.derisk_table.itemSelectionChanged.connect(
            lambda: self.derisk_apply_button.setEnabled(self.derisk_table.currentRow() >= 0)
        )
        self.derisk_table.cellDoubleClicked.connect(lambda _r, _c: self._apply_selected_derisk())

        row_llr = QHBoxLayout()
        row_llr.addWidget(self.esm_llr_button)
        row_llr.addStretch()

        row_derisk = QHBoxLayout()
        row_derisk.addWidget(QLabel("目标风险位点"))
        row_derisk.addWidget(self.derisk_target_combo, 1)
        row_derisk.addWidget(self.derisk_scan_button)
        row_derisk.addWidget(self.derisk_apply_button)

        layout = QVBoxLayout(self.esm_llr_section)
        layout.addWidget(self.esm_llr_notice)
        layout.addLayout(row_llr)
        layout.addWidget(self.esm_llr_result)
        layout.addLayout(row_derisk)
        layout.addWidget(self.derisk_status)
        layout.addWidget(self.derisk_table)

    def _missing_esm_dependencies(self) -> tuple[str, ...]:
        if self._esm_scorer is not None and getattr(self._esm_scorer, "_provider", None) is not None:
            return ()
        return tuple(name for name in ("torch", "transformers") if importlib.util.find_spec(name) is None)

    def _esm_unavailable_message(self, missing: tuple[str, ...]) -> str:
        return (
            f"当前环境（{sys.executable}）未安装 {', '.join(missing)}，无法运行本地 ESM2 零样本推理。"
            "请使用含 PyTorch 的环境启动（例如 E:\\ANACONDA\\python.exe -m desktop.main），或安装 python -m pip install \".[dl]\"。"
        )

    def _get_esm_scorer(self) -> ESM2MutationScorer:
        if self._esm_scorer is None:
            self._esm_scorer = ESM2MutationScorer(local_files_only=True, batch_size=16)
        return self._esm_scorer

    def _refresh_v3_liability_choices(self):
        self._llr_generation += 1
        self._v3_liabilities = []
        self._derisk_candidates = []
        self.derisk_target_combo.clear()
        self.derisk_table.setRowCount(0)
        self.derisk_apply_button.setEnabled(False)
        self.esm_llr_result.setText("当前突变 LLR：尚未计算（点击按钮触发本地推理）")

        seq = normalize_sequence(self.sequence.toPlainText())
        valid, _ = validate_sequence(seq)
        if not valid:
            self.derisk_scan_button.setEnabled(False)
            self.esm_llr_button.setEnabled(False)
            self.derisk_status.setText("请输入有效的当前链序列，以启用 v3 风险位点识别与 ESM2 评估。")
            return

        chain_label = self.chain.currentData() if self.chain.currentData() in {"VH", "VL"} else None
        analysis = analyze_chain_v3(seq, chain_label=chain_label)
        self._v3_liabilities = actionable_liabilities(analysis)
        for hit in self._v3_liabilities:
            self.derisk_target_combo.addItem(format_liability_choice(hit), hit)

        busy = self._llr_worker is not None
        self.esm_llr_button.setEnabled(not busy)
        self.derisk_scan_button.setEnabled((not busy) and bool(self._v3_liabilities))
        if self._v3_liabilities:
            self.derisk_status.setText(
                f"v3 已在当前链检出 {len(self._v3_liabilities)} 个中高危风险位点（CDR 优先），选择后可一键扫描 19 种替代方案。"
            )
        else:
            self.derisk_status.setText("v3 未在当前链检出中高危风险位点；仍可直接输入任意突变评估 ESM2 LLR。")

    def score_current_mutation_llr(self):
        if self._llr_worker is not None:
            return
        seq = normalize_sequence(self.sequence.toPlainText())
        valid, err = validate_sequence(seq)
        if not valid:
            self.esm_llr_result.setText(f"无法评估：序列无效（{err}）")
            return
        mut_text = self.mutation.text().strip().upper()
        if not mut_text:
            self.esm_llr_result.setText("请先在上方“突变”框输入突变（如 N55Q）。")
            return
        missing = self._missing_esm_dependencies()
        if missing:
            self.esm_llr_result.setText(self._esm_unavailable_message(missing))
            return

        scorer = self._get_esm_scorer()
        token = self._llr_generation
        self.esm_llr_button.setEnabled(False)
        self.derisk_scan_button.setEnabled(False)
        self.esm_llr_result.setText("正在使用本地 ESM2-150M 评估进化耐受度（LLR）…")

        def _task():
            score = scorer.score_mutation(seq, mut_text)
            first_pos = int("".join(ch for ch in score.mutations[0] if ch.isdigit()))
            prof = scorer.profile_sites(seq, [first_pos])[first_pos]
            return score, prof

        worker = Worker(_task)
        self._llr_worker = worker
        worker.signals.finished.connect(lambda res, t=token: self._llr_done(res, t))
        worker.signals.error.connect(lambda msg, t=token: self._llr_error(msg, t))
        self.pool.start(worker)

    def _llr_done(self, payload, token):
        self._llr_worker = None
        self.esm_llr_button.setEnabled(True)
        self.derisk_scan_button.setEnabled(bool(self._v3_liabilities))
        if token != self._llr_generation:
            return
        score, prof = payload
        self.esm_llr_result.setText(
            f"突变 {', '.join(score.mutations)} | ESM2 LLR = {score.total_llr:+.3f}（{tier_zh(score.tolerance_tier)}） | "
            f"位点熵 = {prof.entropy_bits:.2f} bits（WT 概率 {prof.wt_prob:.1%}） | "
            f"Δ净电荷(pH7.4) = {score.delta_net_charge_ph74:+.2f} | ΔpI = {score.delta_pi:+.2f} | ΔGRAVY = {score.delta_gravy:+.4f}"
        )

    def _llr_error(self, message, token):
        self._llr_worker = None
        self.esm_llr_button.setEnabled(True)
        self.derisk_scan_button.setEnabled(bool(self._v3_liabilities))
        if token != self._llr_generation:
            return
        self.esm_llr_result.setText("ESM2 LLR 评估失败：" + sanitize_error(str(message)))

    def run_derisking_scan(self):
        if self._llr_worker is not None:
            return
        idx = self.derisk_target_combo.currentIndex()
        if idx < 0 or idx >= len(self._v3_liabilities):
            self.derisk_status.setText("请先选择有效的目标风险位点。")
            return
        missing = self._missing_esm_dependencies()
        if missing:
            self.derisk_status.setText(self._esm_unavailable_message(missing))
            return
        seq = normalize_sequence(self.sequence.toPlainText())
        target = self._v3_liabilities[idx]
        scorer = self._get_esm_scorer()
        token = self._llr_generation

        self.esm_llr_button.setEnabled(False)
        self.derisk_scan_button.setEnabled(False)
        self.derisk_status.setText(f"正在对 {format_liability_choice(target)} 运行 ESM2 饱和扫描（19 种/位点）…")

        worker = Worker(scorer.scan_liability_derisking, seq, target, top_k=0)
        self._llr_worker = worker
        worker.signals.finished.connect(lambda cands, t=token, tgt=target: self._derisk_done(cands, t, tgt))
        worker.signals.error.connect(lambda msg, t=token: self._derisk_error(msg, t))
        self.pool.start(worker)

    def _derisk_done(self, candidates, token, target):
        self._llr_worker = None
        self.esm_llr_button.setEnabled(True)
        self.derisk_scan_button.setEnabled(bool(self._v3_liabilities))
        if token != self._llr_generation:
            return
        self._derisk_candidates = list(candidates)
        self.derisk_table.setRowCount(0)
        clean_cnt = 0
        trap_cnt = 0
        for c in self._derisk_candidates:
            if c.clean_derisk:
                clean_cnt += 1
            elif c.target_resolved and c.new_liabilities:
                trap_cnt += 1
            row = self.derisk_table.rowCount()
            self.derisk_table.insertRow(row)
            trap_text = "无（干净去风险）" if c.clean_derisk else ("；".join(c.new_liabilities) if c.new_liabilities else "未完全消除")
            values = (
                c.mutation,
                c.region,
                f"{c.llr:+.3f}",
                tier_zh(c.tolerance_tier),
                "是" if c.target_resolved else "否",
                trap_text,
                f"{c.delta_net_charge_ph74:+.2f}",
                f"{c.delta_gravy:+.4f}",
            )
            bg = QColor(235, 248, 238) if c.clean_derisk else (QColor(255, 241, 232) if c.new_liabilities else None)
            for col, val in enumerate(values):
                item = QTableWidgetItem(str(val))
                if bg is not None:
                    item.setBackground(bg)
                self.derisk_table.setItem(row, col, item)
        self.derisk_status.setText(
            f"已完成 {format_liability_choice(target)} 扫描：共 {len(self._derisk_candidates)} 项（{clean_cnt} 项干净去风险，{trap_cnt} 项拦截到新增风险陷阱）。双击任意行可填入上方突变框。"
        )

    def _derisk_error(self, message, token):
        self._llr_worker = None
        self.esm_llr_button.setEnabled(True)
        self.derisk_scan_button.setEnabled(bool(self._v3_liabilities))
        if token != self._llr_generation:
            return
        self.derisk_status.setText("去风险饱和扫描失败：" + sanitize_error(str(message)))

    def _apply_selected_derisk(self):
        row = self.derisk_table.currentRow()
        if 0 <= row < len(self._derisk_candidates):
            self.mutation.setText(self._derisk_candidates[row].mutation)

    def _build_ml_section(self):
        self.ml_section = QGroupBox("实验性 ML 比较")
        self.ml_status = QLabel("实验性 ML 比较需要同时提供 VH 和 VL 序列。")
        self.ml_status.setWordWrap(True)
        self.ml_run_button = QPushButton("运行 ML 比较")
        self.ml_details_button = QPushButton("模型详情")
        self.ml_details_button.setEnabled(False)
        self.ml_hic_baseline = QLabel("-"); self.ml_hic_mutant = QLabel("-"); self.ml_hic_delta = QLabel("-")
        self.ml_probability_baseline = QLabel("-"); self.ml_probability_mutant = QLabel("-"); self.ml_probability_delta = QLabel("-")
        self.ml_warning = QLabel("ML 差值仅是模型估计值之差，不是经过实验验证的突变效应测量。")
        self.ml_warning.setWordWrap(True); self.ml_warning.setVisible(False)
        self.ml_details = QPlainTextEdit(); self.ml_details.setReadOnly(True); self.ml_details.setVisible(False)
        self.ml_run_button.clicked.connect(self.run_ml_comparison)
        self.ml_details_button.clicked.connect(lambda: self.ml_details.setVisible(not self.ml_details.isVisible()))
        grid = QFormLayout()
        grid.addRow("", QLabel("基线 | 突变体 | 差值 Δ"))
        grid.addRow("HIC 模型估计值", self._ml_values_row(self.ml_hic_baseline, self.ml_hic_mutant, self.ml_hic_delta))
        grid.addRow("不可开发类别概率 P(NOT_DEVELOPABLE)", self._ml_values_row(self.ml_probability_baseline, self.ml_probability_mutant, self.ml_probability_delta))
        actions = QHBoxLayout(); actions.addWidget(self.ml_run_button); actions.addWidget(self.ml_details_button); actions.addStretch()
        layout = QVBoxLayout(self.ml_section)
        from desktop.ml_deployment import deployment_notice
        self.ml_deployment_notice = QLabel(deployment_notice())
        self.ml_deployment_notice.setWordWrap(True)
        layout.addWidget(self.ml_deployment_notice)
        layout.addLayout(grid); layout.addWidget(QLabel(notice_zh(RESEARCH_SUPPORT_NOTICE))); layout.addWidget(self.ml_status); layout.addWidget(self.ml_warning); layout.addLayout(actions); layout.addWidget(self.ml_details)

    def notify_deployment_changed(self):
        from desktop.ml_deployment import deployment_notice
        self.ml_deployment_notice.setText(deployment_notice())
        self._invalidate_ml()
        if self._on_state_changed:
            self._on_state_changed()

    @staticmethod
    def _ml_values_row(baseline, mutant, delta):
        row = QHBoxLayout(); row.addWidget(baseline); row.addWidget(QLabel(" | ")); row.addWidget(mutant); row.addWidget(QLabel(" | ")); row.addWidget(delta); row.addStretch()
        widget = QWidget(); widget.setLayout(row); return widget

    def _set_active_sequence_alias(self):
        self.sequence = self.vl_sequence if self.chain.currentData() == "VL" else self.vh_sequence

    def _chain_changed(self, _value):
        self._set_active_sequence_alias()
        self._baseline_edited()

    def _mutation_edited(self):
        self._rule_generation += 1
        self._comparison = None
        self._selected_candidate = None
        self._reset_results()
        self._invalidate_ml()

    def _rule_input_snapshot(self):
        return (self.antibody_id.text().strip(), self.chain.currentData(),
                normalize_sequence(self.vh_sequence.toPlainText()),
                normalize_sequence(self.vl_sequence.toPlainText()),
                self.mutation.text().strip().upper())

    def _rule_finished(self, worker, token, snapshot, result=None, error=None):
        if self._worker is worker:
            self._worker = None
            self.simulate_button.setEnabled(True)
        if token != self._rule_generation or snapshot != self._rule_input_snapshot():
            return
        if error is not None:
            self._error(error)
        else:
            self._done(result)

    def _active_comparison(self):
        return self._selected_candidate or self._comparison

    def _invalidate_ml(self):
        self._ml_generation += 1
        self._ml_snapshot = None
        self._reset_ml_result()
        if callable(self._on_state_changed):
            self._on_state_changed()

    def _reset_ml_result(self):
        self._ml_comparison = None
        self.ml_provenance = None
        for label in (self.ml_hic_baseline, self.ml_hic_mutant, self.ml_hic_delta, self.ml_probability_baseline, self.ml_probability_mutant, self.ml_probability_delta):
            label.setText("-")
        self.ml_warning.setVisible(False)
        self.ml_details.clear(); self.ml_details.setVisible(False); self.ml_details_button.setEnabled(False)
        self.ml_status.setText("已就绪，点击按钮运行本地 ML 比较。" if self._active_comparison() and self._valid_ml_pair_available() else "实验性 ML 比较需要同时提供 VH 和 VL 序列。")
        self.ml_run_button.setEnabled(False if self._ml_worker else bool(self._active_comparison() and self._valid_ml_pair_available()))

    def _valid_ml_pair_available(self):
        if self.chain.currentData() not in {"VH", "VL"}:
            return False
        for value in (self.vh_sequence.toPlainText(), self.vl_sequence.toPlainText()):
            valid, _ = validate_sequence(normalize_sequence(value))
            if not valid:
                return False
        return True

    def _candidate_selected(self):
        row = self.candidates.currentRow()
        self._selected_candidate = self._candidates[row] if 0 <= row < len(self._candidates) else None
        self._invalidate_ml()

    @staticmethod
    def _format_delta(value, suffix):
        return f"{value:+.2f} {suffix}"

    def run_ml_comparison(self):
        if self._ml_worker is not None:
            return
        comparison = self._active_comparison()
        if not comparison:
            self.ml_status.setText("请先完成有效的规则突变比较，再运行 ML 比较。")
            return
        try:
            pairs = build_mutation_pairs(self.chain.currentData(), self.vh_sequence.toPlainText(), self.vl_sequence.toPlainText(), comparison.original_sequence, comparison.mutant_sequence)
        except ValueError as error:
            self.ml_status.setText(notice_zh(error))
            return
        try:
            status = self._ml_service.status()
        except Exception as error:
            self.ml_status.setText("本地 ML 比较状态不可用，请查看“模型详情”。")
            self.ml_details.setPlainText(sanitize_error(str(error))); self.ml_details_button.setEnabled(True)
            return
        if status_code(status) != STATUS_READY:
            self.ml_status.setText(notice_zh(status_message(status)))
            self.ml_details.setPlainText(str(status.get("error", "")) if isinstance(status, dict) else "")
            self.ml_details_button.setEnabled(bool(self.ml_details.toPlainText()))
            return
        self._last_ml_status = dict(status) if isinstance(status, dict) else {}
        self._ml_snapshot = (sequence_hash(pairs[0]), sequence_hash(pairs[1]), sequence_hash(pairs[2]), sequence_hash(pairs[3]), comparison.mutation)
        token = self._ml_generation
        self.ml_run_button.setEnabled(False); self.ml_status.setText("正在运行本地 ML 比较…")
        self._ml_worker = Worker(compare_mutation_ml, self._ml_service, *pairs)
        self._ml_worker.signals.finished.connect(lambda result, t=token, s=self._ml_snapshot: self._ml_done(result, t, s))
        self._ml_worker.signals.error.connect(lambda message, t=token: self._ml_error(message, t))
        self.pool.start(self._ml_worker)

    def _current_ml_snapshot(self):
        comparison = self._active_comparison()
        if not comparison:
            return None
        try:
            pairs = build_mutation_pairs(self.chain.currentData(), self.vh_sequence.toPlainText(), self.vl_sequence.toPlainText(), comparison.original_sequence, comparison.mutant_sequence)
        except ValueError:
            return None
        return (sequence_hash(pairs[0]), sequence_hash(pairs[1]), sequence_hash(pairs[2]), sequence_hash(pairs[3]), comparison.mutation)

    def _ml_done(self, result, token, snapshot):
        self._ml_worker = None
        if token != self._ml_generation or snapshot != self._current_ml_snapshot():
            self._reset_ml_result(); return
        self._ml_comparison = result
        self.ml_hic_baseline.setText(f"{result.baseline_hic:.2f} min")
        self.ml_hic_mutant.setText(f"{result.mutant_hic:.2f} min")
        self.ml_hic_delta.setText(self._format_delta(result.delta_hic, "min"))
        self.ml_probability_baseline.setText(f"{result.baseline_probability:.1%}")
        self.ml_probability_mutant.setText(f"{result.mutant_probability:.1%}")
        self.ml_probability_delta.setText(f"{result.delta_probability * 100:+.1f} 个百分点")
        self.ml_warning.setVisible(True)
        self.ml_provenance = dict(result.metadata)
        self.ml_provenance["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
        self.ml_provenance["device"] = self._last_ml_status.get("device", "unknown")
        self.ml_details.setPlainText(model_details_zh(
            "HIC: " + evidence_text("hic") + "\n"
            "Composite: " + evidence_text("developability") + "\n"
            f"Benchmark scope: {BENCHMARK_SCOPE}.\n{LIMITATION}\n"
            f"Model IDs: {self.ml_provenance['model_ids']}\n"
            f"Model version: {self.ml_provenance['model_version']}\n"
            f"Model manifest: {self.ml_provenance['model_manifest']}\n"
            f"Device: {self.ml_provenance['device']}\n"
            f"Run UTC: {self.ml_provenance['timestamp_utc']}\n"
            "The models were benchmarked on antibody-level experimental properties. "
            "Single-mutation effect-size accuracy has not been independently validated.\n"
            f"{NO_CATEGORICAL_DECISION_NOTICE}\n{RESEARCH_SUPPORT_NOTICE}"
        ))
        self.ml_details_button.setEnabled(True); self.ml_status.setText("ML 比较已完成，数值仅供科研辅助参考。"); self.ml_run_button.setEnabled(True)

    def _ml_error(self, message, token):
        self._ml_worker = None
        if token != self._ml_generation:
            self._reset_ml_result(); return
        self.ml_status.setText("ML 比较失败，已有规则突变结果已保留。")
        self.ml_details.setPlainText(sanitize_error(message)); self.ml_details_button.setEnabled(True); self.ml_run_button.setEnabled(True)

    def get_research_summary_state(self):
        """Expose existing mutation evidence without running any calculation."""

        return {
            "mutation_analysis": self._selected_candidate or self._comparison,
            "mutation_ml": self._ml_comparison,
            "provenance": dict(self.ml_provenance or {}),
        }

    def _risk_table(self):
        table = QTableWidget(0, len(self.RISK_COLUMNS)); table.setHorizontalHeaderLabels(self.RISK_COLUMNS); return table

    def _set_result_controls(self, enabled):
        self.add_candidate_button.setEnabled(enabled); self.simulate_button.setEnabled(not bool(self._worker))

    def load_sequence(self, antibody_id, sequence, chain="Unspecified", vh_sequence=None, vl_sequence=None):
        self._rule_generation += 1
        self._worker = None; self._comparison = None; self._selected_candidate = None; self._candidates.clear(); self.candidates.setRowCount(0)
        canonical_chain = chain if chain in {"VH", "VL", "Unspecified"} else "Unspecified"
        baseline_vh = sequence if vh_sequence is None and canonical_chain != "VL" else (vh_sequence or "")
        baseline_vl = sequence if vl_sequence is None and canonical_chain == "VL" else (vl_sequence or "")
        self.antibody_id.blockSignals(True); self.vh_sequence.blockSignals(True); self.vl_sequence.blockSignals(True); self.chain.blockSignals(True)
        self.antibody_id.setText(str(antibody_id or "")); self.vh_sequence.setPlainText(str(baseline_vh or "")); self.vl_sequence.setPlainText(str(baseline_vl or "")); self.chain.setCurrentIndex(self.chain.findData(canonical_chain)); self._set_active_sequence_alias()
        self.antibody_id.blockSignals(False); self.vh_sequence.blockSignals(False); self.vl_sequence.blockSignals(False); self.chain.blockSignals(False); self._invalidate_ml(); self._reset_results(); self._clear_combo_orders(); self._refresh_v3_liability_choices(); self.simulate_button.setEnabled(True)

    def _baseline_edited(self):
        self._rule_generation += 1
        self._comparison = None; self._selected_candidate = None; self._candidates.clear(); self.candidates.setRowCount(0); self._reset_results()
        self._clear_combo_orders()
        self._invalidate_ml()
        self._refresh_v3_liability_choices()

    def _reset_results(self):
        self.original_summary.setText("长度：- | 规则计算分数：- | 规则风险等级：- | 总位点数：- | CDR 位点数：-")
        self.mutant_summary.setText("突变：- | 长度：- | 规则计算分数：- | 规则风险等级：- | 总位点数：- | CDR 位点数：-")
        self.comparison.setText("规则计算分数：- → - (Δ -) | 总位点数：- → - (Δ -) | CDR 位点数：- → - (Δ -)")
        self.message.clear(); self._set_result_controls(False)
        self._reset_ml_result()
        self.find_removed_button.setEnabled(False); self.find_added_button.setEnabled(False)
        for table in (self.removed_table, self.added_table, self.unchanged_table): table.setRowCount(0)

    def simulate(self):
        if self._worker: return
        self._invalidate_ml(); self._selected_candidate = None; self.message.clear(); self.simulate_button.setEnabled(False)
        mutation = self.mutation.text().strip().upper()
        self.mutation.setText(mutation)
        worker = Worker(compare_mutation, self.sequence.toPlainText(), mutation, self.antibody_id.text(), self.chain.currentData())
        self._worker = worker
        token, snapshot = self._rule_generation, self._rule_input_snapshot()
        worker.signals.finished.connect(lambda result, w=worker, t=token, s=snapshot: self._rule_finished(w, t, s, result=result))
        worker.signals.error.connect(lambda error, w=worker, t=token, s=snapshot: self._rule_finished(w, t, s, error=error))
        self.pool.start(worker)

    def _done(self, result: MutationComparison):
        self._worker = None; self._comparison = result; self._selected_candidate = None; self.simulate_button.setEnabled(True); self._render(result); self.add_candidate_button.setEnabled(True); self._reset_ml_result()

    def _error(self, message):
        self._worker = None; self.simulate_button.setEnabled(True); self._comparison = None; self._ml_comparison = None; self.add_candidate_button.setEnabled(False); self.message.setText(notice_zh(sanitize_error(message)))

    def _render(self, result):
        self.original_summary.setText(f"长度：{len(result.original_sequence)} | 规则计算分数：{result.original_score:.2f} | 规则风险等级：{display_value(result.original_level)} | 总位点数：{result.original_total_sites} | CDR 位点数：{result.original_cdr_sites}")
        self.mutant_summary.setText(f"突变：{result.mutation} | 长度：{len(result.mutant_sequence)} | 规则计算分数：{result.mutant_score:.2f} | 规则风险等级：{display_value(result.mutant_level)} | 总位点数：{result.mutant_total_sites} | CDR 位点数：{result.mutant_cdr_sites}")
        self.comparison.setText(f"规则计算分数：{result.original_score:.2f} → {result.mutant_score:.2f} (Δ {result.delta_score:+.2f}) | 总位点数：{result.original_total_sites} → {result.mutant_total_sites} (Δ {result.delta_total_sites:+d}) | CDR 位点数：{result.original_cdr_sites} → {result.mutant_cdr_sites} (Δ {result.delta_cdr_sites:+d})")
        self._fill_risks(self.removed_table, result.removed_risks); self._fill_risks(self.added_table, result.added_risks); self._fill_risks(self.unchanged_table, result.unchanged_risks)

    def _fill_risks(self, table, risks):
        table.setRowCount(0)
        for risk in risks:
            row = table.rowCount(); table.insertRow(row)
            for col, value in enumerate((display_value(risk.chain), risk.position, risk.motif, risk.category, display_value(risk.region))): table.setItem(row, col, QTableWidgetItem(str(value)))
            table.item(row, 0).setData(32, risk)

    def _risk_table_selected(self, table, button):
        button.setEnabled(bool(self._open_literature and table.currentRow() >= 0))

    def find_literature(self, table, change_type):
        item = table.item(table.currentRow(), 0) if table.currentRow() >= 0 else None
        risk = item.data(32) if item else None
        if risk and self._open_literature and self._comparison:
            self._open_literature(mutation_risk_context(self._comparison.mutation, risk, change_type, risk.chain))

    def add_candidate(self):
        if not self._comparison: return
        if any(candidate.mutation == self._comparison.mutation and candidate.chain == self._comparison.chain for candidate in self._candidates): return
        self._candidates.append(self._comparison); row = self.candidates.rowCount(); self.candidates.insertRow(row); result = self._comparison
        values = [result.mutation, display_value(result.chain), f"{result.original_score:.2f}", f"{result.mutant_score:.2f}", f"{result.delta_score:+.2f}", len(result.removed_risks), len(result.added_risks)]
        for col, value in enumerate(values): self.candidates.setItem(row, col, QTableWidgetItem(str(value)))
        self.candidates.selectRow(row); self._selected_candidate = result; self._invalidate_ml()

    def clear(self):
        self.load_sequence("", "", "Unspecified"); self.mutation.clear()
