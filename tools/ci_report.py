"""Emit GitHub workflow annotations from local result files.

CI logs/artifacts may be unreachable from some networks; annotations travel
with the check run and are visible via `gh run view`. Usage:

    python tools/ci_report.py --pytest-log pytest.log --label ubuntu
    python tools/ci_report.py --manifest screenshots/manifest.json
    python tools/ci_report.py --live live-feeds/live-feeds.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def fix_stdio() -> None:
    """Make console output Unicode-safe (Windows cp1252 would crash on ⚪/فا)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def read_log(path: str) -> str:
    """Read a CI log regardless of the encoding PowerShell's tee used."""
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    return raw.decode("utf-8", errors="replace")


def esc(text: str) -> str:
    return str(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def error(title: str, message: str, file: str = "", line: int = 0) -> None:
    loc = f" file={file},line={line}" if file else ""
    print(f"::error title={esc(title)}{loc}::{esc(message)[:4000]}", flush=True)


def notice(title: str, message: str) -> None:
    print(f"::notice title={esc(title)}::{esc(message)[:4000]}", flush=True)


def report_pytest(path: str, label: str) -> None:
    text = read_log(path)
    failed = re.findall(r"^FAILED (\S+)(?: - (.*))?$", text, re.M)
    errors = re.findall(r"^ERROR (\S+)(?: - (.*))?$", text, re.M)
    summary = [ln for ln in text.splitlines()
               if re.search(r"\d+ (passed|failed|error)", ln)]
    if not summary:
        # No summary line means pytest never finished (crash/timeout):
        # report the tail verbatim so the cause is visible.
        tail = "\n".join(text.splitlines()[-40:])
        notice(f"pytest {label}: NO SUMMARY (run aborted?)", tail or "(empty log)")
    else:
        notice(f"pytest {label}: {len(failed)} failed, {len(errors)} errors",
               " | ".join(summary[-3:]))
    shown = 0
    for name, reason in (failed + errors)[:12]:
        # Grab the matching traceback chunk from the long log.
        chunk = ""
        marker = f"_{name.split('::')[-1]} _"
        idx = text.find(marker)
        if idx != -1:
            chunk = text[idx: idx + 2500]
        else:
            # Fallback: last 1500 chars around the test id mention.
            idx = text.rfind(name.split("::")[-1])
            chunk = text[max(0, idx - 500): idx + 1000] if idx != -1 else reason
        error(f"pytest {label}: {name}", chunk or reason or "no detail")
        shown += 1
    if len(failed) + len(errors) > shown:
        notice(f"pytest {label}: truncated", f"+{len(failed) + len(errors) - shown} more")


def report_manifest(path: str) -> None:
    manifest = json.loads(read_log(path))
    notice("ui-verify localization", json.dumps(manifest.get("localization", {})))
    for name, info in manifest.get("tabs", {}).items():
        if info.get("status") == "FAILED":
            error(f"ui-verify: {name}", info.get("detail", "no detail")[:3500])
        else:
            notice(f"ui-verify: {name} ok", f"{info.get('seconds', 0)}s")


def report_live(path: str) -> None:
    payload = json.loads(read_log(path))
    for check in payload.get("checks", []):
        title = f"live {check['provider']} {check['symbol']} {check['timeframe']}"
        if check["status"] == "ok":
            notice(title + " ok",
                   f"bars={check.get('bars')} age_min={check.get('last_bar_age_min')} "
                   f"lat={check.get('latency_ms')}ms {check.get('engine_verdict')}")
        else:
            error(title, check.get("error", "?") + "\n" + check.get("trace", "")[:2000])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pytest-log", default=None)
    parser.add_argument("--label", default="")
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--live", default=None)
    parser.add_argument("--text-log", default=None,
                        help="Generic log file: emit its tail as an annotation.")
    args = parser.parse_args()
    fix_stdio()
    try:
        if args.pytest_log and Path(args.pytest_log).exists():
            report_pytest(args.pytest_log, args.label)
        if args.manifest and Path(args.manifest).exists():
            report_manifest(args.manifest)
        if args.live and Path(args.live).exists():
            report_live(args.live)
        if args.text_log and Path(args.text_log).exists():
            tail = read_log(args.text_log)[-3500:]
            lowered = tail.lower()
            if "error" in lowered or "failed" in lowered or "exception" in lowered:
                error(f"build log: {args.label}", tail)
            else:
                notice(f"build log: {args.label}", tail[-1500:])
    except Exception as exc:  # reporting must never fail the build
        print(f"::warning title=ci_report::{esc(exc)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
