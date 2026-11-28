# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded local layout process; no credentials forwarded into PDF parsing."""
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time


def limits():
    resource.setrlimit(resource.RLIMIT_CPU, (240, 240))
    resource.setrlimit(resource.RLIMIT_FSIZE, (100 * 1024 * 1024, 100 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def worker_environment(scratch, assets):
    home = scratch / "home"
    cache = home / ".cache" / "babeldoc"
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name in ("cmap", "fonts", "models", "tiktoken", "ocr"):
        link = cache / name
        if not link.is_symlink():
            link.symlink_to(assets / name, target_is_directory=True)
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
    env.update(HOME=str(home), TMPDIR=str(scratch), PYTHONDONTWRITEBYTECODE="1",
               TOKENIZERS_PARALLELISM="false")
    return env


def run_worker(arguments, scratch, assets):
    env = worker_environment(scratch, assets)
    with open(scratch / "worker.log", "wb") as log:
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("layout_worker.py")), *map(str, arguments)],
            env=env, stdout=log, stderr=log, start_new_session=True, preexec_fn=limits,
        )
        deadline = time.monotonic() + 300
        try:
            while process.poll() is None:
                if time.monotonic() >= deadline:
                    raise ValueError("PDF layout timed out")
                rss_kb = 0
                if sys.platform == "linux":
                    try:
                        status = Path(f"/proc/{process.pid}/status").read_text()
                        rss_kb = next((int(line.split()[1]) for line in status.splitlines()
                                       if line.startswith("VmRSS:")), 0)
                    except FileNotFoundError:
                        pass  # The worker exited between poll and observation.
                else:
                    rss = subprocess.run(["ps", "-o", "rss=", "-p", str(process.pid)],
                                         capture_output=True, text=True, timeout=2)
                    rss_kb = int(rss.stdout.strip() or "0")
                if rss_kb > 2 * 1024 * 1024:
                    raise ValueError("PDF layout memory limit exceeded")
                time.sleep(.1)
            if process.returncode:
                # Logs can contain extracted document text. They stay in the private job directory.
                error_file = scratch / "error.json"
                code = json.loads(error_file.read_text()).get("code") if error_file.exists() else None
                safe_codes = {"SCAN", "OVERFLOW", "FONT", "CHANGED_VALUES", "LIMIT", "UNSUPPORTED"}
                raise ValueError("PDF layout failed" + (": " + code if code in safe_codes else ""))
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
