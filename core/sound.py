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


def build_shred_wav_bytes(duration_sec: float = 0.85, sample_rate: int = 22050) -> bytes:
    """用标准库合成带机械齿轮咬合与纸张撕裂感的音效 WAV"""
    num_samples = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        frames = bytearray()
        lp_state = 0.0
        gear_phase = 0.0

        for i in range(num_samples):
            t = i / sample_rate
            env = min(1.0, t / 0.04) * min(1.0, (duration_sec - t) / 0.08)
            env = max(0.0, env)

            rip_mod = 0.45 + 0.55 * abs(
                math.sin(2 * math.pi * 27.0 * t + 0.6 * math.sin(2 * math.pi * 7.0 * t))
            )
            white = random.uniform(-1.0, 1.0)

            lp_state = 0.72 * lp_state + 0.28 * white
            crisp_noise = (white - lp_state) * rip_mod

            gear_freq = 92.0 + 14.0 * math.sin(2 * math.pi * 6.5 * t)
            gear_phase += 2 * math.pi * gear_freq / sample_rate
            gear_hum = 0.24 * math.sin(gear_phase) + 0.10 * math.sin(3 * gear_phase)

            sample = (0.68 * crisp_noise + gear_hum) * env * 0.75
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
            tmp.write(build_shred_wav_bytes(duration_sec=0.85))
            tmp.flush()
            tmp.close()
            temp_file_path = tmp.name
            self._temp_path = temp_file_path
            wav_source_path = temp_file_path

        self._effect = QSoundEffect(parent)
        self._effect.setSource(QUrl.fromLocalFile(wav_source_path))
        self._effect.setLoopCount(-1)
        self._effect.setVolume(0.85)

    def start(self) -> None:
        if not self._effect.isPlaying():
            self._effect.play()

    def stop(self) -> None:
        if self._effect.isPlaying():
            self._effect.stop()

    def cleanup(self) -> None:
        self.stop()
        if self._temp_path:
            try:
                if os.path.exists(self._temp_path):
                    os.remove(self._temp_path)
            except OSError:
                pass
            finally:
                self._temp_path = None

    def __del__(self) -> None:
        try:
            self.cleanup()
        except (OSError, RuntimeError):
            pass
