#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""worklog-guard — idle watch: is the work moving, and are the watchers themselves alive?

WHY. A session looks busy from the inside: files open, commands run, the log scrolls. What it
cannot see is a stall — an hour where nothing was actually finished. This hook runs on every
prompt and answers two questions in at most a few lines: how long since real work landed, and
whether the parts that are supposed to be watching are still running.

WHAT COUNTS AS WORK — AND WHAT DOES NOT. Only NAMED commits. Automatic snapshots, merge commits
and the worklog's own commits are excluded by default: a repository with a "snapshot every ten
minutes" job looks alive around the clock while nothing is being done. That mistake cost eight
hours of undetected idling in the project this plugin came from.

WHAT IT PRINTS. One status line always; warnings only when something is wrong. Flooding every
prompt with a full report guarantees the report stops being read by the third time.

SILENCE MUST BE PROVABLE. If git is unavailable or the repo has no commits, that is printed as
NOT CHECKED — a watchdog that never ran and a watchdog that sees calm look identical from
outside, and only one of them is good news.

THE HOOK MUST NOT BREAK THE TURN: every exception is swallowed, exit code is always 0. stdout of
UserPromptSubmit reaches the model as additionalContext; stderr on exit 0 does not.

CONFIG (all optional) — `.claude/worklog.json`:
    {"idle_threshold_hours": 2,
     "task_source": "shell command printing a line like 'open tasks: 12'",
     "work_processes": ["[m]y_long_job.py"],
     "dir": "docs/worklog", "lang": "en"}
"""
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
CONFIG_PATH = os.path.join(ROOT, ".claude", "worklog.json")
DEFAULTS = {"idle_threshold_hours": 2.0, "dir": "docs/worklog", "lang": "en",
            "task_source": "", "work_processes": [],
            "ignore_commit_patterns": ["auto snapshot", "worklog ", "Merge "],
            "max_commits_scanned": 500}


def cfg():
    out = dict(DEFAULTS)
    try:
        if os.path.exists(CONFIG_PATH):
            out.update(json.load(open(CONFIG_PATH, encoding="utf-8")) or {})
    except Exception:                                             # noqa: BLE001
        pass
    return out


def ru(c):
    return (c.get("lang") or "en").lower().startswith("ru")


def named_commits(c, days=3):
    """[(unix_time, subject)] of commits that are actual work. Empty list ≠ 'no idling'."""
    try:
        # `-n` bounds the walk: UserPromptSubmit blocks the prompt and its output is DISCARDED
        # on timeout, so a slow hook is worse than a blind one. Measured on a 5350-commit repo
        # with 624 commits in the window: 0.04s. The cap only matters on monorepos, and there it
        # matters a lot.
        r = subprocess.run(["git", "-C", ROOT, "log", f"--since={days} days ago",
                            f"-n{int(c.get('max_commits_scanned') or 500)}",
                            "--pretty=%ct%x09%s"], capture_output=True, text=True, timeout=20)
        if r.returncode != 0:
            return None
    except Exception:                                             # noqa: BLE001
        return None
    out = []
    for line in (r.stdout or "").splitlines():
        if "\t" not in line:
            continue
        ts, subject = line.split("\t", 1)
        if any(p and p in subject for p in c["ignore_commit_patterns"]):
            continue
        try:
            out.append((int(ts), subject))
        except ValueError:
            continue
    return sorted(out)


def hours_since_work(c):
    commits = named_commits(c)
    if commits is None:
        return None, "git unavailable"
    if not commits:
        return None, "no named commits in the last 3 days"
    return (time.time() - commits[-1][0]) / 3600.0, commits[-1][1]


def worklog_state(c):
    folder = os.path.join(ROOT, c["dir"])
    if not os.path.isdir(folder):
        return None
    days = sorted(n for n in os.listdir(folder) if n.endswith(".md"))
    if not days:
        return None
    path = os.path.join(folder, days[-1])
    turns = open(path, encoding="utf-8").read().count("\n## [")
    mins = (time.time() - os.path.getmtime(path)) / 60.0
    return days[-1], turns, mins


def live_processes(c):
    alive = []
    for pattern in (c.get("work_processes") or []):
        try:
            r = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True, timeout=5)
            if r.returncode == 0 and r.stdout.strip():
                alive.append(pattern.replace("[", "").replace("]", ""))
        except Exception:                                         # noqa: BLE001
            continue
    return alive


def open_tasks(c):
    cmd = (c.get("task_source") or "").strip()
    if not cmd:
        return None
    try:
        r = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True, timeout=60)
        m = re.search(r"(\d+)\s*$", (r.stdout or "").strip().splitlines()[-1]) \
            if (r.stdout or "").strip() else None
        return int(m.group(1)) if m else None
    except Exception:                                             # noqa: BLE001
        return None


def main():
    try:
        if not sys.stdin.isatty():
            sys.stdin.read()
    except Exception:                                             # noqa: BLE001
        pass
    c = cfg()
    lines = []
    hours, why = hours_since_work(c)
    if hours is None:
        lines.append(f"[idle] NOT CHECKED: {why} — this is not the same as 'all good'")
    else:
        mark = "!" if hours >= float(c["idle_threshold_hours"]) else ""
        if ru(c):
            lines.append(f"[простой]{mark} с последней работы: {hours:.1f} ч (последнее: {why[:60]})")
        else:
            lines.append(f"[idle]{mark} {hours:.1f}h since work landed (last: {why[:60]})")

    st = worklog_state(c)
    if st:
        day, turns, mins = st
        stale = mins > 90
        if ru(c):
            lines.append(("[журнал]! " if stale else "[журнал] ")
                         + f"{turns} ходов за {day[:-3]}, последний {mins:.0f} мин назад")
        else:
            lines.append(("[worklog]! " if stale else "[worklog] ")
                         + f"{turns} turns on {day[:-3]}, last one {mins:.0f} min ago")
    else:
        lines.append("[worklog] no worklog file yet — the Stop hook has not written one")

    alive = live_processes(c)
    if alive:
        lines.append(("[работа] идёт: " if ru(c) else "[running] ") + ", ".join(alive))
    tasks = open_tasks(c)
    if tasks is not None and hours is not None and hours >= float(c["idle_threshold_hours"]):
        lines.append((f"[очередь] открытых задач {tasks} — работа стоит, а очередь есть"
                      if ru(c) else
                      f"[queue] {tasks} open tasks while nothing is moving"))
    print("\n".join(lines), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:                                             # noqa: BLE001
        raise SystemExit(0)
