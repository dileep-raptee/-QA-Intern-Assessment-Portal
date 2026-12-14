#!/usr/bin/python3 -I
"""Run a submitted script against an empty exercise portal on private loopback."""
import json
import os
import secrets
import subprocess
import sys
import time


def docker(*args, **kwargs):
    return subprocess.run(["/usr/bin/docker", *args], check=True, **kwargs)


def run(code):
    started = time.monotonic()
    ident = secrets.token_hex(12)
    target, runner = "qa-target-" + ident, "qa-run-" + ident
    limits = ["--read-only", "--user", "1000:1000", "--cap-drop=ALL",
              "--security-opt=no-new-privileges", "--pids-limit=160",
              "--cpus=1", "--log-driver=none", "--init", "--pull=never"]
    try:
        docker("run", "-d", "--name", target, "--network=none", *limits,
               "--memory=384m", "--tmpfs=/tmp:size=32m,mode=1777",
               "-e", "QA_DATA_DIR=/tmp", "-e", "QA_TEST_MODE=target",
               "-e", "QA_ADMIN_PASSWORD=" + secrets.token_hex(32),
               "qa-exercise:local", stdout=subprocess.DEVNULL, timeout=12)
        # The tests see a disposable target at the same URL used in the exercise.
        # No host directory, Docker socket, metadata endpoint or live DB is exposed.
        command = """
set -eu
cd /tmp
cat > test_assessment.py
for i in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:5000/health >/dev/null 2>&1; then break; fi
  sleep .25
done
set +e
timeout -k 1 20 python -m pytest -v --tb=short -p no:cacheprovider test_assessment.py >result 2>&1
status=$?
head -c 24000 result
exit "$status"
"""
        result = subprocess.run(
            ["/usr/bin/docker", "run", "-i", "--name", runner, *limits,
             "--network=container:" + target, "--memory=1100m", "--shm-size=160m",
             "--tmpfs=/tmp:size=192m,mode=1777", "-e", "HOME=/tmp",
             "-e", "PORTAL_BASE_URL=http://127.0.0.1:5000",
             "qa-pytest:local", "sh", "-c", command],
            input=code, capture_output=True, timeout=40,
        )
        expired = result.returncode in (124, 137)
        return dict(stdout=result.stdout.decode(errors="replace"), stderr=result.stderr[:4096].decode(errors="replace"),
                    returncode=result.returncode, timed_out=expired, duration_ms=int(1000*(time.monotonic()-started)))
    except subprocess.TimeoutExpired:
        return dict(stdout="", stderr="Test worker timed out.", returncode=-1, timed_out=True,
                    duration_ms=int(1000*(time.monotonic()-started)))
    finally:
        subprocess.run(["/usr/bin/docker", "rm", "-f", runner, target],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)


if __name__ == "__main__":
    os.chdir("/")
    code = sys.stdin.buffer.read(51201)
    if len(code) > 51200:
        sys.exit("Submission exceeds 50 KiB")
    print(json.dumps(run(code)))
