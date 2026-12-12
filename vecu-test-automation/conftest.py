"""
conftest.py - shared pytest setup for every lab (pytest loads it automatically).

Java bridge: this file is where JUnit 5 extensions and shared @BeforeAll code
would live. Fixtures defined here can be used by any test just by naming them
as a parameter (pytest injects them, like Spring's @Autowired).

Two jobs:
  1. Fixtures: `lib` (the real C code, loaded once) and `bench` (a fresh SIL
     bench per test: plant + ECU + rest-bus on the virtual CAN bus).
  2. Traceability: @pytest.mark.req("REQ-CC-005") puts the requirement ID into
     the JUnit XML report, so lab2's matrix can link requirements to results.
"""
import re

import pytest

from vecutest import config

REQ_ID = re.compile(r"^REQ-CC-\d{3}$")


def pytest_collection_modifyitems(config, items):
    for item in items:
        ids = [i for m in item.iter_markers("req") for i in m.args]
        bad = [i for i in ids if not REQ_ID.match(i)]
        if bad:
            raise pytest.UsageError(f"{item.nodeid}: malformed requirement id(s) {bad}")
        if ids:
            item.user_properties.append(("requirements", " ".join(sorted(set(ids)))))
        level = item.get_closest_marker("level")
        if level:
            item.user_properties.append(("level", level.args[0]))


@pytest.fixture(scope="session")
def lib():
    """The real cruise-control C code, compiled for the PC (build/sil)."""
    from vecutest.sil import SilLibrary
    if not config.SIL_LIB.exists():
        pytest.fail(f"{config.SIL_LIB} missing: run `make sil-lib` first")
    return SilLibrary()


@pytest.fixture
def cruise(lib):
    """A fresh controller for each test, like `new CruiseControl()` in @BeforeEach."""
    return lib.cruise()


def _bench_name(request):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.name)[:80]


@pytest.fixture
def bench(request):
    """A fresh SIL bench per test. Options via @pytest.mark.bench(restbus=False, restbus_args=[...])."""
    from vecutest.bench import SilBench
    opts = request.node.get_closest_marker("bench")
    kwargs = dict(opts.kwargs) if opts else {}
    b = SilBench(_bench_name(request), **kwargs)
    yield b
    b.close()
    request.node.user_properties.append(("trace", str(b.trace_path)))


def pytest_configure(config):
    config.addinivalue_line("markers", "bench(**options): options for the SIL bench fixture")
