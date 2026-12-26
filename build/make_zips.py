"""Make the two release zips from this repo.

    python build/make_zips.py [--python DIR] [--out DIR] [--with-readme] [--with-launcher]

- "RFP Builder vX.Y.Z (full).zip": an "RFP Builder" folder with the launcher, README,
  CHANGELOG, app\\, python\\ and an empty data\\ folder.
- "RFP Builder vX.Y.Z (app only).zip": app\\ and CHANGELOG.md at the top level (no root
  folder), plus README.md and the launcher when --with-readme / --with-launcher.
Skip the full zip with --app-only (when Python and libraries haven't changed).
Both zips go through build/privacy_scan.py; a problem stops the build.
"""
import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
NAME = "RFP Builder"
LAUNCHER = "RFP Builder.bat"


def app_files():
    for f in sorted((REPO / "app").rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
            yield f, f.relative_to(REPO).as_posix()


def write(z: zipfile.ZipFile, src: Path, arc: str) -> None:
    z.write(src, arc, compress_type=zipfile.ZIP_DEFLATED)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=str(REPO / "python"), help="the built python folder")
    ap.add_argument("--out", default=str(REPO / "dist"))
    ap.add_argument("--with-readme", action="store_true")
    ap.add_argument("--with-launcher", action="store_true")
    ap.add_argument("--app-only", action="store_true", help="skip the full zip")
    args = ap.parse_args()
    version = (REPO / "app" / "VERSION.txt").read_text().splitlines()[0].strip()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    made = []

    app_zip = out / f"{NAME} v{version} (app only).zip"
    with zipfile.ZipFile(app_zip, "w") as z:
        for f, arc in app_files():
            write(z, f, arc)
        write(z, REPO / "CHANGELOG.md", "CHANGELOG.md")
        if args.with_readme:
            write(z, REPO / "README.md", "README.md")
        if args.with_launcher:
            write(z, REPO / LAUNCHER, LAUNCHER)
    made.append(app_zip)

    if not args.app_only:
        py = Path(args.python)
        if not (py / "python.exe").exists():
            print(f"No python.exe in {py}: run build/make_python.py first, or use --app-only.")
            return 1
        # no file in python\\ may hold the build PC's folders (they can include a user name)
        marks = {str(py.resolve()), str(REPO), str(Path(sys.executable).resolve().parent)}
        marks = [m.encode() for m in marks] + [m.encode("utf-16-le") for m in marks]
        bad = [f for f in py.rglob("*") if f.is_file() and any(m in f.read_bytes() for m in marks)]
        if bad:
            print(f"{len(bad)} files in python\\ hold a build folder path (e.g. {bad[0]}): "
                  "rebuild python\\.")
            return 1
        full_zip = out / f"{NAME} v{version} (full).zip"
        with zipfile.ZipFile(full_zip, "w") as z:
            for name in (LAUNCHER, "README.md", "CHANGELOG.md"):
                write(z, REPO / name, f"{NAME}/{name}")
            for f, arc in app_files():
                write(z, f, f"{NAME}/{arc}")
            z.writestr(f"{NAME}/data/", "")
            for f in sorted(py.rglob("*")):  # with its precompiled .pyc files (make_python.py)
                if f.is_file():
                    write(z, f, f"{NAME}/python/{f.relative_to(py).as_posix()}")
        made.append(full_zip)

    scan = subprocess.run([sys.executable, str(HERE / "privacy_scan.py"), *map(str, made)])
    if scan.returncode:
        for m in made:
            m.unlink()
        print("Zips removed: fix the privacy problems above first.")
        return 1
    for m in made:
        print(f"{m.name}: {m.stat().st_size / 1024 / 1024:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
