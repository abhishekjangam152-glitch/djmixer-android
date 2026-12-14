"""
media.py: decode / encode / time-stretch / preview, on the PC (FFmpeg) or on Android (no FFmpeg).

Android: decoding and AAC (.m4a) encoding go through Android's own MediaCodec, via the Kotlin
class com.djmixer.app.AudioBridge (called from Python with Chaquopy). Time-stretch is WSOLA in numpy.
"""
import os
import shutil
import subprocess
import uuid

import numpy as np

try:
    from java import jclass                     # only exists inside the Android app (Chaquopy)
    _BRIDGE = jclass("com.djmixer.app.AudioBridge")
    ON_ANDROID = True
except Exception:
    _BRIDGE = None
    ON_ANDROID = False

FFMPEG = shutil.which("ffmpeg")
SR = 44100
OUT_EXT = "m4a" if ON_ANDROID else "mp3"       # what a finished mix is saved as


def _tmp(workdir, ext):
    return os.path.join(workdir, uuid.uuid4().hex[:8] + "." + ext)


# ------------------------------------------------------------------ decode anything -> 44.1 kHz stereo WAV
def decode(path, workdir):
    import aio
    import dsp
    out = _tmp(workdir, "wav")
    if FFMPEG and not ON_ANDROID:
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", path, "-ac", "2", "-ar", str(SR), out], check=True)
        return out
    if ON_ANDROID:
        raw = _tmp(workdir, "wav")
        if not _BRIDGE.decode(path, raw):
            raise RuntimeError("Android couldn't decode " + os.path.basename(path))
    else:
        raw = path                              # no FFmpeg and not Android: must already be WAV
    y, sr = aio.read(raw, always_2d=True)
    if y.shape[1] == 1:
        y = np.repeat(y, 2, axis=1)
    y = y[:, :2]
    if sr != SR:
        y = dsp.resample(y.T, sr, SR).T
    aio.write(out, y, SR)
    if raw != path and os.path.exists(raw):
        os.remove(raw)
    return out


# ------------------------------------------------------------------ encode the finished mix
def encode(wav, out, bitrate="320k"):
    """out ends in .mp3 (PC) or .m4a (Android / AAC). Returns the path actually written."""
    kbps = int(str(bitrate).rstrip("k") or 320)
    if ON_ANDROID or not FFMPEG:
        if not out.endswith(".m4a"):
            out = os.path.splitext(out)[0] + ".m4a"
        if ON_ANDROID:
            if not _BRIDGE.encodeAac(wav, out, min(kbps, 256) * 1000):
                raise RuntimeError("Android couldn't save the mix")
        else:
            shutil.copy(wav, os.path.splitext(out)[0] + ".wav")
            return os.path.splitext(out)[0] + ".wav"
        return out
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", wav, "-codec:a", "libmp3lame",
                    "-b:a", f"{kbps}k", out], check=True)
    return out


# ------------------------------------------------------------------ time-stretch (keeps pitch)
def wsola(y, ratio, frame=2048, tol=512):
    """WSOLA time-stretch: ratio > 1 = faster/shorter. y: (n, 2) float32."""
    if abs(ratio - 1) < 0.002:
        return y
    y = np.asarray(y, dtype=np.float32)
    hop_out = frame // 2
    hop_in = hop_out * ratio
    win = np.hanning(frame).astype(np.float32)[:, None]
    n_out = int(len(y) / ratio)
    out = np.zeros((n_out + frame, y.shape[1]), np.float32)
    norm = np.zeros(n_out + frame, np.float32)
    mono = y.mean(axis=1)
    pad = np.pad(mono, (tol, frame + tol))
    ypad = np.pad(y, ((tol, frame + tol), (0, 0)))
    prev_end = None                         # natural continuation of the last frame we placed
    k = 0
    while True:
        o = k * hop_out
        if o >= n_out:
            break
        c = int(round(k * hop_in))          # nominal input position
        if prev_end is None:
            best = 0
        else:
            ref = pad[prev_end + tol: prev_end + tol + hop_out]
            seg = pad[c: c + 2 * tol + hop_out]
            if len(ref) == hop_out and len(seg) >= hop_out:
                # cross-correlation via FFT: find the offset that continues the waveform best
                L = 1 << int(np.ceil(np.log2(len(seg) + hop_out)))
                cc = np.fft.irfft(np.fft.rfft(seg, L) * np.conj(np.fft.rfft(ref, L)), L)[: len(seg) - hop_out + 1]
                best = int(np.argmax(cc)) - tol
            else:
                best = 0
        s = c + best
        piece = ypad[s + tol: s + tol + frame]
        if len(piece) < frame:
            piece = np.pad(piece, ((0, frame - len(piece)), (0, 0)))
        out[o:o + frame] += piece * win
        norm[o:o + frame] += win[:, 0]
        prev_end = s + hop_out
        k += 1
    out = out[:n_out] / np.maximum(norm[:n_out], 1e-3)[:, None]
    return out.astype(np.float32)


def time_stretch(y, ratio, workdir):
    if abs(ratio - 1) < 0.002:
        return y
    if FFMPEG and not ON_ANDROID:
        import aio
        a = _tmp(workdir, "wav")
        b = a.replace(".wav", "_o.wav")
        aio.write(a, y, SR)
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", a, "-filter:a", f"atempo={ratio:.5f}", b], check=True)
        out, _ = aio.read(b, always_2d=True)
        os.remove(a)
        os.remove(b)
        return out
    return wsola(y, ratio)


# ------------------------------------------------------------------ preview snippet for the editor
def preview(path, start, end, out):
    """Writes a short clip. On Android it's a WAV (the WebView plays it directly)."""
    import aio
    if FFMPEG and not ON_ANDROID:
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{max(0, start):.2f}", "-t",
                        f"{max(1, end - start):.2f}", "-i", path, "-af", "afade=t=in:d=0.3",
                        "-b:a", "128k", out], check=True)
        return out
    sr = aio.info(path).samplerate
    y, _ = aio.read(path, start=int(max(0, start) * sr), stop=int(end * sr), always_2d=True)
    f = min(len(y), int(0.3 * sr))
    y = y.copy()
    y[:f] *= np.linspace(0, 1, f)[:, None]
    out = os.path.splitext(out)[0] + ".wav"
    aio.write(out, y, sr)
    return out
