# -*- coding: utf-8 -*-
"""HarnessAMS local Spectre batch sweep worker.

Runs Spectre point-by-point on the host that executes this script (a Linux
simulation host, or a Windows host with Spectre on PATH). It is NOT coupled
to any scheduler or channel: run it directly, or submit it to whatever
batch system the host provides.

Mechanisms (via scripts/common/common_sweep_engine.py):
- @@PARAM@@ template substitution and combination generation;
- per-point directory NN/ holding netlist.scs, netlist.scs.raw/, spectre.out and
  point_meta.json (atomic writes);
- sweep_progress.json (30 s cadence),
  .worker_started / .compute_node / .simulator markers and errlog.txt.

Spectre specifics:
- command: <spectre_cmd> -64 <netlist> +escchars +log <log> -format <fmt>
  -raw <raw> [spectre_args], then token-exact defaults +lqtimeout 900,
  -maxw 5, -maxn 5, ++aps, +mt, +logstatus. ++aps is used instead of
  "+preset aps" (SPECTRE-132);
- smart timeout: before killing, a log line "Waiting for available license"
  extends the deadline once (license queue) and any file in the raw directory
  extends it once (simulation in progress);
- psfascii output (output_format, default psfascii) is required for the PSF
  parser; sp.sp stays the S-parameter artifact read by the snp_* tools.

Usage:
  python <plugin scripts>/spectre/spectre_sweep_worker.py --work-dir sweep/Round1/top
         [--config sweep_config.json] [--max-parallel 8] [--spectre-cmd spectre]
  python <plugin scripts>/spectre/spectre_sweep_worker.py --work-dir DIR --self-test

sweep_config.json contract:
  {
    "parameters": { "<name>": [values...] },
    "sweep_mode": "cross_product" | "zip",
    "spectre_cmd": "spectre",
    "spectre_args": ["++aps", "+mt"],
    "output_format": "psfascii",
    "netlist_template": "template.scs",
    "timeout_per_point": 600,
    "max_parallel": 8,
    "cshrc_path": null,
    "metrics_required": [],
    "signals_from": "none" | "psf_info",
    "license_wait_extension_sec": 120,
    "raw_progress_extension_sec": 120
  }

Exit codes: 0 all points success/partial; 1 some point failed; 2 startup/config/
template/executable error (errlog.txt).
"""
import argparse
import concurrent.futures
import json
import os
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.common_sweep_engine import (  # noqa: E402
    PROGRESS_PERIOD_SEC, atomic_write_json, build_netlist,
    generate_combinations, init_worker_state, point_name, utc_now,
    write_errlog, write_progress, write_simulator,
)
from spectre.spectre_psf_parse import scalar_signals  # noqa: E402

print_lock = threading.Lock()

# How often a running Spectre is polled (completion, timeout, extensions)
# while one point runs, in seconds.
POLL_INTERVAL_SEC = 2


def _has_flag(args, flag):
    for a in args:
        a = str(a)
        if a == flag or a.startswith(flag + "="):
            return True
    return False


def build_spectre_cmd(spectre_cmd, spectre_args, output_format, netlist_path,
                      raw_dir, log_file):
    """Assemble the Spectre command line (token-exact default dedup)."""
    args = [str(a) for a in (spectre_args or [])]
    cmd = [spectre_cmd, "-64", netlist_path, "+escchars"]
    if log_file:
        cmd.extend(["+log", log_file])
    if output_format:
        cmd.extend(["-format", output_format])
    if raw_dir:
        cmd.extend(["-raw", raw_dir])
    cmd.extend(args)
    if not _has_flag(args, "+lqtimeout"):
        cmd.extend(["+lqtimeout", "900"])
    if not _has_flag(args, "-maxw"):
        cmd.extend(["-maxw", "5"])
    if not _has_flag(args, "-maxn"):
        cmd.extend(["-maxn", "5"])
    if not _has_flag(args, "++aps") and not _has_flag(args, "+preset"):
        cmd.append("++aps")
    if not _has_flag(args, "+mt"):
        cmd.append("+mt")
    cmd.append("+logstatus")
    return cmd


def scan_signals(raw_dir):
    """Names of PSF signals available for this point (bounded, diagnostic only).

    Names come from the swept files only. ``*.info`` files are never read
    here: they are the bulk of a raw directory and parsing one costs seconds
    per point. ``signals_from: psf_info`` is the opt-in path that reads them.
    """
    if not os.path.isdir(raw_dir):
        return []
    names = set()
    try:
        for name in sorted(os.listdir(raw_dir)):
            path = os.path.join(raw_dir, name)
            if not os.path.isfile(path):
                continue
            if name.endswith((".tran", ".dc", ".ac")):
                names.add(re.sub(r"\.(tran|dc|ac)+$", "", name))
    except OSError:
        pass
    return sorted(names)[:200]


def _extract_err(text):
    for pat in (r"ERROR\s*\([^)]*\):\s*(.*)", r"Fatal\s+error:\s*(.*)", r"Error:\s*(.*)"):
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(0).strip()[:500]
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1][:500] if lines else "Unknown error"


def _drain(stream, buf):
    try:
        for line in iter(stream.readline, ""):
            buf.append(line)
    finally:
        try:
            stream.close()
        except Exception:
            pass


def run_single_point(work_dir, idx, params, config, spectre_cmd):
    name = point_name(idx)
    pdir = os.path.join(work_dir, name)
    os.makedirs(pdir, exist_ok=True)
    template = os.path.join(work_dir, config.get("netlist_template", "template.scs"))
    result = {
        "point_index": idx,
        "point_name": name,
        "simulator": "spectre",
        "params": dict(params),
        "status": "error",
        "returncode": -1,
        "elapsed_sec": 0,
        "error_message": None,
        "signals": {},
        "signals_available": [],
        "unresolved_placeholders": [],
        "defaulted_params": [],
        "raw_dir": None,
        "command": "",
        "license_wait_extended": False,
        "raw_progress_extended": False,
        "started_at": utc_now(),
        "finished_at": None,
    }
    try:
        with open(template, encoding="utf-8") as f:
            text, unresolved, defaulted = build_netlist(f.read(), params)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        # Every read/parse failure of the template is a POINT failure and must
        # land on disk: an exception escaping here used to leave no
        # point_meta.json, so the point stayed "pending" and the batch never
        # reached a terminal state (2026-12-03 review).
        if isinstance(e, FileNotFoundError):
            msg = "netlist template not found: %s" % template
        else:
            msg = "netlist template unreadable (%s): %s" % (type(e).__name__, e)
        write_errlog(work_dir, msg)
        result["error_message"] = msg
        result["finished_at"] = utc_now()
        atomic_write_json(os.path.join(pdir, "point_meta.json"), result)
        return result
    # An undeclared @@temperature@@ resolved to the 27 degC default on the way
    # in (point_meta.defaulted_params) — a warning, never a failed point.
    result["unresolved_placeholders"] = unresolved
    result["defaulted_params"] = defaulted
    netlist_path = os.path.join(pdir, "netlist.scs")
    with open(netlist_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)

    raw_dir = os.path.join(pdir, "netlist.scs.raw")
    log_file = os.path.join(pdir, "spectre.out")
    cmd = build_spectre_cmd(
        spectre_cmd=spectre_cmd,
        spectre_args=config.get("spectre_args"),
        output_format=config.get("output_format", "psfascii"),
        netlist_path=netlist_path,
        raw_dir=raw_dir,
        log_file=log_file,
    )
    result["command"] = " ".join(cmd)
    result["raw_dir"] = raw_dir
    timeout = float(config.get("timeout_per_point", 600))
    lic_ext = float(config.get("license_wait_extension_sec", 120))
    raw_ext = float(config.get("raw_progress_extension_sec", 120))
    cshrc = config.get("cshrc_path")

    started = time.monotonic()
    try:
        if cshrc and os.path.isfile(cshrc):
            # start_new_session puts csh AND its wrapped Spectre in one process
            # group (ignored on Windows, where the csh wrapper never runs) so a
            # timeout can kill the tree, not just the wrapper
            # quoted per token: an unquoted path with a space (or a spectre arg
            # like `[1:0]`) used to be re-split / glob-expanded by csh
            proc = subprocess.Popen(
                ["csh", "-c", "source %s; exec %s" % (
                    shlex.quote(cshrc), " ".join(shlex.quote(a) for a in cmd))],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, cwd=pdir, start_new_session=True)
        else:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, cwd=pdir, start_new_session=True)
        out_buf, err_buf = [], []
        t_out = threading.Thread(target=_drain, args=(proc.stdout, out_buf), daemon=True)
        t_err = threading.Thread(target=_drain, args=(proc.stderr, err_buf), daemon=True)
        t_out.start()
        t_err.start()
        effective_timeout = timeout
        while True:
            retcode = proc.poll()
            elapsed = time.monotonic() - started
            if retcode is not None:
                t_out.join(timeout=10)
                t_err.join(timeout=10)
                result["elapsed_sec"] = round(elapsed, 2)
                result["returncode"] = retcode
                stderr = "".join(err_buf)
                raw_ok = os.path.isdir(raw_dir)
                if retcode == 0:
                    result["status"] = "success"
                elif raw_ok:
                    result["status"] = "partial"
                    result["error_message"] = _extract_err(stderr)
                else:
                    result["status"] = "failure"
                    result["error_message"] = _extract_err(stderr or "".join(out_buf))
                if raw_ok:
                    result["signals_available"] = scan_signals(raw_dir)
                break
            if elapsed > effective_timeout:
                active = False
                if os.path.isfile(log_file):
                    try:
                        with open(log_file, encoding="utf-8", errors="replace") as f:
                            log_text = f.read()
                    except OSError:
                        log_text = ""
                    if "Waiting for available license" in log_text and not result["license_wait_extended"]:
                        # max, not overwrite: when both extensions land in the same
                        # poll tick the second plain assignment used to wind the
                        # deadline BACK below the first one
                        effective_timeout = max(effective_timeout, elapsed + lic_ext)
                        result["license_wait_extended"] = True
                        active = True
                if os.path.isdir(raw_dir) and os.listdir(raw_dir) and not result["raw_progress_extended"]:
                    effective_timeout = max(effective_timeout, elapsed + raw_ext)
                    result["raw_progress_extended"] = True
                    active = True
                if not active:
                    # kill the whole process group: proc.kill() only reaped the
                    # csh wrapper, leaving the wrapped Spectre running (and its
                    # license held) after the point was declared timed out
                    try:
                        if hasattr(os, "killpg"):
                            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                        else:
                            proc.kill()
                    except OSError:
                        pass
                    result["status"] = "timeout"
                    result["elapsed_sec"] = round(elapsed, 2)
                    result["error_message"] = (
                        "Timeout after %.0fs (configured %ss, no output, no license wait)"
                        % (elapsed, timeout))
                    result["returncode"] = -1
                    break
            time.sleep(POLL_INTERVAL_SEC)
    except FileNotFoundError:
        result["status"] = "error"
        result["error_message"] = "Spectre not found: %s" % spectre_cmd
    except Exception:
        result["status"] = "error"
        result["error_message"] = traceback.format_exc()
    result["elapsed_sec"] = result.get("elapsed_sec") or round(time.monotonic() - started, 2)

    if config.get("signals_from") == "psf_info" and os.path.isdir(raw_dir):
        try:
            result["signals"] = scalar_signals(raw_dir)
        except Exception:
            result["signals"] = {}
    required = config.get("metrics_required") or []
    if required and result["status"] in ("success", "partial"):
        missing = [k for k in required if k not in result["signals"]]
        if missing:
            result["status"] = "partial"
            result["error_message"] = "missing metrics: " + ", ".join(missing)
    result["finished_at"] = utc_now()
    atomic_write_json(os.path.join(pdir, "point_meta.json"), result)
    return result


def probe_numpy_state():
    """Numpy tri-state of THIS interpreter, for the toolchain telemetry (decisions.md §7.1).

    "yes" = numpy imports natively; "fallback" = numpy is missing but the
    staged numfallback asset (the pure-stdlib numpy shim at
    <scripts root>/../assets, the same path convention snp_common resolves)
    imports; "no" = neither works (e.g. a python 2 shell where even the
    fallback has py3 syntax). Best-effort: never raises.
    """
    try:
        import numpy  # noqa: F401
        return "yes"
    except Exception:
        pass
    assets = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "assets")
    try:
        if assets and assets not in sys.path:
            sys.path.insert(0, assets)
        import numfallback  # noqa: F401
        return "fallback"
    except Exception:
        return "no"


def resolve_spectre_cmd(config, work_dir, override=None):
    # chain: --spectre-cmd > sweep_config.spectre_cmd > PATH 'spectre' (the
    # workspace spectre_cmd layer retired with harnessams.json, 2026-11-19).
    # Both separators count: a relative "bin/spectre" on Windows carries only
    # '/', which the bare os.sep check used to miss — the path fragment then
    # fell through to the which() lookup instead of joining work_dir
    def _has_sep(s):
        return os.sep in s or "/" in s

    cmd = override or config.get("spectre_cmd")
    if cmd and not os.path.isabs(cmd) and _has_sep(cmd):
        cmd = os.path.normpath(os.path.join(work_dir, cmd))
    if not cmd:
        cmd = "spectre"
    if not os.path.isabs(cmd) and not _has_sep(cmd):
        found = shutil.which(cmd)
        return found or cmd
    return cmd


def main(argv=None):
    ap = argparse.ArgumentParser(description="HarnessAMS local Spectre batch sweep worker")
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--config", default="sweep_config.json")
    ap.add_argument("--max-parallel", type=int, default=None)
    ap.add_argument("--spectre-cmd", default=None)
    args = ap.parse_args(argv)

    work_dir = os.path.abspath(args.work_dir)
    config_path = args.config if os.path.isabs(args.config) else os.path.join(work_dir, args.config)
    if not os.path.isdir(work_dir):
        print("work_dir does not exist: %s" % work_dir, file=sys.stderr)
        return 2
    try:
        with open(config_path, encoding="utf-8-sig") as f:
            config = json.load(f)
        names, combos = generate_combinations(config)
    except (OSError, ValueError) as e:
        write_errlog(work_dir, "config parse failed: %s" % e)
        print("config parse failed: %s" % e, file=sys.stderr)
        return 2

    template = os.path.join(work_dir, config.get("netlist_template", "template.scs"))
    if not os.path.isfile(template):
        msg = "netlist template not found: %s (config netlist_template=%r)" % (
            template, config.get("netlist_template", "template.scs"))
        write_errlog(work_dir, msg)
        print(msg, file=sys.stderr)
        return 2

    spectre_cmd = resolve_spectre_cmd(config, work_dir, args.spectre_cmd)
    probe = spectre_cmd if os.path.isfile(spectre_cmd) else shutil.which(spectre_cmd)
    if not probe:
        msg = ("Spectre executable not found: %r (set sweep_config.spectre_cmd or "
               "--spectre-cmd; remote runs use the batch tools)"
               % spectre_cmd)
        write_errlog(work_dir, msg)
        print(msg, file=sys.stderr)
        return 2
    spectre_cmd = probe
    # toolchain telemetry (decisions.md §7.1): what THIS job
    # really runs under — the interpreter (sys.executable), the resolved
    # spectre binary, the hostname, and the numpy tri-state of this very
    # interpreter (yes / fallback / no; fallback = the staged numfallback
    # asset at <scripts root>/../assets imports). sweep_progress.json carries
    # it; a green self-check reads it back to pin the project (and remember
    # the node) — measurement, never a guess.
    toolchain = {
        "python": sys.executable or None,
        "spectre": spectre_cmd,
        "node": platform.node() or None,
        "numpy": probe_numpy_state(),
    }

    # explicit 0 is an error, not a silent fallback: the old `or` turned 0 into
    # the default 4 without a word (config value included)
    max_parallel = (args.max_parallel if args.max_parallel is not None
                    else int(config.get("max_parallel", 4)))
    if max_parallel <= 0:
        msg = "max_parallel must be a positive integer, got %r" % (max_parallel,)
        write_errlog(work_dir, msg)
        print(msg, file=sys.stderr)
        return 2
    write_simulator(work_dir, "spectre")
    init_worker_state(work_dir, len(combos))
    # The start frame: a poll reading the batch directory before the first
    # point lands must see this run's own 0 of N, never whatever progress
    # file an earlier run left behind. Every later frame follows the 30 s
    # cadence.
    write_progress(work_dir, names, combos, toolchain=toolchain)

    total = len(combos)
    # global budget accounts for both per-point extensions (license wait and
    # raw-progress) so a legitimately extending sweep is not wound down early
    timeout_cfg = float(config.get("timeout_per_point", 600))
    lic_ext = float(config.get("license_wait_extension_sec", 120))
    raw_ext = float(config.get("raw_progress_extension_sec", 120))
    gto = (timeout_cfg + lic_ext + raw_ext) * total / max(1, max_parallel) + 300
    t0 = time.monotonic()
    print("[sweep] spectre: %d points, max_parallel=%d, timeout/point=%ss, global budget=%.0fs"
          % (total, max_parallel, config.get("timeout_per_point", 600), gto))

    def runner(i):
        return run_single_point(work_dir, i, combos[i], config, spectre_cmd)

    metas = [None] * total
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_parallel) as pool:
        futures = {pool.submit(runner, i): i for i in range(total)}
        next_progress = time.monotonic() + PROGRESS_PERIOD_SEC
        pending = set(futures)
        while pending:
            # wake on the next completion OR the 30 s period: as_completed only
            # fired on completions, so one long point left sweep_progress.json
            # untouched for its whole runtime — contradicting the documented
            # "written on a 30 s cadence while running"
            done, pending = concurrent.futures.wait(
                pending, timeout=PROGRESS_PERIOD_SEC,
                return_when=concurrent.futures.FIRST_COMPLETED)
            for fut in done:
                i = futures[fut]
                try:
                    metas[i] = fut.result()
                except Exception as e:
                    metas[i] = {"point_index": i, "point_name": point_name(i),
                                "simulator": "spectre", "params": combos[i],
                                "status": "error", "elapsed_sec": 0,
                                "error_message": "worker exception: %s" % e,
                                "signals": {}, "finished_at": utc_now()}
                    # belt-and-braces: a point with no on-disk meta reads as
                    # pending forever, so the terminal fallback writes one too
                    try:
                        atomic_write_json(
                            os.path.join(work_dir, point_name(i), "point_meta.json"), metas[i])
                    except OSError:
                        pass
                with print_lock:
                    m = metas[i]
                    print("[sweep] %s %s %ss" % (m["point_name"], m["status"],
                                                m.get("elapsed_sec")))
            if time.monotonic() > next_progress:
                write_progress(work_dir, names, combos, toolchain=toolchain)
                next_progress = time.monotonic() + PROGRESS_PERIOD_SEC
            if time.monotonic() - t0 > gto:
                print("[sweep] global budget %.0fs exhausted; winding down early "
                      "(already-submitted but unstarted points get an explicit "
                      "cancelled meta)" % gto)
                for f2 in futures:
                    if f2.cancel():  # True only for futures that never started
                        i2 = futures[f2]
                        atomic_write_json(
                            os.path.join(work_dir, point_name(i2), "point_meta.json"),
                            {"point_index": i2, "point_name": point_name(i2),
                             "simulator": "spectre", "params": combos[i2],
                             "status": "error", "elapsed_sec": 0,
                             "error_message": "cancelled: global sweep budget "
                                              "exhausted before start",
                             "signals": {}, "finished_at": utc_now()})
                break

    prog = write_progress(work_dir, names, combos, toolchain=toolchain)
    n_ok = sum(1 for m in metas if m and m.get("status") == "success")
    n_partial = sum(1 for m in metas if m and m.get("status") == "partial")
    print("[sweep] done: %d success / %d partial / %d failed in %.1fs"
          % (n_ok, n_partial, total - n_ok - n_partial, time.monotonic() - t0))
    return 0 if prog["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
