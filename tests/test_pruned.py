"""The full zip leaves out pydeck and altair (see build/make_python.py): the app must not need them."""
import os
import subprocess
import sys
import textwrap

from conftest import REPO


def test_app_runs_without_pruned_libraries(data_root, tmp_path):
    block = tmp_path / "block"
    block.mkdir()
    (block / "sitecustomize.py").write_text(textwrap.dedent("""
        import sys
        class _Block:
            def find_spec(self, name, path=None, target=None):
                if name.split('.')[0] in ('pydeck', 'altair'):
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
