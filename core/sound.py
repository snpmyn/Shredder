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


def build_shred_wav_bytes(duration_sec: float = 0.72, sample_rate: int = 22050) -> bytes:
    """合成干净的齿轮咬合与纸张碎裂音效 WAV（无尾音啸叫）"""
    num_samples = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        frames = bytearray()
        lp_noise = 0.0
        hp_noise = 0.0
        motor_phase = 0.0
        tooth_phase = 0.0

        for i in range(num_samples):
            t = i / sample_rate
            progress = i / max(1, num_samples - 1)

            # 起音快、收尾平滑衰减，避免尾部突兀发尖
            attack = min(1.0, t / 0.025)
            release = ((1.0 - progress) / 0.16) ** 1.6 if progress > 0.84 else 1.0
            env = max(0.0, min(1.0, attack * release))

            # 纸张撕裂颗粒感（带节奏的碎裂脉冲）
            rip_envelope = 0.35 + 0.65 * (
                    abs(math.sin(2.0 * math.pi * 20.0 * t)) ** 0.7
            )
            white = random.uniform(-1.0, 1.0)
            lp_noise = 0.78 * lp_noise + 0.22 * white
            band_paper = (white - lp_noise) * rip_envelope

            # 轻微高频沙沙声，做平滑高通滤除极低频浑浊
            hp_noise = 0.88 * hp_noise + 0.12 * band_paper
            crisp_shred = band_paper - hp_noise

            # 稍慢的稳定马达底噪 + 规则齿轮齿频
            motor_freq = 62.0
            motor_phase += 2.0 * math.pi * motor_freq / sample_rate
            motor_hum = 0.22 * math.sin(motor_phase) + 0.08 * math.sin(2.0 * motor_phase)

            tooth_freq = 265.0
            tooth_phase += 2.0 * math.pi * tooth_freq / sample_rate
            tooth_click = 0.09 * math.sin(tooth_phase) * (0.5 + 0.5 * math.sin(2.0 * math.pi * 15.0 * t))

            sample = (0.58 * crisp_shred + motor_hum + tooth_click) * env * 0.72
            sample = max(-1.0, min(1.0, sample))
            frames.extend(struct.pack("<h", int(sample * 32767)))

        wf.writeframes(bytes(frames))
    return buf.getvalue()


class ShredSoundPlayer:
    def __init__(self, parent: QWidget, custom_wav_path: str | None = None) -> None:
        self._temp_path: str | None = None
        wav_source_path: str

        if custom_wav_path and os.path.isfile(custom_wav_path):
            wav_source_path = custom_wav_path
        else:
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            tmp.write(build_shred_wav_bytes(duration_sec=0.72))
            tmp.flush()
            tmp.close()
            self._temp_path = tmp.name
            assert self._temp_path is not None
            wav_source_path = self._temp_path

        self._effect = QSoundEffect(parent)
        self._effect.setSource(QUrl.fromLocalFile(wav_source_path))
        self._effect.setLoopCount(-1)
        self._effect.setVolume(0.75)

    def start(self) -> None:
        if not self._effect.isPlaying():
            self._effect.play()

    def stop(self) -> None:
        if self._effect.isPlaying():
            self._effect.stop()

    def cleanup(self) -> None:
        try:
            self.stop()
            self._effect.setSource(QUrl())
        except RuntimeError:
            pass
        if self._temp_path:
            try:
                if os.path.exists(self._temp_path):
                    os.remove(self._temp_path)
            except OSError:
                pass
            finally:
                self._temp_path = None
