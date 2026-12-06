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


def spawn_strips_for_mode(
        strips: list[ConfettiStrip],
        tray: QRectF,
        effect_mode: str,
        count: int,
        success: bool,
) -> None:
    tray_left = tray.left() + 10.0
    tray_right = tray.right() - 10.0
    tray_top_y = tray.top() + 10.0
    tray_span_y = max(40.0, tray.height() * 0.65)

    if effect_mode == "confetti":
        actual_count = count * 2
        palette = Theme.SUCCESS_STRIPS if success else Theme.WARN_STRIPS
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
        glow_palette = (
            [QColor("#F7C948"), QColor("#F25292"), QColor("#34D9BE")]
            if success
            else Theme.WARN_STRIPS
        )
        for _ in range(actual_count):
            base_col = random.choice(glow_palette)
            strips.append(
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

    if effect_mode == "reel":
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

    palette = Theme.SUCCESS_STRIPS if success else Theme.WARN_STRIPS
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


def step_strips(strips: list[ConfettiStrip], tray: QRectF, dt: float) -> bool:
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
            if strip.alpha <= 0 or strip.y >= tray_bottom_y:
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

        if strip.alpha <= 0 or strip.y >= tray_bottom_y:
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
