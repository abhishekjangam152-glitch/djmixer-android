"""
aio.py: WAV read/write with the standard library (replaces soundfile on Android).
Reads 16/24/32-bit PCM and 32-bit float WAV; writes 16-bit PCM (or float32).
"""
import struct
import wave

import numpy as np


class _Info:
    def __init__(self, samplerate, channels, frames):
        self.samplerate, self.channels, self.frames = samplerate, channels, frames
        self.duration = frames / float(samplerate or 1)


def _header(path):
    """Parse a WAV header ourselves (the wave module can't read float WAVs)."""
    with open(path, "rb") as f:
        if f.read(4) != b"RIFF":
            raise ValueError("not a WAV file: " + path)
        f.read(4)
        if f.read(4) != b"WAVE":
            raise ValueError("not a WAV file: " + path)
        fmt = None
        while True:
            hdr = f.read(8)
            if len(hdr) < 8:
                raise ValueError("WAV has no data chunk")
            cid, size = hdr[:4], struct.unpack("<I", hdr[4:])[0]
            if cid == b"fmt ":
                d = f.read(size)
                tag, ch, sr, _, _, bits = struct.unpack("<HHIIHH", d[:16])
                if tag == 0xFFFE and size >= 26:
                    tag = struct.unpack("<H", d[24:26])[0]
                fmt = (tag, ch, sr, bits)
            elif cid == b"data":
                if size in (0, 0xFFFFFFFF):                       # streamed WAV: size unknown
                    pos = f.tell()
                    f.seek(0, 2)
                    size = f.tell() - pos
                    f.seek(pos)
                return fmt, f.tell(), size
            else:
                f.seek(size + (size & 1), 1)


def info(path):
    (tag, ch, sr, bits), _, size = _header(path)
    return _Info(sr, ch, size // (ch * bits // 8))


def read(path, start=0, stop=None, always_2d=False, dtype="float32"):
    (tag, ch, sr, bits), off, size = _header(path)
    bps = bits // 8
    n = size // (ch * bps)
    stop = n if stop is None else min(int(stop), n)
    start = max(0, min(int(start), stop))
    with open(path, "rb") as f:
        f.seek(off + start * ch * bps)
        raw = f.read((stop - start) * ch * bps)
    if tag == 3 and bits == 32:
        y = np.frombuffer(raw, "<f4").astype(np.float32)
    elif bits == 16:
        y = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    elif bits == 24:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        v = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        y = v.astype(np.float32) / float(1 << 23)
    elif bits == 32:
        y = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"unsupported WAV: {bits}-bit")
    y = y.reshape(-1, ch)
    if not always_2d and ch == 1:
        y = y[:, 0]
    return y, sr


def write(path, data, samplerate, subtype="PCM_16"):
    y = np.asarray(data, dtype=np.float32)
    if y.ndim == 1:
        y = y[:, None]
    ch = y.shape[1]
    if subtype == "FLOAT":
        raw, bits, tag = y.astype("<f4").tobytes(), 32, 3
    else:
        raw, bits, tag = (np.clip(y, -1, 1) * 32767).astype("<i2").tobytes(), 16, 1
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(raw)) + b"WAVE")
        f.write(b"fmt " + struct.pack("<IHHIIHH", 16, tag, ch, samplerate, samplerate * ch * bits // 8,
                                      ch * bits // 8, bits))
        f.write(b"data" + struct.pack("<I", len(raw)) + raw)
