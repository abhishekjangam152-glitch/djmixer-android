"""
dsp.py: the small part of librosa that DJMixer needs, in plain numpy (so it runs on Android).
Same function names and conventions (hann window, centred frames, slaney mel, dB scaling) as librosa.
"""
import numpy as np


# ------------------------------------------------------------------ basics
def _hann(n):
    return 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / n)      # periodic, like librosa


def _frames(y, frame_length, hop_length, center=True):
    if center:
        y = np.pad(y, frame_length // 2, mode="reflect" if len(y) > frame_length // 2 else "constant")
    if len(y) < frame_length:
        y = np.pad(y, (0, frame_length - len(y)))
    n = 1 + (len(y) - frame_length) // hop_length
    return np.lib.stride_tricks.as_strided(y, shape=(n, frame_length),
                                           strides=(y.strides[0] * hop_length, y.strides[0]))


def stft(y, n_fft=2048, hop_length=512):
    y = np.ascontiguousarray(y, dtype=np.float32)
    win = _hann(n_fft).astype(np.float32)
    fr = _frames(y, n_fft, hop_length)
    out = np.empty((n_fft // 2 + 1, len(fr)), dtype=np.complex64)
    step = 512                                                     # chunks keep memory low on a phone
    for i in range(0, len(fr), step):
        out[:, i:i + step] = np.fft.rfft(fr[i:i + step] * win, axis=1).T
    return out


def fft_frequencies(sr=22050, n_fft=2048):
    return np.fft.rfftfreq(n_fft, 1.0 / sr)


def time_to_frames(times, sr=22050, hop_length=512):
    return np.floor(np.asarray(times) * sr / hop_length).astype(int)


def autocorrelate(y):
    n = len(y)
    f = np.fft.rfft(y, 2 * n)
    return np.fft.irfft(f * np.conj(f))[:n]


def power_to_db(S, ref=1.0, amin=1e-10, top_db=80.0):
    S = np.asarray(S)
    ref = np.max(S) if callable(ref) or ref == "max" else ref
    db = 10.0 * np.log10(np.maximum(amin, S)) - 10.0 * np.log10(np.maximum(amin, ref))
    if top_db is not None:
        db = np.maximum(db, db.max() - top_db)
    return db


def amplitude_to_db(S, **kw):
    return power_to_db(np.abs(S) ** 2, **kw)


# ------------------------------------------------------------------ resampling + loading
def resample(y, orig_sr, target_sr):
    """Band-limited FFT resampling. y: (..., n) like librosa."""
    if orig_sr == target_sr:
        return y
    y = np.asarray(y, dtype=np.float32)
    n = y.shape[-1]
    m = int(round(n * target_sr / orig_sr))
    Y = np.fft.rfft(y, axis=-1)
    keep = m // 2 + 1
    if Y.shape[-1] >= keep:
        Y = Y[..., :keep]
    else:
        pad = [(0, 0)] * (Y.ndim - 1) + [(0, keep - Y.shape[-1])]
        Y = np.pad(Y, pad)
    return (np.fft.irfft(Y, n=m, axis=-1) * (m / n)).astype(np.float32)


def load(path, sr=22050, mono=True):
    import aio
    y, file_sr = aio.read(path, always_2d=True)
    y = y.mean(axis=1) if mono else y.T
    return resample(y, file_sr, sr) if sr else y, sr or file_sr


# ------------------------------------------------------------------ filter banks
def _hz_to_mel(f):
    f = np.asanyarray(f, dtype=float)
    f_sp = 200.0 / 3
    mels = f / f_sp
    min_log_hz, min_log_mel, logstep = 1000.0, 1000.0 / f_sp, np.log(6.4) / 27.0
    return np.where(f >= min_log_hz, min_log_mel + np.log(np.maximum(f, 1e-9) / min_log_hz) / logstep, mels)


def _mel_to_hz(m):
    m = np.asanyarray(m, dtype=float)
    f_sp = 200.0 / 3
    min_log_hz, min_log_mel, logstep = 1000.0, 1000.0 / f_sp, np.log(6.4) / 27.0
    return np.where(m >= min_log_mel, min_log_hz * np.exp(logstep * (m - min_log_mel)), f_sp * m)


_MEL_CACHE = {}


def mel_filters(sr, n_fft, n_mels=128, fmin=0.0, fmax=None):
    key = (sr, n_fft, n_mels, fmin, fmax)
    if key in _MEL_CACHE:
        return _MEL_CACHE[key]
    fmax = fmax or sr / 2
    fftf = fft_frequencies(sr, n_fft)
    melf = _mel_to_hz(np.linspace(_hz_to_mel(fmin), _hz_to_mel(fmax), n_mels + 2))
    fdiff = np.diff(melf)
    ramps = melf[:, None] - fftf[None, :]
    lower = -ramps[:-2] / fdiff[:-1, None]
    upper = ramps[2:] / fdiff[1:, None]
    w = np.maximum(0, np.minimum(lower, upper))
    w *= (2.0 / (melf[2:n_mels + 2] - melf[:n_mels]))[:, None]   # slaney norm
    _MEL_CACHE[key] = w.astype(np.float32)
    return _MEL_CACHE[key]


_CHROMA_CACHE = {}


def chroma_filters(sr, n_fft):
    key = (sr, n_fft)
    if key in _CHROMA_CACHE:
        return _CHROMA_CACHE[key]
    f = fft_frequencies(sr, n_fft)[1:]
    midi = 69 + 12 * np.log2(f / 440.0)
    pc = np.arange(12)
    d = (midi[None, :] - pc[:, None] + 6) % 12 - 6               # distance to each pitch class (semitones)
    w = np.exp(-0.5 * (d / 0.5) ** 2)
    oct_w = np.exp(-0.5 * ((midi - 60) / 24.0) ** 2)               # favour the middle octaves (like librosa)
    w *= oct_w[None, :]
    w[:, (f < 55) | (f > 5000)] = 0
    w = np.concatenate([np.zeros((12, 1)), w], axis=1)
    _CHROMA_CACHE[key] = w.astype(np.float32)
    return _CHROMA_CACHE[key]


# ------------------------------------------------------------------ features (librosa.feature.*)
class feature:
    @staticmethod
    def melspectrogram(y=None, sr=22050, S=None, n_fft=2048, hop_length=512, n_mels=128, fmax=None, **kw):
        if S is None:
            S = np.abs(stft(y, n_fft, hop_length)) ** 2
            n_fft_ = n_fft
        else:
            n_fft_ = 2 * (S.shape[0] - 1)
        return mel_filters(sr, n_fft_, n_mels, 0.0, fmax) @ S

    @staticmethod
    def rms(y=None, S=None, frame_length=2048, hop_length=512, **kw):
        fr = _frames(np.asarray(y, dtype=np.float32), frame_length, hop_length)
        out = np.empty(len(fr), dtype=np.float32)
        for i in range(0, len(fr), 2048):
            out[i:i + 2048] = np.sqrt(np.mean(fr[i:i + 2048].astype(np.float32) ** 2, axis=1))
        return out[None, :]

    @staticmethod
    def chroma_stft(y=None, sr=22050, S=None, n_fft=2048, hop_length=512, **kw):
        if S is None:
            S = np.abs(stft(y, n_fft, hop_length)) ** 2
        n_fft_ = 2 * (S.shape[0] - 1)
        C = chroma_filters(sr, n_fft_) @ S
        return C / (np.max(C, axis=0, keepdims=True) + 1e-12)

    @staticmethod
    def chroma_cqt(y=None, sr=22050, **kw):
        S = np.abs(stft(y, 4096, 1024)) ** 2                       # finer pitch resolution for key finding
        return feature.chroma_stft(S=S, sr=sr)

    @staticmethod
    def mfcc(y=None, sr=22050, S=None, n_mfcc=20, **kw):
        if S is None:
            S = power_to_db(feature.melspectrogram(y=y, sr=sr))
        n = S.shape[0]
        k = np.arange(n)
        dct = np.cos(np.pi / n * (k[None, :] + 0.5) * np.arange(n_mfcc)[:, None]) * np.sqrt(2.0 / n)
        dct[0] /= np.sqrt(2.0)
        return dct @ S

    @staticmethod
    def spectral_centroid(y=None, sr=22050, S=None, **kw):
        if S is None:
            S = np.abs(stft(y))
        f = fft_frequencies(sr, 2 * (S.shape[0] - 1))
        return ((f[:, None] * S).sum(axis=0) / (S.sum(axis=0) + 1e-12))[None, :]


class onset:
    @staticmethod
    def onset_strength(y=None, sr=22050, S=None, hop_length=512, n_fft=2048, **kw):
        if S is None:
            S = power_to_db(feature.melspectrogram(y=y, sr=sr, n_fft=n_fft, hop_length=hop_length))
        diff = np.maximum(0.0, S[:, 1:] - S[:, :-1]).mean(axis=0)
        pad = 1 + n_fft // (2 * hop_length)
        env = np.concatenate([np.zeros(pad), diff])[:S.shape[1]]
        return env.astype(np.float32)


class beat:
    @staticmethod
    def beat_track(y=None, sr=22050, hop_length=512, units="frames", start_bpm=120.0, **kw):
        env = onset.onset_strength(y=y, sr=sr, hop_length=hop_length)
        env = env - env.mean()
        fps = sr / hop_length
        ac = autocorrelate(env)[: int(fps * 4)]
        lags = np.arange(1, len(ac))
        bpms = 60.0 * fps / lags
        ok = (bpms > 50) & (bpms < 220)
        prior = np.exp(-0.5 * (np.log2(bpms / start_bpm) / 1.0) ** 2)  # like librosa's tempo prior
        score = np.where(ok, ac[1:] * prior, -np.inf)
        lag = lags[int(np.argmax(score))]
        tempo = 60.0 * fps / lag
        # phase: the offset whose comb catches most onset energy
        phases = [env[p::lag].sum() for p in range(lag)]
        p0 = int(np.argmax(phases))
        frames = np.arange(p0, len(env), lag)
        beats = frames * hop_length / sr if units == "time" else frames
        return np.array([tempo]), beats


class decompose:
    @staticmethod
    def hpss(S, kernel_size=31, **kw):
        """Median-filter harmonic/percussive split (soft masks), memory friendly."""
        S = np.asarray(S, dtype=np.float32)
        k = kernel_size // 2
        H = np.empty_like(S)
        P = np.empty_like(S)
        Sp = np.pad(S, ((0, 0), (k, k)), mode="edge")             # harmonic: median along time
        for i in range(0, S.shape[1], 256):
            w = np.lib.stride_tricks.sliding_window_view(Sp[:, i:i + 256 + 2 * k], 2 * k + 1, axis=1)
            H[:, i:i + 256] = np.median(w, axis=2)[:, :S[:, i:i + 256].shape[1]]
        Sf = np.pad(S, ((k, k), (0, 0)), mode="edge")             # percussive: median along frequency
        for i in range(0, S.shape[1], 256):
            w = np.lib.stride_tricks.sliding_window_view(Sf[:, i:i + 256], 2 * k + 1, axis=0)
            P[:, i:i + 256] = np.median(w, axis=2)
        mh, mp = H ** 2, P ** 2
        tot = mh + mp + 1e-12
        return S * mh / tot, S * mp / tot


class effects:
    @staticmethod
    def harmonic(y, margin=1.0, **kw):
        return y                     # only used before pitch tracking; pitch_track is robust enough without it


def pyin(y, fmin=80, fmax=900, sr=22050, frame_length=2048, **kw):
    """Light YIN pitch tracker. Returns (f0, voiced_flag, prob) like librosa.pyin."""
    hop = frame_length // 4
    fr = _frames(np.asarray(y, dtype=np.float32), frame_length, hop)
    W = frame_length // 2
    tmin, tmax = int(sr / fmax), min(W - 1, int(sr / fmin))
    f0 = np.full(len(fr), np.nan)
    voiced = np.zeros(len(fr), bool)
    for i, x in enumerate(fr):
        x = x - x.mean()
        if np.sqrt(np.mean(x ** 2)) < 0.01:
            continue
        a = autocorrelate(x)[:W]
        e = np.cumsum(x[::-1] ** 2)[::-1]
        d = e[0] + e[:W] - 2 * a                                   # YIN difference function (approx)
        cm = d[1:] * np.arange(1, W) / (np.cumsum(d[1:]) + 1e-12)
        seg = cm[tmin - 1:tmax]
        j = int(np.argmin(seg))
        if seg[j] < 0.2:
            tau = j + tmin
            f0[i], voiced[i] = sr / tau, True
    return f0, voiced, voiced.astype(float)
