#!/usr/bin/env python3
"""
wrk_runner.py — Load-generator companion for benchmark.py --remote-wrk wait.

Runs on a separate machine from the Pi. Polls the Pi via SSH for a wrk
request file, runs wrk against the Pi's IP, and sends the output back.

Usage:
    python3 benchmark/wrk_runner.py --pi <ssh-host> --pi-ip <pi-ip> --lua-script wrk_post.lua

Protocol:
    1. benchmark.py (on Pi) writes /tmp/bench_wrk_request.json when ready.
    2. This script polls for that file via SSH.
    3. When found, reads the request (port, threads, connections, duration).
    4. Runs wrk against http://<pi-ip>:<port>/items.
    5. Writes wrk stdout to /tmp/bench_wrk_result.txt on the Pi via SSH.
    6. Loops back to step 2.

Requirements:
    - wrk installed on this machine.
    - SSH access to the Pi without password prompts (key-based auth).
    - wrk_post.lua available locally.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

REQUEST_FILE = "/tmp/bench_wrk_request.json"
RESULT_FILE = "/tmp/bench_wrk_result.txt"
POLL_INTERVAL_S = 1.0


SSH_TIMEOUT = 30
SSH_RETRIES = 3


def ssh_read_file(pi_host: str, path: str) -> str | None:
    """Read a file on the Pi via SSH. Returns content or None if not found."""
    try:
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", pi_host, f"cat {path} 2>/dev/null"],
            capture_output=True, text=True, timeout=SSH_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        print(f"  [ssh] read timed out ({SSH_TIMEOUT}s), will retry next poll",
              flush=True)
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def ssh_delete_file(pi_host: str, path: str) -> None:
    """Delete a file on the Pi via SSH. Best-effort, no error on failure."""
    try:
        subprocess.run(
            ["ssh", "-o", "BatchMode=yes", pi_host, f"rm -f {path}"],
            capture_output=True, text=True, timeout=SSH_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        pass


def ssh_write_file(pi_host: str, path: str, content: str) -> bool:
    """Write content to a file on the Pi via SSH (atomic, with retries).

    Writes to a temp file first, then renames to the target path.
    Retries on timeout/transient SSH failures.
    """
    tmp = path + ".tmp"
    for attempt in range(1, SSH_RETRIES + 1):
        try:
            result = subprocess.run(
                ["ssh", "-o", "BatchMode=yes", pi_host, f"cat > {tmp} && mv {tmp} {path}"],
                input=content, capture_output=True, text=True, timeout=SSH_TIMEOUT,
            )
            return result.returncode == 0
        except subprocess.TimeoutExpired:
            print(f"  [ssh] write attempt {attempt}/{SSH_RETRIES} timed out, retrying...",
                  flush=True)
    return False


def _parse_duration_s(duration: str) -> int:
    """Parse wrk duration string (e.g. '30s', '1m') to seconds."""
    s = duration.strip().lower()
    if s.endswith("m"):
        return int(s[:-1]) * 60
    if s.endswith("h"):
        return int(s[:-1]) * 3600
    return int(s.rstrip("s"))


def run_wrk(
    pi_ip: str,
    port: int,
    threads: int,
    connections: int,
    duration: str,
    lua_script: str,
) -> tuple[bool, str]:
    """Run wrk. Returns (success, stdout_or_error)."""
    url = f"http://{pi_ip}:{port}/items"
    cmd = [
        "wrk",
        f"-t{threads}",
        f"-c{connections}",
        f"-d{duration}",
        "-T30s",
        "-L",
        "-s", lua_script,
        url,
    ]
    wrk_timeout = _parse_duration_s(duration) + 60
    print(f"  [wrk] {' '.join(cmd)}", flush=True)
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=wrk_timeout)
    except subprocess.TimeoutExpired:
        return False, f"ERROR: wrk timed out after {wrk_timeout}s"
    except FileNotFoundError:
        return False, "ERROR: wrk not found — install wrk before running this script"

    if out.returncode != 0:
        return False, f"ERROR: wrk exited {out.returncode}: {out.stderr.strip()[:200]}"

    return True, out.stdout


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Load-generator companion for benchmark.py --remote-wrk wait",
    )
    parser.add_argument("--pi", required=True,
                        help="SSH host for the Pi (e.g. 'pi' or 'user@192.168.1.171')")
    parser.add_argument("--pi-ip", required=True,
                        help="Pi IP reachable from this machine (e.g. '192.168.1.158')")
    parser.add_argument("--lua-dir", required=True,
                        help="Local directory containing wrk Lua scripts on this machine")
    args = parser.parse_args()

    lua_dir = Path(args.lua_dir).expanduser()
    if not lua_dir.is_dir():
        print(f"[ERROR] Lua script directory not found: {lua_dir}", file=sys.stderr)
        sys.exit(1)

    # Verify SSH connectivity
    print(f"[info] Verifying SSH to {args.pi}...", flush=True)
    try:
        check = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", args.pi, "echo ok"],
            capture_output=True, text=True, timeout=10,
        )
        if check.returncode != 0 or "ok" not in check.stdout:
            print(f"[ERROR] SSH to {args.pi} failed: {check.stderr.strip()}", file=sys.stderr)
            sys.exit(1)
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        print(f"[ERROR] SSH check failed: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"[info] SSH OK. Polling for requests on {args.pi}:{REQUEST_FILE}", flush=True)
    print(f"[info] wrk target: http://{args.pi_ip}:<port>/items", flush=True)
    print(f"[info] Lua script dir: {lua_dir}", flush=True)
    print("[info] Waiting for benchmark.py to create request...\n", flush=True)

    run_count = 0
    json_fail_count = 0
    _MAX_JSON_FAILURES = 3
    try:
        while True:
            content = ssh_read_file(args.pi, REQUEST_FILE)
            if content is None:
                json_fail_count = 0
                time.sleep(POLL_INTERVAL_S)
                continue

            try:
                request = json.loads(content)
            except json.JSONDecodeError:
                json_fail_count += 1
                print(f"[WARN] Invalid JSON in request file "
                      f"({json_fail_count}/{_MAX_JSON_FAILURES})", flush=True)
                if json_fail_count >= _MAX_JSON_FAILURES:
                    print("[ERROR] Persistent bad JSON — deleting request file",
                          flush=True)
                    ssh_delete_file(args.pi, REQUEST_FILE)
                    json_fail_count = 0
                time.sleep(POLL_INTERVAL_S)
                continue
            json_fail_count = 0

            # Check for sentinel quit command from benchmark.py
            if request.get("command") == "quit":
                ssh_delete_file(args.pi, REQUEST_FILE)
                print(f"\n[done] Received quit signal. "
                      f"{run_count} wrk runs completed.", flush=True)
                return

            run_count += 1
            port = request["port"]
            threads = request.get("threads", 4)
            connections = request.get("connections", 50)
            duration = request.get("duration", "30s")
            endpoint = request.get("endpoint", "post")
            lua_script_name = request.get("lua_script", "wrk_post.lua")

            lua_path = lua_dir / lua_script_name
            if not lua_path.exists():
                print(f"[ERROR] Lua script not found: {lua_path}", file=sys.stderr, flush=True)
                lua_path = lua_dir / "wrk_post.lua"  # fallback

            # Delete request file BEFORE running wrk to prevent
            # re-processing the same request on SSH write failure.
            ssh_delete_file(args.pi, REQUEST_FILE)

            print(f"[run {run_count}] endpoint={endpoint} port={port} threads={threads} "
                  f"connections={connections} duration={duration} lua={lua_script_name}", flush=True)

            success, output = run_wrk(
                pi_ip=args.pi_ip,
                port=port,
                threads=threads,
                connections=connections,
                duration=duration,
                lua_script=str(lua_path),
            )

            if success:
                m = re.search(r"Requests/sec:\s+([\d.]+)", output)
                rps = m.group(1) if m else "?"
                print(f"  [wrk] done — {rps} req/s", flush=True)
            else:
                print(f"  [wrk] FAILED: {output}", flush=True)

            # Send result to Pi
            if not ssh_write_file(args.pi, RESULT_FILE, output):
                print("[ERROR] Failed to write result to Pi after retries!",
                      file=sys.stderr, flush=True)

            print(flush=True)

    except KeyboardInterrupt:
        print(f"\n[done] {run_count} wrk runs completed.", flush=True)


if __name__ == "__main__":
    main()
