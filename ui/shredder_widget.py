import math
import os
import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from core.sound import ShredSoundPlayer
from core.wiper import secure_delete_target
from ui.theme import Theme

EFFECT_MODES: tuple[tuple[str, str, str], ...] = (
    ("strips", "条纸", "条状碎纸（默认）"),
    ("confetti", "颗粒", "粒状碎屑"),
    ("vaporize", "气化", "光束气化"),
    ("reel", "卷绞", "磁带卷绞"),
)
VALID_EFFECT_MODES: frozenset[str] = frozenset(m for m, _, _ in EFFECT_MODES)
UPPER_BOX_RADIUS: float = 8.0
TRAY_BOX_RADIUS: float = 10.0


@dataclass
class PaperItem:
    path: str
    label: str
    y: float
    target_y: float
    width: float = 212.0
    height: float = 42.0
    shredded: bool = False
    submitted: bool = False
    jitter_x: float = 0.0


@dataclass
class ConfettiStrip:
    x: float
    y: float
    vx: float
    vy: float
    w: float
    h: float
    angle: float
    v_angle: float
    color: QColor
    shade_color: QColor
    phase: float
    kind: str = "strips"
    alpha: float = 255.0


def _panel_gap() -> float:
    return 12.0


class ShredderWidget(QWidget):
    def __init__(self, custom_wav_path: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("桌面粉碎器")
        self._settings = QSettings("ShredderPro", "DesktopShredder")
        self._mini_mode: bool = False
        self._ball_mode: bool = False
        self._auto_dock_after_shred: bool = False
        self._dock_edge: str = "right"
        self._pending_dock_edge: str | None = None
        self._effect_mode: str = self._load_saved_effect_mode()
        self.setFixedSize(*Theme.FULL_SIZE)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._drag_pos: QPointF | None = None
        self._press_pos: QPointF | None = None
        self._moved_during_drag: bool = False
        self._hover_drop: bool = False
        self._hover_btn: str | None = None
        self._pressed_btn: str | None = None
        self._hover_effect_mode: str | None = None
        self._pressed_effect_mode: str | None = None
        self._papers: list[PaperItem] = []
        self._strips: list[ConfettiStrip] = []
        self._status_msg: str = "拖入文件或文件夹彻底粉碎"
        self._led_color: QColor = Theme.LED_IDLE

        # 粉碎模式长条框平滑过渡状态
        self._selector_thumb_x: float | None = None
        self._selector_thumb_w: float | None = None
        self._mode_hover_anim: dict[str, float | int] = dict[str, float | int](
            (m, 0.0) for m, _, _ in EFFECT_MODES
        )

        self._clock = QElapsedTimer()
        self._clock.start()
        self._last_tick_ms: int = self._clock.elapsed()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="shredder-worker")

        project_root = Path(__file__).resolve().parent.parent
        protected: set[str] = set()
        for rel in (
                "main.py",
                "ui/shredder_widget.py",
                "ui/theme.py",
                "core/sound.py",
                "core/wiper.py",
        ):
            candidate = project_root / rel
            if candidate.exists():
                protected.add(str(candidate.resolve()))
        protected.add(str(Path(__file__).resolve()))
        self._protected_files = protected
        self._sound = ShredSoundPlayer(self, custom_wav_path=custom_wav_path)

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

        self._reset_timer = QTimer(self)
        self._reset_timer.setSingleShot(True)
        self._reset_timer.timeout.connect(self._reset_idle)

        self._dock_timer = QTimer(self)
        self._dock_timer.setSingleShot(True)
        self._dock_timer.timeout.connect(self._dock_to_ball)

    def _load_saved_effect_mode(self) -> str:
        saved = self._settings.value("effect_mode", "strips")
        if isinstance(saved, str) and saved in VALID_EFFECT_MODES:
            return saved
        return "strips"

    def _save_effect_mode(self, mode: str) -> None:
        self._settings.setValue("effect_mode", mode)
        self._settings.sync()

    def set_effect_mode(self, mode: str) -> None:
        if mode not in VALID_EFFECT_MODES or mode == self._effect_mode:
            return
        self._effect_mode = mode
        self._save_effect_mode(mode)
        self._strips.clear()
        self.update()

    def _delta_sec(self) -> float:
        now = self._clock.elapsed()
        dt_ms = now - self._last_tick_ms
        self._last_tick_ms = now
        if dt_ms <= 0:
            return 0.016
        return min(0.05, dt_ms / 1000.0)

    def _reset_idle(self) -> None:
        if not self._papers:
            self._led_color = Theme.LED_IDLE
            self._status_msg = "拖入文件或文件夹彻底粉碎"
            self.update()

    def _current_screen_avail_rect(self):
        screen = (
                self.screen()
                or QApplication.screenAt(self.geometry().center())
                or QApplication.primaryScreen()
        )
        return screen.availableGeometry()

    def center_on_screen(self) -> None:
        avail = self._current_screen_avail_rect()
        x = int(avail.left() + (avail.width() - self.width()) / 2.0)
        y = int(avail.top() + (avail.height() - self.height()) / 2.0)
        self.move(x, y)

    def _nearest_edge(self) -> str:
        avail = self._current_screen_avail_rect()
        c = self.geometry().center()
        dists = {
            "left": abs(c.x() - avail.left()),
            "right": abs(avail.right() - c.x()),
            "top": abs(c.y() - avail.top()),
            "bottom": abs(avail.bottom() - c.y()),
        }
        return min(dists, key=lambda edge: dists[edge])

    def _detect_drag_dock_edge(self, desired_x: int, desired_y: int, global_pos: QPointF) -> str | None:
        """检测拖动完整机身时是否触达或越过屏幕边缘，返回吸附方向"""
        avail = self._current_screen_avail_rect()
        w, h = self.width(), self.height()
        push_threshold = 18
        cursor_threshold = 10

        candidates: list[tuple[int, str]] = []
        if desired_x <= avail.left() - push_threshold or global_pos.x() <= avail.left() + cursor_threshold:
            candidates.append((avail.left() - desired_x, "left"))
        if desired_x + w >= avail.right() + push_threshold or global_pos.x() >= avail.right() - cursor_threshold:
            candidates.append(((desired_x + w) - avail.right(), "right"))
        if desired_y <= avail.top() - push_threshold or global_pos.y() <= avail.top() + cursor_threshold:
            candidates.append((avail.top() - desired_y, "top"))
        if desired_y + h >= avail.bottom() + push_threshold or global_pos.y() >= avail.bottom() - cursor_threshold:
            candidates.append(((desired_y + h) - avail.bottom(), "bottom"))

        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    def _snap_ball_to_edge(self, edge: str | None = None) -> None:
        avail = self._current_screen_avail_rect()
        margin = Theme.EDGE_SNAP_MARGIN
        w, h = self.width(), self.height()
        target = edge or self._nearest_edge()
        self._dock_edge = target

        x, y = self.x(), self.y()
        if target == "right":
            x = avail.right() - w - margin
            y = max(avail.top() + margin, min(avail.bottom() - h - margin, y))
        elif target == "left":
            x = avail.left() + margin
            y = max(avail.top() + margin, min(avail.bottom() - h - margin, y))
        elif target == "top":
            x = max(avail.left() + margin, min(avail.right() - w - margin, x))
            y = avail.top() + margin
        elif target == "bottom":
            x = max(avail.left() + margin, min(avail.right() - w - margin, x))
            y = avail.bottom() - h - margin
        self.move(int(x), int(y))

    def _snap_window_to_edge(self, desired_x: int, desired_y: int, threshold: int = 22) -> tuple[int, int]:
        avail = self._current_screen_avail_rect()
        margin = Theme.EDGE_SNAP_MARGIN
        w, h = self.width(), self.height()

        min_x = avail.left() + margin
        max_x = avail.right() - w - margin
        min_y = avail.top() + margin
        max_y = avail.bottom() - h - margin

        x = max(min_x, min(max_x, desired_x))
        y = max(min_y, min(max_y, desired_y))

        if abs(desired_x - min_x) <= threshold:
            x = min_x
        elif abs(max_x - desired_x) <= threshold:
            x = max_x

        if abs(desired_y - min_y) <= threshold:
            y = min_y
        elif abs(max_y - desired_y) <= threshold:
            y = max_y

        return int(x), int(y)

    def _clamp_full_to_screen(self) -> None:
        x, y = self._snap_window_to_edge(self.x(), self.y(), threshold=0)
        self.move(x, y)

    def _dock_to_ball(self, edge: str | None = None) -> None:
        if self._papers:
            return
        self._dock_timer.stop()
        target_edge = edge or self._dock_edge
        old_center = self.geometry().center()

        self._ball_mode = True
        self._mini_mode = False
        self._pending_dock_edge = None
        self._strips.clear()
        self._hover_btn = None
        self._pressed_btn = None
        self._hover_effect_mode = None
        self._pressed_effect_mode = None
        self.setFixedSize(*Theme.BALL_SIZE)
        self.setToolTip("双击放大复原，或直接拖入文件粉碎")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.move(
            int(old_center.x() - self.width() / 2.0),
            int(old_center.y() - self.height() / 2.0),
        )
        self._snap_ball_to_edge(target_edge)
        self.update()

    def _expand_from_ball(self) -> None:
        self._dock_timer.stop()
        if not self._ball_mode:
            self._clamp_full_to_screen()
            return

        ball_center = self.geometry().center()
        self._ball_mode = False
        self._mini_mode = False
        self._pending_dock_edge = None
        self.setToolTip("")
        self.unsetCursor()
        self.setFixedSize(*Theme.FULL_SIZE)
        self._selector_thumb_x = None
        self._selector_thumb_w = None

        desired_x = int(ball_center.x() - self.width() / 2.0)
        desired_y = int(ball_center.y() - self.height() / 2.0)
        x, y = self._snap_window_to_edge(desired_x, desired_y, threshold=0)
        self.move(x, y)
        self.update()

    def toggle_mode(self) -> None:
        self._dock_timer.stop()
        self._auto_dock_after_shred = False
        if not self._ball_mode:
            self._dock_to_ball(self._nearest_edge())
        else:
            self._expand_from_ball()

    def _shell_rect(self) -> QRectF:
        w, h = float(self.width()), float(self.height())
        if self._mini_mode:
            return QRectF(8.0, 8.0, w - 16.0, h - 16.0)
        return QRectF(14.0, 10.0, w - 28.0, h - 20.0)

    def _inner_panel_rect(self) -> QRectF:
        shell = self._shell_rect()
        fw = Theme.MINI_FRAME_WIDTH if self._mini_mode else Theme.FRAME_WIDTH
        return shell.adjusted(fw, fw, -fw, -fw)

    def _header_geometry(self) -> tuple[QPointF, QRectF, QRectF]:
        panel = self._inner_panel_rect()
        gap_v = _panel_gap()
        if self._mini_mode:
            btn_top = panel.top() + 8.0
            edge_pad = 8.0
            btn_size = 14.0
            gap = 4.0
        else:
            btn_top = panel.top() + gap_v
            edge_pad = 14.0
            btn_size = 24.0
            gap = 8.0

        center_y = btn_top + btn_size / 2.0
        led_center = QPointF(panel.left() + edge_pad + btn_size / 2.0, center_y)

        close_rect = QRectF(
            panel.right() - edge_pad - btn_size,
            btn_top,
            btn_size,
            btn_size,
        )
        mode_rect = QRectF(
            close_rect.left() - gap - btn_size,
            btn_top,
            btn_size,
            btn_size,
        )
        return led_center, mode_rect, close_rect

    def _close_rect(self) -> QRectF:
        _, _, close_rect = self._header_geometry()
        return close_rect

    def _mode_btn_rect(self) -> QRectF:
        _, mode_rect, _ = self._header_geometry()
        return mode_rect

    def _selector_bar_rect(self) -> QRectF:
        if self._mini_mode:
            return QRectF()
        panel = self._inner_panel_rect()
        _, _, close_rect = self._header_geometry()
        bar_top = close_rect.bottom() + _panel_gap()
        return QRectF(panel.left() + 14.0, bar_top, panel.width() - 28.0, 34.0)

    def _lcd_rect(self) -> QRectF:
        panel = self._inner_panel_rect()
        lcd_top = self._selector_bar_rect().bottom() + _panel_gap()
        return QRectF(panel.left() + 12.0, lcd_top, panel.width() - 24.0, 30.0)

    def _slot_rect(self) -> QRectF:
        panel = self._inner_panel_rect()
        slot_top = self._lcd_rect().bottom() + _panel_gap()
        return QRectF(panel.left() + 14.0, slot_top, panel.width() - 28.0, 32.0)

    def _tray_rect(self) -> QRectF:
        panel = self._inner_panel_rect()
        gap_v = _panel_gap()
        top_y = self._slot_rect().bottom() + gap_v
        height = max(120.0, panel.bottom() - gap_v - top_y)
        return QRectF(panel.left() + 12.0, top_y, panel.width() - 24.0, height)

    def _mode_selector_rects(self) -> list[tuple[str, QRectF]]:
        if self._mini_mode:
            return []
        bar = self._selector_bar_rect()
        pad = 5.5
        gap = 7.5
        count = len(EFFECT_MODES)
        item_w = (bar.width() - pad * 2.0 - gap * (count - 1)) / count
        item_h = bar.height() - pad * 2.0
        y = bar.top() + pad
        result: list[tuple[str, QRectF]] = []
        for idx, (mode_id, _, _) in enumerate(EFFECT_MODES):
            x = bar.left() + pad + idx * (item_w + gap)
            result.append((mode_id, QRectF(x, y, item_w, item_h)))
        return result

    def _hit_test_button(self, pos: QPointF) -> str | None:
        if self._close_rect().contains(pos):
            return "close"
        if self._mode_btn_rect().contains(pos):
            return "mode"
        return None

    def _hit_test_effect_mode(self, pos: QPointF) -> str | None:
        if self._mini_mode:
            return None
        for mode_id, r in self._mode_selector_rects():
            if r.contains(pos):
                return mode_id
        return None

    def _update_cursor(self) -> None:
        if self._ball_mode or self._hover_btn is not None or self._hover_effect_mode is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()

    @staticmethod
    def _draw_top_button_base(
            painter: QPainter,
            rect: QRectF,
            is_close: bool = False,
            hovered: bool = False,
            pressed: bool = False,
    ) -> None:
        compact = rect.width() < 18
        r = QRectF(rect)
        if pressed:
            r.translate(0.0, 1.2)

        grad = QLinearGradient(0, r.top(), 0, r.bottom())
        if is_close:
            top_c = Theme.BTN_CLOSE_HOVER_TOP if hovered else Theme.BTN_CLOSE_TOP
            bot_c = Theme.BTN_CLOSE_HOVER_BOT if hovered else Theme.BTN_CLOSE_BOT
            border_col = QColor("#FFF0F7") if hovered else Theme.BTN_CLOSE_BORDER
        else:
            top_c = Theme.BTN_MODE_HOVER_TOP if hovered else Theme.BTN_MODE_TOP
            bot_c = Theme.BTN_MODE_HOVER_BOT if hovered else Theme.BTN_MODE_BOT
            border_col = QColor("#FFFFFF") if hovered else Theme.BTN_MODE_BORDER

        if pressed:
            top_c, bot_c = bot_c, top_c

        grad.setColorAt(0.0, top_c)
        grad.setColorAt(1.0, bot_c)

        radius = 7.0 if not compact else 4.0
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)
        painter.fillPath(path, grad)
        painter.setPen(QPen(border_col, 1.35 if hovered else 1.15))
        painter.drawPath(path)

    @staticmethod
    def _draw_mode_icon(painter: QPainter, rect: QRectF, pressed: bool = False) -> None:
        r = QRectF(rect)
        if pressed:
            r.translate(0.0, 1.2)
        compact = r.width() < 18
        pad = 3.2 if compact else 5.2
        inner = r.adjusted(pad, pad, -pad, -pad)
        lw = 1.2 if compact else 1.45
        pen = QPen(
            QColor("#FFFFFF"),
            lw,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        edge_x = inner.right() - (0.6 if compact else 1.0)
        painter.drawLine(QPointF(edge_x, inner.top()), QPointF(edge_x, inner.bottom()))

        mid_y = inner.center().y()
        start_x = inner.left()
        tip_x = edge_x - (2.4 if compact else 3.2)
        head = 2.0 if compact else 2.8
        painter.drawLine(QPointF(start_x, mid_y), QPointF(tip_x, mid_y))
        painter.drawLine(QPointF(tip_x - head, mid_y - head), QPointF(tip_x, mid_y))
        painter.drawLine(QPointF(tip_x - head, mid_y + head), QPointF(tip_x, mid_y))

    @staticmethod
    def _draw_close_icon(painter: QPainter, rect: QRectF, pressed: bool = False) -> None:
        r = QRectF(rect)
        if pressed:
            r.translate(0.0, 1.2)
        compact = r.width() < 18
        pad = 4.0 if compact else 6.5
        inner = r.adjusted(pad, pad, -pad, -pad)
        pen = QPen(
            QColor("#FFFFFF"),
            1.3 if compact else 1.55,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.drawLine(inner.topLeft(), inner.bottomRight())
        painter.drawLine(inner.topRight(), inner.bottomLeft())

    def _draw_top_led(self, painter: QPainter, center: QPointF, radius: float = 5.0) -> None:
        pulse = 0.5 + 0.5 * math.sin(self._clock.elapsed() * (0.014 if self._papers else 0.004))
        glow_r = radius * (1.85 + 0.2 * pulse)
        glow = QRadialGradient(center.x(), center.y(), glow_r)
        glow_col = QColor(self._led_color)
        glow_col.setAlpha(int(64 + 24 * pulse))
        glow.setColorAt(0.0, glow_col)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(
            QRectF(center.x() - glow_r, center.y() - glow_r, glow_r * 2, glow_r * 2),
            glow,
        )

        led_grad = QRadialGradient(
            center.x() - radius * 0.3,
            center.y() - radius * 0.3,
            radius * 1.15,
        )
        led_grad.setColorAt(0.0, QColor("#FFFFFF"))
        led_grad.setColorAt(0.35, self._led_color.lighter(120))
        led_grad.setColorAt(1.0, self._led_color.darker(125))

        painter.setBrush(led_grad)
        painter.setPen(QPen(QColor("#140826"), 1.2))
        painter.drawEllipse(center, radius, radius)

    def _draw_lcd_status(self, painter: QPainter, lcd_rect: QRectF) -> None:
        font = QFont("Microsoft YaHei", 9, QFont.Weight.Medium)
        painter.setFont(font)
        content_rect = lcd_rect.adjusted(10.0, 0.0, -10.0, 0.0)

        if self._papers:
            prefix = "正在粉碎"
            suffix = f"{len(self._papers)}"
            fm = QFontMetrics(font)
            prefix_w = fm.horizontalAdvance(prefix)
            suffix_w = fm.horizontalAdvance(suffix)
            dot_radius = 4.2
            gap_before_dot = 6.0
            gap_after_dot = 6.0
            dot_slot_w = gap_before_dot + dot_radius * 2.0 + gap_after_dot
            total_w = prefix_w + dot_slot_w + suffix_w

            start_x = content_rect.left() + max(0.0, (content_rect.width() - total_w) / 2.0)

            text_box = QRectF(start_x, content_rect.top(), prefix_w + 2.0, content_rect.height())
            bounding = fm.boundingRect(
                text_box.toRect(),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                prefix,
            )
            tight = fm.tightBoundingRect(prefix)
            baseline_y = bounding.y() + fm.ascent()
            glyph_center_y = baseline_y + (tight.top() + tight.bottom()) / 2.0

            text_col = QColor("#5CE6CE")
            painter.setPen(text_col)
            painter.drawText(
                text_box,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                prefix,
            )

            dot_center = QPointF(start_x + prefix_w + gap_before_dot + dot_radius, glyph_center_y)
            pulse = 0.5 + 0.5 * math.sin(self._clock.elapsed() * 0.014)
            glow_r = dot_radius * (1.85 + 0.25 * pulse)
            glow = QRadialGradient(dot_center.x(), dot_center.y(), glow_r)
            glow_col = QColor("#34D9BE")
            glow_col.setAlpha(int(78 + 30 * pulse))
            glow.setColorAt(0.0, glow_col)
            glow.setColorAt(1.0, QColor(52, 217, 190, 0))
            painter.fillRect(
                QRectF(dot_center.x() - glow_r, dot_center.y() - glow_r, glow_r * 2.0, glow_r * 2.0),
                glow,
            )

            dot_grad = QRadialGradient(
                dot_center.x() - dot_radius * 0.32,
                dot_center.y() - dot_radius * 0.32,
                dot_radius * 1.15,
            )
            dot_grad.setColorAt(0.0, QColor("#E8FFF9"))
            dot_grad.setColorAt(0.45, QColor("#34D9BE"))
            dot_grad.setColorAt(1.0, QColor("#127A69"))
            painter.setBrush(dot_grad)
            painter.setPen(QPen(QColor("#0A2424"), 1.0))
            painter.drawEllipse(dot_center, dot_radius, dot_radius)

            suffix_x = start_x + prefix_w + dot_slot_w
            painter.setPen(text_col)
            painter.drawText(
                QRectF(suffix_x, content_rect.top(), suffix_w + 2.0, content_rect.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                suffix,
            )
            return

        painter.setPen(QColor("#E5DCF5"))
        painter.drawText(content_rect, Qt.AlignmentFlag.AlignCenter, self._status_msg)

    @staticmethod
    def _draw_outer_shadow(painter: QPainter, body_rect: QRectF, radius: float) -> None:
        for step, alpha in ((12, 16), (7, 28), (3, 48)):
            shadow_rect = body_rect.adjusted(-step * 0.3, step * 0.45, step * 0.3, step * 0.85)
            shadow_path = QPainterPath()
            shadow_path.addRoundedRect(shadow_rect, radius + step * 0.2, radius + step * 0.2)
            col = QColor("#090414")
            col.setAlpha(alpha)
            painter.fillPath(shadow_path, col)

    def _draw_modern_shell(self, painter: QPainter, shell: QRectF, radius: float) -> QPainterPath:
        self._draw_outer_shadow(painter, shell, radius)

        frame_grad = QLinearGradient(shell.left(), shell.top(), shell.right(), shell.bottom())
        frame_grad.setColorAt(0.0, Theme.FRAME_TOP)
        frame_grad.setColorAt(0.35, Theme.FRAME_UPPER_MID)
        frame_grad.setColorAt(0.7, Theme.FRAME_LOWER_MID)
        frame_grad.setColorAt(1.0, Theme.FRAME_BOTTOM)

        shell_path = QPainterPath()
        shell_path.addRoundedRect(shell, radius, radius)
        painter.fillPath(shell_path, frame_grad)

        painter.save()
        painter.setClipPath(shell_path)

        top_sheen = QLinearGradient(0, shell.top(), 0, shell.top() + 22.0)
        top_sheen.setColorAt(0.0, Theme.FRAME_HIGHLIGHT)
        top_sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(shell.left(), shell.top(), shell.width(), 22.0), top_sheen)

        panel_rect = self._inner_panel_rect()
        panel_grad = QLinearGradient(0, panel_rect.top(), 0, panel_rect.bottom())
        panel_grad.setColorAt(0.0, Theme.PANEL_TOP)
        panel_grad.setColorAt(0.5, Theme.PANEL_MID)
        panel_grad.setColorAt(1.0, Theme.PANEL_BOTTOM)

        panel_path = QPainterPath()
        panel_path.addRoundedRect(panel_rect, Theme.INNER_RADIUS, Theme.INNER_RADIUS)
        painter.fillPath(panel_path, panel_grad)

        painter.save()
        painter.setClipPath(panel_path)
        painter.setPen(QPen(Theme.BRUSH_LINE, 1.0))
        y_line = int(panel_rect.top()) + 2
        while y_line < int(panel_rect.bottom()):
            painter.drawLine(QPointF(panel_rect.left(), float(y_line)), QPointF(panel_rect.right(), float(y_line)))
            y_line += 5

        painter.setPen(QPen(Theme.PANEL_INSET_LIGHT, 1.0))
        painter.drawPath(panel_path)
        painter.restore()

        painter.setPen(QPen(QColor("#0B0618"), 1.35))
        painter.drawPath(panel_path)
        painter.restore()

        highlight_border = self._hover_drop or (self._pending_dock_edge is not None)
        border_col = Theme.FRAME_HOVER_BORDER if highlight_border else Theme.FRAME_BORDER
        painter.setPen(QPen(border_col, 1.8 if highlight_border else 1.5))
        painter.drawPath(shell_path)
        return shell_path

    def _update_selector_animations(self, dt: float) -> bool:
        if self._mini_mode or self._ball_mode:
            return False
        rects = dict(self._mode_selector_rects())
        if not rects:
            return False

        target_rect = rects.get(self._effect_mode)
        changed = False
        if target_rect is not None:
            tx = target_rect.left()
            tw = target_rect.width()
            if self._selector_thumb_x is None or self._selector_thumb_w is None:
                self._selector_thumb_x = tx
                self._selector_thumb_w = tw
            else:
                speed = min(1.0, dt * 16.0)
                dx = tx - self._selector_thumb_x
                dw = tw - self._selector_thumb_w
                if abs(dx) > 0.25 or abs(dw) > 0.25:
                    self._selector_thumb_x += dx * speed
                    self._selector_thumb_w += dw * speed
                    changed = True
                else:
                    self._selector_thumb_x = tx
                    self._selector_thumb_w = tw

        for mode_id, _, _ in EFFECT_MODES:
            target_h = 1.0 if self._hover_effect_mode == mode_id else 0.0
            cur_h = self._mode_hover_anim.get(mode_id, 0.0)
            if abs(target_h - cur_h) > 0.01:
                self._mode_hover_anim[mode_id] = cur_h + (target_h - cur_h) * min(1.0, dt * 14.0)
                changed = True
            else:
                self._mode_hover_anim[mode_id] = target_h

        return changed

    def _draw_surface_effect_selector(self, painter: QPainter) -> None:
        if self._mini_mode:
            return
        bar = self._selector_bar_rect()
        bar_grad = QLinearGradient(bar.left(), bar.top(), bar.right(), bar.bottom())
        bar_grad.setColorAt(0.0, Theme.SELECTOR_BAR_TOP)
        bar_grad.setColorAt(1.0, Theme.SELECTOR_BAR_BOT)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(bar, UPPER_BOX_RADIUS, UPPER_BOX_RADIUS)
        painter.fillPath(bar_path, bar_grad)
        painter.setPen(QPen(Theme.SELECTOR_BAR_BORDER, 1.3))
        painter.drawPath(bar_path)

        selector_items = self._mode_selector_rects()
        if not selector_items:
            return

        first_rect = selector_items[0][1]
        active_rect = dict(selector_items).get(self._effect_mode, first_rect)
        thumb_x = self._selector_thumb_x if self._selector_thumb_x is not None else active_rect.left()
        thumb_w = self._selector_thumb_w if self._selector_thumb_w is not None else active_rect.width()
        thumb_rect = QRectF(thumb_x, active_rect.top(), thumb_w, active_rect.height())
        if self._pressed_effect_mode == self._effect_mode:
            thumb_rect.translate(0.0, 1.0)

        thumb_grad = QLinearGradient(thumb_rect.left(), thumb_rect.top(), thumb_rect.right(), thumb_rect.bottom())
        thumb_grad.setColorAt(0.0, Theme.SELECTOR_ACTIVE_TOP)
        thumb_grad.setColorAt(1.0, Theme.SELECTOR_ACTIVE_BOT)

        thumb_path = QPainterPath()
        thumb_path.addRoundedRect(thumb_rect, 5.5, 5.5)
        painter.fillPath(thumb_path, thumb_grad)
        painter.setPen(QPen(Theme.SELECTOR_ACTIVE_BORDER, 1.35))
        painter.drawPath(thumb_path)

        painter.setPen(QPen(QColor(255, 255, 255, 110), 1.0))
        painter.drawLine(
            QPointF(thumb_rect.left() + 6.0, thumb_rect.top() + 1.5),
            QPointF(thumb_rect.right() - 6.0, thumb_rect.top() + 1.5),
        )

        label_map = {mode_id: short_label for mode_id, short_label, _ in EFFECT_MODES}
        for mode_id, rect in selector_items:
            active = (self._effect_mode == mode_id)
            hovered = (self._hover_effect_mode == mode_id)
            pressed = (self._pressed_effect_mode == mode_id)
            hover_factor = self._mode_hover_anim.get(mode_id, 0.0)

            r = QRectF(rect)
            if pressed:
                r.translate(0.0, 1.0)

            if not active and hover_factor > 0.01:
                shadow_rect = r.adjusted(1.5, 0.5, -1.5, -0.5)
                seg_path = QPainterPath()
                seg_path.addRoundedRect(shadow_rect, 5.0, 5.0)
                hover_fill = QColor("#090414")
                hover_fill.setAlpha(int(95 * hover_factor))
                painter.fillPath(seg_path, hover_fill)
                hover_border = QColor("#F7D060")
                hover_border.setAlpha(int(85 * hover_factor))
                painter.setPen(QPen(hover_border, 1.0))
                painter.drawPath(seg_path)

            if active:
                text_col = QColor("#18092B")
            elif hovered:
                text_col = QColor("#F7D060")
            else:
                text_col = QColor("#B8AED4")

            painter.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Bold))
            painter.setPen(text_col)
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, label_map[mode_id])

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        toggle_act = QAction(
            "切换到完整机身" if (self._mini_mode or self._ball_mode) else "吸附为边缘小球",
            self,
        )
        toggle_act.triggered.connect(self.toggle_mode)
        menu.addAction(toggle_act)

        effect_menu = menu.addMenu("粉碎特效模式")
        group = QActionGroup(effect_menu)
        group.setExclusive(True)
        for mode_id, _, mode_label in EFFECT_MODES:
            act = QAction(mode_label, effect_menu)
            act.setCheckable(True)
            act.setChecked(self._effect_mode == mode_id)
            act.triggered.connect(lambda _checked=False, m=mode_id: self.set_effect_mode(m))
            group.addAction(act)
            effect_menu.addAction(act)

        quit_act = QAction("退出", self)
        quit_act.triggered.connect(self._quit_app)
        menu.addAction(quit_act)

        menu.exec(event.globalPos())

    def _quit_app(self) -> None:
        self._sound.cleanup()
        self._executor.shutdown(wait=False)
        QApplication.quit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._ball_mode:
            self._drag_pos = None
            self._press_pos = None
            self._moved_during_drag = False
            self._auto_dock_after_shred = False
            self._expand_from_ball()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if not self._ball_mode:
                hit_btn = self._hit_test_button(pos)
                if hit_btn is not None:
                    self._pressed_btn = hit_btn
                    self._press_pos = pos
                    self._moved_during_drag = False
                    self.update()
                    event.accept()
                    return

                hit_mode = self._hit_test_effect_mode(pos)
                if hit_mode is not None:
                    self._pressed_effect_mode = hit_mode
                    self._press_pos = pos
                    self._moved_during_drag = False
                    self.update()
                    event.accept()
                    return

            self._press_pos = pos
            self._moved_during_drag = False
            self._pending_dock_edge = None
            self._drag_pos = event.globalPosition() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if not self._ball_mode:
            new_hover_btn = self._hit_test_button(pos)
            new_hover_mode = self._hit_test_effect_mode(pos)
            if new_hover_btn != self._hover_btn or new_hover_mode != self._hover_effect_mode:
                self._hover_btn = new_hover_btn
                self._hover_effect_mode = new_hover_mode
                self._update_cursor()
                self.update()
        else:
            self._update_cursor()

        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if self._press_pos is not None and (pos - self._press_pos).manhattanLength() > 4:
                self._moved_during_drag = True
            target_pt = (event.globalPosition() - self._drag_pos).toPoint()
            if not self._ball_mode:
                sx, sy = self._snap_window_to_edge(target_pt.x(), target_pt.y(), threshold=24)
                self.move(sx, sy)
                if self._moved_during_drag and not self._papers:
                    new_pending = self._detect_drag_dock_edge(
                        target_pt.x(),
                        target_pt.y(),
                        event.globalPosition(),
                    )
                    if new_pending != self._pending_dock_edge:
                        self._pending_dock_edge = new_pending
                        self.update()
            else:
                self.move(target_pt)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            released_btn = self._pressed_btn
            released_mode = self._pressed_effect_mode
            self._pressed_btn = None
            self._pressed_effect_mode = None

            if released_btn is not None:
                if self._hit_test_button(pos) == released_btn:
                    if released_btn == "close":
                        self._quit_app()
                        return
                    if released_btn == "mode":
                        self.toggle_mode()
                        return
                self.update()

            if released_mode is not None:
                if self._hit_test_effect_mode(pos) == released_mode and not self._moved_during_drag:
                    self.set_effect_mode(released_mode)
                self.update()

            if self._moved_during_drag:
                if self._ball_mode:
                    self._snap_ball_to_edge()
                elif self._pending_dock_edge is not None and not self._papers:
                    dock_edge = self._pending_dock_edge
                    self._pending_dock_edge = None
                    self._auto_dock_after_shred = False
                    self._dock_to_ball(dock_edge)
                else:
                    self._pending_dock_edge = None
                    self._clamp_full_to_screen()
            elif self._pending_dock_edge is not None:
                self._pending_dock_edge = None
                self.update()

        self._drag_pos = None
        self._press_pos = None
        self._moved_during_drag = False

    def leaveEvent(self, event) -> None:
        if (
                self._hover_btn is not None
                or self._pressed_btn is not None
                or self._hover_effect_mode is not None
                or self._pressed_effect_mode is not None
        ):
            self._hover_btn = None
            self._pressed_btn = None
            self._hover_effect_mode = None
            self._pressed_effect_mode = None
            self._update_cursor()
            self.update()
        super().leaveEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            self._dock_timer.stop()
            event.acceptProposedAction()
            self._hover_drop = True
            self._led_color = Theme.LED_HOVER
            self._status_msg = "松开鼠标开始粉碎"
            self.update()

    def dragLeaveEvent(self, event) -> None:
        self._hover_drop = False
        if not self._papers:
            self._reset_idle()
        self.update()

    def dropEvent(self, event: QDropEvent) -> None:
        self._hover_drop = False
        if not event.mimeData().hasUrls():
            return

        urls = list(event.mimeData().urls())
        self._dock_timer.stop()
        if self._ball_mode:
            self._auto_dock_after_shred = True
            self._expand_from_ball()

        slot_rect = self._slot_rect()
        added = 0
        for url in urls:
            local_path = url.toLocalFile()
            if not local_path:
                continue
            base_name = os.path.basename(local_path.rstrip("/\\")) or local_path
            if len(base_name) > 22:
                base_name = base_name[:19] + "..."
            item = PaperItem(
                path=local_path,
                label=base_name,
                y=slot_rect.top() - 26.0 - added * 16.0,
                target_y=slot_rect.bottom() - 2.0,
            )
            self._papers.append(item)
            added += 1

        if added > 0:
            self._reset_timer.stop()
            event.acceptProposedAction()
            self._led_color = Theme.LED_SHREDDING
            self._status_msg = f"正在粉碎 {len(self._papers)}"
            self._sound.start()
            self.update()

    def _on_wipe_done(self, paper: PaperItem, ok: bool, msg: str) -> None:
        if not self.isVisible():
            return
        if paper in self._papers:
            self._papers.remove(paper)
        if ok:
            if not self._mini_mode and not self._ball_mode:
                self._spawn_strips(count=48, success=True)
            if not self._papers:
                self._status_msg = "拖入文件或文件夹彻底粉碎"
                self._led_color = Theme.LED_IDLE
                self._sound.stop()
                self._reset_timer.stop()
                if self._auto_dock_after_shred:
                    self._auto_dock_after_shred = False
                    self._dock_timer.start(600)
            else:
                self._status_msg = f"正在粉碎 {len(self._papers)}"
        else:
            self._status_msg = f"跳过: {msg}"
            if not self._mini_mode and not self._ball_mode:
                self._spawn_strips(count=12, success=False)
            if not self._papers:
                self._sound.stop()
                self._reset_timer.stop()
                self._led_color = Theme.LED_IDLE
                if self._auto_dock_after_shred:
                    self._auto_dock_after_shred = False
                    self._dock_timer.start(600)
        self.update()

    def _on_tick(self) -> None:
        dt = self._delta_sec()
        anim_changed = self._update_selector_animations(dt)
        needs_repaint = bool(self._papers or self._strips or anim_changed or self._ball_mode)

        for paper in list(self._papers):
            if not paper.shredded:
                dist = max(0.0, paper.target_y - paper.y)
                speed_px_per_sec = 215.0 if dist > 18.0 else 155.0
                paper.y += speed_px_per_sec * dt
                if dist < 20.0:
                    paper.jitter_x = math.sin(self._clock.elapsed() * 0.068) * 1.15
                else:
                    paper.jitter_x = 0.0
                needs_repaint = True

                if paper.y >= paper.target_y and not paper.submitted:
                    paper.shredded = True
                    paper.submitted = True
                    future = self._executor.submit(
                        secure_delete_target,
                        paper.path,
                        self._protected_files,
                    )

                    def _callback(fut, p=paper):
                        try:
                            ok, msg = fut.result()
                        except Exception as exc:
                            ok, msg = False, str(exc)
                        QTimer.singleShot(0, self, lambda o=ok, m=msg, item=p: self._on_wipe_done(item, o, m))

                    future.add_done_callback(_callback)

        if not self._papers:
            self._sound.stop()

        tray = self._tray_rect()
        tray_bottom_y = tray.bottom() - 4.0
        tray_left = tray.left() + 10.0
        tray_right = tray.right() - 10.0

        for strip in list(self._strips):
            if strip.kind == "vaporize":
                strip.phase += 7.5 * dt
                strip.x += (strip.vx * 55.0 + math.sin(strip.phase) * 28.0 * dt) * dt
                strip.x = max(tray_left + 4.0, min(tray_right - 4.0, strip.x))
                strip.y += strip.vy * dt
                strip.alpha -= 110.0 * dt
                needs_repaint = True
                if strip.alpha <= 0 or strip.y >= tray_bottom_y:
                    self._strips.remove(strip)
                continue

            sway_amp = 48.0 if strip.kind == "reel" else (22.0 if strip.kind == "confetti" else 34.0)
            drift_speed = 92.0 if strip.kind == "reel" else (125.0 if strip.kind == "confetti" else 108.0)
            strip.phase += (10.0 if strip.kind == "reel" else 8.2) * dt
            sway = math.sin(strip.phase) * sway_amp * dt
            strip.x += (strip.vx * 45.0 + sway) * dt
            strip.x = max(tray_left + 4.0, min(tray_right - 4.0, strip.x))
            strip.y += (strip.vy * 22.0 + drift_speed) * dt
            strip.angle += strip.v_angle * 45.0 * dt
            strip.alpha -= 78.0 * dt
            needs_repaint = True

            if strip.alpha <= 0 or strip.y >= tray_bottom_y:
                self._strips.remove(strip)

        if needs_repaint:
            self.update()

    def _spawn_strips(self, count: int, success: bool) -> None:
        tray = self._tray_rect()
        tray_left = tray.left() + 10.0
        tray_right = tray.right() - 10.0
        tray_top_y = tray.top() + 10.0
        tray_span_y = max(40.0, tray.height() * 0.65)
        mode = self._effect_mode

        if mode == "confetti":
            actual_count = count * 2
            palette = Theme.SUCCESS_STRIPS if success else Theme.WARN_STRIPS
            for _ in range(actual_count):
                base_col = random.choice(palette)
                self._strips.append(
                    ConfettiStrip(
                        x=random.uniform(tray_left + 6.0, tray_right - 6.0),
                        y=tray_top_y + random.uniform(0.0, tray_span_y),
                        vx=random.uniform(-2.4, 2.4),
                        vy=random.uniform(0.8, 2.4),
                        w=random.uniform(3.4, 5.2),
                        h=random.uniform(3.4, 5.5),
                        angle=random.uniform(-45, 45),
                        v_angle=random.uniform(-8.0, 8.0),
                        color=base_col,
                        shade_color=base_col.darker(130),
                        phase=random.uniform(0.0, math.tau),
                        kind="confetti",
                        alpha=255.0,
                    )
                )
            return

        if mode == "vaporize":
            actual_count = count + 14
            glow_palette = (
                [QColor("#F7C948"), QColor("#F25292"), QColor("#34D9BE")]
                if success
                else Theme.WARN_STRIPS
            )
            for _ in range(actual_count):
                base_col = random.choice(glow_palette)
                self._strips.append(
                    ConfettiStrip(
                        x=random.uniform(tray_left + 8.0, tray_right - 8.0),
                        y=tray_top_y + random.uniform(2.0, tray_span_y + 16.0),
                        vx=random.uniform(-2.0, 2.0),
                        vy=random.uniform(68.0, 118.0),
                        w=random.uniform(3.2, 5.8),
                        h=random.uniform(3.2, 5.8),
                        angle=0.0,
                        v_angle=0.0,
                        color=base_col,
                        shade_color=base_col,
                        phase=random.uniform(0.0, math.tau),
                        kind="vaporize",
                        alpha=245.0,
                    )
                )
            return

        if mode == "reel":
            palette = (
                [
                    QColor("#F25292"),
                    QColor("#38A3E8"),
                    QColor("#F7C948"),
                    QColor("#B37FEB"),
                ]
                if success
                else Theme.WARN_STRIPS
            )
            for _ in range(count):
                base_col = random.choice(palette)
                self._strips.append(
                    ConfettiStrip(
                        x=random.uniform(tray_left + 6.0, tray_right - 6.0),
                        y=tray_top_y + random.uniform(0.0, tray_span_y),
                        vx=random.uniform(-2.0, 2.0),
                        vy=random.uniform(0.7, 2.0),
                        w=random.uniform(3.4, 5.4),
                        h=random.uniform(15.0, 24.0),
                        angle=random.uniform(-35, 35),
                        v_angle=random.uniform(-7.0, 7.0),
                        color=base_col,
                        shade_color=base_col.darker(130),
                        phase=random.uniform(0.0, math.tau),
                        kind="reel",
                        alpha=255.0,
                    )
                )
            return

        palette = Theme.SUCCESS_STRIPS if success else Theme.WARN_STRIPS
        for _ in range(count):
            base_col = random.choice(palette)
            self._strips.append(
                ConfettiStrip(
                    x=random.uniform(tray_left + 6.0, tray_right - 6.0),
                    y=tray_top_y + random.uniform(0.0, tray_span_y),
                    vx=random.uniform(-1.8, 1.8),
                    vy=random.uniform(0.8, 2.2),
                    w=random.uniform(4.4, 7.4),
                    h=random.uniform(11.0, 19.0),
                    angle=random.uniform(-26, 26),
                    v_angle=random.uniform(-5.5, 5.5),
                    color=base_col,
                    shade_color=base_col.darker(125),
                    phase=random.uniform(0.0, math.tau),
                    kind="strips",
                    alpha=255.0,
                )
            )

    def _paint_edge_ball(self, painter: QPainter) -> None:
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) / 2.0 - 5.0
        is_shredding = bool(self._papers)

        pulse = 0.5 + 0.5 * math.sin(self._clock.elapsed() * (0.014 if is_shredding else 0.005))
        glow_r = radius + 4.0 + 2.0 * pulse
        glow_col = QColor(
            Theme.LED_HOVER if self._hover_drop else (Theme.LED_SHREDDING if is_shredding else Theme.LED_IDLE)
        )
        glow_col.setAlpha(75 if (self._hover_drop or is_shredding) else 42)
        glow = QRadialGradient(cx, cy, glow_r)
        glow.setColorAt(0.55, glow_col)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(0, 0, w, h), glow)

        ball_grad = QRadialGradient(cx - radius * 0.32, cy - radius * 0.35, radius * 1.25)
        ball_grad.setColorAt(0.0, QColor("#FFE082"))
        ball_grad.setColorAt(0.38, Theme.FRAME_TOP)
        ball_grad.setColorAt(0.78, Theme.FRAME_LOWER_MID)
        ball_grad.setColorAt(1.0, QColor("#18102C"))

        painter.setBrush(ball_grad)
        border_col = Theme.FRAME_HOVER_BORDER if self._hover_drop else Theme.FRAME_BORDER
        painter.setPen(QPen(border_col, 1.8 if self._hover_drop else 1.4))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        painter.save()
        painter.translate(cx - radius * 0.2, cy - radius * 0.4)
        painter.rotate(-25.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 70))
        painter.drawEllipse(QRectF(-radius * 0.32, -radius * 0.16, radius * 0.64, radius * 0.32))
        painter.restore()

        if is_shredding:
            cols = [QColor("#FFF59D"), QColor("#80CBC4"), QColor("#FFFFFF")]
            for i, dx in enumerate((-5.5, 0.0, 5.5)):
                dy = math.sin(self._clock.elapsed() * 0.02 + i) * 2.2
                painter.fillRect(QRectF(cx + dx - 1.7, cy - 6.0 + dy, 3.4, 12.0), cols[i])

    def _paint_mini_widget(self, painter: QPainter) -> None:
        w, h = float(self.width()), float(self.height())
        shell = self._shell_rect()
        self._draw_modern_shell(painter, shell, Theme.SHELL_RADIUS)

        led_center, mode_btn, close_btn = self._header_geometry()
        self._draw_top_led(painter, led_center, radius=3.5)
        self._draw_top_button_base(
            painter,
            mode_btn,
            is_close=False,
            hovered=(self._hover_btn == "mode"),
            pressed=(self._pressed_btn == "mode"),
        )
        self._draw_mode_icon(painter, mode_btn, pressed=(self._pressed_btn == "mode"))
        self._draw_top_button_base(
            painter,
            close_btn,
            is_close=True,
            hovered=(self._hover_btn == "close"),
            pressed=(self._pressed_btn == "close"),
        )
        self._draw_close_icon(painter, close_btn, pressed=(self._pressed_btn == "close"))

        cx = w / 2.0
        slot = QRectF(cx - 34, 46, 68, 9)
        painter.setBrush(Theme.SLOT_HOVER_BOTTOM if self._hover_drop else QColor("#120824"))
        painter.setPen(QPen(Theme.SLOT_HOVER_BOTTOM if self._hover_drop else Theme.SLOT_LIP, 1.1))
        painter.drawRoundedRect(slot, 3.5, 3.5)

        mini_strip_colors = [QColor("#F25292"), QColor("#F7C948"), QColor("#34D9BE")]
        for idx, dx in enumerate((-18.0, 0.0, 18.0)):
            offset_y = 3.0 if self._papers else 0.0
            strip_rect = QRectF(cx + dx - 3.5, 60 + offset_y + (idx % 2) * 2, 7, 16)
            col = Theme.LED_SHREDDING if self._papers else mini_strip_colors[idx % len(mini_strip_colors)]
            painter.fillRect(strip_rect, col)

        painter.setFont(QFont("Microsoft YaHei", 7, QFont.Weight.Medium))
        painter.setPen(QColor("#F3D98B"))
        painter.drawText(QRectF(16, 86, w - 32, 16), Qt.AlignmentFlag.AlignCenter, "拖入粉碎")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._ball_mode:
            self._paint_edge_ball(painter)
            return

        if self._mini_mode:
            self._paint_mini_widget(painter)
            return

        w = float(self.width())
        shell = self._shell_rect()
        shell_path = self._draw_modern_shell(painter, shell, Theme.SHELL_RADIUS)

        led_center, mode_rect, close_rect = self._header_geometry()
        self._draw_top_led(painter, led_center, radius=5.0)

        painter.setFont(QFont("Microsoft YaHei", 11, QFont.Weight.Bold))
        painter.setPen(QColor("#F7DE94"))
        painter.drawText(
            QRectF(
                led_center.x() + 16,
                mode_rect.top(),
                mode_rect.left() - led_center.x() - 22,
                mode_rect.height(),
            ),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            "SHREDDER PRO",
        )

        self._draw_top_button_base(
            painter,
            mode_rect,
            is_close=False,
            hovered=(self._hover_btn == "mode"),
            pressed=(self._pressed_btn == "mode"),
        )
        self._draw_mode_icon(painter, mode_rect, pressed=(self._pressed_btn == "mode"))
        self._draw_top_button_base(
            painter,
            close_rect,
            is_close=True,
            hovered=(self._hover_btn == "close"),
            pressed=(self._pressed_btn == "close"),
        )
        self._draw_close_icon(painter, close_rect, pressed=(self._pressed_btn == "close"))

        self._draw_surface_effect_selector(painter)

        lcd_rect = self._lcd_rect()
        lcd_grad = QLinearGradient(0, lcd_rect.top(), 0, lcd_rect.bottom())
        lcd_grad.setColorAt(0.0, Theme.LCD_TOP)
        lcd_grad.setColorAt(1.0, Theme.LCD_BOTTOM)
        lcd_path = QPainterPath()
        lcd_path.addRoundedRect(lcd_rect, UPPER_BOX_RADIUS, UPPER_BOX_RADIUS)
        painter.fillPath(lcd_path, lcd_grad)

        painter.save()
        painter.setClipPath(lcd_path)
        glare_poly = QPainterPath()
        glare_poly.moveTo(lcd_rect.left(), lcd_rect.top())
        glare_poly.lineTo(lcd_rect.left() + lcd_rect.width() * 0.65, lcd_rect.top())
        glare_poly.lineTo(lcd_rect.left() + lcd_rect.width() * 0.42, lcd_rect.bottom())
        glare_poly.lineTo(lcd_rect.left(), lcd_rect.bottom())
        glare_poly.closeSubpath()
        painter.fillPath(glare_poly, Theme.LCD_GLARE)
        painter.restore()

        painter.setPen(QPen(Theme.LCD_BORDER, 1.25))
        painter.drawPath(lcd_path)

        self._draw_lcd_status(painter, lcd_rect)

        slot_rect = self._slot_rect()
        slot_grad = QLinearGradient(0, slot_rect.top(), 0, slot_rect.bottom())
        if self._hover_drop:
            slot_grad.setColorAt(0.0, Theme.SLOT_HOVER_TOP)
            slot_grad.setColorAt(1.0, Theme.SLOT_HOVER_BOTTOM)
        else:
            slot_grad.setColorAt(0.0, Theme.SLOT_DARK_TOP)
            slot_grad.setColorAt(0.6, Theme.SLOT_DARK_MID)
            slot_grad.setColorAt(1.0, QColor("#2E1A5E"))

        slot_path = QPainterPath()
        slot_path.addRoundedRect(slot_rect, UPPER_BOX_RADIUS, UPPER_BOX_RADIUS)
        painter.fillPath(slot_path, slot_grad)

        painter.save()
        painter.setClipPath(slot_path)
        roller_y = slot_rect.center().y() + 3.0
        roller_grad = QLinearGradient(0, roller_y - 3.5, 0, roller_y + 3.5)
        roller_grad.setColorAt(0.0, Theme.ROLLER_LIGHT)
        roller_grad.setColorAt(0.5, Theme.ROLLER_DARK)
        roller_grad.setColorAt(1.0, QColor("#120824"))
        painter.fillRect(QRectF(slot_rect.left() + 8, roller_y - 3.0, slot_rect.width() - 16, 6.0), roller_grad)

        tooth_pen = QPen(Theme.BLADE_TOOTH, 1.0)
        tooth_pen.setColor(QColor(242, 201, 76, 140 if self._papers or self._hover_drop else 75))
        painter.setPen(tooth_pen)
        tx = slot_rect.left() + 14.0
        while tx < slot_rect.right() - 14.0:
            painter.drawLine(QPointF(tx, slot_rect.bottom() - 5.5), QPointF(tx + 2.2, slot_rect.bottom() - 1.5))
            tx += 8.0
        painter.restore()

        painter.setPen(
            QPen(Theme.FRAME_HOVER_BORDER if self._hover_drop else Theme.SLOT_LIP, 1.3)
        )
        painter.drawPath(slot_path)

        painter.save()
        painter.setClipPath(shell_path)
        painter.setClipRect(slot_rect.adjusted(1.0, 1.0, -1.0, -1.0))
        bite_line_y = slot_rect.bottom() - 2.0
        for paper in self._papers:
            px = (w - paper.width) / 2.0 + paper.jitter_x
            visible_h = max(2.0, min(paper.height, bite_line_y - paper.y))
            if visible_h <= 1.0:
                continue
            p_rect = QRectF(px, paper.y, paper.width, visible_h)
            swallow_ratio = max(0.0, min(1.0, (paper.y + paper.height - bite_line_y) / max(1.0, paper.height)))
            alpha = int(255 * (1.0 - 0.55 * (swallow_ratio ** 1.3)))

            paper_grad = QLinearGradient(0, p_rect.top(), 0, p_rect.top() + max(8.0, visible_h))
            top_c = QColor(Theme.PAPER_TOP)
            bot_c = QColor(Theme.PAPER_BOTTOM)
            border_c = QColor(Theme.PAPER_BORDER)
            text_c = QColor(Theme.PAPER_TEXT)
            top_c.setAlpha(alpha)
            bot_c.setAlpha(alpha)
            border_c.setAlpha(alpha)
            text_c.setAlpha(alpha)
            paper_grad.setColorAt(0.0, top_c)
            paper_grad.setColorAt(1.0, bot_c)

            p_path = QPainterPath()
            p_path.addRoundedRect(p_rect, 5, 5)
            painter.fillPath(p_path, paper_grad)
            painter.setPen(QPen(border_c, 1.15))
            painter.drawPath(p_path)

            painter.setPen(QPen(QColor(255, 255, 255, int(210 * alpha / 255.0)), 0.9))
            painter.drawLine(
                QPointF(p_rect.left() + 5, p_rect.top() + 1.2),
                QPointF(p_rect.right() - 5, p_rect.top() + 1.2),
            )

            if visible_h >= 12.0:
                painter.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Bold))
                painter.setPen(text_c)
                painter.drawText(
                    QRectF(p_rect.left() + 10, p_rect.top() + 2, p_rect.width() - 20, visible_h - 4),
                    Qt.AlignmentFlag.AlignCenter,
                    paper.label,
                )
        painter.restore()

        tray_rect = self._tray_rect()
        tray_grad = QLinearGradient(0, tray_rect.top(), 0, tray_rect.bottom())
        tray_grad.setColorAt(0.0, Theme.TRAY_TOP)
        tray_grad.setColorAt(0.75, Theme.TRAY_BOTTOM)
        tray_grad.setColorAt(1.0, QColor("#241447"))
        tray_path = QPainterPath()
        tray_path.addRoundedRect(tray_rect, TRAY_BOX_RADIUS, TRAY_BOX_RADIUS)
        painter.fillPath(tray_path, tray_grad)

        painter.save()
        painter.setClipPath(tray_path)
        top_shadow = QLinearGradient(0, tray_rect.top(), 0, tray_rect.top() + 18)
        top_shadow.setColorAt(0.0, QColor(0, 0, 0, 130))
        top_shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(tray_rect.left(), tray_rect.top(), tray_rect.width(), 18), top_shadow)

        bottom_glow = QLinearGradient(0, tray_rect.bottom() - 22, 0, tray_rect.bottom())
        bottom_glow.setColorAt(0.0, QColor(52, 217, 190, 0))
        bottom_glow.setColorAt(1.0, QColor(52, 217, 190, 26 if self._strips else 12))
        painter.fillRect(QRectF(tray_rect.left(), tray_rect.bottom() - 22, tray_rect.width(), 22), bottom_glow)
        painter.restore()

        painter.setPen(QPen(Theme.TRAY_BORDER, 1.3))
        painter.drawPath(tray_path)

        painter.save()
        painter.setClipRect(tray_rect.adjusted(4, 2, -4, -4))
        for strip in self._strips:
            painter.save()
            painter.translate(strip.x, strip.y)
            painter.rotate(strip.angle)
            alpha_val = max(0, min(255, int(strip.alpha)))
            lit_col = QColor(strip.color)
            lit_col.setAlpha(alpha_val)
            dark_col = QColor(strip.shade_color)
            dark_col.setAlpha(alpha_val)

            if strip.kind == "vaporize":
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(lit_col)
                painter.drawEllipse(QPointF(0.0, 0.0), strip.w * 0.6, strip.h * 0.6)
            elif strip.kind == "confetti":
                half_w = strip.w / 2.0
                half_h = strip.h / 2.0
                painter.fillRect(QRectF(-half_w, -half_h, strip.w, strip.h), lit_col)
                painter.setPen(QPen(dark_col, 0.7))
                painter.drawRect(QRectF(-half_w, -half_h, strip.w, strip.h))
            elif strip.kind == "reel":
                half_w = strip.w / 2.0
                half_h = strip.h / 2.0
                wave = QPainterPath()
                wave.moveTo(-half_w * 0.5, -half_h)
                wave.cubicTo(half_w * 1.4, -half_h * 0.35, -half_w * 1.4, half_h * 0.35, half_w * 0.5, half_h)
                painter.setPen(QPen(lit_col, max(1.6, strip.w * 0.55), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(wave)
            else:
                half_w = strip.w / 2.0
                half_h = strip.h / 2.0
                painter.fillRect(QRectF(-half_w, -half_h, half_w, strip.h), lit_col)
                painter.fillRect(QRectF(0.0, -half_h, half_w, strip.h), dark_col)
            painter.restore()
        painter.restore()
