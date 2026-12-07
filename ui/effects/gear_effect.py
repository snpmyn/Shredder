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
ACTIVE_DELETE_ANGULAR_VEL: float = 3.25
MAX_ANGULAR_VEL: float = 4.4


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
    alpha: float = 245.0
    is_strip: bool = False


@dataclass
class _PassingRibbon:
    """正在经过齿轮组并被咬碎的纸条片段"""
    offset_x: float
    progress: float  # 0.0 (刚接触齿轮组上缘) -> 1.0 (穿过齿轮组下缘并碎尽)
    speed: float
    width: float
    length: float
    tear_seed: float
    color: QColor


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


def _compute_cluster_scale_and_offset(tray: QRectF, gears: list[_BrassGear]) -> tuple[float, float, float]:
    """计算齿轮组整体包围盒的缩放比例与局部中心，使齿轮组作为一个整体严格居中于托盘"""
    if not gears:
        return 1.0, 0.0, 0.0

    min_x = min(g.local_x - g.pitch_radius * 1.05 for g in gears)
    max_x = max(g.local_x + g.pitch_radius * 1.05 for g in gears)
    min_y = min(g.local_y - g.pitch_radius * 1.05 for g in gears)
    max_y = max(g.local_y + g.pitch_radius * 1.05 for g in gears)

    box_w = max(1.0, max_x - min_x)
    box_h = max(1.0, max_y - min_y)
    local_cx = (min_x + max_x) * 0.5
    local_cy = (min_y + max_y) * 0.5

    avail_w = max(20.0, tray.width() - 16.0)
    avail_h = max(20.0, tray.height() - 12.0)
    scale = min(1.0, avail_w / box_w, avail_h / box_h)
    return scale, local_cx, local_cy


def _gear_center(tray: QRectF, gear: _BrassGear, gears: list[_BrassGear]) -> QPointF:
    scale, local_cx, local_cy = _compute_cluster_scale_and_offset(tray, gears)
    c = tray.center()
    cx = c.x() + (gear.local_x - local_cx) * scale
    cy = c.y() + (gear.local_y - local_cy) * scale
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

    pin_grad = QRadialGradient(-1.2 * scale, -1.2 * scale, r_hub_outer * 0.9)
    pin_grad.setColorAt(0.0, QColor("#F9FAFB"))
    pin_grad.setColorAt(0.6, QColor("#6B7280"))
    pin_grad.setColorAt(1.0, QColor("#1F2937"))
    painter.setBrush(pin_grad)
    painter.setPen(QPen(QColor("#111827"), 1.0))
    painter.drawEllipse(QPointF(0.0, 0.0), r_hub_outer * 0.65, r_hub_outer * 0.65)
    painter.restore()


class GearShredEffect(TrayEffect):
    """方案 A：整体居中的咬合齿轮组，默认缓慢转动，纸条穿过齿轮组时被咬合撕裂并切出纸条与碎屑"""

    mode_id = "gear"
    short_label = "齿轮"
    full_name = "精密齿轮切屑模式"

    def __init__(self) -> None:
        self._angular_vel: float = IDLE_ANGULAR_VEL
        self._target_vel: float = IDLE_ANGULAR_VEL
        self._boost_hold_sec: float = 0.0
        self._shred_flash_sec: float = 0.0
        self._chips: list[_PaperMicroChip] = []
        self._ribbons: list[_PassingRibbon] = []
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
        self._shred_flash_sec = 0.0
        self._chips.clear()
        self._ribbons.clear()
        self._settle_level = 0.0

    def _cluster_vertical_span(self, tray: QRectF, scale: float) -> tuple[float, float]:
        """返回齿轮组在托盘中的顶缘与底缘 Y 坐标，作为纸条经过齿轮组的上下穿行区间"""
        max_ext_y = max(abs(g.local_y) + g.pitch_radius * 1.05 for g in self._gears) * scale
        cy = tray.center().y()
        top_y = max(tray.top() + 2.0, cy - max_ext_y - 4.0)
        bot_y = min(tray.bottom() - 3.0, cy + max_ext_y + 4.0)
        return top_y, max(top_y + 10.0, bot_y)

    def _spawn_passing_ribbons_and_chips(self, tray: QRectF, count: int = 1, dense: bool = True) -> None:
        scale, _, _ = _compute_cluster_scale_and_offset(tray, self._gears)
        bite_center = tray.center()
        span_x = max(24.0, min(tray.width() * 0.62, 66.0 * scale))

        ribbon_n = (4 if dense else 2) * max(1, min(3, count))
        for i in range(ribbon_n):
            if len(self._ribbons) >= 12:
                break
            frac = (i + 0.5) / max(1, ribbon_n) - 0.5
            ox = frac * span_x + random.uniform(-6.0, 6.0)
            self._ribbons.append(
                _PassingRibbon(
                    offset_x=ox,
                    progress=random.uniform(0.0, 0.18 if dense else 0.25),
                    speed=random.uniform(1.55, 2.25),
                    width=random.uniform(4.5, 8.0) * max(0.75, scale),
                    length=random.uniform(16.0, 26.0) * max(0.75, scale),
                    tear_seed=random.uniform(0.0, math.tau),
                    color=random.choice(self._chip_palette),
                )
            )

        top_y, bot_y = self._cluster_vertical_span(tray, scale)
        mid_y = (top_y + bot_y) * 0.5
        chip_n = (14 if dense else 7) * max(1, min(3, count))
        for _ in range(chip_n):
            sx = bite_center.x() + random.uniform(-span_x * 0.52, span_x * 0.52)
            sy = random.uniform(top_y + 2.0, bot_y - 2.0)
            side = -1.0 if sx < bite_center.x() else 1.0
            is_strip = random.random() < 0.42
            self._chips.append(
                _PaperMicroChip(
                    x=sx,
                    y=sy,
                    vx=side * random.uniform(22.0, 66.0) + random.uniform(-18.0, 18.0),
                    vy=random.uniform(28.0, 82.0) if sy >= mid_y else random.uniform(15.0, 58.0),
                    w=random.uniform(2.0, 3.2) if is_strip else random.uniform(2.4, 4.4),
                    h=random.uniform(10.0, 17.0) if is_strip else random.uniform(2.4, 4.6),
                    angle=random.uniform(-45.0, 45.0),
                    v_angle=side * random.uniform(150.0, 310.0),
                    phase=random.uniform(0.0, math.tau),
                    color=random.choice(self._chip_palette),
                    alpha=random.uniform(215.0, 250.0),
                    is_strip=is_strip,
                )
            )

    def on_file_fed(self, tray: QRectF, count: int = 1) -> None:
        boosted = min(MAX_ANGULAR_VEL, ACTIVE_DELETE_ANGULAR_VEL + min(0.75, max(0, count - 1) * 0.25))
        self._target_vel = max(self._target_vel, boosted)
        self._angular_vel = max(self._angular_vel, boosted * 0.94)
        self._boost_hold_sec = max(self._boost_hold_sec, 0.48)
        self._shred_flash_sec = 0.24
        self._settle_level = min(1.0, self._settle_level + 0.18 * max(1, count))
        self._spawn_passing_ribbons_and_chips(tray, count=count, dense=True)

    def sustain(self, tray: QRectF, now_ms: int) -> None:
        self._target_vel = max(self._target_vel, ACTIVE_DELETE_ANGULAR_VEL)
        self._boost_hold_sec = max(self._boost_hold_sec, 0.24)
        self._shred_flash_sec = max(self._shred_flash_sec, 0.12)
        if len(self._ribbons) < 8 or len(self._chips) < 42:
            self._spawn_passing_ribbons_and_chips(tray, count=1, dense=False)

    def step(self, tray: QRectF, dt: float) -> bool:
        if self._boost_hold_sec > 0.0:
            self._boost_hold_sec = max(0.0, self._boost_hold_sec - dt)
            if self._boost_hold_sec == 0.0:
                self._target_vel = IDLE_ANGULAR_VEL

        if self._shred_flash_sec > 0.0:
            self._shred_flash_sec = max(0.0, self._shred_flash_sec - dt)

        vel_diff = self._target_vel - self._angular_vel
        if abs(vel_diff) > 0.005:
            rate = 7.5 if vel_diff > 0.0 else 3.2
            self._angular_vel += vel_diff * min(1.0, rate * dt)
        else:
            self._angular_vel = self._target_vel

        speed_factor = max(0.65, self._angular_vel / IDLE_ANGULAR_VEL)
        for g in self._gears:
            g.angle_deg = (g.angle_deg + self._angular_vel * g.speed_ratio * dt * 36.0) % 360.0

        # 更新正在穿过齿轮组的纸条片段
        for rib in list(self._ribbons):
            rib.progress += rib.speed * speed_factor * dt
            rib.tear_seed += 14.0 * dt
            if rib.progress >= 1.0:
                self._ribbons.remove(rib)

        if self._settle_level > 0.002:
            self._settle_level = max(0.0, self._settle_level - 0.10 * dt)

        floor_y = tray.bottom() - 4.0
        for chip in list(self._chips):
            chip.phase += (12.0 if chip.is_strip else 9.0) * dt
            chip.vy = min(155.0, chip.vy + (125.0 if chip.is_strip else 110.0) * dt)
            flutter_amp = 26.0 if chip.is_strip else 18.0
            flutter_x = math.cos(chip.phase) * flutter_amp
            chip.x += (chip.vx + flutter_x) * dt
            chip.y += chip.vy * dt
            chip.angle += chip.v_angle * dt
            chip.v_angle *= math.exp(-1.3 * dt)
            chip.vx *= math.exp(-1.8 * dt)

            if chip.x < tray.left() + 5.0:
                chip.x = tray.left() + 5.0
                chip.vx = abs(chip.vx) * 0.45
            elif chip.x > tray.right() - 5.0:
                chip.x = tray.right() - 5.0
                chip.vx = -abs(chip.vx) * 0.45

            if chip.y >= floor_y:
                chip.y = floor_y
                chip.vy = 0.0
                chip.vx *= 0.55
                chip.v_angle *= 0.45
                chip.alpha -= (170.0 if chip.is_strip else 135.0) * dt
                if chip.alpha <= 4.0:
                    self._chips.remove(chip)

        return True

    def _draw_passing_ribbons(self, painter: QPainter, tray: QRectF, scale: float) -> None:
        """绘制正在从上往下经过齿轮组并被齿牙咬扯、撕碎的纸条片段"""
        if not self._ribbons:
            return
        top_y, bot_y = self._cluster_vertical_span(tray, scale)
        travel_h = max(12.0, bot_y - top_y)
        cx = tray.center().x()

        for rib in self._ribbons:
            p = max(0.0, min(1.0, rib.progress))
            head_y = top_y + travel_h * p
            # 经过齿轮组后半程时长度逐渐被咬短并拉扯摆动
            shred_factor = max(0.25, 1.0 - 0.65 * max(0.0, (p - 0.35) / 0.65))
            cur_len = rib.length * shred_factor
            tail_y = max(top_y, head_y - cur_len)
            if head_y <= tail_y + 1.0:
                continue

            sway_x = math.sin(rib.tear_seed) * (2.5 + 5.5 * p)
            rx = cx + rib.offset_x + sway_x
            half_w = max(1.6, rib.width * 0.5 * (1.0 - 0.35 * p))

            # 用锯齿折线表现被齿轮齿牙咬撕的边缘
            steps = 5
            path = QPainterPath()
            for i in range(steps + 1):
                t = i / steps
                y_pos = tail_y + (head_y - tail_y) * t
                tooth_jag = math.sin(rib.tear_seed + i * 2.1) * (1.4 * scale)
                x_left = rx - half_w + tooth_jag
                if i == 0:
                    path.moveTo(x_left, y_pos)
                else:
                    path.lineTo(x_left, y_pos)

            for i in range(steps, -1, -1):
                t = i / steps
                y_pos = tail_y + (head_y - tail_y) * t
                tooth_jag = math.cos(rib.tear_seed + i * 2.1) * (1.4 * scale)
                x_right = rx + half_w + tooth_jag
                path.lineTo(x_right, y_pos)

            path.closeSubpath()

            alpha = int(245 * (1.0 - 0.72 * (p ** 1.4)))
            fill_col = QColor(rib.color)
            fill_col.setAlpha(max(15, min(255, alpha)))
            border_col = QColor(45, 34, 18, max(15, min(255, int(alpha * 0.65))))

            painter.setBrush(fill_col)
            painter.setPen(QPen(border_col, 0.7))
            painter.drawPath(path)

    def draw(self, painter: QPainter, tray: QRectF) -> None:
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(tray, TRAY_CORNER_RADIUS, TRAY_CORNER_RADIUS)
        painter.setClipPath(clip)

        painter.setPen(QPen(QColor(255, 255, 255, 11), 1.0))
        for ratio in (0.25, 0.5, 0.75):
            gy = tray.top() + tray.height() * ratio
            painter.drawLine(QPointF(tray.left() + 10.0, gy), QPointF(tray.right() - 10.0, gy))

        scale, _, _ = _compute_cluster_scale_and_offset(tray, self._gears)
        jitter_dx = math.sin(self._shred_flash_sec * 95.0) * 1.4 * (
                self._shred_flash_sec / 0.24) if self._shred_flash_sec > 0.0 else 0.0

        # 1. 绘制正在穿过齿轮组被咬扯的纸条
        painter.save()
        painter.translate(jitter_dx, 0.0)
        self._draw_passing_ribbons(painter, tray, scale=scale)
        painter.restore()

        # 2. 绘制整体居中的咬合齿轮组（覆盖在穿行纸条上，体现齿轮从正面/咬合面啃噬纸条）
        painter.save()
        painter.translate(jitter_dx, 0.0)
        painter.setOpacity(0.80)
        for gear in self._gears:
            _draw_gear(painter, _gear_center(tray, gear, self._gears), gear, scale=scale)
        painter.restore()

        # 3. 齿轮咬合区撕碎闪光
        if self._shred_flash_sec > 0.0:
            strength = self._shred_flash_sec / 0.24
            glow_r = max(24.0, 42.0 * scale)
            cx, cy = tray.center().x() + jitter_dx, tray.center().y()
            burst = QRadialGradient(cx, cy, glow_r)
            burst.setColorAt(0.0, QColor(254, 243, 199, int(85 * strength)))
            burst.setColorAt(0.6, QColor(245, 158, 11, int(36 * strength)))
            burst.setColorAt(1.0, QColor(245, 158, 11, 0))
            painter.fillRect(QRectF(cx - glow_r, cy - glow_r, glow_r * 2.0, glow_r * 2.0), burst)

        # 4. 底部纸屑沉淀带
        if self._settle_level > 0.02:
            bar_h = 4.5 * self._settle_level
            bar_rect = QRectF(tray.left() + 12.0, tray.bottom() - bar_h - 1.0, tray.width() - 24.0, bar_h)
            bar_grad = QLinearGradient(bar_rect.left(), 0.0, bar_rect.right(), 0.0)
            alpha = int(125 * self._settle_level)
            bar_grad.setColorAt(0.0, QColor(253, 230, 138, 0))
            bar_grad.setColorAt(0.5, QColor(253, 230, 138, alpha))
            bar_grad.setColorAt(1.0, QColor(253, 230, 138, 0))
            painter.fillRect(bar_rect, bar_grad)

        # 5. 绘制经过齿轮组后被切落、飞溅的碎纸条与微碎屑
        for chip in self._chips:
            painter.save()
            painter.translate(chip.x, chip.y)
            painter.rotate(chip.angle)
            c = QColor(chip.color)
            c.setAlpha(max(0, min(255, int(chip.alpha))))
            painter.setPen(QPen(QColor(30, 24, 16, int(c.alpha() * 0.45)), 0.55))
            painter.setBrush(c)
            radius = 0.8 if chip.is_strip else 1.0
            painter.drawRoundedRect(QRectF(-chip.w * 0.5, -chip.h * 0.5, chip.w, chip.h), radius, radius)
            painter.restore()

        painter.restore()
