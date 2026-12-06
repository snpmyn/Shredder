import os
import random
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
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


@dataclass
class PaperItem:
    path: str
    label: str
    y: float
    target_y: float
    width: float = 212.0
    height: float = 54.0
    shredded: bool = False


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
    alpha: float = 255.0


class ShredderWidget(QWidget):
    def __init__(self, custom_wav_path: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("桌面粉碎器")
        self._mini_mode: bool = False
        self.setFixedSize(*Theme.FULL_SIZE)
        self.setAcceptDrops(True)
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
        self._papers: list[PaperItem] = []
        self._strips: list[ConfettiStrip] = []
        self._status_msg: str = "拖入文件或文件夹彻底粉碎"
        self._led_color: QColor = Theme.LED_IDLE

        protected = {str(Path(__file__).resolve())}
        self._protected_files = protected
        self._sound = ShredSoundPlayer(self, custom_wav_path=custom_wav_path)

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

        self._reset_timer = QTimer(self)
        self._reset_timer.setSingleShot(True)
        self._reset_timer.timeout.connect(self._reset_idle)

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

    @staticmethod
    def _draw_top_button_base(painter: QPainter, rect: QRectF, is_close: bool = False) -> None:
        compact = rect.width() < 18
        grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
        if is_close:
            grad.setColorAt(0.0, QColor("#3A2A32"))
            grad.setColorAt(1.0, QColor("#22181E"))
            border_col = QColor("#6E4753")
        else:
            grad.setColorAt(0.0, QColor("#333C4D"))
            grad.setColorAt(1.0, QColor("#1E2430"))
            border_col = QColor("#566278")

        radius = 7.0 if not compact else 4.0
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.fillPath(path, grad)
        painter.setPen(QPen(border_col, 0.9 if compact else 1.1))
        painter.drawPath(path)

        if not compact:
            painter.setPen(QPen(QColor(255, 255, 255, 28), 0.9))
            painter.drawLine(
                QPointF(rect.left() + 4, rect.top() + 1.2),
                QPointF(rect.right() - 4, rect.top() + 1.2),
            )

    @staticmethod
    def _draw_mode_icon(painter: QPainter, rect: QRectF) -> None:
        compact = rect.width() < 18
        pad = 3.2 if compact else 5.0
        inner = rect.adjusted(pad, pad, -pad, -pad)
        pen = QPen(
            QColor("#E2E8F0"),
            1.1 if compact else 1.35,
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
    def _draw_close_icon(painter: QPainter, rect: QRectF) -> None:
        compact = rect.width() < 18
        pad = 4.0 if compact else 6.5
        inner = rect.adjusted(pad, pad, -pad, -pad)
        pen = QPen(
            QColor("#FCA5A5"),
            1.2 if compact else 1.5,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.drawLine(inner.topLeft(), inner.bottomRight())
        painter.drawLine(inner.topRight(), inner.bottomLeft())

    def _draw_top_led(self, painter: QPainter, center: QPointF, radius: float = 5.5) -> None:
        glow_r = radius * 2.2
        glow = QRadialGradient(center.x(), center.y(), glow_r)
        glow_col = QColor(self._led_color)
        glow_col.setAlpha(120)
        glow.setColorAt(0.0, glow_col)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(
            QRectF(center.x() - glow_r, center.y() - glow_r, glow_r * 2, glow_r * 2),
            glow,
        )

        painter.setBrush(self._led_color)
        painter.setPen(QPen(QColor("#0F172A"), 1.2 if radius < 4.5 else 1.5))
        painter.drawEllipse(center, radius, radius)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        toggle_act = QAction(
            "切换到完整机身" if self._mini_mode else "切换到桌面悬浮小组件",
            self,
        )
        toggle_act.triggered.connect(self.toggle_mode)
        menu.addAction(toggle_act)

        quit_act = QAction("退出", self)
        quit_act.triggered.connect(self._quit_app)
        menu.addAction(quit_act)

        menu.exec(event.globalPos())

    def _quit_app(self) -> None:
        self._sound.cleanup()
        QApplication.quit()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._close_rect().contains(pos):
                self._quit_app()
                return
            if self._mode_btn_rect().contains(pos):
                self.toggle_mode()
                return
            self._press_pos = pos
            self._moved_during_drag = False
            self._drag_pos = event.globalPosition() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if self._press_pos is not None and (event.position() - self._press_pos).manhattanLength() > 4:
                self._moved_during_drag = True
            self.move((event.globalPosition() - self._drag_pos).toPoint())
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
                event.button() == Qt.MouseButton.LeftButton
                and self._mini_mode
                and not self._moved_during_drag
                and self._press_pos is not None
                and not self._close_rect().contains(self._press_pos)
                and not self._mode_btn_rect().contains(self._press_pos)
        ):
            self.toggle_mode()
        self._drag_pos = None
        self._press_pos = None
        self._moved_during_drag = False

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
            event.acceptProposedAction()
            self._led_color = Theme.LED_SHREDDING
            self._status_msg = f"正在粉碎 ({len(self._papers)})..."
            self._sound.start()
            self.update()

    def _on_tick(self) -> None:
        needs_repaint = False

        for paper in list(self._papers):
            if not paper.shredded:
                paper.y += 4.2
                needs_repaint = True
                if paper.y >= paper.target_y:
                    paper.shredded = True
                    ok, msg = secure_delete_target(
                        paper.path,
                        protected_files=self._protected_files,
                    )
                    self._status_msg = msg if ok else f"跳过: {msg}"
                    if not self._mini_mode:
                        self._spawn_strips(count=22 if ok else 4, success=ok)
                    self._papers.remove(paper)

        if not self._papers:
            self._sound.stop()
            if not self._strips and self._led_color == Theme.LED_SHREDDING:
                if not self._reset_timer.isActive():
                    self._reset_timer.start(1400)

        for strip in list(self._strips):
            strip.x += strip.vx
            strip.y += strip.vy
            strip.vy += 0.24
            strip.angle += strip.v_angle
            strip.alpha -= 4.2
            needs_repaint = True
            if strip.alpha <= 0 or strip.y > self.height() + 12:
                self._strips.remove(strip)

        if needs_repaint:
            self.update()

    def _spawn_strips(self, count: int, success: bool) -> None:
        slot_center_x = self.width() / 2.0
        slot_y = 232.0
        palette = Theme.SUCCESS_STRIPS if success else Theme.WARN_STRIPS
        for _ in range(count):
            self._strips.append(
                ConfettiStrip(
                    x=slot_center_x + random.uniform(-85, 85),
                    y=slot_y + random.uniform(-6, 8),
                    vx=random.uniform(-1.6, 1.6),
                    vy=random.uniform(1.2, 3.8),
                    w=random.uniform(4.0, 7.5),
                    h=random.uniform(12.0, 22.0),
                    angle=random.uniform(-25, 25),
                    v_angle=random.uniform(-6.5, 6.5),
                    color=random.choice(palette),
                    alpha=255.0,
                )
            )

    def _paint_mini_widget(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        body_rect = QRectF(8, 8, w - 16, h - 18)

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
        self._draw_top_button_base(painter, mode_btn, is_close=False)
        self._draw_mode_icon(painter, mode_btn)
        self._draw_top_button_base(painter, close_btn, is_close=True)
        self._draw_close_icon(painter, close_btn)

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

        self._draw_top_button_base(painter, mode_rect, is_close=False)
        self._draw_mode_icon(painter, mode_rect)
        self._draw_top_button_base(painter, close_rect, is_close=True)
        self._draw_close_icon(painter, close_rect)

        slot_rect = QRectF(46, 136, w - 92, 22)
        slot_grad = QLinearGradient(0, slot_rect.top(), 0, slot_rect.bottom())
        if self._hover_drop:
            slot_grad.setColorAt(0.0, Theme.SLOT_HOVER_TOP)
            slot_grad.setColorAt(1.0, Theme.SLOT_HOVER_BOTTOM)
        else:
            slot_grad.setColorAt(0.0, Theme.SLOT_DARK_TOP)
            slot_grad.setColorAt(0.6, Theme.SLOT_DARK_MID)
            slot_grad.setColorAt(1.0, Theme.SLOT_LIP)

        painter.setBrush(slot_grad)
        painter.setPen(
            QPen(QColor("#F59E0B") if self._hover_drop else QColor("#4B5563"), 1.3)
        )
        painter.drawRoundedRect(slot_rect, 6, 6)

        painter.save()
        painter.setClipRect(QRectF(36, 64, w - 72, slot_rect.center().y() - 64))
        for paper in self._papers:
            px = (w - paper.width) / 2.0
            p_rect = QRectF(px, paper.y, paper.width, paper.height)
            paper_grad = QLinearGradient(0, p_rect.top(), 0, p_rect.bottom())
            paper_grad.setColorAt(0.0, Theme.PAPER_TOP)
            paper_grad.setColorAt(1.0, Theme.PAPER_BOTTOM)

            p_path = QPainterPath()
            p_path.addRoundedRect(p_rect, 6, 6)
            painter.fillPath(p_path, paper_grad)
            painter.setPen(QPen(Theme.PAPER_BORDER, 1.0))
            painter.drawPath(p_path)

            painter.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Medium))
            painter.setPen(Theme.PAPER_TEXT)
            painter.drawText(p_rect.adjusted(10, 4, -10, -4), Qt.AlignmentFlag.AlignCenter, paper.label)
        painter.restore()

        lcd_rect = QRectF(42, 176, w - 84, 44)
        lcd_grad = QLinearGradient(0, lcd_rect.top(), 0, lcd_rect.bottom())
        lcd_grad.setColorAt(0.0, Theme.LCD_TOP)
        lcd_grad.setColorAt(1.0, Theme.LCD_BOTTOM)
        painter.setBrush(lcd_grad)
        painter.setPen(QPen(Theme.LCD_BORDER, 1.2))
        painter.drawRoundedRect(lcd_rect, 10, 10)

        painter.setFont(QFont("Microsoft YaHei", 9))
        painter.setPen(QColor("#94A3B8"))
        painter.drawText(lcd_rect.adjusted(10, 0, -10, 0), Qt.AlignmentFlag.AlignCenter, self._status_msg)

        tray_rect = QRectF(42, 232, w - 84, 148)
        tray_grad = QLinearGradient(0, tray_rect.top(), 0, tray_rect.bottom())
        tray_grad.setColorAt(0.0, Theme.TRAY_TOP)
        tray_grad.setColorAt(1.0, Theme.TRAY_BOTTOM)
        painter.setBrush(tray_grad)
        painter.setPen(QPen(Theme.TRAY_BORDER, 1.0))
        painter.drawRoundedRect(tray_rect, 14, 14)

        painter.save()
        painter.setClipRect(tray_rect.adjusted(4, 2, -4, -4))
        for strip in self._strips:
            painter.save()
            painter.translate(strip.x, strip.y)
            painter.rotate(strip.angle)
            col = QColor(strip.color)
            col.setAlpha(max(0, min(255, int(strip.alpha))))
            painter.fillRect(QRectF(-strip.w / 2.0, -strip.h / 2.0, strip.w, strip.h), col)
            painter.restore()
        painter.restore()
