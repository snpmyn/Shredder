import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from ui.effects.base import TRAY_CORNER_RADIUS, TrayEffect


@dataclass
class _DropletPulse:
    x: float
    y: float
    vy: float
    radius: float
    target_x: float


class FerrofluidPoolEffect(TrayEffect):
    """方案 C：深邃磁流体液面，吞入文件时起磁化尖刺并扩散阻尼涟漪"""

    mode_id = "ferrofluid"
    short_label = "磁流"
    full_name = "磁流体吞噬模式"

    def __init__(self, segments: int = 44) -> None:
        self.segments = max(24, segments)
        self._spike_amp: float = 0.0
        self._spike_vel: float = 0.0
        self._spike_center_norm: float = 0.5
        self._ripple_phase: float = 0.0
        self._ripple_amp: float = 0.0
        self._droplets: list[_DropletPulse] = []

    def clear(self) -> None:
        self._spike_amp = 0.0
        self._spike_vel = 0.0
        self._spike_center_norm = 0.5
        self._ripple_phase = 0.0
        self._ripple_amp = 0.0
        self._droplets.clear()

    @staticmethod
    def _pool_base_y(tray: QRectF) -> float:
        return tray.bottom() - min(42.0, tray.height() * 0.28)

    def _surface_point_at(self, tray: QRectF, base_y: float, t: float) -> QPointF:
        px = tray.left() + t * tray.width()
        dist_c = abs(t - self._spike_center_norm)
        spike = self._spike_amp * math.exp(-(dist_c * dist_c) / 0.012)
        sub_teeth = 0.22 * self._spike_amp * math.exp(-(dist_c * dist_c) / 0.035) * math.cos(t * 58.0)
        ripple = self._ripple_amp * math.sin(t * 22.0 - self._ripple_phase) * math.exp(-dist_c * 3.5)
        py = base_y - max(0.0, spike + sub_teeth) + ripple
        return QPointF(px, py)

    def on_file_fed(self, tray: QRectF, count: int = 1) -> None:
        self._spike_center_norm = max(0.2, min(0.8, 0.5 + random.uniform(-0.18, 0.18)))
        self._spike_amp = min(18.0, max(self._spike_amp, 9.5) + min(6.0, count * 2.0))
        self._spike_vel = 16.0
        self._ripple_amp = min(7.5, max(self._ripple_amp, 3.8) + count * 1.1)

        spawn_n = max(3, min(9, count * 3))
        tx = tray.left() + tray.width() * self._spike_center_norm
        for _ in range(spawn_n):
            self._droplets.append(
                _DropletPulse(
                    x=tx + random.uniform(-24.0, 24.0),
                    y=tray.top() + random.uniform(4.0, 18.0),
                    vy=random.uniform(75.0, 125.0),
                    radius=random.uniform(2.0, 3.6),
                    target_x=tx,
                )
            )

    def sustain(self, tray: QRectF, now_ms: int) -> None:
        self._spike_amp = max(self._spike_amp, 8.0)
        self._ripple_amp = max(self._ripple_amp, 3.0)
        if len(self._droplets) < 5:
            self.on_file_fed(tray, count=1)

    def step(self, tray: QRectF, dt: float) -> bool:
        changed = False

        # 弹簧阻尼回落磁化尖刺
        if abs(self._spike_amp) > 0.04 or abs(self._spike_vel) > 0.04:
            changed = True
            k = 42.0
            damping = 7.5
            acc = -k * self._spike_amp - damping * self._spike_vel
            self._spike_vel += acc * dt
            self._spike_amp += self._spike_vel * dt

        if self._ripple_amp > 0.03:
            changed = True
            self._ripple_phase += 11.0 * dt
            self._ripple_amp = max(0.0, self._ripple_amp - 3.2 * dt)

        pool_y = self._pool_base_y(tray)
        for drop in list(self._droplets):
            changed = True
            drop.vy = min(190.0, drop.vy + 180.0 * dt)
            drop.x += (drop.target_x - drop.x) * min(1.0, dt * 5.0)
            drop.y += drop.vy * dt
            if drop.y >= pool_y - self._spike_amp * 0.4:
                self._ripple_amp = min(8.0, self._ripple_amp + 1.4)
                self._droplets.remove(drop)

        return changed

    def draw(self, painter: QPainter, tray: QRectF) -> None:
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(tray, TRAY_CORNER_RADIUS, TRAY_CORNER_RADIUS)
        painter.setClipPath(clip)

        base_y = self._pool_base_y(tray)
        surface_pts = [
            self._surface_point_at(tray, base_y, i / self.segments)
            for i in range(self.segments + 1)
        ]

        # 磁流体液面路径（含磁刺隆起 + 正弦涟漪）
        path = QPainterPath()
        path.moveTo(tray.left(), tray.bottom())
        for pt in surface_pts:
            path.lineTo(pt)
        path.lineTo(tray.right(), tray.bottom())
        path.closeSubpath()

        fluid_grad = QLinearGradient(0.0, base_y - 18.0, 0.0, tray.bottom())
        fluid_grad.setColorAt(0.0, QColor("#2B303C"))
        fluid_grad.setColorAt(0.35, QColor("#14171F"))
        fluid_grad.setColorAt(1.0, QColor("#08090C"))
        painter.fillPath(path, fluid_grad)

        # 液面镜面边缘（暖银/琥珀微光）
        rim_path = QPainterPath()
        for idx, pt in enumerate(surface_pts):
            if idx == 0:
                rim_path.moveTo(pt)
            else:
                rim_path.lineTo(pt)

        painter.setPen(QPen(QColor("#FDE68A" if self._spike_amp > 1.0 else "#9CA3AF"), 1.25))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(rim_path)

        # 下落磁吸液滴
        for drop in self._droplets:
            g = QRadialGradient(drop.x - drop.radius * 0.3, drop.y - drop.radius * 0.3, drop.radius * 1.2)
            g.setColorAt(0.0, QColor("#FDE68A"))
            g.setColorAt(0.5, QColor("#374151"))
            g.setColorAt(1.0, QColor("#090A0D"))
            painter.setPen(QPen(QColor("#F59E0B"), 0.8))
            painter.setBrush(g)
            painter.drawEllipse(QPointF(drop.x, drop.y), drop.radius, drop.radius * 1.25)

        painter.restore()
