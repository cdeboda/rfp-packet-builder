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
# Parts of the libraries that stay (58 MB in v2.3.0, about 19 MB more in v2.4.3): network, exchange and data file
# formats, the AVIF picture format, Streamlit's chart and map drawing, lxml's extra XML tools, type hints for code
# editors, and files only needed to compile other programs against them.
# tests/test_pruned.py runs the app with these blocked.
PRUNE_FILES = (
    "pyarrow/arrow_flight.dll", "pyarrow/arrow_s3.dll", "pyarrow/arrow_substrait.dll",
    "pyarrow/_flight.*.pyd", "pyarrow/_s3fs.*.pyd", "pyarrow/_substrait.*.pyd", "pyarrow/_orc.*.pyd",
    "pyarrow/_gcsfs.*.pyd", "pyarrow/_azurefs.*.pyd", "pyarrow/_hdfs.*.pyd",
    "pyarrow/_parquet_encryption.*.pyd", "PIL/_avif.*.pyd",
    "pyarrow/parquet.dll", "pyarrow/_parquet.*.pyd", "pyarrow/arrow_dataset.dll", "pyarrow/_dataset*.pyd",
    "pyarrow/arrow_acero.dll", "pyarrow/_acero.*.pyd", "pyarrow/_pyarrow_cpp_tests.*.pyd",
    "pyarrow/arrow_python_flight.dll", "pyarrow/arrow_python_parquet_encryption.dll",
    "lxml/objectify.*", "**/*.pyi",
    *(f"streamlit/static/static/js/{n}*.js" for n in (
        "PlotlyChart.", "DeckGlJsonChart.", "EChartsChart.", "GraphVizChart.", "elk-", "embed.")),
)
PRUNE_SOURCE = (".lib", ".h", ".hpp", ".pyx", ".pxi", ".pxd", ".cc", ".fbs")  # in pyarrow and lxml


def prune(out: Path) -> None:
    site = out / "Lib" / "site-packages"
    for name in PRUNE:
        for p in list(site.glob(name)) + list(site.glob(f"{name}-*.dist-info")):
            shutil.rmtree(p, ignore_errors=True)
    shutil.rmtree(site / "share", ignore_errors=True)  # pydeck's notebook files
    # pip's command launchers (streamlit.exe etc.): unused, and they hold the build PC's Python path
    shutil.rmtree(site / "bin", ignore_errors=True)
    for pkg in ("numpy", "pandas", "pyarrow"):  # their own test suites (~30 MB)
        for t in list((site / pkg).rglob("tests")):
            if t.is_dir():
                shutil.rmtree(t, ignore_errors=True)
    for pattern in PRUNE_FILES:
        for f in list(site.glob(pattern)):
            f.unlink()
    for pkg in ("pyarrow", "lxml"):
        for f in list((site / pkg).rglob("*")):
            if f.is_file() and f.suffix in PRUNE_SOURCE:
                f.unlink()
    for d in (out / "include", out / "libs", site / "pyarrow" / "include", site / "numpy" / "_core" / "include",
              site / "lxml" / "includes", site / "lxml" / "isoschematron",
              out / "Lib" / "pydoc_data"):  # Python's own help texts
        shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(out / "Lib" / "ensurepip", ignore_errors=True)
    for exe in (out / "Scripts").glob("pip*") if (out / "Scripts").is_dir() else []:
        exe.unlink()


def precompile(out: Path) -> None:
    """Ship ready-to-run .pyc files so the first start doesn't compile every library (v2.1.0).

    Hash-based and unchecked: zip and OneDrive can change file times, which would make
    time-checked .pyc files look stale. The build folder is stripped from the paths stored in
    them, so no build PC's folder names end up in the zip."""
    import compileall
    import py_compile
    ok = compileall.compile_dir(
        str(out / "Lib"), quiet=1, stripdir=str(out), workers=0,
        invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    if not ok:
        print("Note: some files didn't compile (normal for a few test and template files).")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "python"), help="where to put the python folder")
    args = ap.parse_args()
    out = Path(args.out)
    version = (HERE / "python-version.txt").read_text().strip()
    minor = version.rpartition(".")[0]
    if "%d.%d" % sys.version_info[:2] != minor:  # .pyc files only work in the Python that made them
        sys.exit(f"Run this with Python {minor}, the bundled version.")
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
        "--target", str(site), "--platform", "win_amd64", "--python-version", minor,
        "--implementation", "cp", "--only-binary=:all:", "-r", str(HERE / "requirements.txt"),
        "-c", str(HERE / "constraints.txt")])
    prune(out)
    for cache in out.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    precompile(out)
    print(f"Done: {out}")


if __name__ == "__main__":
    main()
