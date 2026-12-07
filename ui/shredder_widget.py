import math
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRectF, QSettings, Qt, QTimer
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
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QWidget

from core.sound import ShredSoundPlayer
from core.wiper import can_delete_target, is_small_target, secure_delete_target
from ui.effects import (
    EFFECT_MODES,
    MODE_TO_FULL_NAME,
    VALID_EFFECT_MODES,
    create_effect,
)
from ui.theme import Theme

UPPER_BOX_RADIUS: float = 8.0
TRAY_BOX_RADIUS: float = 10.0

BODY_INNER_PADDING: float = 10.0
HEAD_BOTTOM_GAP: float = 10.0

TICK_INTERVAL_MS: int = 16
DRAG_MOVE_THRESHOLD_PX: int = 4
WINDOW_SNAP_THRESHOLD_PX: int = 24
BALL_SNAP_THRESHOLD_PX: int = 22
MAX_LABEL_LEN: int = 24
RESET_STATUS_DELAY_MS: int = 1500
AUTO_DOCK_DELAY_MS: int = 600
IDLE_SLOT_REPAINT_INTERVAL_MS: int = 120
MIN_SHRED_DURATION_MS: int = 720
EFFECT_SUSTAIN_INTERVAL_MS: int = 120


@dataclass
class PaperItem:
    path: str
    label: str
    y: float
    target_y: float
    width: float = 228.0
    height: float = 46.0
    shredded: bool = False
    jitter_x: float = 0.0
    is_small: bool = False
    delete_finished: bool = False
    delete_ok: bool = False
    delete_msg: str = ""
    start_ms: int = 0
    finish_ready_ms: int = 0


def _panel_gap() -> float:
    return 10.0


def _led_radius() -> float:
    return 4.5


class ShredderWidget(QWidget):
    def __init__(self, custom_wav_path: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("粉碎器")
        self._settings = QSettings("ShredderPro", "shredder")
        self._ball_mode: bool = False
        self._auto_dock_after_shred: bool = False
        self._dock_edge: str = "right"
        self._pending_dock_edge: str | None = None
        self._effect_mode: str = self._load_saved_effect_mode()
        self._effect = create_effect(self._effect_mode)
        self._is_closing: bool = False
        self._failed_count: int = 0
        self._last_failed_msg: str = ""
        self._last_success_msg: str = "已安全放入碎纸篓"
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
        self._status_msg: str = "拖入文件或文件夹，安全放入碎纸篓"
        self._led_color: QColor = Theme.LED_IDLE

        self._selector_thumb_x: float | None = None
        self._selector_thumb_w: float | None = None
        # noinspection PyTypeChecker
        self._mode_hover_anim: dict[str, float] = {m: 0.0 for m, _, _ in EFFECT_MODES}

        self._clock = QElapsedTimer()
        self._clock.start()
        self._last_tick_ms: int = self._clock.elapsed()
        self._last_idle_slot_repaint_ms: int = -IDLE_SLOT_REPAINT_INTERVAL_MS
        self._last_effect_sustain_ms: int = -EFFECT_SUSTAIN_INTERVAL_MS
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="shredder-worker")

        project_root = Path(__file__).resolve().parent.parent
        protected: set[str] = set()
        for rel in (
                "main.py",
                "ui/shredder_widget.py",
                "ui/theme.py",
                "ui/effects/__init__.py",
                "ui/effects/base.py",
                "ui/effects/gear_effect.py",
                "ui/effects/laser_effect.py",
                "ui/effects/ferrofluid_effect.py",
                "core/sound.py",
                "core/wiper.py",
        ):
            candidate = project_root / rel
            if candidate.exists():
                protected.add(str(candidate.resolve()))
        protected.add(str(Path(__file__).resolve()))
        self._protected_files = protected
        self._sound = ShredSoundPlayer(self, custom_wav_path=custom_wav_path, mode=self._effect_mode)

        self._timer = QTimer(self)
        self._timer.setInterval(TICK_INTERVAL_MS)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

        self._reset_timer = QTimer(self)
        self._reset_timer.setSingleShot(True)
        self._reset_timer.timeout.connect(self._reset_idle)

        self._dock_timer = QTimer(self)
        self._dock_timer.setSingleShot(True)
        self._dock_timer.timeout.connect(self._dock_to_ball)

    def _load_saved_effect_mode(self) -> str:
        saved = self._settings.value("effect_mode", "gear")
        if isinstance(saved, str) and saved in VALID_EFFECT_MODES:
            return saved
        return "gear"

    def _save_effect_mode(self, mode: str) -> None:
        self._settings.setValue("effect_mode", mode)
        self._settings.sync()

    def set_effect_mode(self, mode: str, announce: bool = True) -> None:
        if mode not in VALID_EFFECT_MODES or mode == self._effect_mode:
            return
        self._effect_mode = mode
        self._save_effect_mode(mode)
        self._effect = create_effect(mode)
        self._sound.set_mode(mode)
        if self._papers and not self._ball_mode:
            self._effect.on_file_fed(self._tray_rect(), count=len(self._papers))
        if announce and not self._papers:
            mode_title = MODE_TO_FULL_NAME.get(mode, mode)
            self._schedule_idle_reset(
                status_text=f"已切换：{mode_title}",
                led_color=Theme.LED_IDLE,
            )
        self.update()

    def _delta_sec(self) -> float:
        now = self._clock.elapsed()
        dt_ms = now - self._last_tick_ms
        self._last_tick_ms = now
        if dt_ms <= 0:
            return TICK_INTERVAL_MS / 1000.0
        return min(0.05, dt_ms / 1000.0)

    def _reset_idle(self) -> None:
        if not self._papers and not self._is_closing:
            self._led_color = Theme.LED_IDLE
            self._status_msg = "拖入文件或文件夹，安全放入碎纸篓"
            self.update()

    def _schedule_idle_reset(self, status_text: str | None = None, led_color: QColor | None = None) -> None:
        if status_text is not None:
            self._status_msg = status_text
        if led_color is not None:
            self._led_color = led_color
        self._reset_timer.start(RESET_STATUS_DELAY_MS)

    def _current_screen_avail_rect(self, anchor_global: QPoint | None = None):
        screen = None
        if anchor_global is not None:
            screen = QApplication.screenAt(anchor_global)
        if screen is None:
            screen = (
                    self.screen()
                    or QApplication.screenAt(self.geometry().center())
                    or QApplication.primaryScreen()
            )
        return screen.availableGeometry()

    def _is_centered_on_screen(self, tol: float = 2.0) -> bool:
        avail = self._current_screen_avail_rect()
        center = QPointF(self.geometry().center())
        screen_center = QPointF(avail.center())
        return (
                abs(center.x() - screen_center.x()) <= tol
                and abs(center.y() - screen_center.y()) <= tol
        )

    def center_on_screen(self) -> None:
        avail = self._current_screen_avail_rect()
        x = int(avail.left() + (avail.width() - self.width()) / 2.0)
        y = int(avail.top() + (avail.height() - self.height()) / 2.0)
        self.move(x, y)

    def _nearest_edge(self, anchor_global: QPoint | None = None) -> str:
        avail = self._current_screen_avail_rect(anchor_global)
        c = anchor_global or self.geometry().center()
        dists = {
            "left": abs(c.x() - avail.left()),
            "right": abs(avail.right() - c.x()),
            "top": abs(c.y() - avail.top()),
            "bottom": abs(avail.bottom() - c.y()),
        }
        return min(dists, key=lambda edge: dists[edge])

    def _detect_drag_dock_edge(self, desired_x: int, desired_y: int, global_pos: QPointF) -> str | None:
        avail = self._current_screen_avail_rect(global_pos.toPoint())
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

    def _snap_ball_to_edge(
            self,
            edge: str | None = None,
            anchor_global: QPoint | None = None,
            center_on_edge: bool = False,
    ) -> None:
        avail = self._current_screen_avail_rect(anchor_global)
        margin = Theme.EDGE_SNAP_MARGIN
        w, h = self.width(), self.height()
        target = edge or self._nearest_edge(anchor_global)
        self._dock_edge = target

        x, y = float(self.x()), float(self.y())
        if target in ("left", "right"):
            x = (avail.right() - w - margin) if target == "right" else (avail.left() + margin)
            y = (
                avail.top() + (avail.height() - h) / 2.0
                if center_on_edge
                else max(avail.top() + margin, min(avail.bottom() - h - margin, y))
            )
        else:
            x = (
                avail.left() + (avail.width() - w) / 2.0
                if center_on_edge
                else max(avail.left() + margin, min(avail.right() - w - margin, x))
            )
            y = (avail.bottom() - h - margin) if target == "bottom" else (avail.top() + margin)
        self.move(int(round(x)), int(round(y)))

    def _snap_window_to_edge(
            self,
            desired_x: int,
            desired_y: int,
            threshold: int = BALL_SNAP_THRESHOLD_PX,
            anchor_global: QPoint | None = None,
    ) -> tuple[int, int]:
        avail = self._current_screen_avail_rect(anchor_global)
        margin = Theme.EDGE_SNAP_MARGIN
        w, h = self.width(), self.height()

        min_x = avail.left() + margin
        max_x = avail.right() - w - margin
        min_y = avail.top() + margin
        max_y = avail.bottom() - h - margin

        x = desired_x
        y = desired_y
        if threshold > 0:
            if abs(desired_x - min_x) <= threshold:
                x = min_x
            elif abs(max_x - desired_x) <= threshold:
                x = max_x

            if abs(desired_y - min_y) <= threshold:
                y = min_y
            elif abs(max_y - desired_y) <= threshold:
                y = max_y

        x = max(min_x, min(max_x, x))
        y = max(min_y, min(max_y, y))
        return int(x), int(y)

    def _clamp_full_to_screen(self, anchor_global: QPoint | None = None) -> None:
        x, y = self._snap_window_to_edge(self.x(), self.y(), threshold=0, anchor_global=anchor_global)
        self.move(x, y)

    def _dock_to_ball(
            self,
            edge: str | None = None,
            anchor_global: QPoint | None = None,
            center_on_edge: bool = False,
    ) -> None:
        if self._papers or self._is_closing:
            return
        self._dock_timer.stop()
        target_edge = edge or self._dock_edge
        old_center = self.geometry().center()

        self._ball_mode = True
        self._pending_dock_edge = None
        self._effect.clear()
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
        self._snap_ball_to_edge(
            target_edge,
            anchor_global=anchor_global,
            center_on_edge=center_on_edge,
        )
        self.update()

    def _expand_from_ball(self) -> None:
        self._dock_timer.stop()
        if not self._ball_mode:
            self._clamp_full_to_screen()
            return

        ball_center = self.geometry().center()
        self._ball_mode = False
        self._pending_dock_edge = None
        self.setToolTip("")
        self.unsetCursor()
        self.setFixedSize(*Theme.FULL_SIZE)
        self._selector_thumb_x = None
        self._selector_thumb_w = None

        desired_x = int(ball_center.x() - self.width() / 2.0)
        desired_y = int(ball_center.y() - self.height() / 2.0)
        x, y = self._snap_window_to_edge(desired_x, desired_y, threshold=0, anchor_global=ball_center)
        self.move(x, y)
        self.update()

    def toggle_mode(self) -> None:
        self._dock_timer.stop()
        self._auto_dock_after_shred = False
        if not self._ball_mode:
            if self._is_centered_on_screen():
                self._dock_to_ball("right", center_on_edge=True)
            else:
                self._dock_to_ball(self._nearest_edge(), center_on_edge=False)
        else:
            self._expand_from_ball()

    def _body_shell_rect(self) -> QRectF:
        """统一连体机身外框（上部控制舱 + 底部托盘舱连为一体）"""
        w = float(self.width())
        h = float(self.height())
        return QRectF(12.0, 10.0, w - 24.0, h - 20.0)

    def _head_shell_rect(self) -> QRectF:
        body = self._body_shell_rect()
        pad = BODY_INNER_PADDING
        inner_left = body.left() + pad
        inner_top = body.top() + pad
        inner_w = max(0.0, body.width() - pad * 2.0)
        max_h = max(0.0, body.height() - pad * 2.0 - HEAD_BOTTOM_GAP)
        head_h = min(256.0, max_h)
        return QRectF(inner_left, inner_top, inner_w, head_h)

    def _head_inner_rect(self) -> QRectF:
        shell = self._head_shell_rect()
        fw = Theme.FRAME_WIDTH
        return shell.adjusted(fw, fw, -fw, -fw)

    def _slot_rect(self) -> QRectF:
        panel = self._head_inner_rect()
        return QRectF(panel.left() + 14.0, panel.top() + 8.0, panel.width() - 28.0, 26.0)

    def _header_geometry(self) -> tuple[QPointF, QRectF, QRectF]:
        panel = self._head_inner_rect()
        led_r = _led_radius()
        btn_top = self._slot_rect().bottom() + _panel_gap()
        edge_pad = 12.0
        btn_size = 22.0
        gap = 6.0

        center_y = btn_top + btn_size / 2.0
        led_center = QPointF(panel.left() + edge_pad + led_r, center_y)

        close_rect = QRectF(panel.right() - edge_pad - btn_size, btn_top, btn_size, btn_size)
        mode_rect = QRectF(close_rect.left() - gap - btn_size, btn_top, btn_size, btn_size)
        return led_center, mode_rect, close_rect

    def _close_rect(self) -> QRectF:
        _, _, close_rect = self._header_geometry()
        return close_rect

    def _mode_btn_rect(self) -> QRectF:
        _, mode_rect, _ = self._header_geometry()
        return mode_rect

    def _lcd_rect(self) -> QRectF:
        panel = self._head_inner_rect()
        _, _, close_rect = self._header_geometry()
        lcd_top = close_rect.bottom() + _panel_gap()
        return QRectF(panel.left() + 12.0, lcd_top, panel.width() - 24.0, 44.0)

    def _control_row_rect(self) -> QRectF:
        panel = self._head_inner_rect()
        row_top = self._lcd_rect().bottom() + _panel_gap()
        max_h = max(32.0, panel.bottom() - row_top - 6.0)
        return QRectF(panel.left() + 12.0, row_top, panel.width() - 24.0, min(38.0, max_h))

    def _pick_btn_rect(self) -> QRectF:
        row = self._control_row_rect()
        pick_w = 64.0
        return QRectF(row.right() - pick_w, row.top(), pick_w, row.height())

    def _selector_bar_rect(self) -> QRectF:
        row = self._control_row_rect()
        pick = self._pick_btn_rect()
        bar_w = max(120.0, pick.left() - row.left() - 8.0)
        return QRectF(row.left(), row.top(), bar_w, row.height())

    def _tray_shell_rect(self) -> QRectF:
        body = self._body_shell_rect()
        head = self._head_shell_rect()
        pad = BODY_INNER_PADDING
        tray_left = body.left() + pad
        tray_top = head.bottom() + HEAD_BOTTOM_GAP
        tray_bottom = body.bottom() - pad
        tray_w = max(0.0, body.width() - pad * 2.0)
        return QRectF(tray_left, tray_top, tray_w, max(0.0, tray_bottom - tray_top))

    def _tray_rect(self) -> QRectF:
        return self._tray_shell_rect().adjusted(6.0, 6.0, -6.0, -6.0)

    def _mode_selector_rects(self) -> list[tuple[str, QRectF]]:
        bar = self._selector_bar_rect()
        pad = 6.0
        gap = pad
        count = len(EFFECT_MODES)
        item_w = (bar.width() - pad * 2.0 - gap * (count - 1)) / count
        item_h = max(12.0, bar.height() - pad * 2.0)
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
        if self._pick_btn_rect().contains(pos):
            return "pick"
        return None

    def _hit_test_effect_mode(self, pos: QPointF) -> str | None:
        for mode_id, r in self._mode_selector_rects():
            if r.contains(pos):
                return mode_id
        return None

    def _update_cursor(self) -> None:
        if self._ball_mode or self._hover_btn is not None or self._hover_effect_mode is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()

    def _pick_files_dialog(self) -> None:
        if self._is_closing:
            return
        files, _ = QFileDialog.getOpenFileNames(self, "选择要粉碎的文件")
        if files:
            self._enqueue_paths(files)

    @staticmethod
    def _draw_top_button_base(
            painter: QPainter,
            rect: QRectF,
            is_close: bool = False,
            hovered: bool = False,
            pressed: bool = False,
    ) -> None:
        r = QRectF(rect)
        if pressed:
            r.translate(0.0, 1.2)

        grad = QLinearGradient(0, r.top(), 0, r.bottom())
        if is_close:
            top_c = Theme.BTN_CLOSE_HOVER_TOP if hovered else Theme.BTN_CLOSE_TOP
            bot_c = Theme.BTN_CLOSE_HOVER_BOT if hovered else Theme.BTN_CLOSE_BOT
            border_col = QColor("#FFB4BE") if hovered else Theme.BTN_CLOSE_BORDER
        else:
            top_c = Theme.BTN_MODE_HOVER_TOP if hovered else Theme.BTN_MODE_TOP
            bot_c = Theme.BTN_MODE_HOVER_BOT if hovered else Theme.BTN_MODE_BOT
            border_col = QColor("#FFFFFF") if hovered else Theme.BTN_MODE_BORDER

        if pressed:
            top_c, bot_c = bot_c, top_c

        grad.setColorAt(0.0, top_c)
        grad.setColorAt(1.0, bot_c)

        path = QPainterPath()
        path.addRoundedRect(r, 6.0, 6.0)
        painter.fillPath(path, grad)
        painter.setPen(QPen(border_col, 1.25 if hovered else 1.05))
        painter.drawPath(path)

    @staticmethod
    def _make_round_pen(width: float) -> QPen:
        return QPen(
            QColor("#FFFFFF"),
            width,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )

    @classmethod
    def _draw_mode_icon(cls, painter: QPainter, rect: QRectF, pressed: bool = False) -> None:
        r = QRectF(rect)
        if pressed:
            r.translate(0.0, 1.2)
        inner = r.adjusted(5.0, 5.0, -5.0, -5.0)
        lw = 1.4

        edge_x = inner.right() - 1.0
        painter.setPen(cls._make_round_pen(lw))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QPointF(edge_x, inner.top()), QPointF(edge_x, inner.bottom()))

        mid_y = inner.center().y()
        dot_r = 1.9
        dot_cx = inner.left() + dot_r + 0.6
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QPointF(dot_cx, mid_y), dot_r, dot_r)

        painter.setPen(cls._make_round_pen(lw))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        h_start_x = dot_cx + dot_r + 1.8
        h_end_x = edge_x - 2.0
        if h_end_x > h_start_x:
            painter.drawLine(QPointF(h_start_x, mid_y), QPointF(h_end_x, mid_y))

    @classmethod
    def _draw_close_icon(cls, painter: QPainter, rect: QRectF, pressed: bool = False) -> None:
        r = QRectF(rect)
        if pressed:
            r.translate(0.0, 1.2)
        inner = r.adjusted(6.0, 6.0, -6.0, -6.0)
        painter.setPen(cls._make_round_pen(1.45))
        painter.drawLine(inner.topLeft(), inner.bottomRight())
        painter.drawLine(inner.topRight(), inner.bottomLeft())

    def _draw_pick_button(self, painter: QPainter, rect: QRectF) -> None:
        hovered = self._hover_btn == "pick"
        pressed = self._pressed_btn == "pick"
        r = QRectF(rect)
        if pressed:
            r.translate(0.0, 1.0)

        grad = QLinearGradient(0, r.top(), 0, r.bottom())
        top_c = Theme.BTN_PICK_HOVER_TOP if hovered else Theme.BTN_PICK_TOP
        bot_c = Theme.BTN_PICK_HOVER_BOT if hovered else Theme.BTN_PICK_BOT
        if pressed:
            top_c, bot_c = bot_c, top_c
        grad.setColorAt(0.0, top_c)
        grad.setColorAt(1.0, bot_c)

        path = QPainterPath()
        path.addRoundedRect(r, 6.0, 6.0)
        painter.fillPath(path, grad)
        painter.setPen(QPen(QColor("#F59E0B") if hovered else Theme.BTN_PICK_BORDER, 1.15))
        painter.drawPath(path)

        painter.setFont(QFont("Microsoft YaHei", 8, QFont.Weight.Bold))
        painter.setPen(QColor("#FDE68A") if hovered else QColor("#D4D8E2"))
        painter.drawText(r, Qt.AlignmentFlag.AlignCenter, "选文件")

    def _draw_top_led(self, painter: QPainter, center: QPointF, radius: float = 4.5) -> None:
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
        painter.setPen(QPen(QColor("#0E1015"), 1.1))
        painter.drawEllipse(center, radius, radius)

    def _draw_lcd_status(self, painter: QPainter, lcd_rect: QRectF) -> None:
        content_rect = lcd_rect.adjusted(10.0, 2.0, -10.0, -2.0)

        if self._papers:
            prefix = "正在放入文件"
            suffix = f"{len(self._papers)}"
            font = QFont("Microsoft YaHei", 9, QFont.Weight.Bold)
            painter.setFont(font)
            fm = QFontMetrics(font)
            prefix_w = fm.horizontalAdvance(prefix)
            suffix_w = fm.horizontalAdvance(suffix)
            dot_radius = 3.8
            gap_before_dot = 6.0
            gap_after_dot = 6.0
            dot_slot_w = gap_before_dot + dot_radius * 2.0 + gap_after_dot
            total_w = prefix_w + dot_slot_w + suffix_w

            start_x = content_rect.left() + max(0.0, (content_rect.width() - total_w) / 2.0)
            text_box = QRectF(start_x, content_rect.top(), prefix_w + 2.0, content_rect.height())
            text_col = QColor("#FBBF24")
            painter.setPen(text_col)
            painter.drawText(
                text_box,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                prefix,
            )

            dot_center = QPointF(start_x + prefix_w + gap_before_dot + dot_radius, content_rect.center().y())
            pulse = 0.5 + 0.5 * math.sin(self._clock.elapsed() * 0.015)
            dot_grad = QRadialGradient(
                dot_center.x() - dot_radius * 0.3,
                dot_center.y() - dot_radius * 0.3,
                dot_radius * 1.15,
            )
            dot_grad.setColorAt(0.0, QColor("#FFFBEB"))
            dot_grad.setColorAt(0.5, QColor("#F59E0B"))
            dot_grad.setColorAt(1.0, QColor("#B45309"))
            painter.setBrush(dot_grad)
            painter.setPen(QPen(QColor("#1A1205"), 1.0))
            painter.drawEllipse(dot_center, dot_radius * (0.9 + 0.12 * pulse), dot_radius * (0.9 + 0.12 * pulse))

            suffix_x = start_x + prefix_w + dot_slot_w
            painter.setPen(text_col)
            painter.drawText(
                QRectF(suffix_x, content_rect.top(), suffix_w + 2.0, content_rect.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                suffix,
            )
            return

        font = QFont("Microsoft YaHei", 9, QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor("#FDE68A") if self._hover_drop else QColor("#E2E6F0"))
        painter.drawText(content_rect, Qt.AlignmentFlag.AlignCenter, self._status_msg)

    def _draw_unified_body(self, painter: QPainter) -> QPainterPath:
        """绘制连为一体的机箱与托盘外壳及上部控制面板"""
        body = self._body_shell_rect()
        frame_grad = QLinearGradient(body.left(), body.top(), body.right(), body.bottom())
        frame_grad.setColorAt(0.0, Theme.FRAME_TOP)
        frame_grad.setColorAt(0.35, Theme.FRAME_UPPER_MID)
        frame_grad.setColorAt(0.7, Theme.FRAME_LOWER_MID)
        frame_grad.setColorAt(1.0, Theme.FRAME_BOTTOM)

        body_path = QPainterPath()
        body_path.addRoundedRect(body, Theme.SHELL_RADIUS, Theme.SHELL_RADIUS)
        painter.fillPath(body_path, frame_grad)

        painter.save()
        painter.setClipPath(body_path)

        top_sheen = QLinearGradient(0, body.top(), 0, body.top() + 18.0)
        top_sheen.setColorAt(0.0, Theme.FRAME_HIGHLIGHT)
        top_sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(body.left(), body.top(), body.width(), 18.0), top_sheen)

        head_shell = self._head_shell_rect()
        head_shell_path = QPainterPath()
        head_shell_path.addRoundedRect(head_shell, Theme.TRAY_RADIUS, Theme.TRAY_RADIUS)
        head_shell_grad = QLinearGradient(head_shell.left(), head_shell.top(), head_shell.right(), head_shell.bottom())
        head_shell_grad.setColorAt(0.0, Theme.FRAME_UPPER_MID)
        head_shell_grad.setColorAt(1.0, Theme.FRAME_BOTTOM)
        painter.fillPath(head_shell_path, head_shell_grad)

        panel_rect = self._head_inner_rect()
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

        painter.setPen(QPen(QColor("#0B0C0F"), 1.25))
        painter.drawPath(panel_path)

        subtle_head_border = QColor(Theme.FRAME_BORDER)
        subtle_head_border.setAlpha(90)
        painter.setPen(QPen(Theme.FRAME_HOVER_BORDER if self._hover_drop else subtle_head_border, 1.0))
        painter.drawPath(head_shell_path)

        painter.restore()

        highlight_border = self._hover_drop or (self._pending_dock_edge is not None)
        border_col = Theme.FRAME_HOVER_BORDER if highlight_border else Theme.FRAME_BORDER
        painter.setPen(QPen(border_col, 1.7 if highlight_border else 1.35))
        painter.drawPath(body_path)
        return body_path

    def _draw_lower_tray(self, painter: QPainter, body_path: QPainterPath) -> QRectF:
        tray_shell = self._tray_shell_rect()
        shell_path = QPainterPath()
        shell_path.addRoundedRect(tray_shell, Theme.TRAY_RADIUS, Theme.TRAY_RADIUS)

        shell_grad = QLinearGradient(tray_shell.left(), tray_shell.top(), tray_shell.right(), tray_shell.bottom())
        shell_grad.setColorAt(0.0, Theme.FRAME_UPPER_MID)
        shell_grad.setColorAt(1.0, Theme.FRAME_BOTTOM)
        painter.fillPath(shell_path, shell_grad)

        highlight_border = self._hover_drop or bool(self._papers)
        subtle_shell_border = QColor(Theme.FRAME_BORDER)
        subtle_shell_border.setAlpha(90)
        painter.setPen(QPen(Theme.FRAME_HOVER_BORDER if highlight_border else subtle_shell_border, 1.0))
        painter.drawPath(shell_path)

        tray_rect = self._tray_rect()
        tray_grad = QLinearGradient(0, tray_rect.top(), 0, tray_rect.bottom())
        tray_grad.setColorAt(0.0, Theme.TRAY_TOP)
        tray_grad.setColorAt(0.78, Theme.TRAY_BOTTOM)
        tray_grad.setColorAt(1.0, QColor("#1D2028"))
        tray_path = QPainterPath()
        tray_path.addRoundedRect(tray_rect, TRAY_BOX_RADIUS, TRAY_BOX_RADIUS)
        painter.fillPath(tray_path, tray_grad)

        painter.save()
        painter.setClipPath(tray_path)
        top_shadow = QLinearGradient(0, tray_rect.top(), 0, tray_rect.top() + 16)
        top_shadow.setColorAt(0.0, QColor(0, 0, 0, 140))
        top_shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(tray_rect.left(), tray_rect.top(), tray_rect.width(), 16), top_shadow)
        painter.restore()

        subtle_tray_border = QColor(Theme.TRAY_BORDER)
        subtle_tray_border.setAlpha(140)
        painter.setPen(QPen(subtle_tray_border, 1.0))
        painter.drawPath(tray_path)

        self._effect.draw(painter, tray_rect)

        # 连体机身贯穿斜向玻璃高光层
        painter.save()
        painter.setClipPath(body_path)
        body_rect = self._body_shell_rect()
        glass_path = QPainterPath()
        glass_path.moveTo(body_rect.left() + body_rect.width() * 0.14, body_rect.top())
        glass_path.lineTo(body_rect.left() + body_rect.width() * 0.44, body_rect.top())
        glass_path.lineTo(body_rect.left() + body_rect.width() * 0.24, body_rect.bottom())
        glass_path.lineTo(body_rect.left() - body_rect.width() * 0.06, body_rect.bottom())
        glass_path.closeSubpath()
        painter.fillPath(glass_path, QColor(255, 255, 255, 9))
        painter.restore()

        return tray_rect

    def _update_selector_animations(self, dt: float) -> bool:
        if self._ball_mode:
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
        bar = self._selector_bar_rect()
        bar_grad = QLinearGradient(bar.left(), bar.top(), bar.right(), bar.bottom())
        bar_grad.setColorAt(0.0, Theme.SELECTOR_BAR_TOP)
        bar_grad.setColorAt(1.0, Theme.SELECTOR_BAR_BOT)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(bar, UPPER_BOX_RADIUS, UPPER_BOX_RADIUS)
        painter.fillPath(bar_path, bar_grad)
        painter.setPen(QPen(Theme.SELECTOR_BAR_BORDER, 1.2))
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
        painter.setPen(QPen(Theme.SELECTOR_ACTIVE_BORDER, 1.25))
        painter.drawPath(thumb_path)

        label_map = {mode_id: short_label for mode_id, short_label, _ in EFFECT_MODES}
        for mode_id, rect in selector_items:
            active = self._effect_mode == mode_id
            hovered = self._hover_effect_mode == mode_id
            pressed = self._pressed_effect_mode == mode_id
            hover_factor = self._mode_hover_anim.get(mode_id, 0.0)

            r = QRectF(rect)
            if pressed:
                r.translate(0.0, 1.0)

            if not active and hover_factor > 0.01:
                shadow_rect = r.adjusted(1.0, 0.5, -1.0, -0.5)
                seg_path = QPainterPath()
                seg_path.addRoundedRect(shadow_rect, 5.0, 5.0)
                hover_fill = QColor("#FDE68A")
                hover_fill.setAlpha(int(68 * hover_factor))
                painter.fillPath(seg_path, hover_fill)

            if active:
                text_col = QColor("#181004")
            elif hovered:
                text_col = QColor("#FDE68A")
            else:
                text_col = QColor("#AEB4C4")

            painter.setFont(QFont("Microsoft YaHei", 8, QFont.Weight.Bold))
            painter.setPen(text_col)
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, label_map[mode_id])

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        pick_act = QAction("选择文件粉碎…", self)
        pick_act.triggered.connect(self._pick_files_dialog)
        menu.addAction(pick_act)

        toggle_act = QAction(
            "切换到完整机身" if self._ball_mode else "吸附为边缘小球",
            self,
        )
        toggle_act.triggered.connect(self.toggle_mode)
        menu.addAction(toggle_act)

        effect_menu = menu.addMenu("解压效果")
        group = QActionGroup(effect_menu)
        group.setExclusive(True)
        for mode_id, _, mode_label in EFFECT_MODES:
            act = QAction(mode_label, effect_menu)
            act.setCheckable(True)
            act.setChecked(self._effect_mode == mode_id)
            act.triggered.connect(lambda _checked=False, m=mode_id: self.set_effect_mode(m))
            group.addAction(act)
            effect_menu.addAction(act)

        clear_pile_act = QAction("清空底部托盘残留", self)
        clear_pile_act.triggered.connect(self._clear_effect)
        menu.addAction(clear_pile_act)

        quit_act = QAction("退出", self)
        quit_act.triggered.connect(self.close)
        menu.addAction(quit_act)

        menu.exec(event.globalPos())

    def _clear_effect(self) -> None:
        self._effect.clear()
        self.update()

    def _cleanup_resources(self) -> None:
        if self._is_closing:
            return
        self._is_closing = True
        self._timer.stop()
        self._reset_timer.stop()
        self._dock_timer.stop()
        self._sound.cleanup()
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:
            self._executor.shutdown(wait=False)

    def closeEvent(self, event) -> None:
        self._cleanup_resources()
        super().closeEvent(event)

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
            if self._press_pos is not None and (pos - self._press_pos).manhattanLength() > DRAG_MOVE_THRESHOLD_PX:
                self._moved_during_drag = True
            global_pos = event.globalPosition()
            anchor_pt = global_pos.toPoint()
            target_pt = (global_pos - self._drag_pos).toPoint()
            if not self._ball_mode:
                sx, sy = self._snap_window_to_edge(
                    target_pt.x(),
                    target_pt.y(),
                    threshold=WINDOW_SNAP_THRESHOLD_PX,
                    anchor_global=anchor_pt,
                )
                self.move(sx, sy)
                if self._moved_during_drag and not self._papers:
                    new_pending = self._detect_drag_dock_edge(sx, sy, global_pos)
                    if new_pending != self._pending_dock_edge:
                        self._pending_dock_edge = new_pending
                        self.update()
            else:
                self.move(target_pt)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            anchor_pt = event.globalPosition().toPoint()
            released_btn = self._pressed_btn
            released_mode = self._pressed_effect_mode
            self._pressed_btn = None
            self._pressed_effect_mode = None

            if released_btn is not None:
                if self._hit_test_button(pos) == released_btn:
                    if released_btn == "close":
                        self.close()
                        return
                    if released_btn == "mode":
                        self.toggle_mode()
                        return
                    if released_btn == "pick":
                        self.update()
                        self._pick_files_dialog()
                        return
                self.update()

            if released_mode is not None:
                if self._hit_test_effect_mode(pos) == released_mode and not self._moved_during_drag:
                    self.set_effect_mode(released_mode, announce=True)
                self.update()

            if self._moved_during_drag:
                if self._ball_mode:
                    self._snap_ball_to_edge(anchor_global=anchor_pt)
                elif self._pending_dock_edge is not None and not self._papers:
                    dock_edge = self._pending_dock_edge
                    self._pending_dock_edge = None
                    self._auto_dock_after_shred = False
                    self._dock_to_ball(dock_edge, anchor_global=anchor_pt)
                else:
                    self._pending_dock_edge = None
                    self._clamp_full_to_screen(anchor_global=anchor_pt)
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
            self._reset_timer.stop()
            event.setDropAction(Qt.DropAction.CopyAction)
            event.acceptProposedAction()
            self._hover_drop = True
            self._led_color = Theme.LED_HOVER
            self._status_msg = "松手，安全放入碎纸篓"
            self.update()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._hover_drop = False
        if not self._papers:
            self._reset_idle()
        self.update()

    def _sustain_effect_during_delete(self, now_ms: int) -> None:
        if self._ball_mode:
            return
        has_active_delete = any(not p.delete_finished for p in self._papers)
        if not has_active_delete:
            return
        if now_ms - self._last_effect_sustain_ms >= EFFECT_SUSTAIN_INTERVAL_MS:
            self._last_effect_sustain_ms = now_ms
            self._effect.sustain(self._tray_rect(), now_ms)

    def _sync_sound_state(self) -> None:
        if self._is_closing or not self._papers:
            self._sound.stop()
        else:
            self._sound.start()

    def _finalize_paper_item(self, paper: PaperItem) -> None:
        if self._is_closing or not self.isVisible():
            return
        if paper in self._papers:
            self._papers.remove(paper)

        if paper.delete_ok:
            self._last_success_msg = "已安全放入碎纸篓"
        else:
            self._failed_count += 1
            self._last_failed_msg = paper.delete_msg or "删除失败"

        remaining_count = len(self._papers)
        if remaining_count == 0:
            self._sync_sound_state()
            if self._failed_count > 0:
                summary = (
                    f"无法删除: {self._last_failed_msg}"
                    if self._failed_count == 1
                    else f"{self._failed_count} 项失败: {self._last_failed_msg}"
                )
            else:
                summary = self._last_success_msg
            self._failed_count = 0
            self._last_failed_msg = ""
            self._schedule_idle_reset(
                status_text=summary,
                led_color=Theme.LED_IDLE,
            )
            if self._auto_dock_after_shred:
                self._auto_dock_after_shred = False
                self._dock_timer.start(AUTO_DOCK_DELAY_MS)
        else:
            self._status_msg = f"正在放入文件 {remaining_count}"

        self.update()

    def _enqueue_paths(self, raw_paths: list[str]) -> bool:
        self._dock_timer.stop()
        self._reset_timer.stop()

        supported_paths: list[str] = []
        unsupported_reasons: list[str] = []
        seen_norms: set[str] = {
            os.path.normcase(os.path.abspath(p.path)) for p in self._papers
        }

        for local_path in raw_paths:
            if not local_path:
                unsupported_reasons.append("路径无效")
                continue
            norm_path = os.path.normcase(os.path.abspath(local_path))
            if norm_path in seen_norms:
                continue
            seen_norms.add(norm_path)

            can_del, reason = can_delete_target(local_path, protected_files=self._protected_files)
            if can_del:
                supported_paths.append(local_path)
            else:
                unsupported_reasons.append(reason or "不支持删除")

        if not supported_paths:
            if not self._papers:
                reason_text = unsupported_reasons[0] if unsupported_reasons else "不支持删除"
                self._led_color = Theme.LED_IDLE
                self._status_msg = f"无法删除: {reason_text}"
                self._reset_timer.start(RESET_STATUS_DELAY_MS)
            self.update()
            return False

        if self._ball_mode:
            self._auto_dock_after_shred = True
            self._expand_from_ball()

        slot_rect = self._slot_rect()
        now_ms = self._clock.elapsed()
        added = 0
        for local_path in supported_paths:
            base_name = os.path.basename(local_path.rstrip("/\\")) or local_path
            if len(base_name) > MAX_LABEL_LEN:
                base_name = base_name[: MAX_LABEL_LEN - 3] + "..."
            small_flag = is_small_target(local_path)
            item = PaperItem(
                path=local_path,
                label=base_name,
                y=slot_rect.top() - 26.0 - added * 18.0,
                target_y=slot_rect.bottom() + 18.0,
                is_small=small_flag,
                start_ms=now_ms,
                finish_ready_ms=now_ms + (MIN_SHRED_DURATION_MS if small_flag else 0),
            )
            self._papers.append(item)
            added += 1

        self._led_color = Theme.LED_SHREDDING
        self._status_msg = f"正在放入文件 {len(self._papers)}"
        self._sync_sound_state()
        self._sound.play_feed_pulse()
        self._effect.on_file_fed(self._tray_rect(), count=added)
        self._last_effect_sustain_ms = now_ms
        self.update()
        return True

    def dropEvent(self, event: QDropEvent) -> None:
        self._hover_drop = False
        if not event.mimeData().hasUrls():
            event.ignore()
            return

        local_paths = [u.toLocalFile() for u in event.mimeData().urls() if u.toLocalFile()]
        accepted = self._enqueue_paths(local_paths if local_paths else [""])
        if accepted:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.acceptProposedAction()
        else:
            event.ignore()

    def _on_wipe_done(self, paper: PaperItem, ok: bool, msg: str) -> None:
        if self._is_closing or not self.isVisible():
            return
        if paper not in self._papers:
            return
        paper.delete_finished = True
        paper.delete_ok = ok
        paper.delete_msg = msg
        now_ms = self._clock.elapsed()
        if paper.is_small:
            paper.finish_ready_ms = max(paper.finish_ready_ms, paper.start_ms + MIN_SHRED_DURATION_MS)
        else:
            paper.finish_ready_ms = now_ms

        if now_ms >= paper.finish_ready_ms:
            self._finalize_paper_item(paper)

    def _on_tick(self) -> None:
        if self._is_closing:
            return
        dt = self._delta_sec()
        now_ms = self._clock.elapsed()
        anim_changed = self._update_selector_animations(dt)
        needs_repaint = bool(self._papers or anim_changed or self._ball_mode or self._hover_drop)

        self._sustain_effect_during_delete(now_ms)

        for paper in list(self._papers):
            if not paper.shredded:
                dist = max(0.0, paper.target_y - paper.y)
                speed_px_per_sec = 215.0 if dist > 18.0 else 155.0
                paper.y += speed_px_per_sec * dt
                if dist < 24.0:
                    paper.jitter_x = math.sin(self._clock.elapsed() * 0.068) * 1.15
                else:
                    paper.jitter_x = 0.0
                needs_repaint = True

                if paper.y >= paper.target_y:
                    paper.shredded = True
                    future = self._executor.submit(
                        secure_delete_target,
                        paper.path,
                        self._protected_files,
                    )

                    def _callback(fut, p=paper):
                        if self._is_closing:
                            return
                        try:
                            ok, msg = fut.result()
                        except Exception as exc:
                            ok, msg = False, str(exc)
                        QTimer.singleShot(0, self, lambda o=ok, m=msg, item=p: self._on_wipe_done(item, o, m))

                    future.add_done_callback(_callback)
            elif paper.delete_finished and now_ms >= paper.finish_ready_ms:
                self._finalize_paper_item(paper)

        self._sync_sound_state()

        if not self._ball_mode and self._effect.step(self._tray_rect(), dt):
            needs_repaint = True

        if not needs_repaint and not self._ball_mode:
            if now_ms - self._last_idle_slot_repaint_ms >= IDLE_SLOT_REPAINT_INTERVAL_MS:
                self._last_idle_slot_repaint_ms = now_ms
                needs_repaint = True

        if needs_repaint:
            self.update()

    def _paint_edge_ball(self, painter: QPainter) -> None:
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) / 2.0 - 4.0
        is_shredding = bool(self._papers)

        painter.save()
        clip_path = QPainterPath()
        clip_path.addEllipse(QPointF(cx, cy), radius, radius)
        painter.setClipPath(clip_path)

        main_grad = QLinearGradient(cx - radius, cy - radius, cx + radius, cy + radius)
        main_grad.setColorAt(0.00, QColor("#38B85C"))
        main_grad.setColorAt(0.42, QColor("#FFC61A"))
        main_grad.setColorAt(1.00, QColor("#F04B3B"))
        painter.fillRect(QRectF(cx - radius, cy - radius, radius * 2, radius * 2), main_grad)

        spec_ball = QRadialGradient(cx - radius * 0.34, cy - radius * 0.36, radius * 0.92)
        spec_ball.setColorAt(0.00, QColor(255, 255, 255, 195))
        spec_ball.setColorAt(0.32, QColor(255, 253, 232, 105))
        spec_ball.setColorAt(0.68, QColor(255, 255, 255, 22))
        spec_ball.setColorAt(1.00, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(cx - radius, cy - radius, radius * 2, radius * 2), spec_ball)

        gloss_grad = QLinearGradient(0, cy - radius, 0, cy + radius * 0.15)
        gloss_grad.setColorAt(0.00, QColor(255, 255, 255, 128))
        gloss_grad.setColorAt(0.55, QColor(255, 255, 255, 34))
        gloss_grad.setColorAt(1.00, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(cx - radius, cy - radius, radius * 2, radius * 1.15), gloss_grad)

        rim_shade = QRadialGradient(cx + radius * 0.25, cy + radius * 0.25, radius * 1.25)
        rim_shade.setColorAt(0.00, QColor(0, 0, 0, 0))
        rim_shade.setColorAt(0.72, QColor(20, 14, 36, 16))
        rim_shade.setColorAt(1.00, QColor(16, 12, 28, 72))
        painter.fillRect(QRectF(cx - radius, cy - radius, radius * 2, radius * 2), rim_shade)

        inner_highlight = QPen(QColor(255, 255, 255, 115), 1.1)
        painter.setPen(inner_highlight)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius - 1.4, radius - 1.4)
        painter.restore()

        if self._hover_drop:
            painter.setPen(QPen(QColor("#34A853"), 2.1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), radius, radius)
            painter.setPen(QPen(QColor(255, 255, 255, 210), 1.6))
            painter.drawEllipse(QPointF(cx, cy), radius * 0.58, radius * 0.58)
        else:
            ring_grad = QLinearGradient(cx - radius, cy - radius, cx + radius, cy + radius)
            ring_grad.setColorAt(0.00, QColor("#52D177"))
            ring_grad.setColorAt(0.45, QColor("#FFD43B"))
            ring_grad.setColorAt(1.00, QColor("#C93326"))
            painter.setPen(QPen(ring_grad, 1.8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

        if is_shredding:
            cols = [QColor("#34A853"), QColor("#FBBC05"), QColor("#EA4335"), QColor("#FFFFFF")]
            offsets = (-6.6, -2.2, 2.2, 6.6)
            for i, dx in enumerate(offsets):
                dy = math.sin(self._clock.elapsed() * 0.02 + i) * 2.0
                painter.fillRect(QRectF(cx + dx - 1.3, cy - 5.0 + dy, 2.6, 10.0), cols[i])

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._ball_mode:
            self._paint_edge_ball(painter)
            return

        w = float(self.width())
        body_path = self._draw_unified_body(painter)

        slot_rect = self._slot_rect()
        slot_grad = QLinearGradient(0, slot_rect.top(), 0, slot_rect.bottom())
        if self._hover_drop:
            slot_grad.setColorAt(0.0, Theme.SLOT_HOVER_TOP)
            slot_grad.setColorAt(1.0, Theme.SLOT_HOVER_BOTTOM)
        else:
            slot_grad.setColorAt(0.0, Theme.SLOT_DARK_TOP)
            slot_grad.setColorAt(1.0, Theme.SLOT_DARK_MID)

        slot_path = QPainterPath()
        slot_path.addRoundedRect(slot_rect, UPPER_BOX_RADIUS, UPPER_BOX_RADIUS)
        painter.fillPath(slot_path, slot_grad)

        painter.save()
        painter.setClipPath(slot_path)
        now_ms = float(self._clock.elapsed())
        active_teeth = bool(self._papers or self._hover_drop)

        tooth_top_y = slot_rect.bottom() - 5.5
        roller_h = 6.0
        roller_center_y = (slot_rect.top() + tooth_top_y) / 2.0
        roller_rect = QRectF(
            slot_rect.left() + 8.0,
            roller_center_y - roller_h / 2.0,
            slot_rect.width() - 16.0,
            roller_h,
        )
        roller_grad = QLinearGradient(0, roller_rect.top(), 0, roller_rect.bottom())
        roller_grad.setColorAt(0.0, Theme.ROLLER_LIGHT)
        roller_grad.setColorAt(0.5, Theme.ROLLER_DARK)
        roller_grad.setColorAt(1.0, QColor("#0C0D10"))
        roller_path = QPainterPath()
        roller_path.addRoundedRect(roller_rect, 3.0, 3.0)
        painter.fillPath(roller_path, roller_grad)

        roll_speed = 0.045 if self._papers else (0.025 if self._hover_drop else 0.0045)
        tick_spacing = 12.0
        tick_offset = (now_ms * roll_speed) % tick_spacing
        painter.setPen(QPen(QColor(255, 255, 255, 105 if active_teeth else 45), 1.0))
        rx = roller_rect.left() + 6.0 + tick_offset
        while rx < roller_rect.right() - 6.0:
            painter.drawLine(QPointF(rx, roller_rect.top() + 1.0), QPointF(rx, roller_rect.bottom() - 1.0))
            rx += tick_spacing

        tooth_col = QColor(Theme.BLADE_TOOTH)
        tooth_col.setAlpha(235 if active_teeth else 95)
        painter.setPen(QPen(tooth_col, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        tx = slot_rect.left() + 14.0
        idx_tooth = 0
        while tx < slot_rect.right() - 14.0:
            bite_dy = math.sin(now_ms * 0.018 + idx_tooth * 0.7) * 0.8 if active_teeth else 0.0
            painter.drawLine(
                QPointF(tx, tooth_top_y + bite_dy),
                QPointF(tx + 2.2, slot_rect.bottom() - 1.5),
            )
            tx += 8.0
            idx_tooth += 1
        painter.restore()

        painter.setPen(QPen(Theme.FRAME_HOVER_BORDER if self._hover_drop else Theme.SLOT_LIP, 1.25))
        painter.drawPath(slot_path)

        led_center, mode_rect, close_rect = self._header_geometry()
        self._draw_top_led(painter, led_center, radius=_led_radius())

        painter.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Bold))
        painter.setPen(QColor("#FDE68A"))
        painter.drawText(
            QRectF(
                led_center.x() + 12.0,
                mode_rect.top(),
                mode_rect.left() - led_center.x() - 16.0,
                mode_rect.height(),
            ),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            "S-01 · SHREDDER",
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

        painter.setPen(QPen(Theme.LCD_BORDER, 1.15))
        painter.drawPath(lcd_path)
        self._draw_lcd_status(painter, lcd_rect)

        self._draw_surface_effect_selector(painter)
        self._draw_pick_button(painter, self._pick_btn_rect())

        painter.save()
        feed_clip = QRectF(slot_rect.left(), 0.0, slot_rect.width(), slot_rect.height() + 26.0)
        painter.setClipRect(feed_clip)
        bite_line_y = slot_rect.bottom() - 1.0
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

            if visible_h >= 12.0:
                painter.setFont(QFont("Microsoft YaHei", 8, QFont.Weight.Bold))
                painter.setPen(text_c)
                painter.drawText(
                    QRectF(p_rect.left() + 8, p_rect.top() + 2, p_rect.width() - 16, visible_h - 4),
                    Qt.AlignmentFlag.AlignCenter,
                    paper.label,
                )
        painter.restore()

        self._draw_lower_tray(painter, body_path)
