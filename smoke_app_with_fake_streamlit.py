"""Run app.py end to end against a fake `streamlit`, to catch runtime errors (bad columns, KeyErrors).

This does NOT check how the page looks. Run the real app with `streamlit run app.py` for that.
Usage: python tests/smoke_app_with_fake_streamlit.py [--click-refresh]
"""
import runpy
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CLICK_REFRESH = "--click-refresh" in sys.argv
SESSION = {}          # persists across reruns, like Streamlit's session_state
calls = {"dataframe": 0, "metric": 0, "chart": 0, "markdown": 0, "rerun": 0, "button_clicked": 0, "success": 0, "error": 0}
FAKE = types.ModuleType("streamlit")


class _Rerun(Exception):
    pass


class Ctx:
    """Context manager whose methods behave like the top-level streamlit functions (e.g. col.slider)."""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __getattr__(self, name):
        return getattr(FAKE, name)


def _count(name):
    def f(*a, **k):
        calls[name] += 1
        return Ctx()
    return f


def _first(options):
    options = list(options)
    return options[0] if options else None


class _CacheData:
    def __call__(self, *a, **k):
        def deco(fn):
            return fn
        return deco(a[0]) if a and callable(a[0]) else deco

    def clear(self):
        pass


def _button(label, **k):
    if "Refresh" in label and CLICK_REFRESH and not SESSION.get("_clicked"):
        SESSION["_clicked"] = True
        calls["button_clicked"] += 1
        return True
    return False


def _rerun():
    calls["rerun"] += 1
    raise _Rerun()


class _ColumnConfig:
    def __getattr__(self, name):
        return lambda *a, **k: {"type": name, "args": a, "kwargs": k}


FAKE.session_state = SESSION
FAKE.dataframe = _count("dataframe")
FAKE.metric = _count("metric")
FAKE.bar_chart = _count("chart")
FAKE.altair_chart = _count("chart")
FAKE.markdown = _count("markdown")
FAKE.success = _count("success")
FAKE.error = _count("error")
for _n in ["title", "caption", "subheader", "header", "write", "info", "warning"]:
    setattr(FAKE, _n, lambda *a, **k: Ctx())
FAKE.set_page_config = lambda **k: None
FAKE.cache_data = _CacheData()
FAKE.button = _button
FAKE.spinner = lambda *a, **k: Ctx()
FAKE.expander = lambda *a, **k: Ctx()
FAKE.sidebar = Ctx()
FAKE.rerun = _rerun
FAKE.columns = lambda spec, **k: [Ctx() for _ in range(spec if isinstance(spec, int) else len(spec))]
FAKE.tabs = lambda names: [Ctx() for _ in names]
FAKE.selectbox = lambda label, options, index=0, **k: list(options)[index] if len(list(options)) else None
FAKE.radio = lambda label, options, **k: _first(options)
FAKE.multiselect = lambda label, options, default=None, **k: list(default) if default else []
FAKE.slider = lambda label, lo=0, hi=100, value=None, step=None, **k: value if value is not None else lo
FAKE.checkbox = lambda label, value=False, **k: value
FAKE.column_config = _ColumnConfig()


def run_once():
    sys.modules["streamlit"] = FAKE
    try:
        import altair  # noqa: F401 - real Streamlit installs it; only stub it when missing
    except ModuleNotFoundError:
        from unittest.mock import MagicMock
        sys.modules["altair"] = MagicMock()
    try:
        runpy.run_path(str(ROOT / "app.py"), run_name="__main__")
    except _Rerun:
        pass


if __name__ == "__main__":
    if CLICK_REFRESH:
        # Point the refresher at a temp dir with fake sources so the test needs no network.
        import tempfile

        from auction import refresh as R

        tmp = Path(tempfile.mkdtemp())
        fake_sources = {"fake ok": lambda d: "ok", "fake fail": lambda d: (_ for _ in ()).throw(RuntimeError("no network in test"))}
        orig = R.run_all
        R.run_all = lambda *a, **k: orig(tmp, fake_sources)
    run_once()
    if CLICK_REFRESH:
        assert calls["button_clicked"] == 1 and calls["rerun"] == 1, calls
        assert "refresh_result" in SESSION and SESSION["refresh_result"]["results"]["fake ok"]["ok"]
        run_once()      # the rerun after the click: should now show one success and one error message
        assert calls["success"] >= 1 and calls["error"] >= 1, calls
    print(calls)
    assert calls["dataframe"] >= 8 and calls["metric"] >= 3 and calls["chart"] >= 3, calls
    print("SMOKE TEST PASSED")
