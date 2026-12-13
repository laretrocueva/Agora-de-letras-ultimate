"""100% Offline Procedural Ambient Sound Mixer & Neural/Offline Audiobook TTS Engine."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QThread, QUrl, Signal
try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    HAS_MULTIMEDIA = True
except Exception:
    QAudioOutput = None
    QMediaPlayer = None
    HAS_MULTIMEDIA = False

from .settings import get_app_data_dir


AMBIENT_CHANNELS = [
    ("rain", "🌧️ Lluvia"),
    ("fireplace", "🔥 Chimenea"),
    ("forest", "🌲 Bosque"),
    ("cafe", "☕ Biblioteca"),
]

TTS_VOICES = [
    ("Alvaro (Español España · Neural)", "es-ES-AlvaroNeural"),
    ("Elvira (Español España · Neural)", "es-ES-ElviraNeural"),
    ("Dalia (Español México · Neural)", "es-MX-DaliaNeural"),
    ("Tomas (Español Argentina · Neural)", "es-AR-TomasNeural"),
    ("Aria (English US · Neural)", "en-US-AriaNeural"),
    ("Voz Offline Windows (Sin internet)", "offline-sapi"),
]


def _write_stereo_wav(path: Path, left: np.ndarray, right: np.ndarray, sr: int = 22050) -> None:
    """Apply crossfade edges for seamless loop and write 16-bit stereo WAV."""
    n = len(left)
    fade = min(4000, n // 10)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade)
        left = left.copy()
        right = right.copy()
        left[:fade] = left[:fade] * ramp + left[-fade:] * (1.0 - ramp)
        right[:fade] = right[:fade] * ramp + right[-fade:] * (1.0 - ramp)

    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    scale = 0.72 / peak
    interleaved = np.empty(n * 2, dtype=np.int16)
    interleaved[0::2] = np.clip(left * scale * 32767.0, -32767, 32767).astype(np.int16)
    interleaved[1::2] = np.clip(right * scale * 32767.0, -32767, 32767).astype(np.int16)

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(interleaved.tobytes())


def _lowpass(sig: np.ndarray, kernel_size: int) -> np.ndarray:
    k = np.ones(kernel_size, dtype=np.float32) / float(kernel_size)
    return np.convolve(sig, k, mode="same")


def ensure_ambient_wav(channel_key: str) -> Path:
    """Generate a smooth 100% offline procedural stereo ambient loop WAV on demand."""
    amb_dir = get_app_data_dir() / "cache" / "ambient"
    amb_dir.mkdir(parents=True, exist_ok=True)
    out = amb_dir / f"{channel_key}_v2.wav"
    if out.is_file() and out.stat().st_size > 10_000:
        return out

    sr = 22050
    dur = 8.0
    n = int(sr * dur)
    rng = np.random.default_rng(abs(hash(channel_key)) % (2**32))
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)

    if channel_key == "rain":
        # Soft pink-ish rain bed + gentle stereo droplet texture
        w1 = rng.standard_normal(n).astype(np.float32)
        w2 = rng.standard_normal(n).astype(np.float32)
        left = _lowpass(w1, 9) * 0.6 + _lowpass(w1, 35) * 0.4
        right = _lowpass(w2, 9) * 0.6 + _lowpass(w2, 35) * 0.4
        mod = 0.85 + 0.15 * np.sin(2.0 * np.pi * 0.25 * t)
        left *= mod
        right *= mod
    elif channel_key == "fireplace":
        # Warm hearth rumble + sparse crisp wood crackles
        base_l = _lowpass(rng.standard_normal(n).astype(np.float32), 65)
        base_r = _lowpass(rng.standard_normal(n).astype(np.float32), 65)
        crackles = np.zeros(n, dtype=np.float32)
        pop_indices = rng.integers(0, n - 80, size=65)
        for idx in pop_indices:
            amp = rng.uniform(0.25, 0.9)
            decay = np.exp(-np.linspace(0, 6, 70, dtype=np.float32))
            crackles[idx : idx + 70] += amp * decay * rng.standard_normal(70).astype(np.float32)
        left = base_l * 0.8 + crackles * 0.35
        right = base_r * 0.8 + np.roll(crackles, 180) * 0.35
    elif channel_key == "forest":
        # Swaying soft wind through pines + distant subtle organic swell
        w1 = _lowpass(rng.standard_normal(n).astype(np.float32), 28)
        w2 = _lowpass(rng.standard_normal(n).astype(np.float32), 28)
        breeze = 0.55 + 0.45 * np.sin(2.0 * np.pi * 0.125 * t)
        breeze2 = 0.55 + 0.45 * np.cos(2.0 * np.pi * 0.125 * t)
        left = w1 * breeze
        right = w2 * breeze2
    else:  # cafe / library cozy low murmur
        w1 = _lowpass(rng.standard_normal(n).astype(np.float32), 45)
        w2 = _lowpass(rng.standard_normal(n).astype(np.float32), 45)
        hum = 0.08 * np.sin(2.0 * np.pi * 110.0 * t)
        left = w1 * 0.75 + hum
        right = w2 * 0.75 + hum

    _write_stereo_wav(out, left, right, sr=sr)
    return out


class AmbientSoundMixer(QObject):
    """Multi-channel procedural ambient mixer using Qt6 QMediaPlayer (100% offline)."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._players: dict[str, tuple[QMediaPlayer, QAudioOutput]] = {}

    def set_channel_volume(self, channel_key: str, percent: int) -> None:
        if not HAS_MULTIMEDIA:
            return
        vol = max(0, min(100, int(percent)))
        if vol == 0:
            if channel_key in self._players:
                player, audio = self._players[channel_key]
                audio.setVolume(0.0)
                player.stop()
            return

        if channel_key not in self._players:
            wav_path = ensure_ambient_wav(channel_key)
            player = QMediaPlayer(self)
            audio = QAudioOutput(self)
            player.setAudioOutput(audio)
            player.setLoops(QMediaPlayer.Loops.Infinite)
            player.setSource(QUrl.fromLocalFile(str(wav_path)))
            self._players[channel_key] = (player, audio)

        player, audio = self._players[channel_key]
        audio.setVolume(vol / 100.0)
        if player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            player.play()

    def stop_all(self) -> None:
        for player, _ in self._players.values():
            try:
                player.stop()
            except Exception:
                pass


# ----------------------------------------------------------------------
# Audiobook & Podcast TTS Engine (Edge Neural + Windows SAPI5 Offline)
# ----------------------------------------------------------------------
class _TtsSynthWorker(QThread):
    ready = Signal(str)   # path to generated mp3/wav
    failed = Signal(str)

    def __init__(self, text: str, voice: str, rate: float, out_path: Path):
        super().__init__()
        self.text = text
        self.voice = voice
        self.rate = rate
        self.out_path = out_path

    def run(self) -> None:
        clean = " ".join(self.text.split())[:8000]
        if not clean:
            self.failed.emit("No hay texto para leer en voz alta.")
            return

        # Try Edge Neural TTS first unless offline explicitly requested
        if self.voice != "offline-sapi":
            try:
                import edge_tts

                pct = int(round((self.rate - 1.0) * 100))
                rate_str = f"+{pct}%" if pct >= 0 else f"{pct}%"

                async def _gen() -> None:
                    comm = edge_tts.Communicate(clean, voice=self.voice, rate=rate_str)
                    await comm.save(str(self.out_path))

                asyncio.run(_gen())
                if self.out_path.is_file() and self.out_path.stat().st_size > 200:
                    self.ready.emit(str(self.out_path))
                    return
            except Exception:
                pass  # Graceful automatic fallback to 100% offline Windows SAPI5!

        # 100% Offline Native OS TTS fallback (Windows SAPI5 / macOS say / Linux espeak-ng)
        try:
            wav_out = self.out_path.with_suffix(".wav")
            txt_file = self.out_path.with_suffix(".txt")
            txt_file.write_text(clean, encoding="utf-8")
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

            if sys.platform == "win32":
                sapi_rate = max(-6, min(6, int(round((self.rate - 1.0) * 6))))
                ps = (
                    "Add-Type -AssemblyName System.Speech; "
                    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    f"$s.Rate = {sapi_rate}; "
                    f'$s.SetOutputToWaveFile("{wav_out}"); '
                    f'$t = Get-Content -Raw -Encoding UTF8 "{txt_file}"; '
                    "$s.Speak($t); "
                    "$s.Dispose()"
                )
                res = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps],
                    capture_output=True,
                    creationflags=creationflags,
                    timeout=90,
                )
                txt_file.unlink(missing_ok=True)
                if res.returncode == 0 and wav_out.is_file():
                    self.ready.emit(str(wav_out))
                    return
            elif sys.platform == "darwin":
                aiff_out = self.out_path.with_suffix(".aiff")
                wpm = max(110, min(360, int(round(185 * self.rate))))
                res = subprocess.run(
                    ["say", "-r", str(wpm), "-o", str(aiff_out), "-f", str(txt_file)],
                    capture_output=True,
                    timeout=90,
                )
                txt_file.unlink(missing_ok=True)
                if res.returncode == 0 and aiff_out.is_file():
                    self.ready.emit(str(aiff_out))
                    return
            else:
                espeak = shutil.which("espeak-ng") or shutil.which("espeak")
                if espeak:
                    wpm = max(100, min(320, int(round(165 * self.rate))))
                    res = subprocess.run(
                        [espeak, "-v", "es", "-s", str(wpm), "-w", str(wav_out), "-f", str(txt_file)],
                        capture_output=True,
                        timeout=90,
                    )
                    txt_file.unlink(missing_ok=True)
                    if res.returncode == 0 and wav_out.is_file():
                        self.ready.emit(str(wav_out))
                        return
                txt_file.unlink(missing_ok=True)

            self.failed.emit("No se pudo sintetizar audio TTS (revisa tu conexión o instala espeak-ng en Linux).")
        except Exception as exc:
            self.failed.emit(f"Error TTS: {exc}")


class AudiobookTtsController(QObject):
    """Controls Audiobook / Podcast speech synthesis & Qt6 playback."""

    status_changed = Signal(str)
    finished = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._player = QMediaPlayer(self) if HAS_MULTIMEDIA else None
        self._audio = QAudioOutput(self) if HAS_MULTIMEDIA else None
        if self._player is not None and self._audio is not None:
            self._audio.setVolume(0.95)
            self._player.setAudioOutput(self._audio)
            self._player.playbackStateChanged.connect(self._on_state_changed)
        self._worker: _TtsSynthWorker | None = None
        self._tmp_dir = tempfile.TemporaryDirectory(prefix="agora_tts_")
        self._seq = 0

    def speak(self, text: str, voice: str = "es-ES-AlvaroNeural", rate: float = 1.0) -> None:
        self.stop()
        self._seq += 1
        out_mp3 = Path(self._tmp_dir.name) / f"tts_{self._seq}.mp3"
        self.status_changed.emit("Sintetizando voz…")
        self._worker = _TtsSynthWorker(text, voice, rate, out_mp3)
        self._worker.ready.connect(self._play_file)
        self._worker.failed.connect(lambda err: self.status_changed.emit(err))
        self._worker.start()

    def _play_file(self, path_str: str) -> None:
        if self._player is None:
            self.status_changed.emit("Audio QtMultimedia no disponible en este sistema")
            return
        self._player.setSource(QUrl.fromLocalFile(path_str))
        self._player.play()
        self.status_changed.emit("Reproduciendo audiolibro ▶")

    def toggle_pause(self) -> None:
        if self._player is None:
            return
        state = self._player.playbackState()
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
            self.status_changed.emit("En pausa ⏸")
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self._player.play()
            self.status_changed.emit("Reproduciendo audiolibro ▶")

    def stop(self) -> None:
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                pass
        self.status_changed.emit("Detenido")

    def _on_state_changed(self, state) -> None:
        if state == QMediaPlayer.PlaybackState.StoppedState:
            self.finished.emit()

    def cleanup(self) -> None:
        self.stop()
        try:
            self._tmp_dir.cleanup()
        except Exception:
            pass
