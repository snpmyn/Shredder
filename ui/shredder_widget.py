import math
import os
import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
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

EFFECT_MODES: tuple[tuple[str, str], ...] = (
    ("strips", "条状碎纸（默认）"),
    ("confetti", "粒状碎屑"),
    ("vaporize", "光束气化"),
    ("reel", "磁带卷绞"),
)


@dataclass
class PaperItem:
    path: str
    label: str
    y: float
    target_y: float
    width: float = 212.0
    height: float = 54.0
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


class ShredderWidget(QWidget):
    def __init__(self, custom_wav_path: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("桌面粉碎器")
        self._mini_mode: bool = False
        self._effect_mode: str = "strips"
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
        self._papers: list[PaperItem] = []
        self._strips: list[ConfettiStrip] = []
        self._status_msg: str = "拖入文件或文件夹彻底粉碎"
        self._led_color: QColor = Theme.LED_IDLE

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

    def set_effect_mode(self, mode: str) -> None:
        valid_modes = {m for m, _ in EFFECT_MODES}
        if mode not in valid_modes or mode == self._effect_mode:
            return
        self._effect_mode = mode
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

    def toggle_mode(self) -> None:
        self._mini_mode = not self._mini_mode
        if self._mini_mode:
            self.setFixedSize(*Theme.MINI_SIZE)
        else:
            self.setFixedSize(*Theme.FULL_SIZE)
        self._strips.clear()
        self._hover_btn = None
        self._pressed_btn = None
        self.unsetCursor()
        self.update()

    def _header_geometry(self) -> tuple[QPointF, QRectF, QRectF]:
        w = float(self.width())
        if self._mini_mode:
            panel_left = 15.0
            panel_right = w - 15.0
            panel_top = 13.0
            edge_pad = 9.0
            btn_size = 14.0
            gap = 4.0
        else:
            panel_left = 26.0
            panel_right = w - 26.0
            panel_top = 20.0
            edge_pad = 16.0
            btn_size = 24.0
            gap = 8.0

        center_y = panel_top + edge_pad + btn_size / 2.0
        led_center = QPointF(panel_left + edge_pad + btn_size / 2.0, center_y)

        close_rect = QRectF(
            panel_right - edge_pad - btn_size,
            panel_top + edge_pad,
            btn_size,
            btn_size,
        )
        mode_rect = QRectF(
            close_rect.left() - gap - btn_size,
            panel_top + edge_pad,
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

    def _hit_test_button(self, pos: QPointF) -> str | None:
        if self._close_rect().contains(pos):
            return "close"
        if self._mode_btn_rect().contains(pos):
            return "mode"
        return None

    def _update_cursor(self) -> None:
        if self._hover_btn is not None:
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
            top_c = QColor("#54313D") if hovered else QColor("#3A2A32")
            bot_c = QColor("#291820") if hovered else QColor("#22181E")
            border_col = QColor("#FB7185") if hovered else QColor("#6E4753")
        else:
            top_c = QColor("#455168") if hovered else QColor("#333C4D")
            bot_c = QColor("#252D3B") if hovered else QColor("#1E2430")
            border_col = QColor("#93C5FD") if hovered else QColor("#566278")

        if pressed:
            top_c, bot_c = bot_c, top_c

        grad.setColorAt(0.0, top_c)
        grad.setColorAt(1.0, bot_c)

        radius = 7.0 if not compact else 4.0
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)
        painter.fillPath(path, grad)
        painter.setPen(QPen(border_col, 1.15 if hovered else (0.9 if compact else 1.1)))
        painter.drawPath(path)

        if not compact and not pressed:
            painter.setPen(QPen(QColor(255, 255, 255, 44 if hovered else 28), 0.9))
            painter.drawLine(
                QPointF(r.left() + 4, r.top() + 1.2),
                QPointF(r.right() - 4, r.top() + 1.2),
            )

    @staticmethod
    def _draw_mode_icon(painter: QPainter, rect: QRectF, pressed: bool = False) -> None:
        r = QRectF(rect)
        if pressed:
            r.translate(0.0, 1.2)
        compact = r.width() < 18
        pad = 3.2 if compact else 5.0
        inner = r.adjusted(pad, pad, -pad, -pad)
        pen = QPen(
            QColor("#F8FAFC"),
            1.15 if compact else 1.35,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        back_rect = QRectF(inner.left(), inner.top(), inner.width() * 0.72, inner.height() * 0.72)
        painter.drawRoundedRect(back_rect, 1.5 if compact else 2.0, 1.5 if compact else 2.0)

        front_rect = QRectF(
            inner.left() + inner.width() * 0.28,
            inner.top() + inner.height() * 0.28,
            inner.width() * 0.72,
            inner.height() * 0.72,
        )
        painter.setBrush(QColor("#28303F"))
        painter.drawRoundedRect(front_rect, 1.6 if compact else 2.2, 1.6 if compact else 2.2)

    @staticmethod
    def _draw_close_icon(painter: QPainter, rect: QRectF, pressed: bool = False) -> None:
        r = QRectF(rect)
        if pressed:
            r.translate(0.0, 1.2)
        compact = r.width() < 18
        pad = 4.0 if compact else 6.5
        inner = r.adjusted(pad, pad, -pad, -pad)
        pen = QPen(
            QColor("#FECDD3"),
            1.25 if compact else 1.5,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.drawLine(inner.topLeft(), inner.bottomRight())
        painter.drawLine(inner.topRight(), inner.bottomLeft())

    def _draw_top_led(self, painter: QPainter, center: QPointF, radius: float = 5.5) -> None:
        pulse = 0.5 + 0.5 * math.sin(self._clock.elapsed() * (0.014 if self._papers else 0.004))
        glow_r = radius * (2.15 + 0.25 * pulse)
        glow = QRadialGradient(center.x(), center.y(), glow_r)
        glow_col = QColor(self._led_color)
        glow_col.setAlpha(int(105 + 45 * pulse))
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
        led_grad.setColorAt(0.0, self._led_color.lighter(135))
        led_grad.setColorAt(0.65, self._led_color)
        led_grad.setColorAt(1.0, self._led_color.darker(145))

        painter.setBrush(led_grad)
        painter.setPen(QPen(QColor("#0F172A"), 1.2 if radius < 4.5 else 1.5))
        painter.drawEllipse(center, radius, radius)

    @staticmethod
    def _draw_screw(painter: QPainter, center: QPointF, radius: float = 3.2) -> None:
        screw_grad = QLinearGradient(center.x(), center.y() - radius, center.x(), center.y() + radius)
        screw_grad.setColorAt(0.0, Theme.SCREW_FACE_TOP)
        screw_grad.setColorAt(1.0, Theme.SCREW_FACE_BOT)

        painter.save()
        painter.setBrush(screw_grad)
        painter.setPen(QPen(Theme.SCREW_RING, 0.85))
        painter.drawEllipse(center, radius, radius)

        painter.setPen(QPen(Theme.SCREW_SLOT, 0.9))
        painter.drawLine(
            QPointF(center.x() - radius * 0.55, center.y() - radius * 0.25),
            QPointF(center.x() + radius * 0.55, center.y() + radius * 0.25),
        )
        painter.restore()

    @staticmethod
    def _draw_outer_shadow(painter: QPainter, body_rect: QRectF, radius: float) -> None:
        for step, alpha in ((10, 14), (6, 26), (3, 44)):
            shadow_rect = body_rect.adjusted(-step * 0.35, step * 0.55, step * 0.35, step * 0.95)
            shadow_path = QPainterPath()
            shadow_path.addRoundedRect(shadow_rect, radius + step * 0.25, radius + step * 0.25)
            col = QColor(Theme.SHADOW_COLOR)
            col.setAlpha(alpha)
            painter.fillPath(shadow_path, col)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        toggle_act = QAction(
            "切换到完整机身" if self._mini_mode else "切换到桌面悬浮小组件",
            self,
        )
        toggle_act.triggered.connect(self.toggle_mode)
        menu.addAction(toggle_act)

        effect_menu = menu.addMenu("粉碎特效模式")
        group = QActionGroup(effect_menu)
        group.setExclusive(True)
        for mode_id, mode_label in EFFECT_MODES:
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

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            hit = self._hit_test_button(pos)
            if hit is not None:
                self._pressed_btn = hit
                self._press_pos = pos
                self._moved_during_drag = False
                self.update()
                event.accept()
                return
            self._press_pos = pos
            self._moved_during_drag = False
            self._drag_pos = event.globalPosition() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        new_hover = self._hit_test_button(pos)
        if new_hover != self._hover_btn:
            self._hover_btn = new_hover
            self._update_cursor()
            self.update()

        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if self._press_pos is not None and (pos - self._press_pos).manhattanLength() > 4:
                self._moved_during_drag = True
            self.move((event.globalPosition() - self._drag_pos).toPoint())
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            released_btn = self._pressed_btn
            self._pressed_btn = None

            if released_btn is not None:
                if self._hit_test_button(pos) == released_btn:
                    if released_btn == "close":
                        self._quit_app()
                        return
                    if released_btn == "mode":
                        self.toggle_mode()
                        return
                self.update()

            if (
                    self._mini_mode
                    and not self._moved_during_drag
                    and self._press_pos is not None
                    and self._hit_test_button(self._press_pos) is None
            ):
                self.toggle_mode()

        self._drag_pos = None
        self._press_pos = None
        self._moved_during_drag = False

    def leaveEvent(self, event) -> None:
        if self._hover_btn is not None or self._pressed_btn is not None:
            self._hover_btn = None
            self._pressed_btn = None
            self._update_cursor()
            self.update()
        super().leaveEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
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

        urls = event.mimeData().urls()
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
                y=60.0 - added * 18.0,
                target_y=152.0,
            )
            self._papers.append(item)
            added += 1

        if added > 0:
            self._reset_timer.stop()
            event.acceptProposedAction()
            self._led_color = Theme.LED_SHREDDING
            self._status_msg = f"正在粉碎 ({len(self._papers)})..."
            self._sound.start()
            self.update()

    def _on_wipe_done(self, paper: PaperItem, ok: bool, msg: str) -> None:
        if not self.isVisible():
            return
        self._status_msg = msg if ok else f"跳过: {msg}"
        if not self._mini_mode:
            self._spawn_strips(count=42 if ok else 10, success=ok)
        if paper in self._papers:
            self._papers.remove(paper)
        if not self._papers:
            self._sound.stop()
            self._reset_timer.stop()
            self._led_color = Theme.LED_IDLE
        self.update()

    def _on_tick(self) -> None:
        dt = self._delta_sec()
        needs_repaint = bool(self._papers or self._strips)

        for paper in list(self._papers):
            if not paper.shredded:
                dist = max(0.0, paper.target_y - paper.y)
                speed_px_per_sec = 255.0 if dist > 26.0 else 195.0
                paper.y += speed_px_per_sec * dt
                if dist < 28.0:
                    paper.jitter_x = math.sin(self._clock.elapsed() * 0.068) * 1.4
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

        tray_bottom_y = 382.0
        tray_left = 48.0
        tray_right = float(self.width()) - 48.0

        for strip in list(self._strips):
            if strip.kind == "vaporize":
                strip.phase += 7.5 * dt
                strip.x += (strip.vx * 55.0 + math.sin(strip.phase) * 28.0 * dt) * dt
                strip.x = max(tray_left + 4.0, min(tray_right - 4.0, strip.x))
                strip.y += strip.vy * dt
                strip.alpha -= 115.0 * dt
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
            strip.alpha -= 82.0 * dt
            needs_repaint = True

            if strip.alpha <= 0 or strip.y >= tray_bottom_y:
                self._strips.remove(strip)

        if needs_repaint:
            self.update()

    def _spawn_strips(self, count: int, success: bool) -> None:
        tray_left = 48.0
        tray_right = float(self.width()) - 48.0
        tray_top_y = 234.0
        tray_span_y = 112.0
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
                        shade_color=base_col.darker(135),
                        phase=random.uniform(0.0, math.tau),
                        kind="confetti",
                        alpha=255.0,
                    )
                )
            return

        if mode == "vaporize":
            actual_count = count + 14
            glow_palette = [QColor("#FDE68A"), QColor("#FBBF24"), QColor("#34D399")] if success else Theme.WARN_STRIPS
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
            palette = [QColor("#334155"), QColor("#475569"), QColor("#64748B"),
                       QColor("#94A3B8")] if success else Theme.WARN_STRIPS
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
                        shade_color=base_col.darker(135),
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
                    shade_color=base_col.darker(128),
                    phase=random.uniform(0.0, math.tau),
                    kind="strips",
                    alpha=255.0,
                )
            )

    def _paint_mini_widget(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        body_rect = QRectF(8, 8, w - 16, h - 18)

        self._draw_outer_shadow(painter, body_rect, Theme.MINI_RADIUS)

        frame_grad = QLinearGradient(0, body_rect.top(), 0, body_rect.bottom())
        frame_grad.setColorAt(0.0, Theme.FRAME_TOP)
        frame_grad.setColorAt(0.5, Theme.FRAME_LOWER_MID)
        frame_grad.setColorAt(1.0, Theme.FRAME_BOTTOM)
        frame_path = QPainterPath()
        frame_path.addRoundedRect(body_rect, Theme.MINI_RADIUS, Theme.MINI_RADIUS)
        painter.fillPath(frame_path, frame_grad)
        painter.setPen(QPen(Theme.SLOT_HOVER_BOTTOM if self._hover_drop else Theme.FRAME_BORDER, 1.4))
        painter.drawPath(frame_path)

        inner_rect = QRectF(body_rect.x() + 5, body_rect.y() + 5, body_rect.width() - 10, body_rect.height() - 10)
        inner_grad = QLinearGradient(0, inner_rect.top(), 0, inner_rect.bottom())
        inner_grad.setColorAt(0.0, Theme.PANEL_TOP)
        inner_grad.setColorAt(1.0, Theme.PANEL_BOTTOM)
        inner_path = QPainterPath()
        inner_path.addRoundedRect(inner_rect, Theme.MINI_RADIUS - 4, Theme.MINI_RADIUS - 4)
        painter.fillPath(inner_path, inner_grad)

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
        slot = QRectF(cx - 34, 48, 68, 9)
        painter.setBrush(Theme.SLOT_HOVER_BOTTOM if self._hover_drop else Theme.SLOT_DARK_TOP)
        painter.setPen(QPen(Theme.SLOT_HOVER_BOTTOM if self._hover_drop else Theme.SLOT_LIP, 1.1))
        painter.drawRoundedRect(slot, 3.5, 3.5)

        for idx, dx in enumerate((-18.0, 0.0, 18.0)):
            offset_y = 3.0 if self._papers else 0.0
            strip_rect = QRectF(cx + dx - 3.5, 62 + offset_y + (idx % 2) * 2, 7, 16)
            painter.fillRect(strip_rect, Theme.LED_SHREDDING if self._papers else QColor("#CBD5E1"))

        painter.setFont(QFont("Microsoft YaHei", 7))
        painter.setPen(QColor("#94A3B8"))
        painter.drawText(QRectF(16, 89, w - 32, 16), Qt.AlignmentFlag.AlignCenter, "拖入粉碎")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._mini_mode:
            self._paint_mini_widget(painter)
            return

        w, h = self.width(), self.height()
        body_rect = QRectF(16, 12, w - 32, h - 24)

        self._draw_outer_shadow(painter, body_rect, Theme.WINDOW_RADIUS)

        frame_grad = QLinearGradient(0, body_rect.top(), 0, body_rect.bottom())
        frame_grad.setColorAt(0.0, Theme.FRAME_TOP)
        frame_grad.setColorAt(0.15, Theme.FRAME_UPPER_MID)
        frame_grad.setColorAt(0.85, Theme.FRAME_LOWER_MID)
        frame_grad.setColorAt(1.0, Theme.FRAME_BOTTOM)

        frame_path = QPainterPath()
        frame_path.addRoundedRect(body_rect, Theme.WINDOW_RADIUS, Theme.WINDOW_RADIUS)
        painter.fillPath(frame_path, frame_grad)
        painter.setPen(QPen(Theme.FRAME_BORDER, 1.2))
        painter.drawPath(frame_path)

        painter.save()
        painter.setClipPath(frame_path)
        painter.setPen(QPen(Theme.FRAME_HIGHLIGHT, 1.1))
        painter.drawLine(
            QPointF(body_rect.left() + Theme.WINDOW_RADIUS, body_rect.top() + 1.2),
            QPointF(body_rect.right() - Theme.WINDOW_RADIUS, body_rect.top() + 1.2),
        )
        screw_inset = 10.5
        for sx, sy in (
                (body_rect.left() + screw_inset, body_rect.top() + screw_inset),
                (body_rect.right() - screw_inset, body_rect.top() + screw_inset),
                (body_rect.left() + screw_inset, body_rect.bottom() - screw_inset),
                (body_rect.right() - screw_inset, body_rect.bottom() - screw_inset),
        ):
            self._draw_screw(painter, QPointF(sx, sy), radius=2.8)
        painter.restore()

        inner_rect = QRectF(
            body_rect.x() + 8,
            body_rect.y() + 8,
            body_rect.width() - 16,
            body_rect.height() - 16,
        )
        inner_grad = QLinearGradient(0, inner_rect.top(), 0, inner_rect.bottom())
        inner_grad.setColorAt(0.0, Theme.PANEL_TOP)
        inner_grad.setColorAt(0.5, Theme.PANEL_MID)
        inner_grad.setColorAt(1.0, Theme.PANEL_BOTTOM)
        inner_path = QPainterPath()
        inner_path.addRoundedRect(inner_rect, Theme.INNER_RADIUS, Theme.INNER_RADIUS)
        painter.fillPath(inner_path, inner_grad)

        painter.save()
        painter.setClipPath(inner_path)
        painter.setPen(QPen(Theme.BRUSH_LINE, 1.0))
        for y_line in range(int(inner_rect.top()) + 4, int(inner_rect.bottom()), 6):
            painter.drawLine(
                QPointF(inner_rect.left(), y_line),
                QPointF(inner_rect.right(), y_line),
            )
        painter.setPen(QPen(Theme.PANEL_INSET_DARK, 2.0))
        painter.drawLine(
            QPointF(inner_rect.left() + 4, inner_rect.top() + 1.5),
            QPointF(inner_rect.right() - 4, inner_rect.top() + 1.5),
        )
        painter.setPen(QPen(Theme.PANEL_INSET_LIGHT, 1.0))
        painter.drawLine(
            QPointF(inner_rect.left() + 8, inner_rect.bottom() - 1.0),
            QPointF(inner_rect.right() - 8, inner_rect.bottom() - 1.0),
        )
        painter.restore()

        led_center, mode_rect, close_rect = self._header_geometry()
        self._draw_top_led(painter, led_center, radius=5.5)

        painter.setFont(QFont("Microsoft YaHei", 11, QFont.Weight.Bold))
        painter.setPen(QColor("#E2E8F0"))
        painter.drawText(
            QRectF(
                led_center.x() + 20,
                mode_rect.top(),
                mode_rect.left() - led_center.x() - 28,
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

        slot_rect = QRectF(46, 136, w - 92, 22)
        slot_grad = QLinearGradient(0, slot_rect.top(), 0, slot_rect.bottom())
        if self._hover_drop:
            slot_grad.setColorAt(0.0, Theme.SLOT_HOVER_TOP)
            slot_grad.setColorAt(1.0, Theme.SLOT_HOVER_BOTTOM)
        else:
            slot_grad.setColorAt(0.0, Theme.SLOT_DARK_TOP)
            slot_grad.setColorAt(0.6, Theme.SLOT_DARK_MID)
            slot_grad.setColorAt(1.0, Theme.SLOT_LIP)

        slot_path = QPainterPath()
        slot_path.addRoundedRect(slot_rect, 6, 6)
        painter.fillPath(slot_path, slot_grad)

        painter.save()
        painter.setClipPath(slot_path)
        roller_y = slot_rect.center().y() + 2.5
        roller_grad = QLinearGradient(0, roller_y - 3, 0, roller_y + 3)
        roller_grad.setColorAt(0.0, Theme.ROLLER_LIGHT)
        roller_grad.setColorAt(0.5, Theme.ROLLER_DARK)
        roller_grad.setColorAt(1.0, Theme.SLOT_DARK_TOP)
        painter.fillRect(QRectF(slot_rect.left() + 8, roller_y - 2.5, slot_rect.width() - 16, 5.0), roller_grad)

        tooth_pen = QPen(Theme.BLADE_TOOTH, 1.0)
        tooth_pen.setColor(QColor(203, 213, 225, 145 if self._papers or self._hover_drop else 75))
        painter.setPen(tooth_pen)
        tx = slot_rect.left() + 14.0
        while tx < slot_rect.right() - 14.0:
            painter.drawLine(QPointF(tx, slot_rect.bottom() - 4.5), QPointF(tx + 2.2, slot_rect.bottom() - 1.2))
            tx += 8.0
        painter.restore()

        painter.setPen(
            QPen(QColor("#F59E0B") if self._hover_drop else QColor("#4B5563"), 1.3)
        )
        painter.drawPath(slot_path)

        painter.save()
        painter.setClipRect(QRectF(36, 64, w - 72, slot_rect.center().y() - 64))
        for paper in self._papers:
            px = (w - paper.width) / 2.0 + paper.jitter_x
            p_rect = QRectF(px, paper.y, paper.width, paper.height)
            paper_grad = QLinearGradient(0, p_rect.top(), 0, p_rect.bottom())
            paper_grad.setColorAt(0.0, Theme.PAPER_TOP)
            paper_grad.setColorAt(1.0, Theme.PAPER_BOTTOM)

            p_path = QPainterPath()
            p_path.addRoundedRect(p_rect, 6, 6)
            painter.fillPath(p_path, paper_grad)
            painter.setPen(QPen(Theme.PAPER_BORDER, 1.0))
            painter.drawPath(p_path)

            painter.setPen(QPen(QColor(255, 255, 255, 210), 0.9))
            painter.drawLine(QPointF(p_rect.left() + 5, p_rect.top() + 1.2),
                             QPointF(p_rect.right() - 5, p_rect.top() + 1.2))

            painter.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Medium))
            painter.setPen(Theme.PAPER_TEXT)
            painter.drawText(p_rect.adjusted(10, 4, -10, -4), Qt.AlignmentFlag.AlignCenter, paper.label)
        painter.restore()

        lcd_rect = QRectF(42, 176, w - 84, 44)
        lcd_grad = QLinearGradient(0, lcd_rect.top(), 0, lcd_rect.bottom())
        lcd_grad.setColorAt(0.0, Theme.LCD_TOP)
        lcd_grad.setColorAt(1.0, Theme.LCD_BOTTOM)
        lcd_path = QPainterPath()
        lcd_path.addRoundedRect(lcd_rect, 10, 10)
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

        painter.setPen(QPen(Theme.LCD_BORDER, 1.2))
        painter.drawPath(lcd_path)

        painter.setFont(QFont("Microsoft YaHei", 9))
        painter.setPen(QColor("#CBD5E1") if self._papers else QColor("#94A3B8"))
        painter.drawText(lcd_rect.adjusted(10, 0, -10, 0), Qt.AlignmentFlag.AlignCenter, self._status_msg)

        tray_rect = QRectF(42, 232, w - 84, 148)
        tray_grad = QLinearGradient(0, tray_rect.top(), 0, tray_rect.bottom())
        tray_grad.setColorAt(0.0, Theme.TRAY_TOP)
        tray_grad.setColorAt(1.0, Theme.TRAY_BOTTOM)
        tray_path = QPainterPath()
        tray_path.addRoundedRect(tray_rect, 14, 14)
        painter.fillPath(tray_path, tray_grad)

        painter.save()
        painter.setClipPath(tray_path)
        top_shadow = QLinearGradient(0, tray_rect.top(), 0, tray_rect.top() + 18)
        top_shadow.setColorAt(0.0, Theme.TRAY_SHADOW)
        top_shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(tray_rect.left(), tray_rect.top(), tray_rect.width(), 18), top_shadow)
        painter.restore()

        painter.setPen(QPen(Theme.TRAY_BORDER, 1.0))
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
