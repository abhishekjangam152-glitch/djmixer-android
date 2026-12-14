"""
DJ Brain
--------
Turns a vibe ("rainy night drive, romantic then sad, 10 min") into a finished mix:

  1. understand  : words -> moods, language, energy shape, length   (own rules, + Ollama if running)
  2. gather      : trending searches for the vibe + songs it already knows (library) + your links
  3. feel        : gives every song an energy and happiness level from its audio
  4. choose+order: beam search for the set of songs that follows the energy shape
                   with smooth tempo/key steps between neighbours, plus your taste
  5. shape       : which part of each song (opener / peak / closer) and how each change feels
  6. learn       : your 🔥/👍/👎 ratings and ❤️/🚫 per song change what it picks next time
"""
import json
import math
import os
import re
import time
import urllib.request

import numpy as np

import engine

BASE = os.path.dirname(os.path.abspath(__file__))
BRAIN_DIR = os.path.join(os.environ.get("DJMIXER_HOME") or BASE, "output", "brain")
LIB_AUDIO = os.path.join(BRAIN_DIR, "library")
LIB_META = os.path.join(BRAIN_DIR, "library.json")
TASTE = os.path.join(BRAIN_DIR, "taste.json")
OLLAMA = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
os.makedirs(LIB_AUDIO, exist_ok=True)

# ----------------------------------------------------------------------------------------------
# Energy shapes: position in the mix (0..1) -> target energy (0 calm .. 1 hype)
# ----------------------------------------------------------------------------------------------
SHAPES = {
    "journey":  ("Warm-up → peak → cool-down", lambda x: 0.35 + 0.6 * math.sin(min(1, x / 0.7) * math.pi / 2) if x < 0.7 else 0.95 - (x - 0.7) / 0.3 * 0.4),
    "build":    ("Build up (calm → hype)", lambda x: 0.25 + 0.7 * x),
    "peak":     ("Non-stop hype", lambda x: 0.85 + 0.08 * math.sin(x * math.pi)),
    "cooldown": ("Wind down (hype → calm)", lambda x: 0.9 - 0.65 * x),
    "chill":    ("Chill all the way", lambda x: 0.3 + 0.05 * math.sin(x * math.pi)),
    "steady":   ("Steady groove", lambda x: 0.55 + 0.05 * math.sin(x * math.pi)),
    "wave":     ("Rollercoaster (ups and downs)", lambda x: 0.55 + 0.33 * math.sin(x * math.pi * 3 - math.pi / 2)),
}

# ----------------------------------------------------------------------------------------------
# 1. UNDERSTAND THE VIBE
# ----------------------------------------------------------------------------------------------
_WORDS = [  # (regex, mood)
    (r"party|club|celebrat|night ?out|pre-?game|banger", "party"),
    (r"danc|nach|thumka|groove", "dance"),
    (r"romant|love|date|crush|valentine|pyaar|ishq|couple", "romantic"),
    (r"\bsad|cry|emotional|dard|alone|lonely|miss (you|her|him)", "sad"),
    (r"break ?up|heart ?break|bewafa|ex\b", "breakup"),
    (r"happy|fun|feel ?good|cheer|smile|positive", "happy"),
    (r"chill|relax|calm|study|work(ing)? from|focus|sleep|lazy", "chill"),
    (r"morning|sunrise|chai|coffee|wake", "morning"),
    (r"gym|workout|run(ning)?|exercise|lift|cardio", "workout"),
    (r"motivat|inspir|hustle|grind", "motivation"),
    (r"road ?trip|travel|journey|long drive|drive", "roadtrip"),
    (r"night drive|late night|midnight|2 ?am", "nightdrive"),
    (r"gen ?z|reels?|viral|insta|tiktok|trending", "genz"),
    (r"girl|female|women|ladies|queen", "female"),
    (r"wedding|sangeet|shaadi|baraat|mehendi|haldi", "wedding"),
    (r"devotion|bhakti|bhajan|puja|aarti|god|spiritual", "devotional"),
    (r"retro|90s|80s|2000s|old ?school|old songs|purane|classic", "retro"),
    (r"lo-?fi", "lofi"),
    (r"sufi|qawwali", "sufi"),
    (r"bhangra|dhol", "bhangra"),
    (r"rain|baarish|monsoon|barsaat", "monsoon"),
]
_LANG = [(r"hindi|bollywood|desi", "bollywood"), (r"punjabi", "punjabi"), (r"english|western|pop\b", "english"),
         (r"tamil", "tamil"), (r"telugu", "telugu"), (r"marathi", "marathi"), (r"gujarati|garba", "gujarati"),
         (r"bhojpuri", "bhojpuri"), (r"haryanvi", "haryanvi"), (r"\bedm\b|electronic|techno|house music", "edm"),
         (r"hip ?hop|rap\b|r&b", "hiphop"), (r"k-?pop|korean", "kpop")]
_E = r"\W+(?:\w+\W+){0,3}?"          # up to 3 words in between ("end with some bangers")
_SHAPE_WORDS = [
    (r"(?:start|begin|open)\w*" + _E + r"(?:slow|chill|calm|soft|easy)\w*.{0,40}?(?:end|finish|close)\w*" + _E +
     r"(?:hype|high|loud|party|banger|dance|energy)\w*|build ?up|\bbuild\b|warm ?up|crescendo", "build"),
    (r"(?:start|begin|open)\w*" + _E + r"(?:hype|high|loud|party|banger)\w*.{0,40}?(?:end|finish|close)\w*" + _E +
     r"(?:calm|chill|soft|slow)\w*|wind ?down|cool ?down|after ?party|winding|end (?:calm|chill|soft)", "cooldown"),
    (r"non ?stop|high energy|full power|hype|no slow|banger", "peak"),
    (r"roller ?coaster|ups? and downs?|wave|mix of everything", "wave"),
    (r"\bpeak\b|journey|whole night|all night", "journey"),
    (r"\bsoft\b|gentle|slow songs|soothing|peaceful", "chill"),
]
HIGH = {"party", "dance", "workout", "wedding", "bhangra"}
SINGERS = ["arijit singh", "atif aslam", "shreya ghoshal", "sonu nigam", "jubin nautiyal", "b praak", "vishal mishra",
           "darshan raval", "neha kakkar", "badshah", "honey singh", "diljit dosanjh", "ap dhillon", "karan aujla",
           "sidhu moose wala", "guru randhawa", "harrdy sandhu", "shubh", "king", "armaan malik", "kk", "mohit chauhan",
           "sunidhi chauhan", "shilpa rao", "jasleen royal", "asees kaur", "tulsi kumar", "dhvani bhanushali",
           "anuv jain", "prateek kuhad", "lata mangeshkar", "kishore kumar", "a r rahman", "pritam", "shankar mahadevan",
           "sachet tandon", "parampara", "taylor swift", "ed sheeran", "the weeknd", "dua lipa", "billie eilish",
           "justin bieber", "bruno mars", "coldplay", "imagine dragons", "sabrina carpenter", "olivia rodrigo",
           "sid sriram", "anirudh", "yo yo honey singh", "mika singh", "sukhwinder singh", "kailash kher", "nusrat"]
CORE = {"party", "dance", "romantic", "sad", "breakup", "happy", "chill", "workout", "motivation", "female"}
CALM = {"romantic", "sad", "breakup", "chill", "morning", "devotional", "lofi", "sufi", "monsoon", "nightdrive"}


def _rules(text):
    t = text.lower()
    shape, shape_span = None, ""
    for rx, sname in _SHAPE_WORDS:
        mm = re.search(rx, t)
        if mm:
            shape, shape_span = sname, mm.group(0)
            break
    # "start chill" describes the shape, not a mood: ignore only the calm words inside that phrase
    tm = t.replace(shape_span, re.sub(r"slow|chill|calm|soft|easy", " ", shape_span)) if shape in ("build", "cooldown") else t
    found = []
    for rx, m in _WORDS:
        mm = re.search(rx, tm)
        if mm and m not in [x for _, x in found]:
            found.append((mm.start(), m))
    moods = [m for _, m in sorted(found)]
    if "nightdrive" in moods and "roadtrip" in moods and not re.search(r"road ?trip|travel", t):
        moods.remove("roadtrip")
    # feelings first (romantic, sad, party...), then settings (rain, drive, morning...); max 3
    core = [m for m in moods if m in CORE]
    moods = (core + [m for m in moods if m not in CORE])[:3]
    no = re.findall(r"(?:no|without|not|avoid)\s+(\w+)", t)
    for w in no:
        for rx, m in _WORDS:
            if re.search(rx, w) and m in moods:
                moods.remove(m)
    langs = []
    for rx, l in _LANG:
        if re.search(rx, t) and l not in langs and not any(re.search(rx, w) for w in no):
            langs.append(l)
    if not shape:
        calm = [m for m in moods if m in CALM]
        high = [m for m in moods if m in HIGH]
        if calm and not high:
            shape = "chill"
        elif high and not calm:
            shape = "peak" if any(m in ("workout", "party", "bhangra") for m in moods) else "steady"
        elif high and calm:
            shape = "journey"
        else:
            shape = "steady"
    # a shape that goes from calm to hype (or back) needs songs for both ends
    if shape in ("build", "cooldown", "journey", "wave") and moods:
        if all(m in HIGH or m not in CALM for m in moods) and not any(m in CALM for m in moods):
            moods = (moods + ["chill"])[:3] if len(moods) < 3 else moods[:2] + ["chill"]
        elif all(m in CALM for m in moods):
            moods = (moods + ["party"])[:3] if len(moods) < 3 else moods[:2] + ["party"]
    length = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h\b)", t)
    if m:
        length = float(m.group(1)) * 3600
    m = re.search(r"(\d+(?:\.\d+)?)\s*(minutes?|mins?|m\b)", t)
    if m:
        length = float(m.group(1)) * 60
    artists = [a for a in SINGERS if re.search(r"\b" + re.escape(a) + r"\b", t)]
    for a in SINGERS:                                   # first name is enough when it's distinctive ("arijit")
        first = a.split()[0]
        if len(a.split()) > 1 and len(first) >= 5 and first not in ("honey", "shubh") and a not in artists \
                and re.search(r"\b" + first + r"\b", t):
            artists.append(a)
    artists += [a.strip() for a in re.findall(r"(?:songs? by|singer)\s+([a-z][a-z .]{2,30}?)(?:\s+songs?|,|\.|$| and )", t)
                if not any(re.search(rx, a) for rx, _ in _WORDS + _LANG) and a.strip() not in artists]
    artists = artists[:3]
    return {"moods": moods or ["party"], "languages": langs or ["bollywood"], "shape": shape,
            "length": length, "artists": artists, "understood_by": "rules"}


def ollama_model():
    """Name of an installed small model, or None if Ollama isn't running."""
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=2) as r:
            names = [m["name"] for m in json.load(r).get("models", [])]
    except Exception:
        return None
    for pref in ("qwen2.5:3b", "llama3.2:3b", "qwen2.5:1.5b", "gemma2:2b", "phi3", "llama3.2"):
        for n in names:
            if n.startswith(pref):
                return n
    return names[0] if names else None


def _ollama(text, log):
    model = ollama_model()
    if not model:
        return None
    prompt = (
        "You are a DJ. Turn the listener's request into JSON for a music mix.\n"
        f"Allowed moods: {', '.join(engine.MOODS)}.\n"
        f"Allowed languages: {', '.join(engine.CATEGORY_WORDS)}.\n"
        f"Allowed shapes: {', '.join(SHAPES)} (energy over time: build = calm to hype, peak = non-stop hype, "
        "cooldown = hype to calm, chill = calm all the way, steady = medium, wave = ups and downs, journey = warm-up, peak, cool-down).\n"
        "Return ONLY JSON: {\"moods\":[...1-3 moods], \"languages\":[...], \"shape\":\"...\", "
        "\"length_minutes\": number or null, \"artists\": [singer names mentioned, else empty]}\n"
        f"Request: {text}")
    body = json.dumps({"model": model, "prompt": prompt, "format": "json", "stream": False,
                       "keep_alive": 0,                       # free the RAM right after
                       "options": {"temperature": 0.1, "num_predict": 160}}).encode()
    try:
        log(f"🧠 Asking {model} (Ollama) what you mean...")
        req = urllib.request.Request(OLLAMA + "/api/generate", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.loads(json.load(r)["response"])
    except Exception as e:
        log(f"   (Ollama didn't answer: {str(e)[:60]}, using my own rules)")
        return None
    moods = [m for m in (out.get("moods") or []) if m in engine.MOODS][:3]
    langs = [l for l in (out.get("languages") or []) if l in engine.CATEGORY_WORDS][:3]
    shape = out.get("shape") if out.get("shape") in SHAPES else None
    lm = out.get("length_minutes")
    arts = [a for a in (out.get("artists") or []) if isinstance(a, str) and 2 < len(a) < 40][:3]
    return {"moods": moods, "languages": langs, "shape": shape,
            "length": float(lm) * 60 if isinstance(lm, (int, float)) and 0 < lm < 300 else None,
            "artists": arts, "understood_by": model}


def understand(text, use_ai=True, log=print, overrides=None):
    """Vibe text -> plan dict. Rules always run; the AI fills in / corrects when available."""
    v = _rules(text or "")
    if use_ai and text and text.strip():
        ai = _ollama(text, log)
        if ai:
            for k in ("moods", "languages", "artists"):
                if ai[k]:
                    v[k] = list(dict.fromkeys(ai[k] + [x for x in v[k] if k != "moods"]))[:3]
            if ai["shape"]:
                v["shape"] = ai["shape"]
            if ai["length"]:
                v["length"] = ai["length"]
            v["understood_by"] = ai["understood_by"]
    for k, val in (overrides or {}).items():
        if val not in (None, "", "auto", []):
            v[k] = val
    if not v.get("length"):
        v["length"] = 300.0
    v["count"] = int(v.get("count") or max(3, min(12, round(v["length"] / 80))))
    return v


def describe(v):
    moods = " + ".join(f"{engine.mood_info(m)['emoji']} {engine.mood_info(m)['label']}" for m in v["moods"])
    langs = ", ".join(engine.CATEGORY_WORDS.get(l, l).title() for l in v["languages"])
    s = f"{moods} · {langs} · {SHAPES[v['shape']][0]} · {engine.fmt(v['length'])} · {v['count']} songs"
    if v.get("artists"):
        s += " · artists: " + ", ".join(a.title() for a in v["artists"])
    return s


# ----------------------------------------------------------------------------------------------
# library (songs the brain already knows) + taste
# ----------------------------------------------------------------------------------------------
def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def library():
    return _load(LIB_META, {})


def taste():
    return _load(TASTE, {"songs": {}, "channels": {}, "moods": {}, "transitions": {}, "bpm": [], "energy": [],
                         "banned": [], "ratings": 0})


def _vid(url):
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", url or "")
    return m.group(1) if m else None


_KEEP = ("title", "bpm", "key", "camelot", "duration", "energy", "mood", "mood_score", "feat", "sections",
         "peaks", "seg_start", "seg_end", "seg_beats", "lead_beats", "hook", "grid_first", "grid_bpm", "vocal",
         "channel", "views", "score")


def load_song(url, work, seg_beats, mood, log, meta=None, want_vocal=False):
    """Download (or reuse from the library), analyse (or reuse), return track dict with a fresh WAV."""
    vid = _vid(url) if url.startswith("http") else None
    lib = library()
    entry = lib.get(vid) if vid else None
    ckey = f"auto|{seg_beats}|{int(bool(want_vocal))}"     # tempo range follows how the song sounds
    try:
        if entry and os.path.exists(entry.get("file", "")):
            wav = engine.to_wav(entry["file"], work)
            title = entry["title"]
        elif vid:
            log(f"Downloading: {(meta or {}).get('title', url)[:60]}")
            wav, title = engine.with_timeout(engine.download_audio, engine.SONG_TIMEOUT, url, work, log,
                                             keep_dir=LIB_AUDIO)
            info = getattr(engine.download_audio, "last_info", {}) or {}
            entry = {"title": title, "file": info.get("file", ""), "channel": info.get("channel", ""),
                     "views": info.get("views", 0), "analysis": {}, "added": time.time()}
        else:                                   # local file
            wav, title, entry = engine.to_wav(url, work), os.path.splitext(os.path.basename(url))[0], None
    except Exception as e:
        log(f"  !! skipped ({re.sub(chr(27) + r'[[0-9;]*m', '', str(e))[:120]})")
        return None
    t = {"path": wav, "title": title, "source": url, "id": vid or url}
    if meta:
        t.update({k: meta[k] for k in ("views", "score", "channel") if k in meta})
    elif entry:
        t.update({"views": entry.get("views", 0), "channel": entry.get("channel", "")})
    cached = (entry or {}).get("analysis", {}).get(ckey)
    if cached:
        t.update(cached)
        t["path"] = wav
        log(f"  🧠 already knows: {title[:50]}")
    else:
        t["prior"] = engine.energy_prior(mood)
        try:
            engine.with_timeout(engine.analyse, engine.SONG_TIMEOUT, t, seg_beats, log, "all", want_vocal)
        except Exception as e:
            log(f"  !! skipped {title[:40]} ({e})")
            return None
        if entry is not None and vid:
            entry.setdefault("analysis", {})[ckey] = {k: t[k] for k in _KEEP if k in t}
    if entry is not None and vid:
        entry["last_used"] = time.time()
        lib = library()
        lib[vid] = entry
        _save(LIB_META, lib)
    return t


# ----------------------------------------------------------------------------------------------
# 3. FEEL: energy + happiness for each song
# ----------------------------------------------------------------------------------------------
def _sig(x):
    return 1 / (1 + math.exp(-x))


def feel(tracks):
    if not tracks:
        return tracks
    ms = np.array([t["mood_score"] for t in tracks], float)
    rms = np.array([t.get("energy", 0.1) for t in tracks], float)
    bpm = np.array([t["bpm"] for t in tracks], float)
    perc = np.array([t.get("feat", {}).get("perc", 0.3) for t in tracks], float)
    bright = np.array([t.get("feat", {}).get("bright", 2000) for t in tracks], float)
    z = lambda v: (v - v.mean()) / (v.std() + 1e-9) if len(v) > 1 else v * 0
    raw = 0.4 * z(ms) + 0.25 * z(rms) + 0.2 * z(bpm) + 0.15 * z(perc)
    pct = (np.argsort(np.argsort(raw)) / max(1, len(raw) - 1)) if len(raw) > 1 else np.array([0.5])
    for i, t in enumerate(tracks):
        absolute = _sig(t["mood_score"] / 1.6)                 # does it sound energetic on its own?
        t["vibe_energy"] = round(float(0.6 * absolute + 0.4 * pct[i]), 3)
        major = 0.25 if t["key"].endswith("major") else -0.15
        t["vibe_happy"] = round(float(np.clip(0.5 + major + 0.12 * z(bright)[i] + 0.1 * z(bpm)[i], 0, 1)), 3)
    return tracks


# ----------------------------------------------------------------------------------------------
# 4. CHOOSE + ORDER
# ----------------------------------------------------------------------------------------------
def taste_score(t, ts):
    s = 0.0
    sid = t.get("id")
    s += 1.5 * float(np.clip(ts["songs"].get(sid, 0), -3, 3))
    ch = (t.get("channel") or "").lower()
    if ch:
        s += 0.3 * float(np.clip(ts["channels"].get(ch, 0), -3, 3))
    w = t.get("want")
    if w:
        s += 0.3 * float(np.clip(ts["moods"].get(w, 0), -3, 3))
    if len(ts["bpm"]) >= 3:
        s -= 0.4 * min(2, abs(t["bpm"] - float(np.mean(ts["bpm"]))) / 25)
    return s


def _popularity(t):
    v = t.get("views") or 0
    return float(np.clip((math.log10(v + 10) - 5) / 3, 0, 1)) if v else 0.3


def choose_and_order(cands, v, use_taste=True, log=print):
    """Beam search: the set + order of songs whose energy follows the shape and that flow into each other."""
    ts = taste() if use_taste else taste() | {"songs": {}, "channels": {}, "moods": {}, "bpm": []}
    banned = set(ts.get("banned", []))
    pool = [t for t in cands if t.get("id") not in banned]
    n = min(v["count"], len(pool))
    shape = SHAPES[v["shape"]][1]
    target = [shape(k / max(1, n - 1)) for k in range(n)]
    base = {id(t): 0.8 * _popularity(t) + (taste_score(t, ts) if use_taste else 0) for t in pool}

    def step(prev, t, k):
        c = 4.0 * abs(t["vibe_energy"] - target[k]) - base[id(t)]
        if prev is not None:
            # tempo steps matter, but a planned calm->hype jump is fine (echo / fade handle it)
            gap = bpm_gap(prev["bpm"], t["bpm"])
            c += 1.5 * min(gap / 0.12, 1.0)
            # keys only matter when the two songs will be blended (overlap); an echo/fade barely overlaps
            blended = engine.bpm_ratio(prev["bpm"], t["bpm"]) <= 0.12
            c += (0.5 if blended else 0.12) * min(engine.camelot_dist(prev["camelot"], t["camelot"]), 4)
            if (prev.get("channel") or "x").lower() == (t.get("channel") or "y").lower() and \
                    _artist(prev) == _artist(t):
                c += 0.8                                   # same artist back to back
            want_dir = target[k] - target[k - 1]
            got_dir = t["vibe_energy"] - prev["vibe_energy"]
            if abs(want_dir) > 0.05 and want_dir * got_dir < 0 and abs(got_dir) > 0.12:
                c += 0.8                                   # energy moving the wrong way
            if prev.get("want") != t.get("want"):
                c += 0.25                                  # keep moods in blocks, don't ping-pong
        return c

    beams = [(0.0, [])]
    for k in range(n):
        nxt = []
        for cost, seq in beams:
            used = {id(x) for x in seq}
            prev = seq[-1] if seq else None
            for t in pool:
                if id(t) in used:
                    continue
                nxt.append((cost + step(prev, t, k), seq + [t]))
        nxt.sort(key=lambda x: x[0])
        beams = nxt[:40]
    best = beams[0][1] if beams else []
    return best, target


def bpm_gap(a, b):
    """Tempo distance that also accepts half / double time."""
    return min(engine.bpm_ratio(a, b), engine.bpm_ratio(a, b * 2), engine.bpm_ratio(a * 2, b))


def _artist(t):
    m = re.split(r"[|\-–(]", t.get("title", ""))
    return m[1].strip().lower() if len(m) > 1 else (t.get("channel") or "").lower()


# ----------------------------------------------------------------------------------------------
# 5. SHAPE: parts + transitions, with reasons
# ----------------------------------------------------------------------------------------------
def _sec(t, name, which="first"):
    s = [x for x in t.get("sections", []) if x["label"].startswith(name)]
    return (s[0] if which == "first" else s[-1]) if s else None


def pick_part(t, role, seconds):
    """opener: build in from the intro/verse; peak: straight to the chorus; closer: last chorus + outro."""
    ch1, chL = _sec(t, "Chorus"), _sec(t, "Chorus", "last")
    hook = ch1["start"] if ch1 else t["hook"]
    if role == "opener":
        intro, verse = _sec(t, "Intro"), _sec(t, "Verse")
        start = (verse or intro or {"start": max(0, hook - 30)})["start"]
        start = max(start, hook - max(20, seconds * 0.5))
        end = min(t["duration"], max(start + seconds, (ch1 or {"end": start + seconds})["end"]))
        why = "opens from the verse so the mix warms up into its first chorus"
    elif role == "closer":
        outro = _sec(t, "Outro")
        end = outro["end"] if outro else t["duration"]
        start = max(0, (chL or {"start": end - seconds})["start"] - 8)
        if end - start > seconds * 1.6:
            start = end - seconds * 1.6
        why = "ends on its last chorus and natural outro, so the mix finishes cleanly"
    elif role == "calm":
        verse = _sec(t, "Verse")
        start = verse["start"] if verse and verse["start"] < hook else max(0, hook - seconds * 0.45)
        end = min(t["duration"], max(hook + 20, start + seconds))
        why = "uses verse into chorus, gentle for a calm stretch"
    else:
        start = max(0, hook - 16 * 60 / t["bpm"])
        end = min(t["duration"], start + seconds + 16 * 60 / t["bpm"])
        if ch1 and end < ch1["end"] and ch1["end"] - start < seconds * 1.5:
            end = ch1["end"]
        why = "jumps straight to the chorus, its strongest part"
    return round(start, 2), round(end, 2), why


def pick_transition(prev, cur, tgt_prev, tgt_cur):
    gap = engine.bpm_ratio(prev["bpm"], cur["bpm"])   # real gap: a beat-matched blend can't jump half/double time
    kd = engine.camelot_dist(prev["camelot"], cur["camelot"])
    rise = tgt_cur - tgt_prev
    calm = max(prev["vibe_energy"], cur["vibe_energy"]) < 0.45
    keys = "keys match" if kd <= 1 else ("keys are close" if kd == 2 else "keys clash")
    tempo = f"{prev['bpm']:.0f}→{cur['bpm']:.0f} BPM"
    if gap <= 0.08 and kd <= 2:
        if calm:
            return "soft", 32, f"{tempo}, {keys}: a long, smooth beat-matched crossfade"
        if rise > 0.12:
            return "blend", 16, f"{tempo}, {keys}, energy rising: quick 16-beat blend, bass swaps right into the drop"
        if rise < -0.12:
            return "soft", 16, f"{tempo}, {keys}, energy easing off: soft beat-matched blend"
        return "blend", 32, f"{tempo}, {keys}: long 32-beat DJ blend with bass swap"
    if gap <= 0.12:
        return "blend", 8, f"{tempo}, {keys}: short 8-beat blend so the songs overlap only briefly"
    if rise > 0.1 or (not calm and rise >= 0):
        return "echo", 16, f"{tempo} is too far to blend: echo out, then drop the new song on its hook"
    return "fade", 16, f"{tempo} is too far to blend and energy is calm: slow 12-second fade"


def shape_mix(order, target, v):
    """-> (edits for engine.plan_manual, reasons)."""
    n = len(order)
    overlap = 16 * 60 / np.mean([t["bpm"] for t in order])
    each = (v["length"] + (n - 1) * overlap) / n
    edits, reasons = [], []
    for k, t in enumerate(order):
        role = "opener" if k == 0 else ("closer" if k == n - 1 else ("calm" if target[k] < 0.45 else "peak"))
        start, end, why_part = pick_part(t, role, each)
        if k == 0:
            tr, xb, why_tr = "auto", 16, "starts the mix"
        else:
            tr, xb, why_tr = pick_transition(order[k - 1], t, target[k - 1], target[k])
        edits.append({"idx": k, "start": start, "end": end, "transition": tr, "xfade": xb})
        reasons.append({"title": t["title"], "energy": t["vibe_energy"], "target": round(target[k], 2),
                        "part": f"{engine.fmt(start)}–{engine.fmt(end)}", "why_part": why_part,
                        "transition": tr, "why_transition": why_tr})
    return edits, reasons


def why_picked(t, k, target, ts):
    bits = [f"energy {t['vibe_energy']:.2f} fits slot {k + 1} (wants {target[k]:.2f})"]
    if t.get("views"):
        bits.append(f"{t['views'] / 1e6:.1f}M views")
    if ts["songs"].get(t.get("id"), 0) > 0:
        bits.append("you liked it before")
    w = t.get("want")
    if w and w != "all":
        bits.append(engine.mood_info(w)["label"].lower() + " vibe")
    return ", ".join(bits)


# ----------------------------------------------------------------------------------------------
# the whole thing
# ----------------------------------------------------------------------------------------------
def think(text, work, log=print, items=None, source="trending", use_ai=True, use_taste=True,
          overrides=None, seg_beats=128):
    """Returns dict(vibe, tracks (in mix order), edits, reasons, target, actual)."""
    os.makedirs(work, exist_ok=True)
    v = understand(text, use_ai, log, overrides)
    log(f"🧠 I understood: {describe(v)}  (via {v['understood_by']})")
    want_vocal = "female" in v["moods"]
    ts = taste()
    cands, seen = [], set()

    def add(t):
        if t and t.get("id") not in seen:
            seen.add(t.get("id"))
            cands.append(t)

    if items:                                            # your own songs: the brain only chooses + orders
        log("Using your songs; I'll choose the best order and parts.")
        for it in engine.expand_playlists(items, log):
            add(load_song(it, work, seg_beats, v["moods"][0] if len(v["moods"]) == 1 else "all", log,
                          want_vocal=want_vocal))
        for t in cands:
            ok = [m for m in v["moods"] if engine.fits_mood(t, m, strict=False)]
            t["want"] = ok[0] if ok else v["moods"][0]
    else:
        pool_n = min(18, round(v["count"] * 1.7) + 2)
        # songs it knows and you liked, that fit the vibe
        liked = [(sid, sc) for sid, sc in ts["songs"].items() if sc > 0 and sid not in ts.get("banned", [])]
        lib = library()
        known = 0
        for sid, _ in sorted(liked, key=lambda x: -x[1]):
            e = lib.get(sid)
            if not e or known >= max(1, v["count"] // 3):
                continue
            t = load_song(f"https://www.youtube.com/watch?v={sid}", work, seg_beats, "all", log, want_vocal=want_vocal)
            if t:
                ok = [m for m in v["moods"] if engine.fits_mood(t, m, strict=False)]
                if ok:
                    t["want"] = ok[0]
                    add(t)
                    known += 1
        # fresh searches for every mood x language (+ artists)
        per_mood = []
        per = max(2, math.ceil((pool_n - known) / max(1, len(v["moods"]))))
        for m in v["moods"]:
            qs = []
            for lang in v["languages"]:
                qs += engine.mood_queries(lang, m)[:2]
                for a in v.get("artists", []):
                    qs.append(f"{a} {engine.mood_info(m)['label'].lower()} songs")
            log(f"--- looking for {engine.mood_info(m)['emoji']} {engine.mood_info(m)['label']} songs ---")
            lst = engine.search_trending(v["languages"][0], per + 2, log, m, queries=qs,
                                         recent=m not in ("retro", "devotional", "sufi"))
            for f in lst:
                f["want"] = m
            per_mood.append(lst)
        found, ids = [], set()                          # take turns between moods, no duplicates
        for k in range(max(len(l) for l in per_mood) if per_mood else 0):
            for lst in per_mood:
                if k < len(lst) and lst[k]["id"] not in ids and lst[k]["id"] not in seen:
                    ids.add(lst[k]["id"])
                    found.append(lst[k])
        log(f"Listening to {min(len(found), pool_n - known)} candidates (songs I already know load instantly)...")
        for f in found[:pool_n - known]:
            if f["id"] in ts.get("banned", []):
                continue
            t = load_song(f["url"], work, seg_beats, f["want"], log, meta=f, want_vocal=want_vocal)
            if t:
                ok = [m for m in [f["want"]] + v["moods"] if engine.fits_mood(t, m, strict=False)]
                if ok:                                  # it may fit another mood of the vibe
                    t["want"] = ok[0]
                    add(t)
                else:
                    log(f"  -> not the vibe: {t['title'][:50]} (sounds {t['mood']})")
    if len(cands) < 2:
        raise RuntimeError("I couldn't find enough songs for that vibe. Try other words, or paste some links.")
    feel(cands)
    order, target = choose_and_order(cands, v, use_taste, log)
    actual = [t["vibe_energy"] for t in order]
    log("🧠 My set list:")
    for k, t in enumerate(order):
        log(f"  {k + 1}. {t['title'][:48]}  — {why_picked(t, k, target, ts)}")
    edits, reasons = shape_mix(order, target, v)
    for r in reasons[1:]:
        log(f"  ↪ into {r['title'][:32]}: {r['why_transition']}")
    left = [t for t in cands if t not in order]
    return {"vibe": v, "tracks": order, "edits": edits, "reasons": reasons,
            "target": [round(x, 3) for x in target], "actual": actual,
            "not_used": [f"{t['title']} (energy {t['vibe_energy']:.2f})" for t in left]}


# ----------------------------------------------------------------------------------------------
# 6. LEARN
# ----------------------------------------------------------------------------------------------
def learn(mix, rating=None, songs=None):
    """mix: the stored brain result. rating: 2 (loved) / 1 (good) / -1 (bad).
    songs: {song_id: +1 (❤️) | -1 (meh) | 'ban' (🚫 never again)}"""
    ts = taste()
    if rating:
        for t in mix["tracks"]:
            sid = t.get("id")
            ts["songs"][sid] = ts["songs"].get(sid, 0) + 0.5 * rating
            ch = (t.get("channel") or "").lower()
            if ch:
                ts["channels"][ch] = ts["channels"].get(ch, 0) + 0.2 * rating
            w = t.get("want")
            if w:
                ts["moods"][w] = ts["moods"].get(w, 0) + 0.3 * rating
            if rating > 0:
                ts["bpm"] = (ts["bpm"] + [t["bpm"]])[-60:]
                ts["energy"] = (ts["energy"] + [t.get("vibe_energy", 0.5)])[-60:]
        for e in mix["edits"][1:]:
            ts["transitions"][e["transition"]] = ts["transitions"].get(e["transition"], 0) + 0.3 * rating
    for sid, val in (songs or {}).items():
        if val == "ban":
            if sid not in ts["banned"]:
                ts["banned"].append(sid)
            ts["songs"][sid] = -3
        else:
            ts["songs"][sid] = float(np.clip(ts["songs"].get(sid, 0) + 1.5 * float(val), -3, 3))
    ts["ratings"] = ts.get("ratings", 0) + 1
    _save(TASTE, ts)
    return summary()


def summary():
    ts, lib = taste(), library()
    likes = sum(1 for v in ts["songs"].values() if v > 0)
    fav = sorted(ts["moods"].items(), key=lambda x: -x[1])[:2]
    s = {"known_songs": len(lib), "ratings": ts.get("ratings", 0), "liked": likes, "banned": len(ts.get("banned", [])),
         "fav_moods": [engine.mood_info(m)["label"] for m, sc in fav if sc > 0],
         "fav_bpm": round(float(np.mean(ts["bpm"]))) if len(ts["bpm"]) >= 3 else None,
         "ai": ollama_model()}
    return s


def reset_taste():
    _save(TASTE, {"songs": {}, "channels": {}, "moods": {}, "transitions": {}, "bpm": [], "energy": [],
                  "banned": [], "ratings": 0})
    return summary()
