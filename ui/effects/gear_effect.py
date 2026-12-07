import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from ui.effects.base import TRAY_CORNER_RADIUS, TrayEffect

IDLE_ANGULAR_VEL: float = 1.15
ACTIVE_DELETE_ANGULAR_VEL: float = 3.1
MAX_ANGULAR_VEL: float = 4.2


@dataclass
class _PaperMicroChip:
    x: float
    y: float
    vx: float
    vy: float
    w: float
    h: float
    angle: float
    v_angle: float
    phase: float
    color: QColor
    alpha: float = 235.0


@dataclass
class _BrassGear:
    local_x: float
    local_y: float
    pitch_radius: float
    teeth: int
    spokes: int
    speed_ratio: float
    angle_deg: float = 0.0
    is_brass: bool = True


def _compute_cluster_transform(tray: QRectF, gears: list[_BrassGear]) -> tuple[QPointF, float, float]:
    """计算齿轮组整体包围盒中心与适配缩放，使齿轮组作为一个整体严格居中于托盘"""
    if not gears:
        return tray.center(), 0.0, 0.0

    min_x = float("inf")
    max_x = float("-inf")
    min_y = float("inf")
    max_y = float("-inf")
    for g in gears:
        r_ext = g.pitch_radius * 1.05
        min_x = min(min_x, g.local_x - r_ext)
        max_x = max(max_x, g.local_x + r_ext)
        min_y = min(min_y, g.local_y - r_ext)
        max_y = max(max_y, g.local_y + r_ext)

    box_w = max(1.0, max_x - min_x)
    box_h = max(1.0, max_y - min_y)
    local_cx = (min_x + max_x) * 0.5
    local_cy = (min_y + max_y) * 0.5

    avail_w = max(20.0, tray.width() - 16.0)
    avail_h = max(20.0, tray.height() - 12.0)
    scale = min(1.0, avail_w / box_w, avail_h / box_h)

    return tray.center(), local_cx * scale, local_cy * scale


def _gear_center(tray: QRectF, gear: _BrassGear, gears: list[_BrassGear]) -> QPointF:
    center, scaled_lx, scaled_ly = _compute_cluster_transform(tray, gears)
    avail_w = max(20.0, tray.width() - 16.0)
    avail_h = max(20.0, tray.height() - 12.0)
    box_w = max(1.0, max(g.local_x + g.pitch_radius * 1.05 for g in gears) - min(
        g.local_x - g.pitch_radius * 1.05 for g in gears))
    box_h = max(1.0, max(g.local_y + g.pitch_radius * 1.05 for g in gears) - min(
        g.local_y - g.pitch_radius * 1.05 for g in gears))
    scale = min(1.0, avail_w / box_w, avail_h / box_h)

    cx = center.x() + (gear.local_x * scale - scaled_lx)
    cy = center.y() + (gear.local_y * scale - scaled_ly)
    return QPointF(cx, cy)


def _draw_gear(painter: QPainter, center: QPointF, gear: _BrassGear, scale: float = 1.0) -> None:
    r_root = gear.pitch_radius * 0.84 * scale
    r_tip = gear.pitch_radius * 1.05 * scale
    tooth_half_ang = math.pi / (gear.teeth * 2.1)

    path = QPainterPath()
    for i in range(gear.teeth):
        base_ang = math.radians(i * (360.0 / gear.teeth))
        a0 = base_ang - tooth_half_ang * 1.35
        a1 = base_ang - tooth_half_ang * 0.75
        a2 = base_ang + tooth_half_ang * 0.75
        a3 = base_ang + tooth_half_ang * 1.35

        p0 = QPointF(math.cos(a0) * r_root, math.sin(a0) * r_root)
        p1 = QPointF(math.cos(a1) * r_tip, math.sin(a1) * r_tip)
        p2 = QPointF(math.cos(a2) * r_tip, math.sin(a2) * r_tip)
        p3 = QPointF(math.cos(a3) * r_root, math.sin(a3) * r_root)

        if i == 0:
            path.moveTo(p0)
        else:
            path.lineTo(p0)
        path.lineTo(p1)
        path.lineTo(p2)
        path.lineTo(p3)
    path.closeSubpath()

    # 镂空辐条孔
    r_rim_inner = r_root * 0.72
    r_hub_outer = r_root * 0.36
    if r_rim_inner > r_hub_outer + 3.0 * scale and gear.spokes >= 3:
        spoke_step = (2.0 * math.pi) / gear.spokes
        spoke_pad = 0.24
        for s_idx in range(gear.spokes):
            start_a = s_idx * spoke_step + spoke_pad
            end_a = (s_idx + 1) * spoke_step - spoke_pad
            if end_a <= start_a:
                continue
            hole = QPainterPath()
            hole.moveTo(math.cos(start_a) * r_hub_outer, math.sin(start_a) * r_hub_outer)
            hole.arcTo(
                QRectF(-r_rim_inner, -r_rim_inner, r_rim_inner * 2.0, r_rim_inner * 2.0),
                -math.degrees(start_a),
                -math.degrees(end_a - start_a),
            )
            hole.lineTo(math.cos(end_a) * r_hub_outer, math.sin(end_a) * r_hub_outer)
            hole.arcTo(
                QRectF(-r_hub_outer, -r_hub_outer, r_hub_outer * 2.0, r_hub_outer * 2.0),
                -math.degrees(end_a),
                math.degrees(end_a - start_a),
            )
            hole.closeSubpath()
            path = path.subtracted(hole)

    painter.save()
    painter.translate(center)
    painter.rotate(gear.angle_deg)

    grad = QConicalGradient(0.0, 0.0, 45.0)
    if gear.is_brass:
        grad.setColorAt(0.0, QColor("#FDE68A"))
        grad.setColorAt(0.28, QColor("#D99B26"))
        grad.setColorAt(0.62, QColor("#8C5A14"))
        grad.setColorAt(0.88, QColor("#E7B84B"))
        grad.setColorAt(1.0, QColor("#FDE68A"))
        border = QColor("#4A2E07")
    else:
        grad.setColorAt(0.0, QColor("#D1D5DB"))
        grad.setColorAt(0.35, QColor("#7B8494"))
        grad.setColorAt(0.7, QColor("#3B404C"))
        grad.setColorAt(1.0, QColor("#D1D5DB"))
        border = QColor("#181A20")

    painter.setBrush(grad)
    painter.setPen(QPen(border, 1.0))
    painter.drawPath(path)

    # 中心轴销
    pin_grad = QRadialGradient(-1.2 * scale, -1.2 * scale, r_hub_outer * 0.9)
    pin_grad.setColorAt(0.0, QColor("#F9FAFB"))
    pin_grad.setColorAt(0.6, QColor("#6B7280"))
    pin_grad.setColorAt(1.0, QColor("#1F2937"))
    painter.setBrush(pin_grad)
    painter.setPen(QPen(QColor("#111827"), 1.0))
    painter.drawEllipse(QPointF(0.0, 0.0), r_hub_outer * 0.65, r_hub_outer * 0.65)
    painter.restore()


class GearShredEffect(TrayEffect):
    """方案 A：整体居中的咬合齿轮组，默认缓慢转动，执行删除时稍微快速转动并切落纸屑"""

    mode_id = "gear"
    short_label = "齿轮"
    full_name = "精密齿轮切屑模式"

    def __init__(self) -> None:
        self._angular_vel: float = IDLE_ANGULAR_VEL
        self._target_vel: float = IDLE_ANGULAR_VEL
        self._boost_hold_sec: float = 0.0
        self._chips: list[_PaperMicroChip] = []
        self._settle_level: float = 0.0
        self._gears: list[_BrassGear] = [
            _BrassGear(local_x=-26.0, local_y=1.5, pitch_radius=21.0, teeth=12, spokes=4, speed_ratio=1.0,
                       is_brass=True),
            _BrassGear(local_x=6.5, local_y=4.5, pitch_radius=15.75, teeth=9, spokes=3, speed_ratio=-1.333,
                       is_brass=False),
            _BrassGear(local_x=29.0, local_y=-5.5, pitch_radius=12.25, teeth=7, spokes=3, speed_ratio=1.714,
                       is_brass=True),
        ]
        self._chip_palette: list[QColor] = [
            QColor("#FFFBEB"),
            QColor("#FDE68A"),
            QColor("#F59E0B"),
            QColor("#E5E7EB"),
        ]

    def clear(self) -> None:
        self._target_vel = IDLE_ANGULAR_VEL
        self._angular_vel = IDLE_ANGULAR_VEL
        self._boost_hold_sec = 0.0
        self._chips.clear()
        self._settle_level = 0.0

    def on_file_fed(self, tray: QRectF, count: int = 1) -> None:
        # 仅在可删除文件进入吞噬/删除流程时触发，适度提升转速（稍微快速）
        boosted = min(MAX_ANGULAR_VEL, ACTIVE_DELETE_ANGULAR_VEL + min(0.75, max(0, count - 1) * 0.25))
        self._target_vel = max(self._target_vel, boosted)
        self._angular_vel = max(self._angular_vel, boosted * 0.92)
        self._boost_hold_sec = max(self._boost_hold_sec, 0.45)

        self._settle_level = min(1.0, self._settle_level + 0.14 * max(1, count))
        spawn_n = max(10, min(32, count * 12))
        span_x = max(24.0, tray.width() * 0.68)
        cx = tray.center().x()
        for _ in range(spawn_n):
            sx = cx + random.uniform(-span_x * 0.5, span_x * 0.5)
            base_c = random.choice(self._chip_palette)
            self._chips.append(
                _PaperMicroChip(
                    x=sx,
                    y=tray.top() + random.uniform(2.0, 12.0),
                    vx=random.uniform(-22.0, 22.0),
                    vy=random.uniform(42.0, 78.0),
                    w=random.uniform(2.2, 4.2),
                    h=random.uniform(5.0, 9.5),
                    angle=random.uniform(-45.0, 45.0),
                    v_angle=random.uniform(-210.0, 210.0),
                    phase=random.uniform(0.0, math.tau),
                    color=base_c,
                    alpha=random.uniform(195.0, 245.0),
                )
            )

    def sustain(self, tray: QRectF, now_ms: int) -> None:
        self._target_vel = max(self._target_vel, ACTIVE_DELETE_ANGULAR_VEL)
        self._boost_hold_sec = max(self._boost_hold_sec, 0.24)
        if len(self._chips) < 28:
            self.on_file_fed(tray, count=1)

    def step(self, tray: QRectF, dt: float) -> bool:
        changed = True

        if self._boost_hold_sec > 0.0:
            self._boost_hold_sec = max(0.0, self._boost_hold_sec - dt)
            if self._boost_hold_sec == 0.0:
                self._target_vel = IDLE_ANGULAR_VEL

        # 平滑过渡到目标转速（删除时稍微快速，空闲时回落至默认缓慢转动）
        vel_diff = self._target_vel - self._angular_vel
        if abs(vel_diff) > 0.005:
            rate = 7.0 if vel_diff > 0.0 else 3.2
            self._angular_vel += vel_diff * min(1.0, rate * dt)
        else:
            self._angular_vel = self._target_vel

        for g in self._gears:
            g.angle_deg = (g.angle_deg + self._angular_vel * g.speed_ratio * dt * 36.0) % 360.0

        if self._settle_level > 0.002:
            self._settle_level = max(0.0, self._settle_level - 0.12 * dt)

        floor_y = tray.bottom() - 4.0
        for chip in list(self._chips):
            chip.phase += 9.0 * dt
            chip.vy = min(135.0, chip.vy + 115.0 * dt)
            flutter_x = math.cos(chip.phase) * 18.0
            chip.x += (chip.vx + flutter_x) * dt
            chip.y += chip.vy * dt
            chip.angle += chip.v_angle * dt
            chip.v_angle *= math.exp(-1.4 * dt)

            if chip.x < tray.left() + 5.0:
                chip.x = tray.left() + 5.0
                chip.vx = abs(chip.vx) * 0.4
            elif chip.x > tray.right() - 5.0:
                chip.x = tray.right() - 5.0
                chip.vx = -abs(chip.vx) * 0.4

            if chip.y >= floor_y:
                chip.y = floor_y
                chip.vy = 0.0
                chip.vx *= 0.6
                chip.v_angle *= 0.5
                chip.alpha -= 145.0 * dt
                if chip.alpha <= 4.0:
                    self._chips.remove(chip)

        return changed

    def draw(self, painter: QPainter, tray: QRectF) -> None:
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(tray, TRAY_CORNER_RADIUS, TRAY_CORNER_RADIUS)
        painter.setClipPath(clip)

        # 暗舱网格刻度线，增强机械深度
        painter.setPen(QPen(QColor(255, 255, 255, 11), 1.0))
        for ratio in (0.25, 0.5, 0.75):
            gy = tray.top() + tray.height() * ratio
            painter.drawLine(QPointF(tray.left() + 10.0, gy), QPointF(tray.right() - 10.0, gy))

        # 齿轮组作为一个整体严格上下左右居中绘制
        avail_w = max(20.0, tray.width() - 16.0)
        avail_h = max(20.0, tray.height() - 12.0)
        box_w = max(
            1.0,
            max(g.local_x + g.pitch_radius * 1.05 for g in self._gears)
            - min(g.local_x - g.pitch_radius * 1.05 for g in self._gears),
        )
        box_h = max(
            1.0,
            max(g.local_y + g.pitch_radius * 1.05 for g in self._gears)
            - min(g.local_y - g.pitch_radius * 1.05 for g in self._gears),
        )
        scale = min(1.0, avail_w / box_w, avail_h / box_h)

        painter.save()
        painter.setOpacity(0.76)
        for gear in self._gears:
            _draw_gear(painter, _gear_center(tray, gear, self._gears), gear, scale=scale)
        painter.restore()

        # 底部微弱纸屑余韵条带
        if self._settle_level > 0.02:
            bar_h = 4.0 * self._settle_level
            bar_rect = QRectF(tray.left() + 12.0, tray.bottom() - bar_h - 1.0, tray.width() - 24.0, bar_h)
            bar_grad = QLinearGradient(bar_rect.left(), 0.0, bar_rect.right(), 0.0)
            alpha = int(110 * self._settle_level)
            bar_grad.setColorAt(0.0, QColor(253, 230, 138, 0))
            bar_grad.setColorAt(0.5, QColor(253, 230, 138, alpha))
            bar_grad.setColorAt(1.0, QColor(253, 230, 138, 0))
            painter.fillRect(bar_rect, bar_grad)

        # 绘制切落碎纸屑
        for chip in self._chips:
            painter.save()
            painter.translate(chip.x, chip.y)
            painter.rotate(chip.angle)
            c = QColor(chip.color)
            c.setAlpha(max(0, min(255, int(chip.alpha))))
            painter.setPen(QPen(QColor(30, 24, 16, int(c.alpha() * 0.45)), 0.55))
            painter.setBrush(c)
            painter.drawRoundedRect(QRectF(-chip.w * 0.5, -chip.h * 0.5, chip.w, chip.h), 1.0, 1.0)
            painter.restore()

        painter.restore()
