"""Native chart widgets: candlesticks, indicator overlays, zones, drawings."""

from __future__ import annotations

import pandas as pd
import pyqtgraph as pg
from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QBrush, QColor, QPainter, QPicture
from PyQt5.QtWidgets import QGraphicsRectItem


class CandlestickItem(pg.GraphicsObject):
    def __init__(self, up: str = "#00c853", down: str = "#ff1744"):
        super().__init__()
        self.picture = QPicture()
        self.up = up
        self.down = down

    def set_data(self, data) -> None:
        self.picture = QPicture()
        painter = QPainter(self.picture)
        w = 0.4
        for (t, o, c, l, h) in data:
            color = self.up if c >= o else self.down
            painter.setPen(pg.mkPen(color))
            painter.setBrush(pg.mkBrush(color))
            painter.drawLine(QPointF(t, l), QPointF(t, h))
            top = max(o, c)
            painter.drawRect(QRectF(t - w, top, w * 2, abs(c - o) or 1e-9))
        painter.end()
        self.prepareGeometryChange()

    def paint(self, painter, *args) -> None:
        painter.drawPicture(0, 0, self.picture)

    def boundingRect(self):
        return QRectF(self.picture.boundingRect())


class NativeChart(pg.PlotWidget):
    """pyqtgraph price chart with EMA overlays, zones and drawing tools."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.showGrid(x=True, y=True, alpha=0.3)
        self.setLabel("left", "قیمت / Price")
        self.candles = CandlestickItem()
        self.addItem(self.candles)
        self.ema20_line = self.plot(pen=pg.mkPen("#FFD700", width=1.5))
        self.ema50_line = self.plot(pen=pg.mkPen("#00BFFF", width=1.5))
        self.bb_upper = self.plot(pen=pg.mkPen("#9e9e9e", width=1, style=Qt.DotLine))
        self.bb_lower = self.plot(pen=pg.mkPen("#9e9e9e", width=1, style=Qt.DotLine))
        self.entries: list = []
        self.zone_items: list = []
        self.drawing_items: list = []
        self.tool_mode = "none"
        self.pending_point = None
        self.on_status = lambda msg: None
        self.scene().sigMouseClicked.connect(self._on_click)

    # ------------------------------------------------------------------ data
    def set_ohlcv(self, df: pd.DataFrame, *, show_bb: bool = False) -> None:
        data = [(i, r["open"], r["close"], r["low"], r["high"])
                for i, (_, r) in enumerate(df.iterrows())]
        self.candles.set_data(data)
        xs = list(range(len(df)))
        ema20 = df["close"].ewm(span=20).mean()
        ema50 = df["close"].ewm(span=50).mean()
        self.ema20_line.setData(xs, ema20.values)
        self.ema50_line.setData(xs, ema50.values)
        if show_bb and len(df) >= 20:
            mid = df["close"].rolling(20).mean()
            sd = df["close"].rolling(20).std()
            self.bb_upper.setData(xs, (mid + 2 * sd).values)
            self.bb_lower.setData(xs, (mid - 2 * sd).values)
        else:
            self.bb_upper.clear()
            self.bb_lower.clear()
        ticks = [(i, str(df.index[i])[:16]) for i in range(0, len(df), max(1, len(df) // 8))]
        self.getAxis("bottom").setTicks([ticks])

    def set_zones(self, zones: list[dict]) -> None:
        for item in self.zone_items:
            try:
                self.removeItem(item)
            except Exception:
                pass
        self.zone_items = []
        colors = {
            "support": (0, 200, 83, 40), "resistance": (255, 23, 68, 40),
            "bull_ob": (0, 255, 0, 45), "bear_ob": (255, 0, 0, 45),
            "bull_fvg": (0, 255, 255, 35), "bear_fvg": (255, 165, 0, 35),
        }
        for zone in zones:
            if not zone or zone.get("low") is None:
                continue
            brush = colors.get(zone.get("kind", ""), (150, 150, 150, 35))
            item = pg.LinearRegionItem(values=(zone["low"], zone["high"]),
                                       orientation="horizontal", movable=False,
                                       brush=brush, pen=pg.mkPen("transparent"))
            self.addItem(item)
            self.zone_items.append(item)

    def set_trade_markers(self, trades: list[dict]) -> None:
        for item in self.entries:
            try:
                self.removeItem(item)
            except Exception:
                pass
        self.entries = []
        for t in trades[-50:]:
            idx = t.get("index")
            px = t.get("filled_entry")
            if idx is None or px is None:
                continue
            color = "#00e676" if t.get("side") == "long" else "#ff5252"
            marker = pg.ScatterPlotItem(x=[idx], y=[px], symbol="t1" if t.get("side") == "long" else "t",
                                        brush=color, size=12)
            self.addItem(marker)
            self.entries.append(marker)

    # ---------------------------------------------------------------- drawing
    def set_tool(self, mode: str) -> None:
        self.tool_mode = mode
        self.pending_point = None

    def clear_drawings(self) -> None:
        for item in self.drawing_items:
            try:
                self.removeItem(item)
            except Exception:
                pass
        self.drawing_items = []

    def _on_click(self, ev) -> None:
        if self.tool_mode == "none":
            return
        vb = self.getViewBox()
        pos = vb.mapSceneToView(ev.scenePos())
        x, y = pos.x(), pos.y()
        if self.tool_mode == "hline":
            item = pg.InfiniteLine(pos=y, angle=0, movable=True, pen=pg.mkPen("#00FFFF", width=2))
            self.addItem(item)
            self.drawing_items.append(item)
            return
        if self.tool_mode == "vline":
            item = pg.InfiniteLine(pos=x, angle=90, movable=True, pen=pg.mkPen("#00FFFF", width=2))
            self.addItem(item)
            self.drawing_items.append(item)
            return
        if self.pending_point is None:
            self.pending_point = (x, y)
            self.on_status("نقطه اول ثبت شد، نقطه دوم را بزن")
            return
        x1, y1 = self.pending_point
        self.pending_point = None
        if self.tool_mode == "trend":
            item = self.plot([x1, x], [y1, y], pen=pg.mkPen("#00FFFF", width=2))
            self.drawing_items.append(item)
        elif self.tool_mode == "channel":
            offset = abs(y - y1) * 0.5 + (y * 0.01)
            i1 = self.plot([x1, x], [y1, y], pen=pg.mkPen("#FF00FF", width=2))
            i2 = self.plot([x1, x], [y1 + offset, y + offset], pen=pg.mkPen("#FF00FF", width=2))
            self.drawing_items.extend([i1, i2])
        elif self.tool_mode == "rect":
            rx, ry = min(x1, x), min(y1, y)
            item = QGraphicsRectItem(rx, ry, abs(x - x1), abs(y - y1))
            item.setPen(pg.mkPen("#FFFF00", width=2))
            item.setBrush(QBrush(QColor(255, 255, 0, 40)))
            self.addItem(item)
            self.drawing_items.append(item)


class SeriesPlot(pg.PlotWidget):
    """Small single/multi-series plot (RSI, MACD, equity curves...)."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setTitle(title)
        self.showGrid(x=True, y=True, alpha=0.3)
        self._items = []

    def set_series(self, series: dict[str, list], bands: list[float] | None = None) -> None:
        self.clear()
        self._items = []
        colors = ["#58a6ff", "#ffab70", "#00e676", "#ff5252", "#c792ea"]
        for i, (name, values) in enumerate(series.items()):
            item = self.plot(list(range(len(values))), list(values),
                             pen=pg.mkPen(colors[i % len(colors)], width=1.5), name=name)
            self._items.append(item)
        if bands:
            for level in bands:
                line = pg.InfiniteLine(pos=level, angle=0, movable=False,
                                       pen=pg.mkPen("#9e9e9e", width=1, style=Qt.DashLine))
                self.addItem(line)
                self._items.append(line)
