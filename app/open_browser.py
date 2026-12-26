"""Opens the browser once the builder's server answers, so the first page never shows "can't connect".

Started in the background by "RFP Builder.bat". Gives up quietly after 2 minutes."""
import sys
import time
import urllib.request
import webbrowser

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8501"
# Check at 127.0.0.1 (where the server listens): "localhost" can try IPv6 first and stall ~2 s per check.
CHECK = URL.replace("://localhost", "://127.0.0.1", 1)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never send localhost through a proxy

deadline = time.time() + 120
while time.time() < deadline:
    try:
        with opener.open(CHECK + "/_stcore/health", timeout=2) as r:
            if r.status == 200:
                webbrowser.open(URL)
                break
    except Exception:  # noqa: BLE001 - not up yet
        pass
    time.sleep(0.5)
