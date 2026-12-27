from __future__ import annotations

import inspect
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QPushButton,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from desktop.batch_adapter import BatchResult, analyze_file, fasta_requires_chain, input_mapping, merge_assay_table
from desktop.bio_v3_adapter import flag_badge_zh
from desktop.column_mapping import infer_smart_mapping
import pandas as pd
from desktop.widgets.column_mapping_dialog import ColumnMappingDialog
from desktop.widgets.lead_scatter import LeadScatterPlot
from desktop.batch_export import (
    v3_screening_frame,
    write_summary_csv,
    write_summary_xlsx,
    write_template,
    write_v3_screening_xlsx,
)
from desktop.workers import Worker, sanitize_error
from core import validate_sequence
from desktop.zh_cn import display_value, notice_zh


class BatchAnalysisPage(QWidget):
    COLUMNS = ["抗体 ID", "VH 长度", "VL 长度", "规则计算分数", "规则风险等级", "总位点数", "CDR 位点数", "PTM 位点数", "风险位点数", "状态"]
    V3_COLUMNS = [
        "抗体 ID", "克隆家族", "代表", "临床红绿灯", "CDR-H3长",
        "MW(kDa)", "A280(0.1%)", "Fv pI", "净电荷(pH6)", "FvCSP", "CDR芳香族", "CDR中高危", "硬性红灯",
    ]
    DEFAULT_NUMERIC_AXES = [
        ("fv_pi", "Fv 理论 pI"),
        ("fv_net_charge_ph60", "Fv 净电荷 (pH 6.0)"),
        ("fv_csp_ph74", "FvCSP (pH 7.4)"),
        ("cdr_aromatic_count", "CDR 芳香族数"),
        ("cdr_h3_length", "CDR-H3 长度"),
        ("fv_mw_kda", "Fv 分子量 (kDa)"),
        ("fv_a280_01", "NanoDrop A280(0.1%)"),
        ("v3_cdr_high_count", "v3 CDR 中高危数"),
        ("rule_score", "基线规则分"),
    ]

    def __init__(self, parent=None, open_single=None, open_mutation=None):
        super().__init__(parent)
        self.pool = QThreadPool.globalInstance()
        self.records = []
        self._result = None
        self._merged_df = None
        self._assay_numeric_cols = []
        self._active_worker = None
        self._open_single = open_single
        self._open_mutation = open_mutation
        self.source = QLabel("尚未选择文件")
        self.risk_filter = QComboBox()
        for label, value in (("全部", "All"), ("低风险", "Low"), ("中风险", "Medium"), ("高风险", "High")):
            self.risk_filter.addItem(label, value)
        self.search = QLineEdit()
        self.search.setPlaceholderText("抗体 ID / 克隆家族")
        self.mutation_chain = QComboBox()
        self.mutation_chain.addItems(["VH", "VL"])
        self.send_mutation_button = QPushButton("发送至突变工作区")
        self.import_button = QPushButton("导入文件")
        self.template_button = QPushButton("下载模板")
        self.export_csv_button = QPushButton("导出 CSV")
        self.export_xlsx_button = QPushButton("导出 XLSX")
        self.export_v3_button = QPushButton("导出 v3 筛选表 (XLSX)")
        self.open_single_button = QPushButton("在单条分析中打开")
        self.analyze_button = QPushButton("分析")

        self.import_button.clicked.connect(self.import_file)
        self.template_button.clicked.connect(self.download_template)
        self.export_csv_button.clicked.connect(self.export_csv)
        self.export_xlsx_button.clicked.connect(self.export_xlsx)
        self.export_v3_button.clicked.connect(self.export_v3_xlsx)
        self.open_single_button.clicked.connect(self.open_in_single)
        self.send_mutation_button.clicked.connect(self.send_to_mutation)
        self.mutation_chain.currentTextChanged.connect(self.refresh_transfer_actions)
        self.analyze_button.clicked.connect(self.analyze)
        for btn in (self.analyze_button, self.export_csv_button, self.export_xlsx_button, self.export_v3_button, self.open_single_button, self.send_mutation_button):
            btn.setEnabled(False)
        self.risk_filter.currentTextChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)

        self.summary = QLabel("已载入：0 | 成功：0 | 部分有效：0 | 无效：0")
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.itemSelectionChanged.connect(self.show_detail)
        self.detail = QLabel("请选择一条抗体记录以查看详情。")
        self.detail.setWordWrap(True)
        self.detail_table = QTableWidget(0, 5)
        self.detail_table.setHorizontalHeaderLabels(["链", "位置", "基序", "类别", "区域"])

        # Sub-tabs: 1) Rule baseline (compatible with legacy tests) 2) v3 Clonotyping & Clinical Lights 3) Assay Merge & Lead Scatter
        self.batch_tabs = QTabWidget()

        tab_rule = QWidget()
        rule_lay = QVBoxLayout(tab_rule)
        rule_lay.addWidget(self.table)
        rule_lay.addWidget(self.detail)
        rule_lay.addWidget(self.detail_table)
        self.batch_tabs.addTab(tab_rule, "规则总表与详情")

        tab_v3 = QWidget()
        v3_lay = QVBoxLayout(tab_v3)
        v3_filters = QHBoxLayout()
        self.clinical_filter = QComboBox()
        for label, val in (("全部红绿灯", "ALL"), ("🟢 仅常规临床区", "GREEN"), ("🟡 边缘预警", "AMBER"), ("🔴 高危红灯", "RED")):
            self.clinical_filter.addItem(label, val)
        self.rep_only_check = QCheckBox("仅看克隆家族代表（按 CDR-H3 ≥80% 去冗余）")
        self.v3_stats = QLabel("分析完成后展示 IMGT 切分、CDR-H3 家族数、MW/ε₂₈₀ 与 Jain 137 临床红绿灯统计。")
        self.v3_stats.setWordWrap(True)
        v3_filters.addWidget(QLabel("临床红绿灯"))
        v3_filters.addWidget(self.clinical_filter)
        v3_filters.addWidget(self.rep_only_check)
        v3_filters.addStretch()
        self.clinical_filter.currentIndexChanged.connect(self.refresh_v3_table)
        self.rep_only_check.toggled.connect(self.refresh_v3_table)

        self.v3_table = QTableWidget(0, len(self.V3_COLUMNS))
        self.v3_table.setHorizontalHeaderLabels(self.V3_COLUMNS)
        self.v3_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.v3_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.v3_table.setSortingEnabled(True)
        self.v3_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.v3_table.horizontalHeader().setStretchLastSection(True)
        self.v3_table.itemSelectionChanged.connect(self._sync_selection_from_v3)
        v3_lay.addLayout(v3_filters)
        v3_lay.addWidget(self.v3_stats)
        v3_lay.addWidget(self.v3_table, 1)
        self.batch_tabs.addTab(tab_v3, "v3 体检 · 克隆聚类 · MW/ε₂₈₀")

        tab_lead = QWidget()
        lead_lay = QVBoxLayout(tab_lead)
        lead_bar = QHBoxLayout()
        self.merge_assay_button = QPushButton("导入湿实验表征表 (CSV/XLSX) 拼表…")
        self.merge_assay_button.setEnabled(False)
        self.merge_assay_button.clicked.connect(self.import_assay_table)
        self.x_axis_combo = QComboBox()
        self.y_axis_combo = QComboBox()
        self.x_axis_combo.currentIndexChanged.connect(self.refresh_lead_plot)
        self.y_axis_combo.currentIndexChanged.connect(self.refresh_lead_plot)
        lead_bar.addWidget(self.merge_assay_button)
        lead_bar.addWidget(QLabel("X 轴"))
        lead_bar.addWidget(self.x_axis_combo)
        lead_bar.addWidget(QLabel("Y 轴"))
        lead_bar.addWidget(self.y_axis_combo)
        lead_bar.addStretch()
        self.lead_status = QLabel("完成批量分析后即可绘制 2D Lead 筛选散点图；也可导入 SEC / HIC / Tm / ELISA / KD 等湿实验表按抗体 ID 自动合并。")
        self.lead_status.setWordWrap(True)
        self.lead_plot = LeadScatterPlot()
        self.lead_plot.point_selected.connect(self._on_scatter_point_selected)
        self.lead_selected_info = QLabel("点击散点可查看该克隆全部指标与家族信息。")
        self.lead_selected_info.setWordWrap(True)
        lead_lay.addLayout(lead_bar)
        lead_lay.addWidget(self.lead_status)
        lead_lay.addWidget(self.lead_plot, 1)
        lead_lay.addWidget(self.lead_selected_info)
        self.batch_tabs.addTab(tab_lead, "湿实验拼表 · 2D Lead 筛选图")

        self.analyze_button.setMinimumWidth(68)
        top = QHBoxLayout()
        for w in (self.import_button, self.template_button, self.analyze_button, self.export_csv_button, self.export_xlsx_button, self.export_v3_button):
            top.addWidget(w)
        top.addStretch()
        transfer_row = QHBoxLayout()
        for w in (self.open_single_button, self.mutation_chain, self.send_mutation_button, self.source):
            transfer_row.addWidget(w)
        transfer_row.addStretch()
        filters = QFormLayout()
        filters.addRow("规则风险等级", self.risk_filter)
        filters.addRow("搜索", self.search)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(transfer_row)
        layout.addWidget(self.summary)
        layout.addLayout(filters)
        layout.addWidget(self.batch_tabs, 1)
        self._populate_axis_combos()

    def _populate_axis_combos(self):
        self.x_axis_combo.blockSignals(True)
        self.y_axis_combo.blockSignals(True)
        prev_x = self.x_axis_combo.currentData()
        prev_y = self.y_axis_combo.currentData()
        self.x_axis_combo.clear()
        self.y_axis_combo.clear()
        for key, label in self.DEFAULT_NUMERIC_AXES:
            self.x_axis_combo.addItem(label, key)
            self.y_axis_combo.addItem(label, key)
        for col in self._assay_numeric_cols:
            self.x_axis_combo.addItem(f"[湿实验] {col}", col)
            self.y_axis_combo.addItem(f"[湿实验] {col}", col)
        ix = self.x_axis_combo.findData(prev_x) if prev_x else self.x_axis_combo.findData("fv_net_charge_ph60")
        iy = self.y_axis_combo.findData(prev_y) if prev_y else self.y_axis_combo.findData("cdr_aromatic_count")
        self.x_axis_combo.setCurrentIndex(max(0, ix))
        self.y_axis_combo.setCurrentIndex(max(0, iy))
        self.x_axis_combo.blockSignals(False)
        self.y_axis_combo.blockSignals(False)

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入抗体文件", "", "抗体文件 (*.csv *.xlsx *.fasta *.fa *.faa)")
        if path:
            self.set_source(path)

    def set_source(self, path):
        self._path = str(path)
        self.source.setText(Path(path).name)
        self.analyze_button.setEnabled(True)

    def download_template(self):
        path, _ = QFileDialog.getSaveFileName(self, "下载模板", "antibody_batch_template.xlsx", "Excel 文件 (*.xlsx)")
        if path:
            write_template(path)
            self.summary.setText(f"模板已保存：{Path(path).name}")

    def _result_path(self, caption, default, filter_text):
        return QFileDialog.getSaveFileName(self, caption, default, filter_text)[0]

    def export_csv(self):
        if self.records:
            path = self._result_path("导出 CSV", "antibody_batch_results.csv", "CSV 文件 (*.csv)")
            if path:
                write_summary_csv(self._result, path)
                self.summary.setText(f"CSV 已保存：{Path(path).name}")

    def export_xlsx(self):
        if self.records:
            path = self._result_path("导出 XLSX", "antibody_batch_results.xlsx", "Excel 文件 (*.xlsx)")
            if path:
                write_summary_xlsx(self._result, path)
                self.summary.setText(f"XLSX 已保存：{Path(path).name}")

    def export_v3_xlsx(self):
        if self.records:
            df = self._merged_df if self._merged_df is not None else v3_screening_frame(self._result)
            path = self._result_path("导出 v3 筛选与表征表", "antibody_v3_screening.xlsx", "Excel 文件 (*.xlsx)")
            if path:
                write_v3_screening_xlsx(df, path)
                self.summary.setText(f"v3 筛选表已保存：{Path(path).name}")

    @staticmethod
    def _supports_vl_kwarg(callback) -> bool:
        try:
            return "vl_sequence" in inspect.signature(callback).parameters
        except (TypeError, ValueError):
            return False

    def open_in_single(self):
        record = self._active_record()
        chain = self.get_preferred_transfer_chain(record)
        if record and chain and self._open_single:
            vh_ok = self.is_chain_transferable(record, "VH")
            vl_ok = self.is_chain_transferable(record, "VL")
            primary = record.vh_sequence if chain == "VH" else record.vl_sequence
            if vh_ok and vl_ok and self._supports_vl_kwarg(self._open_single):
                self._open_single(record.antibody_id, record.vh_sequence, vl_sequence=record.vl_sequence)
                return
            self._open_single(record.antibody_id, primary)

    def is_chain_transferable(self, record, chain):
        if record is None or chain not in {"VH", "VL"}:
            return False
        sequence = getattr(record, f"{chain.lower()}_sequence", "")
        return validate_sequence(sequence, allow_empty=False)[0]

    def get_preferred_transfer_chain(self, record):
        for chain in ("VH", "VL"):
            if self.is_chain_transferable(record, chain):
                return chain
        return None

    def _active_record(self):
        if self.batch_tabs.currentIndex() == 1 and self.v3_table.currentRow() >= 0:
            item = self.v3_table.item(self.v3_table.currentRow(), 0)
            if item is not None and item.data(32) is not None:
                return item.data(32)
        return self._selected_record(self.table.currentRow())

    def refresh_transfer_actions(self):
        record = self._active_record()
        preferred = self.get_preferred_transfer_chain(record)
        selected = self.mutation_chain.currentText()
        self.open_single_button.setEnabled(bool(preferred and self._open_single))
        self.send_mutation_button.setEnabled(bool(self.is_chain_transferable(record, selected) and self._open_mutation))

    def send_to_mutation(self):
        record = self._active_record()
        if not record or not self._open_mutation:
            return
        chain = self.mutation_chain.currentText()
        sequence = getattr(record, f"{chain.lower()}_sequence") if self.is_chain_transferable(record, chain) else ""
        if not sequence:
            return
        if chain == "VH" and self.is_chain_transferable(record, "VL") and self._supports_vl_kwarg(self._open_mutation):
            self._open_mutation(record.antibody_id, sequence, chain, vl_sequence=record.vl_sequence)
            return
        self._open_mutation(record.antibody_id, sequence, chain)

    def _selected_record(self, row):
        if row < 0 or row >= self.table.rowCount():
            return None
        item = self.table.item(row, 0)
        return item.data(32) if item is not None else None

    def _sync_selection_from_v3(self):
        self.refresh_transfer_actions()

    def analyze(self):
        if not getattr(self, "_path", None) or self._active_worker:
            return
        mapping, chain = self._resolve_input()
        if mapping is False or chain is False:
            return
        self.import_button.setEnabled(False)
        self.analyze_button.setEnabled(False)
        self.summary.setText("正在分析…")
        worker = Worker(analyze_file, self._path, mapping, chain)
        self._active_worker = worker
        worker.signals.finished.connect(self._done)
        worker.signals.error.connect(self._error)
        self.pool.start(worker)

    def _resolve_input(self):
        path = Path(self._path)
        mapping = input_mapping(path)
        if path.suffix.lower() in {".csv", ".xlsx"} and mapping is None:
            frame = pd.read_csv(path, nrows=100) if path.suffix.lower() == ".csv" else pd.read_excel(path, nrows=100)
            suggested_mapping, _ = infer_smart_mapping(frame)
            dialog = ColumnMappingDialog(frame.columns, self, suggested_mapping)
            return (dialog.mapping(), None) if dialog.exec() else (False, None)
        if fasta_requires_chain(path):
            choice, ok = QInputDialog.getItem(self, "选择 FASTA 链类型", "未标记链类型的序列应按以下类型处理：", ["VH", "VL"], 0, False)
            return (None, choice) if ok else (None, False)
        return mapping, None

    def _done(self, result: BatchResult):
        self._active_worker = None
        self.import_button.setEnabled(True)
        self.analyze_button.setEnabled(True)
        self._result = result
        self.records = result.records
        self._merged_df = v3_screening_frame(result)
        self._assay_numeric_cols = []
        self.export_csv_button.setEnabled(True)
        self.export_xlsx_button.setEnabled(True)
        self.export_v3_button.setEnabled(True)
        self.merge_assay_button.setEnabled(True)
        self.summary.setText(f"已载入：{result.loaded} | 成功：{result.success} | 部分有效：{result.partial} | 无效：{result.invalid}")
        self._populate_axis_combos()
        self.refresh()
        self.refresh_v3_table()
        self.refresh_lead_plot()

    def _error(self, message):
        self._active_worker = None
        self.import_button.setEnabled(True)
        self.analyze_button.setEnabled(True)
        self.summary.setText(sanitize_error(message))

    def refresh(self):
        needle = self.search.text().lower()
        level = self.risk_filter.currentData().lower()
        rows = [
            r for r in self.records
            if (not needle or needle in r.antibody_id.lower() or needle in r.clonotype_id.lower())
            and (level == "all" or r.risk_level.lower().startswith(level))
        ]
        self.table.setRowCount(0)
        for r in rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            values = [
                r.antibody_id, r.vh_length, r.vl_length,
                "不适用" if r.risk_score != r.risk_score else f"{r.risk_score:.2f}",
                display_value(r.risk_level), r.total_sites, r.cdr_sites,
                r.ptm_sites, r.liability_sites, display_value(r.status),
            ]
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(str(value)))
            self.table.item(row, 0).setData(32, r)
        self.refresh_v3_table()

    def refresh_v3_table(self):
        needle = self.search.text().lower()
        cflag = self.clinical_filter.currentData()
        rep_only = self.rep_only_check.isChecked()
        filtered = [
            r for r in self.records
            if (not needle or needle in r.antibody_id.lower() or needle in r.clonotype_id.lower())
            and (cflag == "ALL" or r.clinical_flag == cflag)
            and (not rep_only or r.is_representative)
        ]
        self.v3_table.setSortingEnabled(False)
        self.v3_table.setRowCount(0)
        for r in filtered:
            row = self.v3_table.rowCount()
            self.v3_table.insertRow(row)
            fam = f"{r.clonotype_id} ({r.family_size})" if r.family_size else r.clonotype_id
            rep_txt = "★代表" if r.is_representative else (f"重复({r.exact_duplicate_of})" if r.exact_duplicate_of else "成员")
            vals = [
                r.antibody_id,
                fam,
                rep_txt,
                flag_badge_zh(r.clinical_flag),
                str(r.cdr_h3_length) if r.cdr_h3_length else "-",
                f"{r.fv_mw_kda:.2f}" if pd.notna(r.fv_mw_kda) else "-",
                f"{r.fv_a280_01:.3f}" if pd.notna(r.fv_a280_01) else "-",
                f"{r.fv_pi:.2f}" if pd.notna(r.fv_pi) else "-",
                f"{r.fv_net_charge_ph60:+.2f}" if pd.notna(r.fv_net_charge_ph60) else "-",
                f"{r.fv_csp_ph74:+.2f}" if pd.notna(r.fv_csp_ph74) else "-",
                str(r.cdr_aromatic_count) if r.cdr_aromatic_count else "-",
                str(r.v3_cdr_high_count),
                r.hard_red_flags or "无",
            ]
            bg = (
                QColor(235, 248, 238) if r.clinical_flag == "GREEN"
                else (QColor(255, 248, 225) if r.clinical_flag == "AMBER" else (QColor(255, 234, 232) if r.clinical_flag == "RED" else None))
            )
            for col, val in enumerate(vals):
                cell = QTableWidgetItem(val)
                if bg is not None:
                    cell.setBackground(bg)
                self.v3_table.setItem(row, col, cell)
            self.v3_table.item(row, 0).setData(32, r)
        self.v3_table.setSortingEnabled(True)

        unique_fams = len({r.clonotype_id for r in self.records if r.family_size > 0})
        g_cnt = sum(1 for r in self.records if r.clinical_flag == "GREEN")
        a_cnt = sum(1 for r in self.records if r.clinical_flag == "AMBER")
        r_cnt = sum(1 for r in self.records if r.clinical_flag == "RED")
        self.v3_stats.setText(
            f"显示 {len(filtered)}/{len(self.records)} 条 | 独立克隆家族（CDR-H3 ≥80%）：{unique_fams} 个 | "
            f"Jain 137 临床红绿灯：🟢 {g_cnt} / 🟡 {a_cnt} / 🔴 {r_cnt}"
        )

    def import_assay_table(self):
        if self._merged_df is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "导入湿实验表征数据表", "", "表格文件 (*.csv *.xlsx)")
        if path:
            self.merge_assay_path(path)

    def merge_assay_path(self, path: str):
        if self._result is None:
            return
        try:
            base = v3_screening_frame(self._result)
            merged, new_cols, matched = merge_assay_table(base, path, fuzzy_id=True)
        except Exception as exc:
            self.lead_status.setText("湿实验表合并失败：" + sanitize_error(str(exc)))
            return
        self._merged_df = merged
        self._assay_numeric_cols = new_cols
        self._populate_axis_combos()
        if new_cols:
            self.y_axis_combo.setCurrentIndex(self.y_axis_combo.findData(new_cols[0]))
        self.lead_status.setText(
            f"已合并 {Path(path).name}：匹配 {matched}/{len(base)} 条克隆，新增 {len(new_cols)} 个数值表征列（已同步纳入“导出 v3 筛选表”）。"
        )
        self.refresh_lead_plot()

    def refresh_lead_plot(self):
        if self._merged_df is None or self._merged_df.empty:
            self.lead_plot.set_data([], "", "")
            return
        x_col = self.x_axis_combo.currentData()
        y_col = self.y_axis_combo.currentData()
        if not x_col or not y_col or x_col not in self._merged_df.columns or y_col not in self._merged_df.columns:
            self.lead_plot.set_data([], "", "")
            return
        pts = []
        for _, row in self._merged_df.iterrows():
            pts.append({
                "id": row["antibody_id"],
                "x": row[x_col],
                "y": row[y_col],
                "flag": row.get("clinical_flag", "N/A"),
                "clonotype": row.get("clonotype_id", ""),
                "pi": row.get("fv_pi"),
                "mw": row.get("fv_mw_kda"),
            })
        self.lead_plot.set_data(pts, self.x_axis_combo.currentText(), self.y_axis_combo.currentText())

    def _on_scatter_point_selected(self, payload: dict):
        self.lead_selected_info.setText(
            f"选中克隆：{payload['id']}（家族 {payload.get('clonotype', '-')}，{flag_badge_zh(str(payload.get('flag', 'N/A')))}） | "
            f"{self.x_axis_combo.currentText()} = {payload['x']:.4g} | {self.y_axis_combo.currentText()} = {payload['y']:.4g} | "
            f"MW = {payload.get('mw', '-')} kDa | Fv pI = {payload.get('pi', '-')}"
        )

    def show_detail(self):
        row = self.table.currentRow()
        if row < 0 or row >= self.table.rowCount():
            self.detail.setText("请选择一条抗体记录以查看详情。")
            self.detail_table.setRowCount(0)
            self.refresh_transfer_actions()
            return
        record = self._selected_record(row)
        if not record:
            return
        self.refresh_transfer_actions()
        categories = {category: sum(risk.category == category for _, risk in record.risks) for category in ("脱酰胺化", "异构化", "氧化", "N-糖基化", "O-糖基化")}
        category_text = " | ".join(f"{category}: {count}" for category, count in categories.items())
        warnings = "; ".join(notice_zh(warning) for warning in record.warnings) or "无"
        self.detail.setText(
            f"{record.antibody_id} | 家族 {record.clonotype_id} | {flag_badge_zh(record.clinical_flag)} | "
            f"VH {record.vh_length} | VL {record.vl_length} | 规则计算分数 {record.risk_score} | {display_value(record.risk_level)} | {display_value(record.status)}\n"
            f"科学规则版本：{record.rule_version} | MW={record.fv_mw_kda} kDa | A280(0.1%)={record.fv_a280_01} | Fv pI={record.fv_pi}\n"
            f"类别：{category_text}\n警告：{warnings}"
        )
        self.detail_table.setRowCount(0)
        for chain, risk in record.risks:
            rr = self.detail_table.rowCount()
            self.detail_table.insertRow(rr)
            values = [chain, risk.position, risk.motif, risk.category, display_value(risk.region)]
            for col, value in enumerate(values):
                self.detail_table.setItem(rr, col, QTableWidgetItem(str(value)))
