"""The full zip leaves out some libraries and parts of others (see build/make_python.py): the app must not
need them."""
import os
import subprocess
import sys
import textwrap

from conftest import REPO


def test_prune_takes_only_what_is_listed(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_python", REPO / "build" / "make_python.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    site = tmp_path / "Lib" / "site-packages"
    js = "streamlit/static/static/js/"
    keep = ["pyarrow/arrow.dll", "pyarrow/arrow_compute.dll", "pyarrow/lib.cp313-win_amd64.pyd", "PIL/_webp.pyd",
            "PIL/_imaging.cp313-win_amd64.pyd", js + "index.abc.js", "numpy/__init__.py",
            "pyarrow/arrow_python.dll", "pyarrow/_compute.cp313-win_amd64.pyd", "lxml/etree.cp313-win_amd64.pyd"]
    drop = ["pyarrow/arrow_flight.dll", "pyarrow/arrow_s3.dll", "pyarrow/_flight.cp313-win_amd64.pyd",
            "pyarrow/arrow.lib", "pyarrow/include/arrow/api.h", "PIL/_avif.cp313-win_amd64.pyd",
            js + "PlotlyChart.abc.js", js + "elk-X.abc.js", "altair/__init__.py",
            "pyarrow/parquet.dll", "pyarrow/_dataset_parquet.cp313-win_amd64.pyd", "pyarrow/arrow_acero.dll",
            "lxml/objectify.cp313-win_amd64.pyd", "lxml/etree.pyx", "lxml/isoschematron/__init__.py",
            "numpy/__init__.pyi"]
    for name in keep + drop:
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text("x")
    tool.prune(tmp_path)
    assert all((site / n).exists() for n in keep)
    assert not any((site / n).exists() for n in drop)


def test_app_runs_without_pruned_libraries(data_root, tmp_path):
    block = tmp_path / "block"
    block.mkdir()
    (block / "sitecustomize.py").write_text(textwrap.dedent("""
        import sys
        class _Block:
            def find_spec(self, name, path=None, target=None):
                if name.split('.')[0] in ('pydeck', 'altair') or name in (
                        'pyarrow._flight', 'pyarrow._s3fs', 'pyarrow._substrait', 'pyarrow._orc',
                        'pyarrow._gcsfs', 'pyarrow._azurefs', 'pyarrow._hdfs',
                        'pyarrow._parquet_encryption', 'PIL._avif', 'pyarrow._parquet',
                        'pyarrow._dataset', 'pyarrow._acero', 'lxml.objectify',
                        'lxml.isoschematron', 'pydoc_data'):
                    raise ImportError('left out of the full zip: ' + name)
        sys.meta_path.insert(0, _Block())
    """))
    code = textwrap.dedent(f"""
        import sys
        sys.path.insert(0, {str(REPO / 'tests')!r})
        from pathlib import Path
        from conftest import start_app
        at = start_app(Path({str(data_root)!r}))
        for tab in ["1 · Project", "2 · Timeline", "3 · Details", "4 · Rooms", "5 · Files", "6 · Build"]:
            at.session_state["main_tabs"] = tab
            at.run()
            assert not at.exception, at.exception
        print("OK")
    """)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(block), os.environ.get("PYTHONPATH", "")]), HOME=str(tmp_path / "home"))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                       timeout=600)
    assert "OK" in r.stdout, r.stderr[-2000:]
