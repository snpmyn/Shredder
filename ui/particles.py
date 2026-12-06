import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from ui.theme import Theme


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


@dataclass
class PileGrain:
    norm_x: float
    height_px: float
    color: QColor
    shade_color: QColor
    kind: str
    tilt: float
    jitter_y: float = 0.0


class DebrisPile:
    """底部托盘碎屑堆积层（由碎纸屑交错层叠出的实体纸堆）"""

    def __init__(self, columns: int = 44, max_pile_height: float = 42.0) -> None:
        self.columns = max(12, columns)
        self.max_pile_height = max_pile_height
        self.heights: list[float] = [0.0] * self.columns
        self.grains: list[PileGrain] = []

    def clear(self) -> None:
        self.heights = [0.0] * self.columns
        self.grains.clear()

    def deposit_at(self, tray: QRectF, x: float, effect_mode: str, color: QColor, shade_color: QColor) -> None:
        inner_left = tray.left() + 10.0
        inner_right = tray.right() - 10.0
        span = max(1.0, inner_right - inner_left)
        norm_x = max(0.0, min(0.9999, (x - inner_left) / span))
        col = int(norm_x * self.columns)

        grow_base = 2.4 if effect_mode == "confetti" else (1.4 if effect_mode == "vaporize" else 1.9)
        for offset in (-2, -1, 0, 1, 2):
            idx = col + offset
            if 0 <= idx < self.columns:
                weight = 1.0 if offset == 0 else (0.58 if abs(offset) == 1 else 0.25)
                self.heights[idx] = min(
                    self.max_pile_height,
                    self.heights[idx] + grow_base * weight * random.uniform(0.7, 1.3),
                )

        if len(self.grains) < 280:
            self.grains.append(
                PileGrain(
                    norm_x=norm_x,
                    height_px=random.uniform(3.0, 7.5),
                    color=QColor(color),
                    shade_color=QColor(shade_color),
                    kind=effect_mode,
                    tilt=random.uniform(-42.0, 42.0),
                    jitter_y=random.uniform(-1.5, 1.5),
                )
            )

    @staticmethod
    def _draw_single_grain(
            painter: QPainter,
            gx: float,
            gy: float,
            tilt: float,
            kind: str,
            color: QColor,
            shade_color: QColor,
            depth_scale: float = 1.0,
    ) -> None:
        painter.save()
        painter.translate(gx, gy)
        painter.rotate(tilt)
        if kind == "confetti":
            s = 4.2 * depth_scale
            painter.setPen(QPen(shade_color.darker(125), 0.7))
            painter.setBrush(color)
            painter.drawRect(QRectF(-s / 2.0, -s / 2.0, s, s))
        elif kind == "vaporize":
            r = 2.5 * depth_scale
            c = QColor(color)
            c.setAlpha(int(215 * depth_scale))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c)
            painter.drawEllipse(QPointF(0.0, 0.0), r, r)
        elif kind == "reel":
            h_len = 4.4 * depth_scale
            painter.setPen(
                QPen(
                    color,
                    max(1.2, 1.6 * depth_scale),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(QPointF(-h_len, 0.0), QPointF(h_len, 0.0))
        else:
            hw = 2.3 * depth_scale
            hh = 4.8 * depth_scale
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawRect(QRectF(-hw, -hh, hw, hh * 2.0))
            painter.setBrush(shade_color)
            painter.drawRect(QRectF(0.0, -hh, hw, hh * 2.0))
        painter.restore()

    def draw(self, painter: QPainter, tray: QRectF) -> None:
        if max(self.heights) <= 0.2 and not self.grains:
            return

        inner_left = tray.left() + 10.0
        inner_right = tray.right() - 10.0
        bottom_y = tray.bottom() - 4.0
        span = max(1.0, inner_right - inner_left)
        step = span / self.columns

        painter.save()
        painter.setClipRect(tray.adjusted(4, 2, -4, -4))

        # 1. 下层暗色碎屑填充（替代灰块底座，营造纸堆厚度）
        if max(self.heights) > 0.2:
            smoothed: list[float] = []
            for i in range(self.columns):
                prev_h = self.heights[i - 1] if i > 0 else self.heights[i]
                cur_h = self.heights[i]
                next_h = self.heights[i + 1] if i + 1 < self.columns else self.heights[i]
                smoothed.append(0.22 * prev_h + 0.56 * cur_h + 0.22 * next_h)

            for i, h_val in enumerate(smoothed):
                if h_val <= 1.0:
                    continue
                cx = inner_left + (i + 0.5) * step
                rows = max(1, int(h_val // 4.2))
                for r_idx in range(rows):
                    frac = (r_idx + 0.5) / max(1, rows)
                    gy = bottom_y - frac * max(2.0, h_val - 2.0)
                    gx = cx + math.sin(i * 1.9 + r_idx * 2.3) * (step * 0.42)
                    tilt = math.cos(i * 1.3 + r_idx * 1.7) * 36.0
                    base_g = self.grains[(i * 7 + r_idx * 13) % len(self.grains)] if self.grains else None
                    lit = base_g.color.darker(155) if base_g else QColor("#52586A")
                    shd = base_g.shade_color.darker(175) if base_g else QColor("#363B48")
                    kind = base_g.kind if base_g else "strips"
                    self._draw_single_grain(painter, gx, gy, tilt, kind, lit, shd, depth_scale=0.88)

        # 2. 堆积表层彩色碎屑细节
        for g in self.grains:
            gx = inner_left + g.norm_x * span
            col_idx = min(self.columns - 1, max(0, int(g.norm_x * self.columns)))
            surface_y = bottom_y - self.heights[col_idx]
            gy = min(bottom_y - 1.5, surface_y + g.jitter_y)
            self._draw_single_grain(painter, gx, gy, g.tilt, g.kind, g.color, g.shade_color, depth_scale=1.0)

        painter.restore()


def spawn_strips_for_mode(
        strips: list[ConfettiStrip],
        tray: QRectF,
        effect_mode: str,
        count: int,
        success: bool,
) -> None:
    if not success:
        return

    tray_left = tray.left() + 12.0
    tray_right = tray.right() - 12.0
    tray_top_y = tray.top() + 8.0
    tray_span_y = max(24.0, tray.height() * 0.35)

    if effect_mode == "confetti":
        actual_count = count * 2
        palette = Theme.SUCCESS_STRIPS
        for _ in range(actual_count):
            base_col = random.choice(palette)
            strips.append(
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

    if effect_mode == "vaporize":
        actual_count = count + 14
        glow_palette = [QColor("#F7C948"), QColor("#F25292"), QColor("#34D9BE")]
        for _ in range(actual_count):
            base_col = random.choice(glow_palette)
            strips.append(
                ConfettiStrip(
                    x=random.uniform(tray_left + 8.0, tray_right - 8.0),
                    y=tray_top_y + random.uniform(2.0, tray_span_y + 12.0),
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

    if effect_mode == "reel":
        palette = [
            QColor("#F25292"),
            QColor("#38A3E8"),
            QColor("#F7C948"),
            QColor("#B37FEB"),
        ]
        for _ in range(count):
            base_col = random.choice(palette)
            strips.append(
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

    palette = Theme.SUCCESS_STRIPS
    for _ in range(count):
        base_col = random.choice(palette)
        strips.append(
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


def step_strips(
        strips: list[ConfettiStrip],
        tray: QRectF,
        dt: float,
        pile: DebrisPile | None = None,
) -> bool:
    if not strips:
        return False

    tray_bottom_y = tray.bottom() - 4.0
    tray_left = tray.left() + 10.0
    tray_right = tray.right() - 10.0

    for strip in list(strips):
        if strip.kind == "vaporize":
            strip.phase += 7.5 * dt
            strip.x += (strip.vx * 55.0 + math.sin(strip.phase) * 28.0 * dt) * dt
            strip.x = max(tray_left + 4.0, min(tray_right - 4.0, strip.x))
            strip.y += strip.vy * dt
            strip.alpha -= 110.0 * dt
            if strip.y >= tray_bottom_y:
                if pile is not None and strip.alpha > 40:
                    pile.deposit_at(tray, strip.x, strip.kind, strip.color, strip.shade_color)
                strips.remove(strip)
            elif strip.alpha <= 0:
                strips.remove(strip)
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

        if strip.y >= tray_bottom_y:
            if pile is not None and strip.alpha > 45:
                pile.deposit_at(tray, strip.x, strip.kind, strip.color, strip.shade_color)
            strips.remove(strip)
        elif strip.alpha <= 0:
            strips.remove(strip)

    return True


def draw_strips(painter: QPainter, strips: list[ConfettiStrip], tray_rect: QRectF) -> None:
    if not strips:
        return

    painter.save()
    painter.setClipRect(tray_rect.adjusted(4, 2, -4, -4))
    for strip in strips:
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
