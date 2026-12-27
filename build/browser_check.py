"""Opens the builder in a hidden browser on a copy of a data folder and checks the screens you name.

    python build/browser_check.py --tabs all --settings all --pages all
    python build/browser_check.py --data DIR --project NAME --tabs Rooms --themes light,dark --shots shots

Without --data it uses the tests' made-up sample project. Name only the screens that changed, and check both themes
when colors or layout changed. It fails (exit code 1) on an app error, a browser error, a page wider than the window,
or a screen that doesn't open. It doesn't judge how a screen looks: use --shots and look at the pictures. They can
show real projects, so keep them out of the repo.

Needs Playwright for Python (install.py setup) and a browser: --browser chrome, msedge, or the path of another one
such as Brave (default: Playwright's own Chromium). The browser runs with a temporary, empty profile and can reach only
the builder. The data is copied to a temporary folder, deleted at the end. The app runs with --python (default: the
Python running this script).
"""
import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from install import app_env, healthy, project_folders, remove, start_server, use_own_data

REPO = Path(__file__).resolve().parent.parent
TABS = ["Project", "Timeline", "Details", "Rooms", "Files", "Build"]
SETTINGS = ["General", "Packet", "Templates", "Saved files", "Appearance", "Backups", "About"]
PAGES = ["Defaults", "Pick Lists"]


def pick(text: str, names: list[str]) -> list[str]:
    if text == "all":
        return names
    chosen = [t.strip() for t in text.split(",") if t.strip()]
    unknown = [c for c in chosen if c not in names]
    if unknown:
        sys.exit(f"Unknown screen: {', '.join(unknown)}. Choose from: {', '.join(names)}")
    return chosen


def make_data(src: Path | None, dst: Path) -> None:
    """A copy of `src`, or the sample. It uses its own folder, and the theme follows the browser."""
    if src:
        if not src.is_dir():
            sys.exit(f"No data folder at {src}")
        shutil.copytree(src, dst, copy_function=shutil.copyfile)
    else:
        sys.path.insert(0, str(REPO / "tests"))
        from conftest import make_sample
        make_sample(dst)
    use_own_data(dst)
    path = dst / "settings.json"
    settings = json.loads(path.read_text("utf-8"))
    settings.pop("theme", None)
    path.write_text(json.dumps(settings, indent=2), "utf-8")


def settle(page) -> None:
    """Wait until Streamlit has finished running."""
    page.wait_for_timeout(400)
    page.wait_for_function("() => !document.querySelector('[data-testid=stStatusWidget]')"
                           " && document.querySelector('[data-testid=stApp]')?.dataset.testScriptState !== 'running'",
                           timeout=60000)
    page.wait_for_timeout(400)


def check(page, name: str, shots: Path | None, problems: list[str]) -> None:
    settle(page)
    for e in page.locator('[data-testid="stException"]:visible').all():
        problems.append(f"{name}: app error: {e.inner_text()[:300]}")
    if page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1"):
        problems.append(f"{name}: wider than the window")
    if shots:
        page.screenshot(path=shots / f"{name.lower().replace(' ', '-')}.png")
    print("checked", name)


def walk(page, a, theme: str, project: Path | None, problems: list[str]) -> None:
    if a.tabs:
        page.locator('.st-key-sb_open [data-testid="stSelectbox"] input').click()
        page.get_by_role("option", name=project.name, exact=False).first.click()
        tabs = page.locator('.st-key-main_tabs [role="tablist"]').first.locator('[role="tab"]')
        tabs.first.wait_for()
        settle(page)
    for t in a.tabs:
        tab = tabs.nth(TABS.index(t))
        tab.click()
        check(page, f"{theme} {t}", a.shots, problems)
        if tab.get_attribute("aria-selected") != "true":
            problems.append(f"{theme} {t}: the tab didn't open")
    for p in a.pages:
        page.locator(".st-key-sb_pages button:visible", has_text=p).first.click()
        page.locator('.st-key-sb_pages button[kind="primary"]:visible', has_text=p).first.wait_for()
        check(page, f"{theme} {p}", a.shots, problems)
    if a.settings:
        page.locator(".st-key-open_settings button:visible").first.click()  # those with a tip are drawn twice
        page.locator(".st-key-settings_nav").wait_for()
        settle(page)
    for s in a.settings:
        option = page.locator('.st-key-settings_nav [role="radiogroup"] label').nth(SETTINGS.index(s))
        option.click()
        check(page, f"{theme} Settings {s}", a.shots, problems)
        if not option.locator("input").is_checked():
            problems.append(f"{theme} Settings {s}: the section didn't open")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, help="data folder to copy; the original is only read (default: a sample)")
    ap.add_argument("--project", default="", help="folder name of the project to open (default: the first)")
    ap.add_argument("--app", type=Path, default=REPO / "app", help="the app folder to run")
    ap.add_argument("--python", default=sys.executable, help="Python that runs the app, e.g. python/python.exe")
    ap.add_argument("--tabs", default="Project", help='comma-separated, "all", or "" for none')
    ap.add_argument("--settings", default="", help='Settings sections, comma-separated or "all"')
    ap.add_argument("--pages", default="", help='"Defaults", "Pick Lists" or "all"')
    ap.add_argument("--themes", default="light", help="light, dark or light,dark")
    ap.add_argument("--width", type=int, default=1500)
    ap.add_argument("--shots", type=Path, help="save a screenshot of each screen in this folder")
    ap.add_argument("--browser", default="", help='"chrome", "msedge" or the path of a browser')
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    a.tabs, a.settings, a.pages = pick(a.tabs, TABS), pick(a.settings, SETTINGS), pick(a.pages, PAGES)
    themes = pick(a.themes, ["light", "dark"])
    from playwright.sync_api import Error, sync_playwright
    if a.shots:
        a.shots.mkdir(parents=True, exist_ok=True)

    problems: list[str] = []
    tmp = Path(tempfile.mkdtemp(prefix="rfp-browser-")).resolve()
    try:
        shutil.copytree(a.app, tmp / "app", ignore=shutil.ignore_patterns("__pycache__"), copy_function=shutil.copyfile)
        for name in ("README.md", "CHANGELOG.md"):  # shown in Settings > About
            if (a.app.parent / name).exists():
                shutil.copyfile(a.app.parent / name, tmp / name)
        make_data(a.data, tmp / "data")
        projects = [p for p in project_folders(tmp / "data") if a.project in ("", p.name)]
        if a.tabs and not projects:
            sys.exit("No such project" if a.project else "The data has no project to open: use --tabs \"\"")
        (tmp / "home").mkdir()
        log_path = tmp / "app.log"
        with open(log_path, "wb") as log:
            server, port = start_server(Path(a.python), tmp / "app", app_env(tmp / "home"), log)
            try:
                if not healthy(server, port):
                    raise RuntimeError("the app didn't start:\n" + log_path.read_text("utf-8", "replace"))
                url = f"http://localhost:{port}/"
                how = {"channel": a.browser} if a.browser in ("chrome", "msedge") else \
                    {"executable_path": a.browser} if a.browser else {}
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(**how)
                    for theme in themes:
                        page = browser.new_page(viewport={"width": a.width, "height": 1000}, color_scheme=theme)
                        page.route(lambda u: not u.startswith((url, "data:", "blob:")), lambda r: r.abort())
                        page.on("pageerror", lambda e, t=theme: problems.append(f"{t}: browser error: {e}"))
                        page.set_default_timeout(15000)
                        try:
                            page.goto(url)
                            page.locator(".st-key-sb_footer").wait_for(timeout=60000)
                            settle(page)
                            walk(page, a, theme, projects[0] if projects else None, problems)
                        except Error as e:
                            problems.append(f"{theme}: a screen didn't open: {str(e)[:400]}")
                            if a.shots:
                                page.screenshot(path=a.shots / f"{theme}-problem.png")
                        page.close()
                    browser.close()
            finally:
                server.kill()  # only the one started here
                server.wait(timeout=20)
        for line in log_path.read_text("utf-8", "replace").splitlines():
            if line.startswith("Traceback") or "Uncaught app exception" in line:
                problems.append(f"app log: {line}")
    finally:
        remove(tmp)
    print("\n".join(["PROBLEMS:"] + problems) if problems else "No problems found.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
