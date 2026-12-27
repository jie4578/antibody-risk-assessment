"""Express wet-lab enzyme kinetics panel (Pain Point 6).

Supports:
  - Direct TSV/CSV paste OR 96-well plate (signal + layout matrix) import
  - Automatic flagging/exclusion of censored instrument readouts (<LOQ, OVRFLW)
  - Michaelis-Menten (+ Wilks 95% profile-likelihood asymmetric CIs),
    Substrate Inhibition, and Hill cooperative kinetics
  - Exact kcat (s^-1) and catalytic efficiency kcat/Km (M^-1 s^-1)
  - Side-by-side Mutant vs WT fold-change comparison + native Qt curves & bar chart
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDoubleSpinBox, QFileDialog, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from protein_engineering.express_kinetics import (
    ExpressFitResult,
    VariantComparisonRow,
    compare_variants_to_wt,
    fit_express_kinetics,
    parse_96well_plate_matrix,
    parse_kinetics_table_text,
)

_PALETTE = [
    QColor("#106a70"), QColor("#d96b27"), QColor("#2b6cb0"),
    QColor("#805ad5"), QColor("#2f855a"), QColor("#c53030"),
]

DEMO_WT_VS_MUTANT = """variant,S,v
WT,2,0.45
WT,5,1.02
WT,10,1.65
WT,20,2.52
WT,40,3.31
WT,80,4.02
WT,160,4.43
WT,320,OVRFLW
M1_Improved,2,1.10
M1_Improved,5,2.25
M1_Improved,10,3.40
M1_Improved,20,4.95
M1_Improved,40,6.20
M1_Improved,80,7.15
M1_Improved,160,7.70
M2_LowKm,2,0.95
M2_LowKm,5,1.88
M2_LowKm,10,2.78
M2_LowKm,20,3.55
M2_LowKm,40,4.08
M2_LowKm,80,4.42
M2_LowKm,160,4.61
"""

DEMO_SUB_INH = """variant,S,v
WT_SubInh,1,1.64
WT_SubInh,2,2.80
WT_SubInh,5,4.71
WT_SubInh,10,6.18
WT_SubInh,20,6.71
WT_SubInh,50,5.80
WT_SubInh,100,4.35
WT_SubInh,200,2.84
WT_SubInh,500,1.38
"""

DEMO_PLATE_SIGNAL = """\t1\t2\t3\t4\t5\t6\t7\t8
A\t0.10\t0.55\t1.12\t1.75\t2.62\t3.41\t4.12\t4.53
B\t0.10\t1.20\t2.35\t3.50\t5.05\t6.30\t7.25\tOVRFLW
"""

DEMO_PLATE_LAYOUT = """\t1\t2\t3\t4\t5\t6\t7\t8
A\tBLANK\tWT:2\tWT:5\tWT:10\tWT:20\tWT:40\tWT:80\tWT:160
B\tBLANK\tM1:2\tM1:5\tM1:10\tM1:20\tM1:40\tM1:80\tM1:160
"""


class ExpressKineticsChart(QWidget):
    """Dual native Qt plot: left = fitted saturation curves; right = fold-change vs WT."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fits: List[ExpressFitResult] = []
        self._rows: List[VariantComparisonRow] = []
        self.setMinimumHeight(260)
        self.setMinimumWidth(400)

    def set_results(self, fits: List[ExpressFitResult], rows: List[VariantComparisonRow]) -> None:
        self._fits = list(fits)
        self._rows = list(rows)
        self.update()

    def _eval_curve(self, f: ExpressFitResult, xs: np.ndarray) -> np.ndarray:
        if f.model == "substrate_inhibition" and f.extra_param_value:
            return f.vmax * xs / (f.km + xs * (1.0 + xs / f.extra_param_value))
        if f.model == "hill" and f.extra_param_value:
            n = f.extra_param_value
            xn = np.power(np.maximum(xs, 0.0), n)
            return f.vmax * xn / (f.km ** n + xn)
        return f.vmax * xs / (f.km + xs)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#ffffff"))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._fits:
            p.setPen(QColor("#5b7083"))
            p.drawText(20, 36, "点击“一键拟合与 WT 对比”后，左侧展示动力学拟合曲线，右侧展示相对 WT 催化效率倍数。")
            return

        w, h = self.width(), self.height()
        mid = int(w * 0.62)

        # --- Left panel: saturation curves ---
        l, t, r, b = 58, 28, mid - 20, h - 42
        pw, ph = max(40, r - l), max(40, b - t)
        s_max = max(max(f.substrates) for f in self._fits) * 1.05
        v_max = max(max(max(f.observed_rates), max(f.fitted_rates)) for f in self._fits) * 1.12
        s_max = max(s_max, 1e-6)
        v_max = max(v_max, 1e-6)

        p.setPen(QPen(QColor("#486175"), 1.2))
        p.drawLine(QPointF(l, t), QPointF(l, b))
        p.drawLine(QPointF(l, b), QPointF(r, b))
        p.setPen(QColor("#1b3449"))
        p.drawText(l, 18, f"酶动力学拟合曲线（{self._fits[0].model}）")
        p.drawText(l, b + 16, "0")
        p.drawText(r - 48, b + 16, f"{s_max:.3g} {self._fits[0].substrate_unit}")
        p.drawText(6, t + 10, f"{v_max:.3g}")
        p.drawText(6, b, "0")

        xs = np.linspace(0.0, s_max, 80)
        for idx, fit in enumerate(self._fits):
            col = _PALETTE[idx % len(_PALETTE)]
            ys = self._eval_curve(fit, xs)
            poly = QPolygonF([QPointF(l + (x / s_max) * pw, b - (y / v_max) * ph) for x, y in zip(xs, ys)])
            p.setPen(QPen(col, 2.0))
            p.drawPolyline(poly)
            p.setBrush(col)
            for sx, sy in zip(fit.substrates, fit.observed_rates):
                px = l + (sx / s_max) * pw
                py = b - (sy / v_max) * ph
                p.drawEllipse(QPointF(px, py), 3.3, 3.3)
            # Legend
            lx = r - 115
            ly = t + 14 + idx * 16
            p.drawText(lx, ly, f"● {fit.variant[:14]}")

        # --- Right panel: Fold-change vs WT bar chart ---
        rl, rt, rr, rb = mid + 28, 28, w - 18, h - 42
        rpw, rph = max(40, rr - rl), max(40, rb - rt)
        p.setPen(QPen(QColor("#486175"), 1.2))
        p.drawLine(QPointF(rl, rt), QPointF(rl, rb))
        p.drawLine(QPointF(rl, rb), QPointF(rr, rb))
        p.setPen(QColor("#1b3449"))
        p.drawText(rl, 18, "相对 WT 催化效率 (kcat/Km) 倍数")

        vals = [row.fold_kcat_km_vs_wt or 0.0 for row in self._rows]
        ymax = max(max(vals, default=1.0) * 1.2, 1.2)
        # 1.0x WT reference dashed line
        y_wt = rb - (1.0 / ymax) * rph
        p.setPen(QPen(QColor("#a0aec0"), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(rl, y_wt), QPointF(rr, y_wt))

        n = max(1, len(self._rows))
        bar_w = min(44.0, (rpw - 16.0) / n * 0.65)
        step = rpw / n
        for idx, row in enumerate(self._rows):
            val = row.fold_kcat_km_vs_wt or 0.0
            bx = rl + idx * step + (step - bar_w) / 2.0
            bh = (val / ymax) * rph
            col = _PALETTE[idx % len(_PALETTE)]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRect(QRectF(bx, rb - bh, bar_w, bh))
            p.setPen(QColor("#1b3449"))
            p.drawText(QPointF(bx, rb - bh - 4), f"{val:.2f}x")
            p.drawText(QPointF(bx, rb + 15), row.variant[:10])


class ExpressKineticsPanel(QWidget):
    """Low-friction wet-lab kinetics workspace inside Page 7."""

    COLUMNS = [
        "变体", "模型", "Vmax", "Vmax 95%剖面CI", "Km / K0.5", "Km 95%剖面CI",
        "kcat (s⁻¹)", "kcat/Km (M⁻¹s⁻¹)", "R²", "相对WT倍数(效率)", "诊断/警告",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fits: List[ExpressFitResult] = []
        self._rows: List[VariantComparisonRow] = []

        root = QVBoxLayout(self)
        intro = QLabel(
            "快速湿实验动力学分析：直接粘贴 [S], v 表或 96 孔板矩阵即可拟合 Michaelis–Menten（含 Wilks 95% 剖面似然非对称置信区间）、"
            "底物抑制或 Hill 协同模型，自动处理 <LOQ / OVRFLW 删失值、换算 kcat / (kcat/Km) 并对比 WT 倍数。"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        # Row 1: Mode & Model (flexible widths so narrow windows never overflow horizontally)
        top = QHBoxLayout()
        self.mode_combo = QComboBox()
        self.mode_combo.setMinimumWidth(0)
        self.mode_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mode_combo.setMinimumContentsLength(10)
        self.mode_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.mode_combo.addItem("长表模式 (variant, S, v)", "table")
        self.mode_combo.addItem("96 孔板矩阵 (信号 + 板位图)", "plate")
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(0)
        self.model_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model_combo.setMinimumContentsLength(12)
        self.model_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.model_combo.addItem("Michaelis–Menten (95% 剖面 CI)", "michaelis_menten")
        self.model_combo.addItem("底物抑制 (Substrate Inhibition, Ki)", "substrate_inhibition")
        self.model_combo.addItem("Hill 协同动力学 (K0.5, n_H)", "hill")
        self.fit_button = QPushButton("一键拟合与 WT 对比")
        self.fit_button.setObjectName("primary")
        self.export_button = QPushButton("导出 XLSX")
        self.export_button.setEnabled(False)
        top.addWidget(QLabel("输入"))
        top.addWidget(self.mode_combo, 1)
        top.addWidget(QLabel("模型"))
        top.addWidget(self.model_combo, 1)
        top.addWidget(self.fit_button)
        top.addWidget(self.export_button)
        root.addLayout(top)

        # Row 2: Units & Enzyme concentration
        params = QHBoxLayout()
        self.sub_unit = QComboBox()
        self.sub_unit.addItems(["uM", "mM", "nM", "M"])
        self.rate_unit = QComboBox()
        self.rate_unit.addItems(["uM/min", "uM/s", "nM/min", "nM/s", "mM/min"])
        self.enzyme_conc = QDoubleSpinBox()
        self.enzyme_conc.setRange(0.0, 1e6)
        self.enzyme_conc.setDecimals(3)
        self.enzyme_conc.setValue(10.0)
        self.enzyme_conc.setToolTip("设为 0 时不换算 kcat")
        self.enzyme_unit = QComboBox()
        self.enzyme_unit.addItems(["nM", "uM", "pM", "mM"])
        self.wt_name = QLineEdit("WT")
        self.wt_name.setMaximumWidth(100)
        for lbl, w in (("底物", self.sub_unit), ("速率", self.rate_unit), ("酶浓度 [E]", self.enzyme_conc), ("单位", self.enzyme_unit), ("WT 对照", self.wt_name)):
            params.addWidget(QLabel(lbl))
            params.addWidget(w)
        params.addStretch()
        root.addLayout(params)

        # Row 3: Quick one-click demos
        demos = QHBoxLayout()
        demos.addWidget(QLabel("一键示例："))
        self.demo_wt_btn = QPushButton("WT vs 突变体（含 OVRFLW）")
        self.demo_plate_btn = QPushButton("96 孔板矩阵")
        self.demo_inh_btn = QPushButton("底物抑制（Ki）")
        demos.addWidget(self.demo_wt_btn)
        demos.addWidget(self.demo_plate_btn)
        demos.addWidget(self.demo_inh_btn)
        demos.addStretch()
        root.addLayout(demos)

        # Input editors
        inputs = QHBoxLayout()
        self.primary_input = QPlainTextEdit()
        self.primary_input.setPlaceholderText("粘贴两列 (S, v) 或三列 (variant, S, v)，支持制表符/逗号分隔与 OVRFLW/<LOQ 标记")
        self.primary_input.setMaximumHeight(130)
        self.layout_input = QPlainTextEdit()
        self.layout_input.setPlaceholderText("96 孔板板位图（例如 BLANK、WT:20、M1:160）")
        self.layout_input.setMaximumHeight(130)
        self.layout_input.setVisible(False)
        inputs.addWidget(self.primary_input, 1)
        inputs.addWidget(self.layout_input, 1)
        root.addLayout(inputs)

        self.status = QLabel("可直接点击上方“示例”按钮一键体验，或从 Excel/酶标仪粘贴原始数据。")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(135)
        root.addWidget(self.table)

        self.chart = ExpressKineticsChart()
        root.addWidget(self.chart)

        # Connections
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        self.demo_wt_btn.clicked.connect(self._load_wt_demo)
        self.demo_plate_btn.clicked.connect(self._load_plate_demo)
        self.demo_inh_btn.clicked.connect(self._load_inh_demo)
        self.fit_button.clicked.connect(self.run_fit)
        self.export_button.clicked.connect(self.export_xlsx)

    def _mode_changed(self):
        is_plate = self.mode_combo.currentData() == "plate"
        self.layout_input.setVisible(is_plate)

    def _load_wt_demo(self):
        self.mode_combo.setCurrentIndex(0)
        self.model_combo.setCurrentIndex(0)
        self.wt_name.setText("WT")
        self.enzyme_conc.setValue(10.0)
        self.primary_input.setPlainText(DEMO_WT_VS_MUTANT.strip())
        self.run_fit()

    def _load_plate_demo(self):
        self.mode_combo.setCurrentIndex(1)
        self.model_combo.setCurrentIndex(0)
        self.wt_name.setText("WT")
        self.enzyme_conc.setValue(10.0)
        self.primary_input.setPlainText(DEMO_PLATE_SIGNAL.strip())
        self.layout_input.setPlainText(DEMO_PLATE_LAYOUT.strip())
        self.run_fit()

    def _load_inh_demo(self):
        self.mode_combo.setCurrentIndex(0)
        self.model_combo.setCurrentIndex(1)
        self.wt_name.setText("WT_SubInh")
        self.enzyme_conc.setValue(10.0)
        self.primary_input.setPlainText(DEMO_SUB_INH.strip())
        self.run_fit()

    def run_fit(self):
        mode = self.mode_combo.currentData()
        model = self.model_combo.currentData()
        wt = self.wt_name.text().strip() or "WT"
        e_conc = self.enzyme_conc.value() if self.enzyme_conc.value() > 0 else None

        try:
            if mode == "plate":
                grouped, censored = parse_96well_plate_matrix(
                    self.primary_input.toPlainText(),
                    self.layout_input.toPlainText(),
                )
            else:
                grouped, censored = parse_kinetics_table_text(
                    self.primary_input.toPlainText(),
                    default_variant=wt,
                )
        except Exception as exc:
            self.status.setText(f"输入解析失败：{exc}")
            return

        if not grouped:
            self.status.setText("未解析出有效底物-速率数据点，请检查粘贴格式。")
            return

        fits: List[ExpressFitResult] = []
        errors: List[str] = []
        for var, (s_list, v_list) in grouped.items():
            n_cens = sum(1 for c in censored if c.variant == var)
            try:
                fits.append(
                    fit_express_kinetics(
                        s_list,
                        v_list,
                        variant=var,
                        model=model,
                        substrate_unit=self.sub_unit.currentText(),
                        rate_unit=self.rate_unit.currentText(),
                        enzyme_conc=e_conc,
                        enzyme_unit=self.enzyme_unit.currentText(),
                        n_censored=n_cens,
                    )
                )
            except Exception as exc:
                errors.append(f"{var}: {exc}")

        if not fits:
            self.status.setText("拟合失败：" + "；".join(errors))
            return

        rows = compare_variants_to_wt(fits, wt_variant=wt)
        self._fits = fits
        self._rows = rows
        self.export_button.setEnabled(True)

        self.table.setRowCount(0)
        for row in rows:
            idx = self.table.rowCount()
            self.table.insertRow(idx)
            fit_obj = next(f for f in fits if f.variant == row.variant)
            extra = f" ({fit_obj.extra_param_name}={fit_obj.extra_param_value:.3g})" if fit_obj.extra_param_name and fit_obj.extra_param_value is not None else ""
            vals = [
                row.variant + (" [WT]" if row.is_wt else ""),
                row.model + extra,
                f"{row.vmax:.4g} {fit_obj.rate_unit}",
                row.vmax_ci_text,
                f"{row.km:.4g} {fit_obj.substrate_unit}",
                row.km_ci_text,
                f"{row.kcat_s_inv:.4g}" if row.kcat_s_inv is not None else "-",
                f"{row.kcat_over_km:.3e}" if row.kcat_over_km is not None else "-",
                f"{row.r_squared:.4f}" if row.r_squared == row.r_squared else "-",
                f"{row.fold_kcat_km_vs_wt:.2f}x" if row.fold_kcat_km_vs_wt is not None else "-",
                row.warnings or "正常",
            ]
            for col, val in enumerate(vals):
                self.table.setItem(idx, col, QTableWidgetItem(val))

        self.chart.set_results(fits, rows)
        cens_msg = f"；自动标记并排除 {len(censored)} 个删失/超量程点" if censored else ""
        err_msg = f"；跳过失败变体：{'；'.join(errors)}" if errors else ""
        self.status.setText(f"已完成 {len(fits)} 个变体拟合（{model}）{cens_msg}{err_msg}。")

    def export_xlsx(self):
        if not self._rows:
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出酶动力学结果", "express_enzyme_kinetics.xlsx", "Excel 文件 (*.xlsx)")
        if not path:
            return
        df = pd.DataFrame([
            {
                "Variant": r.variant,
                "Is_WT": r.is_wt,
                "Model": r.model,
                "Vmax": r.vmax,
                "Vmax_95%_Profile_CI": r.vmax_ci_text,
                "Km_or_K05": r.km,
                "Km_95%_Profile_CI": r.km_ci_text,
                "kcat_s-1": r.kcat_s_inv,
                "kcat_over_Km_M-1s-1": r.kcat_over_km,
                "R2": r.r_squared,
                "Fold_Vmax_vs_WT": r.fold_vmax_vs_wt,
                "Fold_Km_vs_WT": r.fold_km_vs_wt,
                "Fold_Efficiency_vs_WT": r.fold_kcat_km_vs_wt,
                "Warnings": r.warnings,
            }
            for r in self._rows
        ])
        with pd.ExcelWriter(Path(path), engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Kinetics_Summary")
        self.status.setText(f"酶动力学结果已导出：{Path(path).name}")
