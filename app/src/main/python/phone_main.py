"""
Starts DJMixer's engine inside the Android app (called from MixService via Chaquopy).
Everything runs on the phone: the web interface is served at 127.0.0.1 and shown in the app's WebView.
"""
import os
import sys
import threading


def start(files_dir, cache_dir, qjs_path, port=5050):
    os.environ["DJMIXER_HOME"] = files_dir                 # mixes, guides, the Brain's library + taste
    os.environ["DJMIXER_QJS"] = qjs_path                   # QuickJS: yt-dlp needs a JS engine for YouTube
    os.environ.setdefault("TMPDIR", cache_dir)
    try:
        import certifi                                    # HTTPS certificates for YouTube
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except Exception:
        pass
    if os.path.exists(qjs_path):
        try:
            os.chmod(qjs_path, 0o755)
        except OSError:
            pass
    import app                                            # the same app as on the PC
    print("DJMixer engine running on the phone", file=sys.stderr)
    app.app.run(host="127.0.0.1", port=int(port), debug=False, threaded=True, use_reloader=False)


def start_in_thread(*a):
    threading.Thread(target=start, args=a, daemon=True).start()
