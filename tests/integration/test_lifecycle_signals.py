import subprocess
import sys
import textwrap
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX signal semantics only")

_CHILD_TEMPLATE = """
import signal
import sys
import time
import nosql_trace as nt

{extra_setup}

nt.configure(
    mongo_uri="mongodb://192.0.2.1:1/?connectTimeoutMS=100",
    db_name="d",
    server_selection_timeout_ms=100,
    connect_timeout_ms=100,
)

print("ready", flush=True)
time.sleep(30)
"""


def _run_child(extra_setup: str = "") -> subprocess.Popen:
    script = _CHILD_TEMPLATE.format(extra_setup=extra_setup)
    proc = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    line = proc.stdout.readline()
    assert line.strip() == "ready", proc.stderr.read()
    return proc


def test_sigterm_exits_within_timeout():
    proc = _run_child()
    try:
        proc.send_signal(15)  # SIGTERM
        proc.wait(timeout=15)
        assert proc.returncode is not None
    finally:
        if proc.poll() is None:
            proc.kill()


def test_preinstalled_handler_still_runs():
    extra_setup = textwrap.dedent(
        """
        def _prev(signum, frame):
            with open("marker.txt", "w") as f:
                f.write("ran")
            sys.exit(7)

        signal.signal(signal.SIGTERM, _prev)
        """
    )
    proc = _run_child(extra_setup=extra_setup)
    try:
        proc.send_signal(15)
        proc.wait(timeout=15)
        assert proc.returncode == 7
    finally:
        if proc.poll() is None:
            proc.kill()
