"""Build the portable Windows python\\ folder (works from Windows, macOS or Linux).

    python build/make_python.py [--out DIR]

Downloads the official embeddable-style CPython from the "python" NuGet package
(version in build/python-version.txt) and installs build/requirements.txt as
Windows wheels into it. Only needed when Python, a library or this script changes.
"""
import argparse
import io
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent


# Installed with Streamlit or Python but never used by the builder; removed to shrink the
# full zip. Streamlit only imports pydeck/altair when drawing a map or
# chart, which the builder never does. pip/ensurepip only install libraries.
PRUNE = ("pydeck", "altair", "pip")


def prune(out: Path) -> None:
    site = out / "Lib" / "site-packages"
    for name in PRUNE:
        for p in list(site.glob(name)) + list(site.glob(f"{name}-*.dist-info")):
            shutil.rmtree(p, ignore_errors=True)
    shutil.rmtree(site / "share", ignore_errors=True)  # pydeck's notebook files
    for pkg in ("numpy", "pandas", "pyarrow"):  # their own test suites (~30 MB)
        for t in list((site / pkg).rglob("tests")):
            if t.is_dir():
                shutil.rmtree(t, ignore_errors=True)
    shutil.rmtree(out / "Lib" / "ensurepip", ignore_errors=True)
    for exe in (out / "Scripts").glob("pip*") if (out / "Scripts").is_dir() else []:
        exe.unlink()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "python"), help="where to put the python folder")
    args = ap.parse_args()
    out = Path(args.out)
    version = (HERE / "python-version.txt").read_text().strip()
    url = f"https://api.nuget.org/v3-flatcontainer/python/{version}/python.{version}.nupkg"
    print(f"Downloading Python {version} ...")
    data = urllib.request.urlopen(url, timeout=300).read()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            if name.startswith("tools/") and not name.endswith("/"):
                dest = out / name[len("tools/"):]
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(name))
    site = out / "Lib" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    print("Installing Windows wheels ...")
    subprocess.check_call([
        sys.executable, "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check",
        "--target", str(site), "--platform", "win_amd64", "--python-version", "3.13",
        "--implementation", "cp", "--only-binary=:all:", "-r", str(HERE / "requirements.txt"),
        "-c", str(HERE / "constraints.txt")])
    prune(out)
    for cache in out.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    print(f"Done: {out}")


if __name__ == "__main__":
    main()
