"""Starts the phone engine the way the app does (numpy-only, no FFmpeg) and checks every page loads."""
import os, sys, tempfile
os.environ["DJMIXER_LITE"] = "1"
os.environ["DJMIXER_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app", "src", "main", "python"))
import media
media.FFMPEG = None
import app
c = app.app.test_client()
bad = 0
for url in ["/", "/brain/status", "/manifest.json", "/icon.svg", "/sw.js", "/queue"]:
    r = c.get(url)
    print(url, r.status_code)
    bad += r.status_code != 200
html = c.get("/").data.decode()
for must in ("DJ Brain", "Quick Mix", "Studio", "moodChips"):
    if must not in html:
        print("missing in page:", must); bad += 1
sys.exit(1 if bad else 0)
