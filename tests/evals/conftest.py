"""Shared fixtures and the per-rule reporter for the deterministic evals."""

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "scripts"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from evals import golden as G  # noqa: E402
from evals.render_run import render  # noqa: E402
from evals.report import Collector, table  # noqa: E402

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

_COLLECTOR = pytest.StashKey[Collector]()


def pytest_configure(config):
    config.addinivalue_line("markers", "rule(name, *cites): the rule a deterministic eval enforces")
    config.stash[_COLLECTOR] = Collector()


def _rule(item):
    m = item.get_closest_marker("rule")
    return (m.args[0], m.args[1:]) if m else (None, ())


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    rule, cites = _rule(item)
    if rule is None:
        return
    doc = (item.function.__doc__ or "").strip().splitlines()
    xfailed = rep.skipped and hasattr(rep, "wasxfail")
    item.config.stash[_COLLECTOR].add(
        item.nodeid, rule, cites, doc[0] if doc else "",
        "xfailed" if xfailed else ("skipped" if rep.skipped else ("passed" if rep.passed else "failed")),
        rep.longrepr if rep.failed or xfailed else None,
        rep.wasxfail if xfailed else None)


def pytest_sessionfinish(session):
    col = session.config.stash.get(_COLLECTOR, None)
    if col and col.tests:
        col.write()


def pytest_terminal_summary(terminalreporter, config):
    col = config.stash.get(_COLLECTOR, None)
    if col and col.tests:
        terminalreporter.write_sep("=", "deterministic evals by rule")
        terminalreporter.write_line(table(col.build()))
        terminalreporter.write_line("report -> evals/reports/deterministic.json")


@pytest.fixture(autouse=True)
def _needs_ffmpeg(request):
    if not HAVE_FFMPEG and request.node.get_closest_marker("rule"):
        pytest.skip("ffmpeg/ffprobe not installed")


@pytest.fixture
def metrics(request):
    """Attach numbers to this test's entry in the report."""
    store = {}
    yield store
    if store:
        request.config.stash[_COLLECTOR].metrics[request.node.nodeid] = store


@pytest.fixture(scope="session")
def oracle_renders(tmp_path_factory):
    """Every oracle EDL rendered once, keyed by fixture name."""
    base = tmp_path_factory.mktemp("oracle")
    return {name: render(G.oracle_edl(name), base / name / "studio") for name in G.names()}
