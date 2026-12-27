"""Native Qt 2D Lead Selection Scatter Plot (no matplotlib dependency).

Allows wet-lab researchers to merge sequence/biophysics features with external
wet-lab assay tables (Titer, SEC%, Tm, HIC, ELISA EC50, SPR KD) and visually
pick Pareto-optimal Lead candidates colored by Jain 137 clinical traffic lights.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


_FLAG_COLORS: Dict[str, QColor] = {
    "GREEN": QColor("#1b8a5a"),
    "AMBER": QColor("#d9822b"),
    "RED": QColor("#c93b3b"),
    "N/A": QColor("#4e6d88"),
}


class LeadScatterPlot(QWidget):
    """Interactive 2D scatter plot widget with click-to-inspect clone callback."""

    point_selected = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._points: List[Dict[str, object]] = []
        self._screen_pts: List[Tuple[float, float, Dict[str, object]]] = []
        self._x_label = ""
        self._y_label = ""
        self._selected_id: Optional[str] = None
        self.setMinimumHeight(290)
        self.setMinimumWidth(520)

    def set_data(self, points: List[Dict[str, object]], x_label: str, y_label: str) -> None:
        """Set scatter points: each dict must have 'id', 'x', 'y', 'flag'."""
        valid = []
        for p in points:
            try:
                xv = float(p["x"])
                yv = float(p["y"])
            except (KeyError, TypeError, ValueError):
                continue
            if math.isfinite(xv) and math.isfinite(yv):
                valid.append(dict(p, x=xv, y=yv))
        self._points = valid
        self._x_label = x_label
        self._y_label = y_label
        self._selected_id = None
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#ffffff"))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._screen_pts = []

        w, h = self.width(), self.height()
        if not self._points:
            painter.setPen(QColor("#5b7083"))
            painter.drawText(24, 40, "尚未绘制散点图：请先完成批量分析，并选择 X / Y 指标（可导入湿实验表征表合并）。")
            return

        left, top, right, bottom = 74, 30, w - 28, h - 52
        pw, ph = max(40, right - left), max(40, bottom - top)

        xs = [float(p["x"]) for p in self._points]
        ys = [float(p["y"]) for p in self._points]
        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        x_pad = (x_max - x_min) * 0.08 if x_max > x_min else 1.0
        y_pad = (y_max - y_min) * 0.10 if y_max > y_min else 1.0
        x0, x1 = x_min - x_pad, x_max + x_pad
        y0, y1 = y_min - y_pad, y_max + y_pad

        # Light grid & axes
        painter.setPen(QPen(QColor("#e7eef4"), 1))
        for k in range(1, 5):
            gx = left + pw * k / 4.0
            gy = top + ph * k / 4.0
            painter.drawLine(QPointF(gx, top), QPointF(gx, bottom))
            painter.drawLine(QPointF(left, gy), QPointF(right, gy))

        painter.setPen(QPen(QColor("#486175"), 1.2))
        painter.drawLine(QPointF(left, top), QPointF(left, bottom))
        painter.drawLine(QPointF(left, bottom), QPointF(right, bottom))

        # Axis ticks & titles
        painter.setPen(QColor("#2c3e50"))
        painter.drawText(left, 18, f"Lead 候选筛选图（N={len(self._points)}）· 🟢常规 🟡边缘 🔴红灯 · 点击散点查看克隆")
        painter.drawText(left, bottom + 18, f"{x0:.4g}")
        painter.drawText(right - 56, bottom + 18, f"{x1:.4g}")
        painter.drawText(8, top + 10, f"{y1:.4g}")
        painter.drawText(8, bottom, f"{y0:.4g}")
        painter.drawText(left + pw // 3, h - 10, f"X: {self._x_label}")
        painter.drawText(8, top - 12 if top > 20 else 14, f"Y: {self._y_label[:22]}")

        # Draw points
        for p in self._points:
            sx = left + (float(p["x"]) - x0) / (x1 - x0) * pw
            sy = bottom - (float(p["y"]) - y0) / (y1 - y0) * ph
            flag = str(p.get("flag", "N/A"))
            color = _FLAG_COLORS.get(flag, _FLAG_COLORS["N/A"])
            is_sel = (self._selected_id is not None and str(p["id"]) == self._selected_id)
            radius = 6.5 if is_sel else 4.6
            painter.setPen(QPen(QColor("#102a43") if is_sel else QColor("#ffffff"), 1.6 if is_sel else 0.8))
            painter.setBrush(color)
            painter.drawEllipse(QPointF(sx, sy), radius, radius)
            if is_sel or len(self._points) <= 18:
                painter.setPen(QColor("#102a43"))
                painter.drawText(QPointF(sx + 7, sy - 4), str(p["id"])[:16])
            self._screen_pts.append((sx, sy, p))

    def mousePressEvent(self, event) -> None:
        if not self._screen_pts:
            return
        pos = event.position()
        mx, my = pos.x(), pos.y()
        best = None
        best_d2 = 14.0 * 14.0
        for sx, sy, payload in self._screen_pts:
            d2 = (sx - mx) ** 2 + (sy - my) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best = payload
        if best is not None:
            self._selected_id = str(best["id"])
            self.update()
            self.point_selected.emit(best)
