import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from ui.theme import Theme

TRAY_CORNER_RADIUS: float = 10.0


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
    curl: float = 0.0


@dataclass
class PileGrain:
    # 固定托盘坐标，落定后不再随高度曲线整体重排
    x: float
    y: float
    height_px: float
    color: QColor
    shade_color: QColor
    kind: str
    tilt: float
    scale_w: float = 1.0
    scale_h: float = 1.0
    depth: float = 1.0
    curve: float = 0.0


def _make_grain_at(
        x: float,
        y: float,
        effect_mode: str,
        color: QColor,
        shade_color: QColor,
        depth: float = 1.0,
) -> PileGrain:
    darken_factor = int(102 + (1.0 - depth) * 24)
    lit = QColor(color).darker(darken_factor) if depth < 0.85 else QColor(color)
    shd = QColor(shade_color).darker(darken_factor + 12) if depth < 0.85 else QColor(shade_color)
    is_confetti = effect_mode == "confetti"
    return PileGrain(
        x=x,
        y=y,
        height_px=random.uniform(3.2, 5.6) if is_confetti else random.uniform(4.2, 8.0),
        color=lit,
        shade_color=shd,
        kind="confetti" if is_confetti else "strips",
        tilt=random.uniform(-65.0, 65.0) if is_confetti else random.uniform(-32.0, 32.0),
        scale_w=random.uniform(1.05, 1.5) if is_confetti else random.uniform(1.45, 2.05),
        scale_h=random.uniform(1.0, 1.4) if is_confetti else random.uniform(1.0, 1.4),
        depth=depth,
        curve=random.uniform(-1.6, 1.6) if is_confetti else random.uniform(-3.0, 3.0),
    )


class DebrisPile:
    """底部托盘碎屑堆积层（已落颗粒固定不重排、新屑补充到上方、超下方大框2/3高度清空当前一半）"""

    def __init__(self, columns: int = 48, max_pile_height: float = 240.0) -> None:
        self.columns = max(16, columns)
        self.max_pile_height = max_pile_height
        self.heights: list[float] = [0.0] * self.columns
        self.grains: list[PileGrain] = []

    def clear(self) -> None:
        self.heights = [0.0] * self.columns
        self.grains.clear()

    def _two_thirds_limit(self, tray: QRectF) -> float:
        """下方大框高度的 2/3"""
        tray_h = max(0.0, tray.height())
        return min(self.max_pile_height, tray_h * (2.0 / 3.0))

    def _trim_excess_if_needed(self, tray: QRectF) -> None:
        """当堆积超过下方大框高度的 2/3 时，清空当前现有堆积的一半"""
        limit_h = self._two_thirds_limit(tray)
        if limit_h <= 0.0:
            return
        peak_h = max(self.heights) if self.heights else 0.0
        if peak_h <= limit_h:
            return

        # 1. 现有高度减半（清空一半高度）
        new_heights = [h * 0.5 for h in self.heights]
        new_peak_h = max(new_heights) if new_heights else 0.0
        self.heights = new_heights

        # 2. 清空当前现有颗粒的一半（保留靠下的一半，并按减半比例下沉到新堆高内）
        if self.grains:
            bottom_y = tray.bottom()
            # 按 y 从大到小排（越靠下 y 越大），取一半作为保留的底层碎屑
            sorted_by_y = sorted(self.grains, key=lambda g: g.y, reverse=True)
            keep_count = max(1, len(sorted_by_y) // 2)
            kept_raw = sorted_by_y[:keep_count]

            scale = (new_peak_h / peak_h) if peak_h > 1e-6 else 0.5
            kept_adjusted: list[PileGrain] = []
            for g in kept_raw:
                dist_from_bottom = max(0.0, bottom_y - g.y)
                new_y = min(bottom_y - 1.5, bottom_y - dist_from_bottom * scale)
                kept_adjusted.append(
                    PileGrain(
                        x=g.x,
                        y=new_y,
                        height_px=g.height_px,
                        color=g.color,
                        shade_color=g.shade_color,
                        kind=g.kind,
                        tilt=g.tilt,
                        scale_w=g.scale_w,
                        scale_h=g.scale_h,
                        depth=g.depth,
                        curve=g.curve,
                    )
                )
            self.grains = kept_adjusted

    def trim_excess_if_needed(self, tray: QRectF) -> None:
        """公开接口：超过下方大框 2/3 高度时清空当前现有堆积的一半"""
        self._trim_excess_if_needed(tray)

    def _smooth_column_height(self, idx: int) -> float:
        """平滑相邻列高度，避免出现尖锐波浪"""
        if not self.heights:
            return 0.0
        idx = max(0, min(self.columns - 1, idx))
        total_w = 0.0
        total_h = 0.0
        for offset in (-3, -2, -1, 0, 1, 2, 3):
            n_idx = idx + offset
            if 0 <= n_idx < self.columns:
                dist = abs(offset)
                w = 1.0 if dist == 0 else (0.78 if dist == 1 else (0.52 if dist == 2 else 0.25))
                total_w += w
                total_h += self.heights[n_idx] * w
        return total_h / max(1e-6, total_w)

    def surface_y_at(self, tray: QRectF, x: float) -> float:
        span = max(1.0, tray.width())
        norm_x = max(0.0, min(0.9999, (x - tray.left()) / span))
        col_idx = min(self.columns - 1, max(0, int(norm_x * self.columns)))
        return tray.bottom() - self._smooth_column_height(col_idx)

    def deposit_at(self, tray: QRectF, x: float, effect_mode: str, color: QColor, shade_color: QColor) -> None:
        inner_left = tray.left()
        inner_right = tray.right()
        bottom_y = tray.bottom()
        span = max(1.0, inner_right - inner_left)

        clamped_x = max(inner_left + 2.0, min(inner_right - 2.0, x))
        norm_x = max(0.0, min(0.9999, (clamped_x - inner_left) / span))
        col = int(norm_x * self.columns)
        kind = "confetti" if effect_mode == "confetti" else "strips"

        cur_surf_y = self.surface_y_at(tray, clamped_x)

        grow_base = 1.85 if kind == "confetti" else 1.7
        for offset in (-4, -3, -2, -1, 0, 1, 2, 3, 4):
            idx = col + offset
            if 0 <= idx < self.columns:
                dist = abs(offset)
                weight = (
                    1.0
                    if dist == 0
                    else (0.82 if dist == 1 else (0.58 if dist == 2 else (0.34 if dist == 3 else 0.16)))
                )
                self.heights[idx] = min(
                    self.max_pile_height,
                    self.heights[idx] + grow_base * weight * random.uniform(0.94, 1.06),
                )

        new_surf_y = self.surface_y_at(tray, clamped_x)
        top_y = min(cur_surf_y, new_surf_y)
        bot_y = max(cur_surf_y, new_surf_y)

        extra_count = 4 if kind == "confetti" else 3
        for i in range(extra_count):
            gx = max(
                inner_left + 1.0,
                min(inner_right - 1.0, clamped_x + random.uniform(-7.5, 7.5)),
            )
            t = i / max(1, extra_count - 1)
            gy = top_y - random.uniform(0.0, 2.5) + t * max(1.0, (bot_y - top_y))
            gy = max(tray.top() + 2.0, min(bottom_y - 1.5, gy))
            depth = random.uniform(0.65, 1.0)
            self.grains.append(
                _make_grain_at(
                    gx,
                    gy,
                    kind,
                    color,
                    shade_color,
                    depth=depth,
                )
            )

        # 落屑并补充后，若超过下方大框高度的 2/3，则清空当前现有堆积的一半
        self._trim_excess_if_needed(tray)

    @staticmethod
    def _draw_single_grain(
            painter: QPainter,
            gx: float,
            gy: float,
            tilt: float,
            kind: str,
            color: QColor,
            shade_color: QColor,
            scale_w: float = 1.0,
            scale_h: float = 1.0,
            depth: float = 1.0,
            curve: float = 0.0,
    ) -> None:
        painter.save()
        painter.translate(gx, gy)
        painter.rotate(tilt)
        alpha_scale = max(0.92, min(1.0, 0.92 + 0.08 * depth))

        if kind == "confetti":
            w = 4.6 * scale_w
            h = 3.8 * scale_h
            c = QColor(color)
            c.setAlpha(int(255 * alpha_scale))
            edge = QColor(shade_color.darker(128))
            edge.setAlpha(int(215 * alpha_scale))
            grain_path = QPainterPath()
            grain_path.moveTo(-w * 0.5, -h * 0.45 + curve * 0.25)
            grain_path.lineTo(w * 0.5, -h * 0.5)
            grain_path.lineTo(w * 0.44, h * 0.5 + curve * 0.25)
            grain_path.lineTo(-w * 0.46, h * 0.45)
            grain_path.closeSubpath()
            painter.setPen(QPen(edge, 0.6))
            painter.setBrush(c)
            painter.drawPath(grain_path)
        else:
            hw = 6.6 * scale_w
            hh = 2.6 * scale_h
            lit = QColor(color)
            lit.setAlpha(int(255 * alpha_scale))
            shd = QColor(shade_color)
            shd.setAlpha(int(255 * alpha_scale))
            edge = QColor(shade_color.darker(132))
            edge.setAlpha(int(175 * alpha_scale))

            left_strip = QPainterPath()
            left_strip.moveTo(-hw, -hh * 0.75)
            left_strip.quadTo(-hw * 0.5, -hh - curve * 0.45, 0.0, -hh * 0.85)
            left_strip.lineTo(0.0, hh * 0.85)
            left_strip.quadTo(-hw * 0.5, hh - curve * 0.45, -hw, hh * 0.75)
            left_strip.closeSubpath()

            right_strip = QPainterPath()
            right_strip.moveTo(0.0, -hh * 0.85)
            right_strip.quadTo(hw * 0.5, -hh + curve * 0.45, hw, -hh * 0.75)
            right_strip.lineTo(hw, hh * 0.75)
            right_strip.quadTo(hw * 0.5, hh + curve * 0.45, 0.0, hh * 0.85)
            right_strip.closeSubpath()

            painter.setPen(QPen(edge, 0.55))
            painter.setBrush(lit)
            painter.drawPath(left_strip)
            painter.setBrush(shd)
            painter.drawPath(right_strip)
        painter.restore()

    def draw(self, painter: QPainter, tray: QRectF) -> None:
        smoothed = [self._smooth_column_height(i) for i in range(self.columns)]
        max_h = max(smoothed) if smoothed else 0.0
        if max_h <= 0.2 and not self.grains:
            return

        inner_left = tray.left()
        inner_right = tray.right()
        bottom_y = tray.bottom()
        span = max(1.0, inner_right - inner_left)

        painter.save()
        tray_clip = QPainterPath()
        tray_clip.addRoundedRect(tray, TRAY_CORNER_RADIUS, TRAY_CORNER_RADIUS)
        painter.setClipPath(tray_clip)

        # 底部实心底衬：仅托底防止最底部漏出托盘背景
        if max_h > 0.2:
            base_h = min(10.0, max_h * 0.45)
            base_rect = QRectF(inner_left, bottom_y - base_h, span, base_h + 2.0)
            painter.fillRect(base_rect, QColor("#252A36"))

        # 直接按已落定颗粒的固定坐标绘制，每次只补充新碎屑，不再整堆重排
        for g in self.grains:
            if g.y < tray.top() + 1.0:
                continue
            self._draw_single_grain(
                painter,
                g.x,
                g.y,
                g.tilt,
                g.kind,
                g.color,
                g.shade_color,
                scale_w=g.scale_w,
                scale_h=g.scale_h,
                depth=g.depth,
                curve=g.curve,
            )

        painter.restore()


def _top_entry_y(tray: QRectF, span_px: float = 16.0) -> float:
    """下方大框顶部出屑口处生成，确保清晰从托盘顶部向下落下"""
    start_y = tray.top() + 2.0
    end_y = min(tray.bottom() - 4.0, start_y + max(4.0, span_px))
    if end_y <= start_y:
        return start_y
    return random.uniform(start_y, end_y)


def spawn_strips_for_mode(
        strips: list[ConfettiStrip],
        tray: QRectF,
        effect_mode: str,
        count: int,
        success: bool,
        pile: DebrisPile | None = None,
) -> None:
    if not success:
        return

    if pile is not None:
        pile.trim_excess_if_needed(tray)

    tray_left = tray.left()
    tray_right = tray.right()
    palette = Theme.SUCCESS_STRIPS

    if effect_mode == "confetti":
        actual_count = max(10, int(count * 2.2))
        for _ in range(actual_count):
            base_col = random.choice(palette)
            sx = random.uniform(tray_left + 6.0, tray_right - 6.0)
            strips.append(
                ConfettiStrip(
                    x=sx,
                    y=_top_entry_y(tray, span_px=18.0),
                    vx=random.uniform(-32.0, 32.0),
                    vy=random.uniform(36.0, 68.0),
                    w=random.uniform(3.2, 5.0),
                    h=random.uniform(3.0, 4.8),
                    angle=random.uniform(-65.0, 65.0),
                    v_angle=random.uniform(-220.0, 220.0),
                    color=base_col,
                    shade_color=base_col.darker(132),
                    phase=random.uniform(0.0, math.tau),
                    kind="confetti",
                    alpha=255.0,
                    curl=random.uniform(-1.2, 1.2),
                )
            )
        return

    actual_count = max(8, count)
    for _ in range(actual_count):
        base_col = random.choice(palette)
        sx = random.uniform(tray_left + 6.0, tray_right - 6.0)
        strips.append(
            ConfettiStrip(
                x=sx,
                y=_top_entry_y(tray, span_px=16.0),
                vx=random.uniform(-16.0, 16.0),
                vy=random.uniform(30.0, 56.0),
                w=random.uniform(3.4, 5.2),
                h=random.uniform(13.0, 21.0),
                angle=random.uniform(-22.0, 22.0),
                v_angle=random.uniform(-95.0, 95.0),
                color=base_col,
                shade_color=base_col.darker(128),
                phase=random.uniform(0.0, math.tau),
                kind="strips",
                alpha=255.0,
                curl=random.uniform(-2.6, 2.6),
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

    if pile is not None:
        pile.trim_excess_if_needed(tray)

    tray_bottom_y = tray.bottom()
    tray_left = tray.left()
    tray_right = tray.right()

    for strip in list(strips):
        is_confetti = strip.kind == "confetti"
        target_y = pile.surface_y_at(tray, strip.x) if pile is not None else tray_bottom_y
        if target_y <= tray.top() + 12.0 and pile is not None:
            pile.trim_excess_if_needed(tray)
            target_y = pile.surface_y_at(tray, strip.x)

        g_acc = 260.0 if is_confetti else 220.0
        drag = math.exp(-1.45 * dt) if is_confetti else math.exp(-1.65 * dt)
        strip.vy = min(240.0 if is_confetti else 205.0, strip.vy * drag + g_acc * dt)
        strip.vx *= math.exp(-2.3 * dt if is_confetti else -2.0 * dt)

        sway_freq = 11.5 if is_confetti else 7.6
        sway_amp = 38.0 if is_confetti else 32.0
        strip.phase += sway_freq * dt
        flutter_vx = math.cos(strip.phase) * sway_amp

        strip.x += (strip.vx + flutter_vx) * dt
        if strip.x < tray_left:
            strip.x = tray_left
            strip.vx = abs(strip.vx) * 0.45
        elif strip.x > tray_right:
            strip.x = tray_right
            strip.vx = -abs(strip.vx) * 0.45

        strip.y += strip.vy * dt
        strip.angle += strip.v_angle * dt
        strip.v_angle *= math.exp(-1.3 * dt if is_confetti else -1.1 * dt)

        if strip.y >= target_y:
            if pile is not None:
                pile.deposit_at(tray, strip.x, strip.kind, strip.color, strip.shade_color)
            strips.remove(strip)

    return True


def draw_strips(painter: QPainter, strips: list[ConfettiStrip], tray_rect: QRectF) -> None:
    if not strips:
        return

    painter.save()
    tray_clip = QPainterPath()
    tray_clip.addRoundedRect(tray_rect, TRAY_CORNER_RADIUS, TRAY_CORNER_RADIUS)
    painter.setClipPath(tray_clip)
    for strip in strips:
        painter.save()
        painter.translate(strip.x, strip.y)
        painter.rotate(strip.angle)
        alpha_val = max(0, min(255, int(strip.alpha)))
        lit_col = QColor(strip.color)
        lit_col.setAlpha(alpha_val)
        dark_col = QColor(strip.shade_color)
        dark_col.setAlpha(alpha_val)

        half_w = strip.w / 2.0
        half_h = strip.h / 2.0
        if strip.kind == "confetti":
            chip = QPainterPath()
            chip.moveTo(-half_w, -half_h + strip.curl * 0.3)
            chip.lineTo(half_w, -half_h)
            chip.lineTo(half_w * 0.9, half_h + strip.curl * 0.3)
            chip.lineTo(-half_w * 0.9, half_h)
            chip.closeSubpath()
            painter.fillPath(chip, lit_col)
            painter.setPen(QPen(dark_col, 0.75))
            painter.drawPath(chip)
        else:
            bend = strip.curl * 0.55
            left_half = QPainterPath()
            left_half.moveTo(-half_w, -half_h)
            left_half.quadTo(-half_w + bend, 0.0, -half_w, half_h)
            left_half.lineTo(0.0, half_h)
            left_half.quadTo(bend, 0.0, 0.0, -half_h)
            left_half.closeSubpath()

            right_half = QPainterPath()
            right_half.moveTo(0.0, -half_h)
            right_half.quadTo(bend, 0.0, 0.0, half_h)
            right_half.lineTo(half_w, half_h)
            right_half.quadTo(half_w + bend, 0.0, half_w, -half_h)
            right_half.closeSubpath()

            painter.fillPath(left_half, lit_col)
            painter.fillPath(right_half, dark_col)
        painter.restore()
    painter.restore()
