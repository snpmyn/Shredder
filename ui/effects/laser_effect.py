import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from ui.effects.base import TRAY_CORNER_RADIUS, TrayEffect


@dataclass
class _EmberSpark:
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    phase: float
    life: float = 1.0
    decay: float = 0.72


class AmberLaserEffect(TrayEffect):
    """方案 B：暖琥珀激光束位于托盘中下（与磁流体液面基准线一致），切碎气化后余烬向上升腾消散"""

    mode_id = "laser"
    short_label = "光束"
    full_name = "琥珀光束气化模式"

    def __init__(self) -> None:
        self._energy: float = 0.0
        self._sparks: list[_EmberSpark] = []
        self._scan_phase: float = 0.0

    def clear(self) -> None:
        self._energy = 0.0
        self._sparks.clear()
        self._scan_phase = 0.0

    @staticmethod
    def _beam_y(tray: QRectF) -> float:
        return tray.bottom() - min(42.0, tray.height() * 0.28)

    def on_file_fed(self, tray: QRectF, count: int = 1) -> None:
        self._energy = min(1.0, max(self._energy, 0.78) + 0.15 * max(1, count))
        spawn_n = max(16, min(42, count * 16))
        beam_y = self._beam_y(tray)
        cx = tray.center().x()
        spread_w = max(32.0, tray.width() * 0.66)
        for _ in range(spawn_n):
            sx = cx + random.uniform(-spread_w * 0.5, spread_w * 0.5)
            self._sparks.append(
                _EmberSpark(
                    x=sx,
                    y=beam_y + random.uniform(-4.0, 4.0),
                    vx=random.uniform(-16.0, 16.0),
                    vy=random.uniform(-54.0, -22.0),
                    radius=random.uniform(1.3, 2.7),
                    phase=random.uniform(0.0, math.tau),
                    life=1.0,
                    decay=random.uniform(0.55, 0.95),
                )
            )

    def sustain(self, tray: QRectF, now_ms: int) -> None:
        self._energy = max(self._energy, 0.85)
        if len(self._sparks) < 36:
            self.on_file_fed(tray, count=1)

    def step(self, tray: QRectF, dt: float) -> bool:
        changed = False
        self._scan_phase += 5.5 * dt

        if self._energy > 0.01:
            changed = True
            self._energy = max(0.0, self._energy - 1.35 * dt)

        top_limit = tray.top() + 3.0
        for sp in list(self._sparks):
            changed = True
            sp.phase += 7.5 * dt
            swirl_vx = math.sin(sp.phase) * 24.0
            sp.x += (sp.vx + swirl_vx) * dt
            sp.y += sp.vy * dt
            sp.vy = max(-72.0, sp.vy - 12.0 * dt)
            sp.life -= sp.decay * dt

            if sp.life <= 0.0 or sp.y <= top_limit:
                self._sparks.remove(sp)

        return changed

    def draw(self, painter: QPainter, tray: QRectF) -> None:
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(tray, TRAY_CORNER_RADIUS, TRAY_CORNER_RADIUS)
        painter.setClipPath(clip)

        beam_y = self._beam_y(tray)
        pulse = 0.82 + 0.18 * math.sin(self._scan_phase * 2.4)
        intensity = max(0.14, self._energy) * pulse

        # 光束上下双向热能光晕
        glow_h = 26.0
        glow_grad = QLinearGradient(0.0, beam_y - glow_h, 0.0, beam_y + glow_h * 0.75)
        glow_grad.setColorAt(0.0, QColor(245, 158, 11, 0))
        glow_grad.setColorAt(0.55, QColor(245, 158, 11, int(88 * intensity)))
        glow_grad.setColorAt(1.0, QColor(217, 119, 6, int(24 * intensity)))
        painter.fillRect(QRectF(tray.left(), beam_y - glow_h, tray.width(), glow_h * 1.75), glow_grad)

        # 中心细激光线
        pad_x = 18.0
        line_grad = QLinearGradient(tray.left() + pad_x, 0.0, tray.right() - pad_x, 0.0)
        line_grad.setColorAt(0.0, QColor(245, 158, 11, 0))
        line_grad.setColorAt(0.25, QColor(251, 191, 36, int(195 * intensity)))
        line_grad.setColorAt(0.5, QColor(255, 251, 235, int(250 * intensity)))
        line_grad.setColorAt(0.75, QColor(251, 191, 36, int(195 * intensity)))
        line_grad.setColorAt(1.0, QColor(245, 158, 11, 0))

        painter.setPen(QPen(line_grad, 1.85 if self._energy > 0.05 else 1.15))
        painter.drawLine(QPointF(tray.left() + pad_x, beam_y), QPointF(tray.right() - pad_x, beam_y))

        # 扫描焦点光斑
        focus_x = tray.center().x() + math.sin(self._scan_phase) * (tray.width() * 0.24)
        focus_r = 9.5 + 5.0 * self._energy
        focus_grad = QRadialGradient(focus_x, beam_y, focus_r)
        focus_grad.setColorAt(0.0, QColor(255, 255, 255, int(225 * intensity)))
        focus_grad.setColorAt(0.45, QColor(245, 158, 11, int(115 * intensity)))
        focus_grad.setColorAt(1.0, QColor(245, 158, 11, 0))
        painter.fillRect(QRectF(focus_x - focus_r, beam_y - focus_r, focus_r * 2.0, focus_r * 2.0), focus_grad)

        # 余烬粒子：从光束处向上升腾并冷却变暗消散
        for sp in self._sparks:
            t = max(0.0, min(1.0, sp.life))
            if t > 0.55:
                col = QColor("#FDE68A")
            elif t > 0.25:
                col = QColor("#F59E0B")
            else:
                col = QColor("#9A3412")
            col.setAlpha(int(240 * (t ** 1.2)))

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(col)
            painter.drawEllipse(QPointF(sp.x, sp.y), sp.radius * (0.55 + 0.45 * t), sp.radius * (0.55 + 0.45 * t))

        painter.restore()
