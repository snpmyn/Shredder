import io
import math
import os
import random
import struct
import tempfile
import wave

from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtWidgets import QWidget


def build_soothing_wav_bytes(
        mode: str = "gear",
        duration_sec: float = 1.2,
        sample_rate: int = 22050,
) -> bytes:
    """合成舒缓解压底噪 WAV（齿轮微动 / 光束热流 / 磁流低频共振，无尖锐高频啸叫）"""
    num_samples = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        frames = bytearray()
        lp1 = 0.0
        lp2 = 0.0
        phase = 0.0

        for i in range(num_samples):
            t = i / sample_rate
            fade_in = min(1.0, t / 0.08)
            fade_out = min(1.0, (duration_sec - t) / 0.08)
            env = max(0.0, min(1.0, fade_in * fade_out))

            white = random.uniform(-1.0, 1.0)
            lp1 = 0.85 * lp1 + 0.15 * white
            lp2 = 0.80 * lp2 + 0.20 * lp1

            if mode == "laser":
                # 温和热流底噪 + 极轻壁炉微起伏
                warmth = 0.82 + 0.18 * math.sin(2.0 * math.pi * 1.7 * t)
                raw = (lp1 - lp2 * 0.4) * 1.35 * warmth
                gain = 0.30
            elif mode == "ferrofluid":
                # 深沉磁流低频共振 + 极软液面微动
                phase += 2.0 * math.pi * 42.0 / sample_rate
                hum = 0.14 * math.sin(phase)
                raw = hum + lp2 * 0.95
                gain = 0.34
            else:
                # 齿轮微动：温暖低频轴转 + 柔和纤维滑擦
                phase += 2.0 * math.pi * 54.0 / sample_rate
                hum = 0.12 * math.sin(phase)
                rub = (lp1 - lp2) * 0.72
                raw = hum + rub
                gain = 0.34

            sample = max(-1.0, min(1.0, raw * env * gain))
            frames.extend(struct.pack("<h", int(sample * 32767)))

        wf.writeframes(bytes(frames))
    return buf.getvalue()


def _build_feed_pulse_wav_bytes(mode: str = "gear", pitch_scale: float = 1.0, sample_rate: int = 22050) -> bytes:
    """合成单次吞纸解压瞬态音效（清脆克制，带音高随机微调）"""
    duration_sec = 0.085
    num_samples = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        frames = bytearray()
        lp = 0.0
        phase = 0.0
        freq = (320.0 if mode == "gear" else (210.0 if mode == "laser" else 135.0)) * pitch_scale

        for i in range(num_samples):
            t = i / sample_rate
            norm_t = t / duration_sec
            # 快速起音、指数衰减，避免爆音
            env = math.sin(min(1.0, norm_t / 0.15) * (math.pi * 0.5)) * math.exp(-4.5 * norm_t)
            noise = random.uniform(-1.0, 1.0)
            lp = 0.72 * lp + 0.28 * noise
            phase += 2.0 * math.pi * freq / sample_rate
            tone = math.sin(phase) * 0.35
            raw = (lp * 0.9 + tone) * env * 0.42
            sample = max(-1.0, min(1.0, raw))
            frames.extend(struct.pack("<h", int(sample * 32767)))

        wf.writeframes(bytes(frames))
    return buf.getvalue()


def _build_switch_click_wav_bytes(mode: str = "gear", pitch_scale: float = 1.0, sample_rate: int = 22050) -> bytes:
    """合成短促清脆且响亮的模式切换“咔”声（极快起音 + 陡峭衰减 + 清脆卡扣瞬态）"""
    duration_sec = 0.032
    num_samples = max(1, int(duration_sec * sample_rate))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        frames = bytearray()
        lp = 0.0
        hp_prev_in = 0.0
        hp_prev_out = 0.0
        phase_main = 0.0
        phase_over = 0.0

        base_freq = 1180.0 if mode == "gear" else (980.0 if mode == "laser" else 780.0)
        freq = base_freq * pitch_scale

        for i in range(num_samples):
            norm_t = i / max(1, num_samples - 1)
            # 极短促包络：前 2.5% 快速起音，随后陡峭指数衰减，保证短促响亮无拖尾
            attack = min(1.0, norm_t / 0.025)
            decay = math.exp(-12.5 * norm_t)
            env = attack * decay

            noise = random.uniform(-1.0, 1.0)
            # 较高截止的高通滤去沉闷低频，保留清脆机械卡扣颗粒感
            hp = 0.78 * (hp_prev_out + noise - hp_prev_in)
            hp_prev_in = noise
            hp_prev_out = hp
            lp = 0.32 * lp + 0.68 * hp

            inst_freq = freq * (1.0 + 0.14 * (1.0 - norm_t))
            phase_main += 2.0 * math.pi * inst_freq / sample_rate
            phase_over += 2.0 * math.pi * (inst_freq * 2.15) / sample_rate

            # 极短头段加入清脆泛音脉冲，增强“咔”的明亮感
            over_env = math.exp(-24.0 * norm_t)
            snap_tone = math.sin(phase_main) * 0.55 + math.sin(phase_over) * 0.32 * over_env

            raw = (lp * 0.95 + snap_tone) * env * 0.92
            sample = max(-1.0, min(1.0, raw))
            frames.extend(struct.pack("<h", int(sample * 32767)))

        wf.writeframes(bytes(frames))
    return buf.getvalue()


def build_shred_wav_bytes(duration_sec: float = 1.2, sample_rate: int = 22050) -> bytes:
    return build_soothing_wav_bytes(mode="gear", duration_sec=duration_sec, sample_rate=sample_rate)


class ShredSoundPlayer:
    _PITCH_BUCKETS: tuple[float, ...] = (0.94, 0.98, 1.0, 1.02, 1.06)

    def __init__(
            self,
            parent: QWidget,
            custom_wav_path: str | None = None,
            mode: str = "gear",
    ) -> None:
        self._parent = parent
        self._custom_wav_path = custom_wav_path
        self._mode = mode
        self._ambient_cache: dict[str, str] = {}
        self._pulse_cache: dict[tuple[str, float], str] = {}
        self._click_cache: dict[tuple[str, float], str] = {}
        self._all_temp_paths: list[str] = []

        self._effect = QSoundEffect(parent)
        self._effect.setLoopCount(-1)
        self._effect.setVolume(0.36)

        self._pulse = QSoundEffect(parent)
        self._pulse.setLoopCount(1)
        self._pulse.setVolume(0.32)

        self._click = QSoundEffect(parent)
        self._click.setLoopCount(1)
        self._click.setVolume(0.42)

        self._load_source(mode=mode)

    def _write_temp_wav(self, wav_bytes: bytes) -> str:
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        try:
            tmp.write(wav_bytes)
            tmp.flush()
        finally:
            tmp.close()
        self._all_temp_paths.append(tmp.name)
        return tmp.name

    def _get_ambient_path(self, mode: str) -> str:
        if self._custom_wav_path and os.path.isfile(self._custom_wav_path):
            return self._custom_wav_path
        cached = self._ambient_cache.get(mode)
        if cached and os.path.isfile(cached):
            return cached
        path = self._write_temp_wav(build_soothing_wav_bytes(mode=mode, duration_sec=1.2))
        self._ambient_cache[mode] = path
        return path

    def _get_pulse_path(self, mode: str, pitch_scale: float) -> str:
        key = (mode, pitch_scale)
        cached = self._pulse_cache.get(key)
        if cached and os.path.isfile(cached):
            return cached
        path = self._write_temp_wav(_build_feed_pulse_wav_bytes(mode=mode, pitch_scale=pitch_scale))
        self._pulse_cache[key] = path
        return path

    def _get_click_path(self, mode: str, pitch_scale: float) -> str:
        key = (mode, pitch_scale)
        cached = self._click_cache.get(key)
        if cached and os.path.isfile(cached):
            return cached
        path = self._write_temp_wav(_build_switch_click_wav_bytes(mode=mode, pitch_scale=pitch_scale))
        self._click_cache[key] = path
        return path

    def _cleanup_temp_files(self) -> None:
        for p in self._all_temp_paths:
            if not p:
                continue
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass
        self._all_temp_paths.clear()
        self._ambient_cache.clear()
        self._pulse_cache.clear()
        self._click_cache.clear()

    def _load_source(self, mode: str) -> None:
        was_playing = False
        try:
            was_playing = self._effect.isPlaying()
            self._effect.stop()
            self._effect.setSource(QUrl())
        except RuntimeError:
            pass

        wav_source_path = self._get_ambient_path(mode)
        try:
            self._effect.setSource(QUrl.fromLocalFile(wav_source_path))
            self._effect.setVolume(0.30 if mode == "laser" else 0.36)
            if was_playing:
                self._effect.play()
        except RuntimeError:
            pass

    def play_feed_pulse(self) -> None:
        try:
            pitch = random.choice(self._PITCH_BUCKETS)
            wav_path = self._get_pulse_path(self._mode, pitch)
            self._pulse.stop()
            self._pulse.setSource(QUrl.fromLocalFile(wav_path))
            self._pulse.play()
        except RuntimeError:
            pass

    def play_switch_click(self, mode: str | None = None) -> None:
        target_mode = mode or self._mode
        try:
            pitch = random.choice(self._PITCH_BUCKETS)
            wav_path = self._get_click_path(target_mode, pitch)
            self._click.stop()
            self._click.setSource(QUrl.fromLocalFile(wav_path))
            self._click.play()
        except RuntimeError:
            pass

    def set_mode(self, mode: str) -> None:
        if mode == self._mode and self._effect.source().isValid():
            return
        self._mode = mode
        self._load_source(mode=mode)

    def start(self) -> None:
        try:
            if not self._effect.isPlaying():
                self._effect.play()
        except RuntimeError:
            pass

    def stop(self) -> None:
        try:
            if self._effect.isPlaying():
                self._effect.stop()
        except RuntimeError:
            pass

    def cleanup(self) -> None:
        try:
            self.stop()
            self._pulse.stop()
            self._click.stop()
            self._effect.setSource(QUrl())
            self._pulse.setSource(QUrl())
            self._click.setSource(QUrl())
        except RuntimeError:
            pass
        self._cleanup_temp_files()
