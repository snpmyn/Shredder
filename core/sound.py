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


def build_shred_wav_bytes(duration_sec: float = 1.2, sample_rate: int = 22050) -> bytes:
    return build_soothing_wav_bytes(mode="gear", duration_sec=duration_sec, sample_rate=sample_rate)


class ShredSoundPlayer:
    def __init__(
            self,
            parent: QWidget,
            custom_wav_path: str | None = None,
            mode: str = "gear",
    ) -> None:
        self._parent = parent
        self._custom_wav_path = custom_wav_path
        self._mode = mode
        self._temp_path: str | None = None
        self._pulse_temp_path: str | None = None
        self._stale_temp_paths: list[str] = []

        self._effect = QSoundEffect(parent)
        self._effect.setLoopCount(-1)
        self._effect.setVolume(0.36)

        self._pulse = QSoundEffect(parent)
        self._pulse.setLoopCount(1)
        self._pulse.setVolume(0.32)

        self._load_source(mode=mode)

    def _remove_file_quietly(self, path: str | None) -> None:
        if not path:
            return
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            if path not in self._stale_temp_paths:
                self._stale_temp_paths.append(path)

    def _flush_stale_temps(self) -> None:
        if not self._stale_temp_paths:
            return
        remaining: list[str] = []
        for p in self._stale_temp_paths:
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                remaining.append(p)
        self._stale_temp_paths = remaining

    def _cleanup_temp_file(self) -> None:
        self._remove_file_quietly(self._temp_path)
        self._temp_path = None
        self._remove_file_quietly(self._pulse_temp_path)
        self._pulse_temp_path = None
        self._flush_stale_temps()

    def _load_source(self, mode: str) -> None:
        was_playing = False
        try:
            was_playing = self._effect.isPlaying()
            if was_playing:
                self._effect.stop()
        except RuntimeError:
            pass

        self._remove_file_quietly(self._temp_path)
        self._temp_path = None
        self._flush_stale_temps()

        if self._custom_wav_path and os.path.isfile(self._custom_wav_path):
            wav_source_path = self._custom_wav_path
        else:
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            tmp.write(build_soothing_wav_bytes(mode=mode, duration_sec=1.2))
            tmp.flush()
            tmp.close()
            self._temp_path = tmp.name
            wav_source_path = tmp.name

        self._effect.setSource(QUrl.fromLocalFile(wav_source_path))
        self._effect.setVolume(0.30 if mode == "laser" else 0.36)
        if was_playing:
            self._effect.play()

    def play_feed_pulse(self) -> None:
        try:
            self._remove_file_quietly(self._pulse_temp_path)
            self._pulse_temp_path = None
            self._flush_stale_temps()
            pitch = random.uniform(0.92, 1.08)
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            tmp.write(_build_feed_pulse_wav_bytes(mode=self._mode, pitch_scale=pitch))
            tmp.flush()
            tmp.close()
            self._pulse_temp_path = tmp.name
            self._pulse.setSource(QUrl.fromLocalFile(tmp.name))
            self._pulse.play()
        except RuntimeError:
            pass

    def set_mode(self, mode: str) -> None:
        if mode == self._mode and self._effect.source().isValid():
            return
        self._mode = mode
        self._load_source(mode=mode)

    def start(self) -> None:
        if not self._effect.isPlaying():
            self._effect.play()

    def stop(self) -> None:
        if self._effect.isPlaying():
            self._effect.stop()

    def cleanup(self) -> None:
        try:
            self.stop()
            self._pulse.stop()
            self._effect.setSource(QUrl())
            self._pulse.setSource(QUrl())
        except RuntimeError:
            pass
        self._cleanup_temp_file()
