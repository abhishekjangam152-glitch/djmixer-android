"""
DJMixer engine
--------------
1. Get songs   : YouTube links, local audio files, or a "trending" YouTube search
2. Analyse     : BPM, beat grid, musical key (Camelot), loudest/hook section
3. Plan        : order songs so BPM and key flow smoothly (harmonic mixing)
4. Render      : beat-matched, bass-swap / echo-out transitions -> one MP3
   or Guide    : tells you which part of which song to use, in what order
"""
import json
import os
import re
import shutil
import subprocess
import uuid

import numpy as np

import media

# Full librosa / soundfile on the PC; the numpy-only versions (dsp.py, aio.py) on the phone.
if os.environ.get("DJMIXER_LITE") or media.ON_ANDROID:
    import dsp as librosa
    import aio as sf
else:
    try:
        import librosa
        import soundfile as sf
    except ImportError:
        import dsp as librosa
        import aio as sf

SR = 44100            # render sample rate
ASR = 22050           # analysis sample rate
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"

# --------------------------------------------------------------------------
# 1. SOURCES
# --------------------------------------------------------------------------
# Language / genre words used inside the searches
CATEGORY_WORDS = {
    "bollywood": "hindi", "punjabi": "punjabi", "english": "english", "edm": "edm",
    "hiphop": "hip hop", "tamil": "tamil", "telugu": "telugu", "marathi": "marathi",
    "gujarati": "gujarati", "bhojpuri": "bhojpuri", "haryanvi": "haryanvi", "kpop": "k-pop",
}

# Every mood: emoji, YouTube searches ({c} = language word), energy the audio must have,
# and how songs should be blended ("energetic" = beat-matched blends, "calm" = soft fades).
#   energy: high | low | any      key: major | minor | None      vocal: female | None
MOODS = {
    "party":       {"label": "Party", "emoji": "🎉", "energy": "high", "style": "energetic",
                    "q": ["new {c} party songs 2026", "{c} club hits latest", "{c} dance party songs"]},
    "dance":       {"label": "Dance", "emoji": "💃", "energy": "high", "style": "energetic",
                    "q": ["{c} dance songs 2026", "latest {c} dance hits official video"]},
    "romantic":    {"label": "Romantic", "emoji": "❤️", "energy": "low", "style": "calm",
                    "q": ["new romantic {c} songs 2026", "{c} love songs latest", "{c} romantic hits official video"]},
    "sad":         {"label": "Sad", "emoji": "😢", "energy": "low", "style": "calm", "key": "minor",
                    "q": ["new sad {c} songs 2026", "{c} sad songs heart touching", "{c} emotional songs latest"]},
    "breakup":     {"label": "Breakup", "emoji": "💔", "energy": "any", "style": "calm",
                    "q": ["{c} breakup songs latest", "{c} bewafa songs 2026"]},
    "happy":       {"label": "Happy", "emoji": "😊", "energy": "any", "style": "energetic", "key": "major",
                    "q": ["happy {c} songs latest", "feel good {c} songs 2026", "{c} cheerful songs"]},
    "chill":       {"label": "Chill", "emoji": "😌", "energy": "low", "style": "calm",
                    "q": ["chill {c} songs latest", "{c} relaxing songs 2026", "{c} soft songs"]},
    "morning":     {"label": "Morning", "emoji": "🌅", "energy": "low", "style": "calm", "key": "major",
                    "q": ["{c} morning songs fresh", "good morning {c} songs positive", "{c} soothing morning songs"]},
    "workout":     {"label": "Workout / Gym", "emoji": "💪", "energy": "high", "style": "energetic", "min_bpm": 115,
                    "q": ["{c} workout songs 2026", "{c} gym motivation songs", "high energy {c} songs"]},
    "motivation":  {"label": "Motivational", "emoji": "🔥", "energy": "any", "style": "energetic",
                    "q": ["{c} motivational songs latest", "{c} inspirational songs 2026"]},
    "roadtrip":    {"label": "Road trip", "emoji": "🚗", "energy": "any", "style": "energetic",
                    "q": ["{c} road trip songs latest", "{c} travel songs 2026", "{c} long drive songs"]},
    "nightdrive":  {"label": "Night drive", "emoji": "🌃", "energy": "any", "style": "calm",
                    "q": ["{c} night drive songs", "{c} late night songs latest"]},
    "genz":        {"label": "GenZ / Reels viral", "emoji": "⚡", "energy": "any", "style": "energetic",
                    "q": ["trending {c} reels songs 2026", "viral {c} instagram songs this month", "{c} gen z songs trending"]},
    "female":      {"label": "Girl songs (female vocals)", "emoji": "👩‍🎤", "energy": "any", "style": "energetic", "vocal": "female",
                    "q": ["new {c} songs female singer 2026", "{c} female version songs latest", "{c} songs by female singers"]},
    "wedding":     {"label": "Wedding / Sangeet", "emoji": "💍", "energy": "high", "style": "energetic",
                    "q": ["{c} wedding dance songs latest", "{c} sangeet songs 2026", "{c} shaadi songs"]},
    "devotional":  {"label": "Devotional", "emoji": "🙏", "energy": "low", "style": "calm",
                    "q": ["{c} devotional songs latest", "{c} bhakti songs 2026"]},
    "retro":       {"label": "Retro / 90s", "emoji": "📼", "energy": "any", "style": "energetic",
                    "q": ["{c} 90s hit songs", "old {c} superhit songs", "{c} retro songs"]},
    "lofi":        {"label": "Lo-fi", "emoji": "🎧", "energy": "low", "style": "calm",
                    "q": ["{c} lofi songs", "{c} lofi chill"]},
    "sufi":        {"label": "Sufi", "emoji": "✨", "energy": "any", "style": "calm",
                    "q": ["{c} sufi songs latest", "sufi {c} songs 2026"]},
    "bhangra":     {"label": "Bhangra", "emoji": "🥁", "energy": "high", "style": "energetic",
                    "q": ["bhangra songs latest", "punjabi bhangra hits 2026"]},
    "monsoon":     {"label": "Monsoon / Rain", "emoji": "🌧️", "energy": "low", "style": "calm",
                    "q": ["{c} rain songs", "{c} baarish songs latest"]},
}


def mood_info(m):
    """Known mood, or a custom one typed by the user (searched as-is, no audio filter)."""
    if m in MOODS:
        return MOODS[m]
    return {"label": m.title(), "emoji": "🎵", "energy": "any", "style": "energetic",
            "q": ["{c} " + m + " songs latest", m + " {c} songs 2026"]}


def mood_queries(category, mood):
    c = CATEGORY_WORDS.get(category, category)
    return [q.replace("{c}", c).replace("  ", " ").strip() for q in mood_info(mood)["q"]]


def energy_prior(m):
    e = mood_info(m)["energy"]
    return "party" if e == "high" else ("romantic" if e == "low" else None)


def fits_mood(t, m, strict=True):
    """Does an analysed song fit mood m? (energy, tempo, key, female vocals)"""
    info = mood_info(m)
    e = info["energy"]
    if e == "high" and t["mood"] == "romantic":
        return False
    if e == "low" and t["mood"] == "party":
        return False
    if strict and e != "any" and t["mood"] == "either":
        return False
    if info.get("min_bpm") and t["bpm"] < info["min_bpm"]:
        return False
    if info.get("vocal") == "female" and t.get("vocal") == "male":
        return False
    if strict and info.get("key") and not t["key"].endswith(info["key"]):
        return False
    return True


def yt_opts(**extra):
    """Common yt-dlp options. YouTube needs a JavaScript engine since late 2025:
    the phone app ships QuickJS (path in DJMIXER_QJS); on the PC we use whatever is installed."""
    home = os.environ.get("DJMIXER_HOME")
    o = {"quiet": True, "no_warnings": True, "no_color": True,
         **({"cachedir": os.path.join(home, "output", "ytdlp-cache")} if home else {}),
         "socket_timeout": 30, "retries": 3, "fragment_retries": 3,     # never wait forever on a stalled connection
         "extractor_retries": 2}
    rt = {}
    qjs = os.environ.get("DJMIXER_QJS")
    if qjs and os.path.exists(qjs):
        rt["quickjs"] = {"path": qjs}
    for name in ("deno", "node", "qjs"):
        p = shutil.which(name)
        if p:
            rt["quickjs" if name == "qjs" else name] = {"path": p}
    if rt:
        o["js_runtimes"] = rt
    o.update(extra)
    return o


def _yt_dlp():
    try:
        import yt_dlp  # noqa
        return yt_dlp
    except ImportError:
        raise RuntimeError("yt-dlp is not installed. Run: pip install -U yt-dlp")


_JUNK = re.compile(r"jukebox|non[ -]?stop|mashup|playlist|\btop \d+|full album|\bhours?\b|"
                   r"\blofi\b|lo-fi|slowed|reverb|8d audio|lyrics? video|\blyrical\b|status|"
                   r"ringtone|whatsapp|karaoke|instrumental|cover\b|reaction|shorts|#short|"
                   r"teaser|trailer|making of|behind the scenes|bgm|piano|flute|guitar version", re.I)
# spam uploads that stuff titles with keywords instead of a song name
_SPAM = re.compile(r"^\s*new (hindi |punjabi |bollywood )?songs? 20\d\d|new hindi song\s*\||"
                   r"latest hindi song\s*\||\|\s*new song\s*$|trending songs? 20\d\d|"
                   r"viral songs?|best of 20\d\d|romantic songs? 20\d\d", re.I)
OFFICIAL = re.compile(r"t-series|tseries|sony music|zee music|saregama|tips (official|music|films)|\byrf\b|"
                      r"yash raj|times music|speed records|white hill|desi melodies|geet mp3|saga music|"
                      r"jass records|brown studios|humble music|rehaan records|universal music|warner music|"
                      r"venus|shemaroo|eros now|vyrl|jjust music|big bang music|panorama music|aditya music|"
                      r"lahari|think music|junglee|dharma|excel|red chillies|amazon music|\bvevo\b|"
                      r"records\b|official\b|- topic$", re.I)

# YouTube search filter: uploaded this month (keeps results fresh = actually trending now)
_THIS_MONTH = "EgIIBA%3D%3D"


def _flat(ydl, url):
    try:
        return ydl.extract_info(url, download=False).get("entries") or []
    except Exception:
        return []


def search_trending(query, count=6, log=print, mood="party", queries=None, recent=True):
    """Ranked list of real, recent, popular songs: [{'title','url','views','channel','score','id'}]."""
    from urllib.parse import quote_plus
    yt_dlp = _yt_dlp()
    queries = queries or mood_queries(query, mood)
    opts = yt_opts(extract_flat=True, skip_download=True, playlistend=40)
    pool = {}
    with yt_dlp.YoutubeDL(opts) as ydl:
        for q in queries:
            log(f"Searching YouTube: '{q}'")
            entries = _flat(ydl, f"https://www.youtube.com/results?search_query={quote_plus(q)}&sp={_THIS_MONTH}") if recent else []
            entries += _flat(ydl, f"ytsearch30:{q}")
            for e in entries:
                vid, title = e.get("id"), (e.get("title") or "")
                if not vid or vid in pool:
                    continue
                dur = e.get("duration") or 0
                if dur and (dur < 100 or dur > 480):
                    continue
                junk = _JUNK.search(title)
                if junk and mood == "lofi" and re.search(r"lo-?fi|slowed|reverb", junk.group(0), re.I):
                    junk = None
                if junk or _SPAM.search(title):
                    continue
                chan = e.get("channel") or e.get("uploader") or ""
                views = e.get("view_count") or 0
                official = bool(OFFICIAL.search(chan)) or bool(e.get("channel_is_verified"))
                if not official and views < 300_000:
                    continue                      # unknown uploader with few views = not trending
                score = np.log10(views + 10) + (1.5 if official else 0)
                pool[vid] = {"id": vid, "title": title, "url": f"https://www.youtube.com/watch?v={vid}",
                             "views": views, "channel": chan, "score": float(score)}
    # same song uploaded twice (e.g. video + audio): keep the more popular one
    ranked, seen = [], set()
    for p in sorted(pool.values(), key=lambda p: -p["score"]):
        name = re.split(r"[|(\[-]", p["title"])[0].strip().lower()
        name = re.sub(r"\W+", "", name)[:30]
        if name in seen:
            continue
        seen.add(name)
        ranked.append(p)
    for i, p in enumerate(ranked[:count]):
        v = f"{p['views'] / 1e6:.1f}M views" if p["views"] else "views n/a"
        log(f"  #{i + 1} {p['title'][:60]}  [{p['channel'][:22]}, {v}]")
    return ranked[:count]


def expand_playlists(items, log=print):
    """A pasted YouTube playlist link becomes its individual songs."""
    out = []
    for it in items:
        if it.startswith("http") and "list=" in it and "watch?v=" not in it:
            yt_dlp = _yt_dlp()
            with yt_dlp.YoutubeDL(yt_opts(extract_flat=True, playlistend=25)) as ydl:
                ents = _flat(ydl, it)
            log(f"Playlist: {len(ents)} songs")
            out += [f"https://www.youtube.com/watch?v={e['id']}" for e in ents if e.get("id")]
        else:
            out.append(it)
    return out


def download_audio(url, workdir, log=print, keep_dir=None):
    """Download best audio from YouTube (or any yt-dlp site) -> 44.1k stereo WAV. Returns (path, title)."""
    yt_dlp = _yt_dlp()
    uid = uuid.uuid4().hex[:8]
    tmpl = os.path.join(workdir, f"{uid}.%(ext)s")
    attempts = [
        # 1) YouTube's VR app route: no JavaScript puzzle to solve, so seconds instead of minutes.
        #    It sometimes only offers format 18 (360p mp4 with AAC audio): still fine for a mix.
        {"format": "bestaudio[ext=m4a]/bestaudio/18/best",
         "extractor_args": {"youtube": {"player_client": ["android_vr"]}}},
        # 2) normal route (needs the JS engine: QuickJS on the phone, Deno/Node on the PC)
        {"format": "bestaudio[ext=m4a]/bestaudio/best" if media.ON_ANDROID else "bestaudio/best"},
        # YouTube sometimes answers 403 Forbidden: retry with other formats / player clients
        {"format": "bestaudio[ext=m4a]/bestaudio/best",
         "extractor_args": {"youtube": {"player_client": ["android", "web"]}}},
        {"format": "18/best", "extractor_args": {"youtube": {"player_client": ["tv", "ios"]}}},
    ]
    last_err = None
    seen = {"p": -1}

    def hook(d):
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if tot:
                p = int(d.get("downloaded_bytes", 0) * 100 / tot) // 25 * 25
                if p > seen["p"] and p < 100:
                    seen["p"] = p
                    log(f"    {p}% of {tot / 1e6:.1f} MB")
    for extra in attempts:
        extra = {**extra, "progress_hooks": [hook]}
        opts = yt_opts(outtmpl=tmpl, noplaylist=True, **extra)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                raw = ydl.prepare_filename(info)
            if not os.path.exists(raw):
                cands = [f for f in os.listdir(workdir) if f.startswith(uid)]
                if not cands:
                    raise RuntimeError("download produced no file")
                raw = os.path.join(workdir, cands[0])
            wav = to_wav(raw, workdir)       # always 44.1 kHz stereo
            if keep_dir:                     # DJ Brain library: keep the small original file
                os.makedirs(keep_dir, exist_ok=True)
                dst = os.path.join(keep_dir, f"{info.get('id', uid)}{os.path.splitext(raw)[1]}")
                shutil.move(raw, dst)
                download_audio.last_info = {"id": info.get("id"), "title": info.get("title", url),
                                            "channel": info.get("channel") or info.get("uploader") or "",
                                            "views": info.get("view_count") or 0, "file": dst}
            else:
                os.remove(raw)
            return wav, info.get("title", url)
        except Exception as e:
            last_err = re.sub(r"\x1b\[[0-9;]*m", "", str(e))
            for f in os.listdir(workdir):
                if f.startswith(uid):
                    try: os.remove(os.path.join(workdir, f))
                    except OSError: pass
            log(f"  that way didn't work ({re.sub(chr(27) + r'\[[0-9;]*m', '', str(e))[:90]}), trying another way...")
    raise RuntimeError(last_err)


def to_wav(path, workdir):
    """Convert any local audio file to 44.1k stereo WAV (FFmpeg on PC, Android's decoder on the phone)."""
    return media.decode(path, workdir)


def with_timeout(fn, seconds, *a, **kw):
    """Run fn in a helper thread; if it takes longer than `seconds`, give up on it (returns None)."""
    import threading
    box = {}

    def run():
        try:
            box["v"] = fn(*a, **kw)
        except Exception as e:
            box["e"] = e
    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(seconds)
    if th.is_alive():
        raise TimeoutError(f"took longer than {seconds // 60} min" if seconds >= 60 else f"took longer than {seconds} s")
    if "e" in box:
        raise box["e"]
    return box.get("v")


SONG_TIMEOUT = int(os.environ.get("DJMIXER_SONG_TIMEOUT", "240"))


def gather_sources(items, workdir, log=print):
    """items: list of URLs or local file paths. Returns list of {'path','title','source'}."""
    tracks = []
    for it in items:
        it = it.strip()
        if not it:
            continue
        try:
            if os.path.isfile(it):
                log(f"Loading file: {os.path.basename(it)}")
                tracks.append({"path": to_wav(it, workdir),
                               "title": os.path.splitext(os.path.basename(it))[0],
                               "source": it})
            else:
                log(f"Downloading: {it}")
                p, t = with_timeout(download_audio, SONG_TIMEOUT, it, workdir, log)
                log(f"  got: {t}")
                tracks.append({"path": p, "title": t, "source": it})
        except Exception as e:  # keep going with the rest
            msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "")
            log(f"  !! skipped ({msg[:160]})")
    return tracks


# --------------------------------------------------------------------------
# 2. ANALYSIS
# --------------------------------------------------------------------------
_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Camelot numbers indexed by tonic pitch class
CAM_MAJ = [8, 3, 10, 5, 12, 7, 2, 9, 4, 11, 6, 1]   # B
CAM_MIN = [5, 12, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10]   # A


def detect_key(y):
    chroma = librosa.feature.chroma_cqt(y=y, sr=ASR).mean(axis=1)
    best = (-2, 0, "maj")
    for i in range(12):
        for prof, mode in ((_MAJ, "maj"), (_MIN, "min")):
            r = np.corrcoef(chroma, np.roll(prof, i))[0, 1]
            if r > best[0]:
                best = (r, i, mode)
    _, tonic, mode = best
    if mode == "maj":
        return f"{NOTES[tonic]} major", f"{CAM_MAJ[tonic]}B"
    return f"{NOTES[tonic]} minor", f"{CAM_MIN[tonic]}A"


PARTY_WORDS = re.compile(r"party|dance|\bdj\b|remix|club|bhangra|nach|naach|thumka|daaru|\bbass\b|"
                         r"\bitem\b|jhoom|lit\b|banger|groove|desi beat|disco", re.I)
LOVE_WORDS = re.compile(r"\blove\b|romantic|ishq|pyaar|pyar|mohabbat|sanam|dil\b|tum\b|tera\b|tere\b|"
                        r"jaana|jaan\b|unplugged|acoustic|sad\b|ballad|wafa|yaad|baarish|heart", re.I)


def classify_mood(y, raw_bpm, title, S, prior=None):
    """Score > 0 = party, < 0 = romantic. Returns (label, score).
    Uses: how drum-heavy, how much bass, how steady/strong the pulse is, tempo, title words,
    and which mood the song was searched for (prior)."""
    Sr = S[: (S.shape[0] // 2) * 2].reshape(-1, 2, S.shape[1]).mean(axis=1)
    Sr = Sr[:, : (Sr.shape[1] // 4) * 4].reshape(Sr.shape[0], -1, 4).mean(axis=2)
    H, P = librosa.decompose.hpss(Sr, kernel_size=31)
    perc = float(P.sum() / (H.sum() + P.sum() + 1e-9))
    freqs = librosa.fft_frequencies(sr=ASR, n_fft=2048)
    pw = S ** 2
    bass = float(pw[freqs < 150].sum() / (pw.sum() + 1e-9))
    env = librosa.onset.onset_strength(S=librosa.amplitude_to_db(S), sr=ASR)
    bpm = raw_bpm
    while bpm < 70: bpm *= 2
    while bpm > 180: bpm /= 2
    ac = librosa.autocorrelate(env - env.mean())
    lag = int(round(60 / bpm * ASR / 512))
    pulse = float(ac[lag] / (ac[0] + 1e-9)) if 0 < lag < len(ac) else 0.0
    score = 0.0
    score += np.clip((perc - 0.30) * 10, -1.2, 1.2)
    score += np.clip((pulse - 0.30) * 5, -1.0, 1.0)
    score += np.clip((bass - 0.30) * 6, -0.8, 0.8)
    score += 1.0 if bpm >= 118 else (-1.0 if bpm <= 98 else 0)
    if PARTY_WORDS.search(title): score += 1.5
    if LOVE_WORDS.search(title): score -= 1.2
    if prior == "party": score += 0.6
    elif prior == "romantic": score -= 0.6
    label = "party" if score > 0.6 else ("romantic" if score < -0.6 else "either")
    cent = librosa.feature.spectral_centroid(S=S, sr=ASR)
    classify_mood.last = {"perc": round(perc, 3), "pulse": round(pulse, 3), "bass": round(bass, 3),
                          "bright": round(float(np.mean(cent)), 1), "tempo": round(bpm, 1)}
    return label, round(float(score), 2)


def refine_grid(y, bpm, span=0.05):
    """Exact beat grid like DJ software: finds tempo to 0.005 BPM and the beat phase.
    Returns (bpm, time of first beat)."""
    hop = 256
    # kick-weighted onsets: hi-hats sit between the beats, kicks sit ON them
    M = librosa.feature.melspectrogram(y=y, sr=ASR, hop_length=hop, n_mels=64, fmax=8000)
    D = librosa.power_to_db(M)
    full = np.maximum(0, np.diff(D, axis=1)).mean(axis=0)
    low = np.maximum(0, np.diff(D[:6], axis=1)).mean(axis=0)      # ~0-150 Hz
    env = 2.0 * low / (low.mean() + 1e-9) + full / (full.mean() + 1e-9)
    env = np.r_[0, env]
    t = np.arange(len(env)) * hop / ASR

    def search(cands):
        best = (-1.0, bpm, 0.0)
        for b in cands:
            p = 60.0 / b
            z = np.sum(env * np.exp(-2j * np.pi * t / p))
            if abs(z) > best[0]:
                best = (abs(z), b, ((-np.angle(z)) % (2 * np.pi)) / (2 * np.pi) * p)
        return best
    _, b, ph = search(np.arange(bpm * (1 - span), bpm * (1 + span), 0.05))
    _, b, ph = search(np.arange(b - 0.06, b + 0.06, 0.005))
    return float(b), float(ph)


def find_downbeat(S, beats):
    """Which beat (0-3) is the '1' of each bar: the strongest kick and the chord changes land there."""
    hop = 512
    freqs = librosa.fft_frequencies(sr=ASR, n_fft=2048)
    bass = S[freqs < 150].sum(axis=0)
    bass_on = np.maximum(0, np.diff(bass, prepend=bass[0]))
    chroma = librosa.feature.chroma_stft(S=S ** 2, sr=ASR)
    fr = np.clip(librosa.time_to_frames(beats, sr=ASR, hop_length=hop), 0, S.shape[1] - 1)
    w = max(1, int(0.06 * ASR / hop))
    kick = np.array([bass_on[max(0, f - 1):f + w].max() for f in fr])
    # chroma averaged over each whole beat, so a chord change shows up ON the beat it starts
    c = np.stack([chroma[:, fr[k]:fr[k + 1]].mean(axis=1) if fr[k + 1] > fr[k] else chroma[:, fr[k]]
                  for k in range(len(fr) - 1)] + [chroma[:, fr[-1]]], axis=1)
    nov = np.r_[0, np.linalg.norm(np.diff(c, axis=1), axis=0)]
    kick = kick / (kick.mean() + 1e-9)
    nov = nov / (nov.mean() + 1e-9)
    scores = [kick[p::4].mean() + 1.0 * nov[p::4].mean() if len(kick[p::4]) else 0 for p in range(4)]
    return int(np.argmax(scores))


def detect_sections(F, beats, phase, beat_rms, chorus_i, dur):
    """Split a song into parts on bar lines and name them Intro / Verse / Chorus / Bridge / Outro."""
    nb = len(beats)
    if nb < 48:
        return [{"label": "Full song", "start": 0.0, "end": round(dur, 2)}]
    SSM = F @ F.T
    K = 16
    h = K // 2
    kern = np.kron(np.array([[1, -1], [-1, 1]]), np.ones((h, h))) * np.outer(np.hanning(K), np.hanning(K))
    nov = np.zeros(nb)
    for i in range(h, nb - h):
        nov[i] = np.sum(SSM[i - h:i + h, i - h:i + h] * kern)
    lr = np.convolve(beat_rms, np.ones(4) / 4, mode="same")
    jump = np.abs(np.r_[np.zeros(4), lr[4:] - lr[:-4]])
    score = nov / (np.abs(nov).max() + 1e-9) + 0.6 * jump / (jump.max() + 1e-9)
    bars = [i for i in range(phase, nb, 4)]
    thr = score[bars].mean() + 0.4 * score[bars].std()
    bounds = []
    for i in sorted(bars, key=lambda i: -score[i]):
        if score[i] < thr:
            break
        if all(abs(i - b) >= 16 for b in bounds) and 8 <= i <= nb - 8:
            bounds.append(i)
    # every place the chorus comes back, and how long it stays the same = chorus length
    W = 16
    occ = [chorus_i]
    if chorus_i + W <= nb:
        sc = []
        for j in bars:
            if j + W <= nb and abs(j - chorus_i) >= 32:
                sc.append((float(SSM[chorus_i:chorus_i + W, j:j + W].diagonal().mean()), j))
        for v, j in sorted(sc, reverse=True):
            if v < 0.6:
                break
            if all(abs(j - o) >= 32 for o in occ):
                occ.append(j)
    occ.sort()

    def run_len(o1, o2):                         # how many beats two places stay alike
        blk = lambda L: float(SSM[o1 + L:o1 + L + 16, o2 + L:o2 + L + 16].diagonal().mean())
        if o2 + 16 > nb:
            return 0
        ref = blk(0)
        L = 0
        while o2 + L + 16 <= nb and o1 + L + 16 <= o2 and blk(L) > max(0.6, 0.85 * ref):
            L += 16
        return L
    Lc = max([16] + [run_len(occ[0], o) for o in occ[1:]])
    spans = sorted((o, min(nb, o + Lc)) for o in occ)
    chorus_spans = []
    for o, e in spans:                           # a repeat inside a chorus is the same chorus
        if chorus_spans and o < chorus_spans[-1][1] - 4:
            continue                             # repeat inside this chorus: same chorus
        if chorus_spans and o <= chorus_spans[-1][1] + 4:
            chorus_spans[-1] = (chorus_spans[-1][0], max(chorus_spans[-1][1], e))
        else:
            chorus_spans.append((o, e))
    bounds = [b for b in bounds if not any(o + 4 <= b < e - 4 for o, e in chorus_spans)]
    for o, e in chorus_spans:                    # chorus edges are always boundaries
        for must in (o, e):
            if 0 < must < nb:
                bounds = [b for b in bounds if abs(b - must) >= 8] + [must]
    bounds = sorted(set([0] + bounds + [nb]))
    segs = [(bounds[k], bounds[k + 1]) for k in range(len(bounds) - 1) if bounds[k + 1] - bounds[k] >= 4]
    prof = [F[a:b].mean(axis=0) for a, b in segs]
    prof = [p / (np.linalg.norm(p) + 1e-9) for p in prof]
    loud = [float(beat_rms[a:b].mean()) for a, b in segs]
    ci = next((k for k, (a, b) in enumerate(segs) if a <= chorus_i < b), 0)
    labels = [None] * len(segs)
    for k, (a, b) in enumerate(segs):
        if any(o <= a < e for o, e in chorus_spans):
            labels[k] = "Chorus"
    if labels[0] is None and loud[0] < 0.85 * np.median(loud):
        labels[0] = "Intro"
    if labels[-1] is None and beats[min(segs[-1][0], nb - 1)] > 0.75 * dur:
        labels[-1] = "Outro"
    rest = [k for k in range(len(segs)) if labels[k] is None]
    if rest:                                      # biggest group of look-alike parts = verses
        groups = []
        for k in rest:
            for g in groups:
                if float(prof[k] @ prof[g[0]]) > 0.8:
                    g.append(k)
                    break
            else:
                groups.append([k])
        groups.sort(key=len, reverse=True)
        for k in groups[0]:
            labels[k] = "Verse"
        for g in groups[1:]:
            for k in g:
                nxt = labels[k + 1] if k + 1 < len(segs) else None
                labels[k] = "Pre-chorus" if (nxt == "Chorus" and segs[k][1] - segs[k][0] <= 16) else "Bridge"
    med = float(np.median(loud))
    k = 0
    while k < len(segs) and labels[k] != "Chorus" and loud[k] < 0.85 * med and beats[min(segs[k][0], nb - 1)] < 40:
        labels[k] = "Intro"                       # quiet opening parts = one intro
        k += 1
    merged = []                                   # glue neighbours with the same name
    for (a, b), lab in zip(segs, labels):
        if merged and merged[-1][2] == lab:
            merged[-1][1] = b
        else:
            merged.append([a, b, lab])
    segs = [(a, b) for a, b, _ in merged]
    labels = [lab for _, _, lab in merged]
    count, out = {}, []
    for k, (a, b) in enumerate(segs):
        lab = labels[k]
        count[lab] = count.get(lab, 0) + 1
        name = lab if lab in ("Intro", "Outro") else f"{lab} {count[lab]}"
        st = 0.0 if a == 0 else float(beats[a])
        en = float(dur) if b >= nb else float(beats[b])
        out.append({"label": name, "start": round(st, 2), "end": round(en, 2)})
    return out


def waveform_peaks(y, n=600):
    m = len(y) // n
    if m < 1:
        return [0.0] * n
    pk = np.abs(y[:m * n]).reshape(n, m).max(axis=1)
    return [round(float(v), 3) for v in pk / (pk.max() + 1e-9)]


def detect_vocal(y, start, length=20.0):
    """Rough singer check on the chorus: 'female' / 'male' / 'unclear' from the voice pitch."""
    a = int(start * ASR)
    seg = y[a:a + int(length * ASR)]
    if len(seg) < ASR * 5:
        return "unclear"
    H = librosa.effects.harmonic(seg, margin=3)
    f0, voiced, _ = librosa.pyin(H, fmin=80, fmax=900, sr=ASR, frame_length=2048)
    f0 = f0[voiced & ~np.isnan(f0)]
    if len(f0) < 30:
        return "unclear"
    med = float(np.median(f0))
    return "female" if med >= 235 else ("male" if med <= 185 else "unclear")


def analyse(track, seg_beats=128, log=print, mood="party", want_vocal=False):
    """Adds bpm, beats, key, camelot, energy, mood and chosen section to the track dict."""
    y, _ = librosa.load(track["path"], sr=ASR, mono=True)
    dur = len(y) / ASR
    tempo, beats = librosa.beat.beat_track(y=y, sr=ASR, units="time")
    bpm = raw_bpm = float(np.atleast_1d(tempo)[0])
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=512))
    track["mood"], track["mood_score"] = classify_mood(y, raw_bpm, track.get("title", ""), S,
                                                       track.get("prior"))
    # fold tempo into the range that suits the mood (beat grid follows)
    track["feat"] = dict(getattr(classify_mood, "last", {}))
    pr = energy_prior(mood) if mood != "all" else None
    fold = pr or ("romantic" if track["mood"] == "romantic" else "party")
    lo, hi = (88, 176) if fold == "party" else (60, 120)
    while bpm < lo and len(beats) > 4:
        bpm *= 2
        mids = (beats[:-1] + beats[1:]) / 2
        beats = np.sort(np.concatenate([beats, mids]))
    while bpm >= hi and len(beats) > 8:
        bpm /= 2
        beats = beats[::2]
    # exact beat grid: constant tempo + phase, like Rekordbox / Serato
    bpm, first = refine_grid(y, bpm)
    period = 60.0 / bpm
    beats = np.arange(first, dur - period, period)
    key, cam = detect_key(y)
    track["grid_first"], track["grid_bpm"] = float(first), float(bpm)
    phase = find_downbeat(S, beats)          # the "1" of the bar

    # ---- chorus / hook = the phrase that REPEATS most (and is loud), not the outro ----
    hop = 512
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    fr = np.clip(librosa.time_to_frames(beats, sr=ASR, hop_length=hop), 0, S.shape[1] - 1)
    beat_rms = rms[fr] if len(fr) else np.array([0.0])
    chroma = librosa.feature.chroma_stft(S=S ** 2, sr=ASR)
    mfcc = librosa.feature.mfcc(S=librosa.power_to_db(librosa.feature.melspectrogram(S=S ** 2, sr=ASR)), n_mfcc=13)
    edges = np.r_[fr, S.shape[1]]
    F = np.stack([np.r_[chroma[:, edges[k]:max(edges[k] + 1, edges[k + 1])].mean(axis=1),
                        0.5 * mfcc[1:, edges[k]:max(edges[k] + 1, edges[k + 1])].mean(axis=1) / 50]
                  for k in range(len(fr))])
    F = F - F.mean(axis=0)
    F /= (np.linalg.norm(F, axis=1, keepdims=True) + 1e-9)
    SSM = F @ F.T

    n = min(seg_beats, max(32, (len(beats) - 8) // 16 * 16))
    lead = 32 if len(beats) > n + 48 else 16
    W = 32 if len(beats) > 160 else 16
    cands = [i for i in range(phase, len(beats) - max(n, W), 16)
             if i - lead >= 0 and beats[i] >= 15 and beats[i] <= dur * 0.72]
    if not cands:
        cands = [i for i in range(phase, max(phase + 1, len(beats) - 32), 16)] or [phase]
        lead = 0 if cands[0] < 16 else min(lead, cands[0])
    rep, loud = [], []
    for i in cands:
        sims = [SSM[i:i + W, j:j + W].diagonal().mean()
                for j in range(0, len(beats) - W, 4) if abs(j - i) >= W]
        sims = sorted(sims)[-2:] if sims else [0]
        rep.append(float(np.mean(sims)))
        loud.append(float(beat_rms[i:i + n].mean()))
    rep, loud = np.array(rep), np.array(loud)
    z = lambda v: (v - v.mean()) / (v.std() + 1e-9)
    pos = np.array(cands, float) / max(1, len(beats))
    # repeats most + loud; on a tie prefer the FIRST chorus
    total = (0.6 * z(rep) + 0.4 * z(loud) - 0.8 * pos) if len(cands) > 1 else np.zeros(1)
    best_i = cands[int(np.argmax(total))]
    start_i = best_i - lead
    end_i = min(best_i + n, len(beats) - 1)
    end_i = start_i + (end_i - start_i) // 4 * 4          # end on a bar line
    nbeats = end_i - start_i

    # ---- re-measure the beat grid on just the part we will play (handles tempo drift) ----
    s0 = max(0.0, beats[start_i] - 1.0)
    s1 = min(dur, beats[end_i] + 1.0)
    lb, lf = refine_grid(y[int(s0 * ASR):int(s1 * ASR)], bpm, span=0.015)
    lp = 60.0 / lb
    k = np.round((beats[start_i] - s0 - lf) / lp)
    seg_start = s0 + lf + k * lp                            # snapped onto the local grid
    hook_t = seg_start + lead * lp
    track["sections"] = detect_sections(F, beats, phase, beat_rms, best_i, dur)
    track["peaks"] = waveform_peaks(y)
    track["vocal"] = detect_vocal(y, hook_t) if want_vocal else "unknown"
    track.update({
        "bpm": round(lb, 3), "key": key, "camelot": cam, "duration": round(dur, 1),
        "energy": float(beat_rms.mean()), "seg_start": round(float(seg_start), 3),
        "seg_end": round(float(seg_start + nbeats * lp), 3), "seg_beats": int(nbeats),
        "lead_beats": int(lead), "hook": round(float(hook_t), 2),
    })
    log(f"  {track['title'][:44]:44s} {lb:7.2f} BPM  {cam:>3}  {track['mood']:8s} chorus @ {fmt(hook_t)}")
    return track


def fmt(t):
    return f"{int(t // 60)}:{int(t % 60):02d}"


# --------------------------------------------------------------------------
# 3. PLANNING
# --------------------------------------------------------------------------
def camelot_dist(a, b):
    na, la = int(a[:-1]), a[-1]
    nb, lb = int(b[:-1]), b[-1]
    d = min((na - nb) % 12, (nb - na) % 12)
    if la == lb:
        return d                      # same letter: 0 perfect, 1 = adjacent (great)
    return d + 1 if d else 1          # relative major/minor (8A<->8B) is also fine


def bpm_ratio(a, b):
    return abs(a - b) / max(a, b)


def plan_order(tracks, mood="party"):
    """Greedy harmonic + tempo ordering, starting from the calmest song and building energy."""
    if len(tracks) <= 2:
        return sorted(tracks, key=lambda t: t["bpm"])
    left = tracks[:]
    cur = min(left, key=lambda t: (t["bpm"], t["energy"]))
    order = [cur]
    left.remove(cur)
    while left:
        def cost(t):
            c = bpm_ratio(cur["bpm"], t["bpm"]) * 40          # tempo jump
            c += camelot_dist(cur["camelot"], t["camelot"]) * (2.0 if mood == "romantic" else 1.4)
            if mood == "party":
                c += 2 if t["bpm"] < cur["bpm"] - 3 else 0  # party: keep building up
            return c
        nxt = min(left, key=cost)
        order.append(nxt)
        left.remove(nxt)
        cur = nxt
    return order


def style_of(t):
    w = t.get("want")
    if w and w != "all":
        return mood_info(w)["style"]
    return "calm" if t.get("mood") == "romantic" else "energetic"


def _rules(style):
    return (0.12, "blend", "echo") if style == "energetic" else (0.08, "soft", "fade")


def build_plan(order, mood=None):
    """Decide how each song comes in.
    energetic moods: 'blend' = beat-matched with bass swap (pitch-ride), else 'echo' out + drop in
    calm moods:      'soft'  = beat-matched slow crossfade, else 'fade' (12 s, no beat-match)
    where the mood changes between songs: gentle (soft or fade).
    """
    plan = []
    for i, t in enumerate(order):
        prev = order[i - 1] if i else None
        max_gap, beat_mode, other_mode = _rules(style_of(t))
        if prev is not None and (style_of(prev) != style_of(t) or prev.get("want") != t.get("want")) \
                and style_of(prev) != style_of(t):
            max_gap, beat_mode, other_mode = 0.06, "soft", "fade"
        matched = prev is not None and bpm_ratio(prev["bpm"], t["bpm"]) <= max_gap
        mode = "intro" if i == 0 else (beat_mode if matched else other_mode)
        plan.append(_plan_item(t, prev, mode))
    return plan


def _plan_item(t, prev, mode, xfade=None, start=None, end=None):
    d = camelot_dist(prev["camelot"], t["camelot"]) if prev else 0
    match = "—" if prev is None else ("perfect" if d <= 1 else "ok" if d <= 2 else "clash")
    beatm = mode in ("blend", "soft")
    item = {**t, "transition": mode, "key_match": match, "ramp_beats": 16,
            "target_bpm": round(prev["bpm"] if (beatm and prev) else t["bpm"], 3)}
    if start is not None:                       # manual: user picked the part
        bpm = t["bpm"]
        per = 60.0 / bpm
        # snap the start onto the "1" of a bar on this song's grid
        k = np.round((start - t["seg_start"]) / (4 * per))
        st = t["seg_start"] + k * 4 * per
        while st < 0:
            st += 4 * per                       # stay on the bar grid
        nb = max(16, int(round((end - st) / per / 4)) * 4)
        nb = min(nb, int((t["duration"] - st) / per) // 4 * 4)
        xb = int(xfade or 16)
        item.update({"seg_start": round(float(st), 3), "seg_end": round(float(st + nb * per), 3),
                     "seg_beats": int(nb), "lead_beats": xb if beatm else 0,
                     "hook": round(float(st + (xb if beatm else 0) * per), 2)})
        item["xfade_beats"] = max(4, min(xb, nb // 2))
    else:
        item["xfade_beats"] = max(8, min(32, t.get("lead_beats", 32))) if beatm else 32
    return item


def order_all(tracks):
    """All moods: start romantic, move through in-between songs, finish on party (energy build)."""
    rom = [t for t in tracks if t["mood"] == "romantic"]
    mid = [t for t in tracks if t["mood"] == "either"]
    par = [t for t in tracks if t["mood"] == "party"]
    out = []
    out += plan_order(rom, "romantic") if rom else []
    out += sorted(mid, key=lambda t: t["bpm"])
    out += plan_order(par, "party") if par else []
    return out


def plan_manual(tracks, edits):
    """edits: list (in play order) of {idx, start, end, transition, xfade}. transition 'auto' = let the app decide."""
    chosen = []
    for e in edits:
        t = tracks[int(e["idx"])]
        chosen.append((t, e))
    plan = []
    for i, (t, e) in enumerate(chosen):
        prev = plan[-1] if plan else None
        mode = e.get("transition", "auto")
        if i == 0:
            mode = "intro"
        elif mode == "auto":
            max_gap, bm, om = _rules(style_of(t))
            mode = bm if bpm_ratio(prev["bpm"], t["bpm"]) <= max_gap else om
        item = _plan_item(t, prev, mode, xfade=e.get("xfade", 16),
                          start=float(e.get("start", t["seg_start"])),
                          end=float(e.get("end", t["seg_end"])))
        item["gain_db"] = float(e.get("gain", 0) or 0)
        plan.append(item)
    return plan


def guide_text(plan, mood="party"):
    lines = [f"YOUR {mood} DJ MIX GUIDE", "=" * 60,
             "Words used: '1' = first beat of a bar. A phrase = 4 bars = 16 beats.", ""]
    for i, p in enumerate(plan, 1):
        sp = (p["target_bpm"] / p["bpm"] - 1) * 100
        lines.append(f"{i}. {p['title']}")
        lines.append(f"   Key {p['key']} ({p['camelot']})   BPM {p['bpm']:.2f}   Hook/drop at {fmt(p['hook'])}")
        tr = p["transition"]
        if tr == "intro":
            lines.append(f"   Play from {fmt(p['seg_start'])}. Fade it in over 4 bars.")
        elif tr in ("blend", "soft"):
            prev = plan[i - 2]
            xb = p["xfade_beats"]
            out_at = prev["seg_end"] - xb * 60 / prev["bpm"]
            swap_at = prev["seg_end"] - xb / 2 * 60 / prev["bpm"]
            lines.append(f"   Pitch it to {p['target_bpm']:.2f} BPM ({sp:+.1f}%) so the beats match.")
            lines.append(f"   Set a cue point at {fmt(p['seg_start'])}, on the '1' ({xb} beats before its hook).")
            lines.append(f"   When the previous song hits {fmt(out_at)} (a '1'), press play on this one.")
            if tr == "blend":
                lines.append("   Keep its bass (low EQ) OFF. Slowly raise its volume/treble for 4 bars.")
                lines.append(f"   At {fmt(swap_at)} of the previous song (a '1'), swap the bass: old low EQ off, new on.")
                lines.append("   Then fade the old song's treble out over the next 4 bars.")
            else:
                lines.append(f"   Crossfade slowly over the {xb} beats; roll the old song's treble down as it leaves.")
            lines.append(f"   If the kicks start to 'gallop', nudge the jog wheel. The hook drops at {fmt(p['hook'])} as the old song ends.")
            if abs(sp) > 0.5:
                lines.append("   After the old song is gone, slowly bring the pitch back to 0% over 4 bars.")
        elif tr == "echo":
            lines.append(f"   Tempo jump ({plan[i-2]['target_bpm']:.1f} -> {p['bpm']:.1f} BPM) is too big to blend.")
            lines.append("   Over the old song's last 2 bars, sweep a high-pass filter up and add a 1-beat echo.")
            lines.append(f"   Cue this one at its hook ({fmt(p['hook'])}) and drop it on the next '1'.")
        elif tr == "cut":
            lines.append(f"   Hard cut: cue it at {fmt(p['seg_start'])} and switch to it on the '1' right as the old song ends.")
        else:  # fade
            lines.append(f"   Tempos differ ({plan[i-2]['target_bpm']:.1f} vs {p['bpm']:.1f} BPM): don't beat-match.")
            lines.append(f"   Start it from {fmt(p['seg_start'])} with a slow ~12 second crossfade.")
        lines.append(f"   Key match with previous: {p['key_match']}")
        lines.append("")
    lines.append("Tip: songs whose Camelot codes are the same or 1 step apart (e.g. 8A -> 9A or 8A -> 8B)")
    lines.append("     sound smoothest together.")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 4. RENDER
# --------------------------------------------------------------------------
def _read_segment(path, start, end):
    sr = sf.info(path).samplerate
    y, _ = sf.read(path, start=int(start * sr), stop=int(end * sr), always_2d=True, dtype="float32")
    if sr != SR:
        y = librosa.resample(y.T, orig_sr=sr, target_sr=SR).T.astype(np.float32)
    if y.shape[1] == 1:
        y = np.repeat(y, 2, axis=1)
    return y[:, :2]


def _atempo(y, ratio, workdir):
    """Time-stretch with ffmpeg's atempo (keeps pitch, sounds cleaner than a phase vocoder)."""
    return media.time_stretch(y, ratio, workdir)


def _split(y, fc=180):
    """Split into lows and highs (zero-phase, 4th-order Butterworth shape, done with an FFT)."""
    n = len(y)
    if n == 0:
        return y, y
    L = 1 << int(np.ceil(np.log2(n)))
    f = np.fft.rfftfreq(L, 1.0 / SR)
    H = (1.0 / np.sqrt(1.0 + (f / fc) ** 8)).astype(np.float32)
    low = np.fft.irfft(np.fft.rfft(y, L, axis=0) * H[:, None], L, axis=0)[:n].astype(np.float32)
    return low, y - low


def _loudness_match(y, target_rms=0.12):
    r = np.sqrt(np.mean(y ** 2)) + 1e-9
    return y * min(4.0, target_rms / r)


def _echo_tail(y, beat_len, repeats=4, fb=0.5):
    """Feedback echo of the last beat, for echo-out transitions."""
    src = y[-beat_len:]
    tail = np.zeros((beat_len * repeats, 2), np.float32)
    g = fb
    for k in range(repeats):
        tail[k * beat_len:(k + 1) * beat_len] += src * g
        g *= fb
    _, hi = _split(tail, 300)    # thin echo out, no bass mud
    return hi * np.linspace(1, 0, len(hi))[:, None]


def _onset_env(x):
    return librosa.onset.onset_strength(y=x.mean(axis=1), sr=SR, hop_length=256)


def _best_lag(a, b, maxlag):
    """Frames by which b's beats sit LATER than a's (positive = b is late)."""
    best, bestL = -1.0, 0
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    for L in range(-maxlag, maxlag + 1):
        if L >= 0:
            v = float(np.dot(a[:n - L], b[L:]))
        else:
            v = float(np.dot(a[-L:], b[:n + L]))
        if v > best:
            best, bestL = v, L
    return bestL


def _shift(y, samples):
    """Move a whole segment earlier (samples>0) or later (samples<0)."""
    if samples > 0:
        return y[samples:]
    if samples < 0:
        return np.concatenate([np.zeros((-samples, 2), np.float32), y])
    return y


def beat_lock(A, y, X, beat_len, workdir):
    """Line the incoming song's kicks up with the outgoing song's kicks, like a DJ riding
    the jog wheel / pitch fader: fixes phase offset and slow drift across the overlap."""
    hop = 256
    maxlag = max(1, beat_len // 4 // hop)            # never move more than 1/4 beat
    half = X // 2
    ea = _onset_env(A)
    m = len(ea) // 2
    l1 = _best_lag(ea[:m], _onset_env(y[:half]), maxlag)
    l2 = _best_lag(ea[m:], _onset_env(y[half:X]), maxlag)
    drift = l2 - l1
    note = ""
    if drift and half > 0:
        ratio = 1 + drift * hop / half                # >1 = speed incoming song up a touch
        if abs(ratio - 1) < 0.02:
            y = _atempo(y, ratio, workdir)
            note = f"pitch-fix {(ratio - 1) * 100:+.2f}%, "
            l1 = _best_lag(ea[:m], _onset_env(y[:half]), maxlag)
    y = _shift(y, l1 * hop)
    return y, note + f"nudge {l1 * hop / SR * 1000:+.0f} ms"


def _stretch_piece(src, a, b, r, workdir, margin=4096):
    """Time-stretch src[a:b] by ratio r (>1 = faster) using surrounding audio as context,
    so chunk edges don't click. Returns exactly round((b-a)/r) samples."""
    lo, hi = max(0, a - margin), min(len(src), b + margin)
    out_len = int(round((b - a) / r))
    if abs(r - 1) < 0.002:
        piece = src[a:b]
    else:
        st = _atempo(src[lo:hi], r, workdir)
        off = int(round((a - lo) / r))
        piece = st[off:off + out_len]
    if len(piece) < out_len:
        piece = np.concatenate([piece, np.zeros((out_len - len(piece), 2), np.float32)])
    return piece[:out_len]


def _prepare(p, workdir):
    """Read the song part and apply its tempo map. Returns (audio, beat_len_in, beat_len_out)."""
    src = _read_segment(p["path"], p["seg_start"], p["seg_end"] + 0.2)
    nat = p["bpm"]
    ob = SR * 60.0 / nat                         # samples per beat in the original
    nb = p["seg_beats"]
    r0 = p["target_bpm"] / nat
    pieces = []                                  # (first beat, last beat, ratio)
    if p.get("lock"):
        pieces.append((0, nb, r0))
        out = [_stretch_piece(src, 0, int(round(nb * ob)), r0, workdir)]
        bl = int(round(SR * 60.0 / p["target_bpm"]))
        return np.concatenate(out).astype(np.float32), bl, bl
    if p["transition"] in ("blend", "soft") and abs(r0 - 1) >= 0.002:
        xb, R = p["xfade_beats"], p["ramp_beats"]
        pieces.append((0, xb, r0))
        for k in range(xb, min(nb, xb + R), 2):        # ease back to its own tempo, 2 beats at a time
            frac = (k + 1 - xb) / R
            pieces.append((k, min(k + 2, nb), r0 + (1 - r0) * frac))
        if xb + R < nb:
            pieces.append((xb + R, nb, 1.0))
    else:
        pieces.append((0, nb, r0))
    out = [_stretch_piece(src, int(round(b0 * ob)), int(round(b1 * ob)), r, workdir)
           for b0, b1, r in pieces]
    y = np.concatenate(out).astype(np.float32)
    return y, int(round(SR * 60.0 / p["target_bpm"])), int(round(ob))


def preview(path, start, end, out_mp3):
    """Short clip of one song part, for the editor. Returns the file actually written."""
    return media.preview(path, start, end, out_mp3)


def render(plan, out_mp3, workdir, log=print, opts=None):
    """opts: fade_in_beats (16), fade_out (sec, 6), normalize (True), bitrate ('320k'), format (mp3|wav).
       Each plan item may carry gain_db (volume of that song)."""
    opts = opts or {}
    segs = []
    for p in plan:
        y, bl_in, bl_out = _prepare(p, workdir)
        if opts.get("normalize", True):
            y = _loudness_match(y)
        g = float(p.get("gain_db", 0) or 0)
        if g:
            y = y * (10 ** (g / 20))
        segs.append((y.astype(np.float32), bl_in, p, bl_out))
        extra = f", eases {p['target_bpm']:.1f} -> {p['bpm']:.1f} BPM" if abs(p["target_bpm"] - p["bpm"]) > 0.05 else ""
        log(f"  prepared {p['title'][:45]}{extra}")

    mix = None
    for idx, (y, beat_len, p, _bl_out) in enumerate(segs):
        if mix is None:
            fade = min(len(y), max(1, beat_len * int(opts.get("fade_in_beats", 16))))
            y = y.copy()
            y[:fade] *= (np.sin(np.linspace(0, np.pi / 2, fade)) ** 2)[:, None]
            mix = y
            continue
        tr = p["transition"]
        if tr in ("blend", "soft"):
            X = p["xfade_beats"] * beat_len
            X = min(X, (len(mix) // 2) // beat_len * beat_len, (len(y) // 2) // beat_len * beat_len)
            y, note = beat_lock(mix[-X:], y, X, beat_len, workdir)
            log(f"  beat-lock -> {p['title'][:40]}: {note}")
            A, B = mix[-X:], y[:X]
            i = np.arange(X)
            half = (X // 2) // beat_len * beat_len           # a '1' in the middle of the blend
            if tr == "blend":
                # classic 2-deck EQ mix: new highs rise (no bass) -> bass swap on the '1'
                # -> old highs fade out
                aL, aH = _split(A)
                bL, bH = _split(B)
                ramp = max(1, beat_len // 8)              # quick swap right on the "1"
                g_bH = np.sin(np.clip(i / max(1, half), 0, 1) * np.pi / 2)[:, None]
                g_aH = np.cos(np.clip((i - half) / max(1, X - half), 0, 1) * np.pi / 2)[:, None]
                g_aL = np.clip((half - i) / ramp, 0, 1)[:, None]
                g_bL = np.clip((i - (half - ramp)) / ramp, 0, 1)[:, None]
                blend = aH * g_aH + aL * g_aL + bH * g_bH + bL * g_bL
            else:
                t = (i / X)[:, None]
                g_out = np.cos(t * np.pi / 2) ** 1.3
                g_in = np.sin(t * np.pi / 2) ** 1.3
                aL, aH = _split(A, 2500)
                blend = (aL + aH * (1 - t * 0.7)) * g_out + B * g_in
            mix = np.concatenate([mix[:-X], blend, y[X:]])
        elif tr == "echo":          # party, big tempo jump: filter sweep + echo out, drop in
            prev_beat = segs[idx - 1][3]           # old song ends at its own tempo
            cut = prev_beat * 8
            last = mix[-cut:].copy()
            lowpart, _ = _split(last, 200)
            sweep = np.linspace(0, 1, cut)[:, None]
            last = last - lowpart * sweep           # bass fades away over 2 bars
            last *= np.linspace(1, 0.7, cut)[:, None]
            tail = _echo_tail(mix, prev_beat, repeats=6, fb=0.55)
            body = np.concatenate([mix[:-cut], last])
            y = y[p.get("lead_beats", 0) * beat_len:].copy()     # drop in right on the hook
            n = min(len(tail), len(y))
            r = min(len(y), beat_len)
            y[:r] *= np.linspace(0.3, 1, r)[:, None]
            mix = np.concatenate([body, y[:n] + tail[:n], y[n:]])
        elif tr == "cut":           # hard cut on the '1' (tiny 10 ms fade so it doesn't click)
            c = min(int(SR * 0.01), len(y), len(mix))
            r = np.linspace(0, 1, c)[:, None]
            mix = np.concatenate([mix[:-c], mix[-c:] * (1 - r) + y[:c] * r, y[c:]])
        else:                       # romantic, tempos too different: slow 12 s fade
            X = min(int(SR * 12), len(y) // 3, len(mix) // 3)
            t = np.linspace(0, 1, X)[:, None]
            blend = mix[-X:] * np.cos(t * np.pi / 2) + y[:X] * np.sin(t * np.pi / 2)
            mix = np.concatenate([mix[:-X], blend, y[X:]])

    # outro fade + gentle limiter
    fade = min(len(mix), max(1, int(SR * float(opts.get("fade_out", 6)))))
    mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
    peak = np.max(np.abs(mix)) + 1e-9
    mix = mix / peak * 1.4
    mix = np.tanh(mix) * 0.89      # soft-clip -> about -1 dBFS
    if out_mp3.endswith(".wav"):
        sf.write(out_mp3, mix.astype(np.float32), SR, subtype="PCM_16")
    else:
        wav = os.path.join(workdir, "mix.wav")
        sf.write(wav, mix.astype(np.float32), SR)
        br = opts.get("bitrate", "320k") if opts.get("bitrate") in ("128k", "192k", "256k", "320k") else "320k"
        out_mp3 = media.encode(wav, out_mp3, br)        # .mp3 on PC, .m4a on the phone
    log(f"Mix length {fmt(len(mix) / SR)} -> {os.path.basename(out_mp3)}")
    return out_mp3


# --------------------------------------------------------------------------
# One call does everything
# --------------------------------------------------------------------------
def _pick_trending(trending, count, mood, load_for, log=print):
    """Search, load, mood-check and tempo-group trending songs for ONE mood. Returns (tracks, skipped)."""
    skipped_ = []
    pool_n = min(16, count * 2 + 2)
    found = search_trending(trending, pool_n, log, mood)
    if len(found) < min(2, count):
        raise RuntimeError(f"YouTube search returned only {len(found)} usable song(s) for "
                           f"'{mood_info(mood)['label']}'. Try another category or mood, or paste links.")
    cands = []
    for f in found:
        t = load_for(f["url"], f)
        if t:
            t["want"] = mood
            cands.append(t)
    info = mood_info(mood)
    clear = [t for t in cands if fits_mood(t, mood, strict=True)]
    maybe = [t for t in cands if t not in clear and fits_mood(t, mood, strict=False)]
    sign = 1 if info["energy"] == "high" else (-1 if info["energy"] == "low" else 0)
    maybe.sort(key=lambda t: (t["mood_score"] * sign, t.get("score", 0)), reverse=True)
    pool = clear + (maybe[:max(0, count - len(clear))] if len(clear) < count else [])
    for t in cands:
        if t not in pool:
            why = "doesn't sound " + info["label"].lower() if t not in maybe else "less of a match"
            if info.get("vocal") == "female" and t.get("vocal") == "male":
                why = "male singer"
            skipped_.append(f"{t['title']} ({why})")
    gap = 0.08 if info["style"] == "energetic" else 0.06
    best = []
    for c in pool:
        grp = [t for t in pool if bpm_ratio(c["bpm"], t["bpm"]) <= gap]
        grp.sort(key=lambda t: -t.get("score", 0))
        key_ = (min(len(grp), count), sum(t.get("score", 0) for t in grp[:count]))
        if not best or key_ > best[0]:
            best = [key_, grp[:count]]
    tracks = best[1] if best else []
    if len(tracks) < count:
        center = np.median([t["bpm"] for t in tracks]) if tracks else 0
        rest = sorted([t for t in pool if t not in tracks], key=lambda t: abs(t["bpm"] - center))
        tracks += rest[:count - len(tracks)]
    skipped_ += [f"{t['title']} ({t['bpm']:.0f} BPM, doesn't fit the others)" for t in pool if t not in tracks]
    log(f"Picked for {info['label']}: " + " | ".join(f"{t['title'][:28]} ({t['bpm']:.0f})" for t in tracks))
    return tracks, skipped_


def _moods(m):
    if isinstance(m, str):
        m = [x.strip() for x in m.split(",") if x.strip()]
    m = [x for x in (m or []) if x]
    return m or ["party"]


def analyse_songs(items=None, trending=None, count=6, seg_beats=128, mood="party",
                  work="work", log=print):
    """Step 1: get + analyse + select songs. mood = one mood, a list of moods, or 'all'.
    Returns (tracks, skipped). Audio stays in `work`."""
    moods = _moods(mood)
    os.makedirs(work, exist_ok=True)
    items = expand_playlists(list(items or []), log)
    want_vocal = "female" in moods
    names = " + ".join(f"{mood_info(m)['emoji']} {mood_info(m)['label']}" for m in moods) if moods != ["all"] else "ALL moods"
    log(f"Mood: {names}")
    skipped = []

    def load(url, prior=None, meta=None, m=None):
        got = gather_sources([url], work, log)
        if not got:
            return None
        t = got[0]
        t["prior"] = prior
        t.update({k: v for k, v in (meta or {}).items() if k in ("views", "score", "channel")})
        return analyse(t, seg_beats, log, m or (moods[0] if len(moods) == 1 else "all"), want_vocal)

    tracks = []
    if trending:
        plan_m = ["romantic", "party"] if moods == ["all"] else moods
        share = [count // len(plan_m) + (1 if k < count % len(plan_m) else 0) for k in range(len(plan_m))]
        for m, c in zip(plan_m, share):
            if c <= 0:
                continue
            log(f"--- {mood_info(m)['emoji']} {mood_info(m)['label']} songs ---")
            sub, sk = _pick_trending(trending, c, m,
                                     load_for=lambda u, f, m=m: load(u, energy_prior(m), f, m), log=log)
            tracks += [t for t in sub if t not in tracks]
            skipped += sk
    else:
        if len(items) < 2:
            raise RuntimeError("Need at least 2 songs.")
        for it in items:
            t = load(it)
            if not t:
                continue
            if moods == ["all"]:
                t["want"] = "all"
                tracks.append(t)
                continue
            ok = [m for m in moods if fits_mood(t, m, strict=False)]
            if ok:
                t["want"] = ok[0]
                tracks.append(t)
            else:
                why = "male singer" if ("female" in moods and t.get("vocal") == "male") else f"sounds {t['mood']}"
                skipped.append(f"{t['title']} ({why})")
                log(f"  -> left out: {why}")
    for x in skipped:
        log(f"  not used: {x}")
    if len(tracks) < 2:
        raise RuntimeError(f"Found only {len(tracks)} matching song(s) for {names}. "
                           "Add more songs, or pick another mood.")
    return tracks, skipped


def fit_length(t, seconds):
    """Change how much of a song is used (keeps the chorus/hook, stays on bar lines)."""
    per = 60.0 / t["bpm"]
    lead = t.get("lead_beats", 0)
    n = max(32, int(round(seconds / per / 16)) * 16)
    total = lead + n
    st = t["hook"] - lead * per
    while st + total * per > t["duration"] - 0.5 and st - 4 * per >= 0:
        st -= 4 * per                            # not enough song after the hook: start earlier
    total = min(total, int((t["duration"] - 0.5 - st) / per) // 4 * 4)
    t.update(seg_start=round(st, 3), seg_end=round(st + total * per, 3), seg_beats=int(total))
    return t


def fit_total(tracks, total_sec):
    """Share a total mix length between the songs (overlaps counted)."""
    n = len(tracks)
    overlap = np.mean([32 * 60.0 / t["bpm"] for t in tracks])
    each = (total_sec + (n - 1) * overlap) / n
    for t in tracks:
        fit_length(t, max(15.0, each - t.get("lead_beats", 0) * 60.0 / t["bpm"]))
    return tracks


def auto_order(tracks, mood="party", arc="build"):
    """arc: build (calm -> energetic), cooldown (energetic -> calm), listed (mood order as picked)."""
    moods = _moods(mood)
    if moods == ["all"]:
        out = order_all(tracks)
        return out[::-1] if arc == "cooldown" else out
    groups = {}
    for t in tracks:
        groups.setdefault(t.get("want") or moods[0], []).append(t)
    keys = [m for m in moods if m in groups] + [k for k in groups if k not in moods]
    if arc in ("build", "cooldown"):
        keys.sort(key=lambda k: np.mean([t["mood_score"] for t in groups[k]]), reverse=(arc == "cooldown"))
    out = []
    for k in keys:
        st = "party" if mood_info(k)["style"] == "energetic" else "romantic"
        g = plan_order(groups[k], st)
        out += g[::-1] if arc == "cooldown" else g
    return out


def estimate_length(plan):
    """Seconds the finished mix will last."""
    total = 0.0
    for i, p in enumerate(plan):
        tb = p["target_bpm"] if p.get("lock") else p["bpm"]
        total += p["seg_beats"] * 60.0 / tb
        if i:
            tr = p["transition"]
            if tr in ("blend", "soft"):
                total -= p["xfade_beats"] * 60.0 / p["target_bpm"]
            elif tr == "fade":
                total -= 12.0
            elif tr == "echo":
                total -= p.get("lead_beats", 0) * 60.0 / p["bpm"]
    return total


def mix_title(mood):
    moods = _moods(mood)
    if moods == ["all"]:
        return "ALL MOODS"
    return " + ".join(mood_info(m)["label"].upper() for m in moods)


def apply_tempo_mode(plan, tempo="ride", lock_bpm=None):
    """ride   = beat-match on transitions, every song eases back to its own speed (default)
       lock   = the whole mix runs at one BPM (lock_bpm, or the average)
       natural= every song keeps its own speed, no beat-matching (fades / echoes only)"""
    if tempo == "lock":
        bpm = float(lock_bpm) if lock_bpm else float(np.median([p["bpm"] for p in plan]))
        for p in plan:
            # half / double time counts too (62 BPM ballad sits fine under a 124 BPM mix)
            tgt = min((bpm, bpm / 2, bpm * 2), key=lambda b: abs(b / p["bpm"] - 1))
            if abs(tgt / p["bpm"] - 1) <= 0.12:
                p["target_bpm"], p["lock"] = round(tgt, 3), True
            else:                                   # too far: keep its own speed
                p["target_bpm"], p["lock"] = p["bpm"], False
        for i, p in enumerate(plan):
            if not i:
                continue
            both = p["lock"] and plan[i - 1]["lock"] and abs(p["target_bpm"] - plan[i - 1]["target_bpm"]) < 0.01
            if both and p["transition"] in ("echo", "fade"):
                p["transition"] = "blend" if p["transition"] == "echo" else "soft"
            elif not both and p["transition"] in ("blend", "soft"):
                p["transition"] = "echo" if p["transition"] == "blend" else "fade"
    elif tempo == "natural":
        for i, p in enumerate(plan):
            p["target_bpm"] = p["bpm"]
            if p["transition"] == "blend":
                p["transition"] = "echo"
            elif p["transition"] == "soft":
                p["transition"] = "fade"
    return plan


def finish(plan, mood, skipped, out_dir, work, mode="mix", log=print, job=None, opts=None):
    """Step 2: write the guide, and render the MP3 when mode == 'mix'."""
    job = job or uuid.uuid4().hex[:6]
    opts = opts or {}
    os.makedirs(out_dir, exist_ok=True)
    guide = guide_text(plan, mix_title(mood))
    if skipped:
        guide += "\n\nNot used:\n" + "\n".join(f"  - {x}" for x in skipped)
    guide_path = os.path.join(out_dir, f"guide_{job}.txt")
    with open(guide_path, "w", encoding="utf-8") as f:
        f.write(guide)
    result = {"job": job, "guide": guide, "guide_path": guide_path, "mood": mood, "skipped": skipped,
              "plan": [{**{k: p[k] for k in ("title", "bpm", "target_bpm", "key", "camelot", "mood", "hook",
                                             "seg_start", "seg_end", "transition", "key_match")},
                        "want": mood_info(p.get("want") or "party")["label"] if p.get("want") not in (None, "all") else p["mood"]}
                       for p in plan]}
    if mode == "mix":
        log("Rendering the DJ mix...")
        ext = "wav" if opts.get("format") == "wav" else media.OUT_EXT
        tag = re.sub(r"[^a-z0-9]+", "-", mix_title(mood).lower()).strip("-")[:40]
        name = re.sub(r"[^\w\- ]+", "", opts.get("name") or "").strip()
        out = os.path.join(out_dir, f"{name or 'djmix_' + tag}_{job}.{ext}")
        result["mp3"] = render(plan, out, work, log, opts)
    with open(os.path.join(out_dir, f"plan_{job}.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    return result


def make_mix(items=None, trending=None, count=6, seg_beats=128, mode="mix",
             out_dir="output", log=print, mood="party", total_sec=None, arc="build",
             tempo="ride", lock_bpm=None, opts=None):
    """
    items    : list of YouTube links / local file paths (or a playlist link)
    trending : category (bollywood, punjabi, english, edm, hiphop) or any search text
    mood     : 'party', 'romantic' or 'all'
    mode     : 'mix' -> render MP3 + guide,  'guide' -> guide only
    """
    os.makedirs(out_dir, exist_ok=True)
    job = uuid.uuid4().hex[:6]
    work = os.path.join(out_dir, f"work_{job}")
    tracks, skipped = analyse_songs(items, trending, count, seg_beats, mood, work, log)
    goal = total_sec
    for _ in range(3):                            # fit, measure, correct
        if total_sec:
            fit_total(tracks, goal)
        plan = apply_tempo_mode(build_plan(auto_order(tracks, mood, arc), mood), tempo, lock_bpm)
        if not total_sec:
            break
        est = estimate_length(plan)
        if abs(est - total_sec) < 6:
            break
        goal = goal * total_sec / max(30.0, est)
    if total_sec:
        log(f"Target length {fmt(total_sec)}, planned {fmt(estimate_length(plan))}")
    result = finish(plan, mood, skipped, out_dir, work, mode, log, job, opts)
    shutil.rmtree(work, ignore_errors=True)
    return result
