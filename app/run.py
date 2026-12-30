"""Runs the app for "RFP Builder.bat", and installs an update once the app has stopped for it (updates.py).

    run.py                  start the app; returns when it stops
    run.py --check          check that the app's files and libraries load, without starting it
    run.py --finish-update  used by an update that also replaces the python folder
"""
import os
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
sys.dont_write_bytecode = True

import updates  # noqa: E402


def check() -> int:
    for path in APP.rglob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
    updates.clean_python(APP.parent)
    import streamlit
    if not streamlit.__version__:  # it can't show a page without one
        return 1
    from packet import assemble, docx_export, library, model, pages, preview, safety  # noqa: F401
    return 0


def show_address(stopped: threading.Event) -> None:
    """Say where the app is, once it answers. It looks like Streamlit's own message, which is turned off in
    config.toml because a tip for programmers comes with it."""
    while not stopped.wait(0.3):
        if updates._answers():
            os.system("")  # turns on colors in the black window
            blue, bold, plain = "\033[34m", "\033[1m", "\033[0m"
            print(f"\n  {blue}{bold}You can now view RFP Builder in your browser.{plain}\n\n"
                  f"  {blue}URL: {plain}{bold}http://localhost:{updates.port()}{plain}\n", flush=True)
            return


def main() -> int:
    if "--check" in sys.argv:
        return check()
    if "--finish-update" in sys.argv:
        return updates.finish(APP.parent)
    updates.clean()
    updates.clean_python(APP.parent)
    signal.signal(signal.SIGINT, lambda *_: None)  # Ctrl+C stops the app, and then this
    with tempfile.TemporaryDirectory(prefix="rfp-builder-run-") as folder:
        handoff = Path(folder) / "update.txt"
        stopped = threading.Event()
        threading.Thread(target=show_address, args=(stopped,), daemon=True).start()
        code = subprocess.run([sys.executable, "-m", "streamlit", "run", "app.py"], cwd=APP,
                              env={**os.environ, updates.HANDOFF: str(handoff)}).returncode
        stopped.set()
        work = Path(handoff.read_text("utf-8")) if handoff.exists() else None
    return updates.install(APP.parent, work) if work else code


if __name__ == "__main__":
    sys.exit(main())
