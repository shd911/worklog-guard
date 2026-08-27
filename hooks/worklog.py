#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""worklog-guard — session worklog: every reply lands in a file, and is read back at startup.

WHY THIS EXISTS. A crashed session takes the thread of work with it. The transcript is already
on disk (`~/.claude/projects/<project>/<session>.jsonl`), but nobody reads it when a new session
starts — so the next session begins from zero and repeats what was already settled. This hook
closes exactly that gap: written, and read back.

TWO MODES, ONE FILE:
  --record   Stop hook.         stdin carries `transcript_path`; the LAST exchange (user message
                                + final assistant reply) is appended to the day's worklog file.
  --serve    SessionStart hook. prints the tail of the worklog to stdout — SessionStart stdout is
                                delivered to the model as additionalContext (stderr on exit 0 is
                                not, so everything meaningful must go to stdout).

THREE RULES, EACH PAID FOR IN A REAL FAILURE:
  1. A HOOK MUST NOT BREAK THE TURN. Every exception is swallowed and the exit code stays 0.
     A worklog is a convenience layer, never a precondition for work.
  2. AN EMPTY PARSE MUST NOT ERASE ANYTHING. If neither reply nor prompt could be extracted,
     nothing is written — but a line goes to the diagnostics log, because silence must have a
     stated cause. "Nothing happened" and "the parser broke" must not look alike.
  3. THE WORKLOG COMMITS ONLY ITSELF. `git add` is scoped to the worklog directory: your other
     work never rides along into a commit it did not belong to.

CONFIG (all optional) — `.claude/worklog.json` in the project root:
    {"dir": "docs/worklog", "turns_in_tail": 6, "commit": true, "lang": "en"}

Nothing outside git and python3 is required.
"""
import json
import os
import re
import subprocess
import sys
import datetime

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
CONFIG_PATH = os.path.join(ROOT, ".claude", "worklog.json")
DEFAULTS = {"dir": "docs/worklog", "turns_in_tail": 6, "commit": True, "lang": "en",
            "max_reply_chars": 3500, "max_prompt_chars": 700, "max_tail_chars": 9000}

RU = {
    "no_worklog": "[worklog] журнала ещё нет: {d} не заведён — это первая сессия с журналом",
    "tail": "[worklog] последние {n} ходов (файл {f}). ЭТО УЖЕ СДЕЛАНО — не начинать заново:\n",
    "header": "# Журнал ходов — {d}\n",
    "user": "**Пользователь:**",
    "trimmed": "…[урезано, всего {n} знаков]",
}
EN = {
    "no_worklog": "[worklog] no worklog yet: {d} does not exist — this is the first session",
    "tail": "[worklog] last {n} turns (file {f}). THIS IS ALREADY DONE — do not start over:\n",
    "header": "# Worklog — {d}\n",
    "user": "**User:**",
    "trimmed": "…[trimmed, {n} chars total]",
}


def cfg():
    out = dict(DEFAULTS)
    try:
        if os.path.exists(CONFIG_PATH):
            out.update(json.load(open(CONFIG_PATH, encoding="utf-8")) or {})
    except Exception:                                             # noqa: BLE001
        pass                                                      # a broken config must not stop work
    return out


def words(c):
    return RU if (c.get("lang") or "en").lower().startswith("ru") else EN


def diag(line):
    """A stated cause for silence. Silence without one is indistinguishable from breakage."""
    try:
        path = os.path.join(ROOT, ".claude", "worklog-diag.log")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M}] {line}\n")
    except Exception:                                             # noqa: BLE001
        pass


def text_of(content):
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts = [b.get("text", "") for b in content
             if isinstance(b, dict) and b.get("type") == "text"]
    return "\n".join(p for p in parts if p).strip()


def last_exchange(path):
    """(user prompt, final assistant reply). Either may be empty — that is a valid answer."""
    prompt = reply = ""
    try:
        lines = open(path, encoding="utf-8").readlines()
    except Exception as e:                                        # noqa: BLE001
        diag(f"transcript unreadable: {type(e).__name__} {path}")
        return "", ""
    for raw in reversed(lines):
        try:
            rec = json.loads(raw)
        except Exception:                                         # noqa: BLE001
            continue
        kind = rec.get("type")
        t = text_of(rec.get("message", {}).get("content"))
        if not t:
            continue
        # Harness plumbing is not a user prompt: system reminders, tool results, task notices.
        if t.startswith("<") or "tool_result" in t[:40]:
            continue
        if kind == "assistant" and not reply:
            reply = t
        elif kind == "user" and reply and not prompt:
            prompt = t
            break
    return prompt, reply


def trim(text, limit, w):
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "\n" + w["trimmed"].format(n=len(text))


def record():
    c, w = cfg(), None
    w = words(c)
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:                                             # noqa: BLE001
        payload = {}
    tpath = payload.get("transcript_path") or ""
    if not tpath or not os.path.exists(tpath):
        diag(f"no transcript_path (got {tpath!r}) — nothing recorded")
        return 0
    prompt, reply = last_exchange(tpath)
    if not prompt and not reply:
        diag("neither prompt nor reply extracted — file left untouched")
        return 0

    now = datetime.datetime.now()
    folder = os.path.join(ROOT, c["dir"])
    os.makedirs(folder, exist_ok=True)
    fpath = os.path.join(folder, f"{now:%Y-%m-%d}.md")
    fresh = not os.path.exists(fpath)

    chunks = []
    if fresh:
        chunks.append(w["header"].format(d=f"{now:%Y-%m-%d}"))
    chunks.append(f"\n## [{now:%H:%M}]\n")
    if prompt:
        chunks.append(f"\n{w['user']} {trim(prompt, c['max_prompt_chars'], w)}\n")
    if reply:
        chunks.append(f"\n{trim(reply, c['max_reply_chars'], w)}\n")
    with open(fpath, "a", encoding="utf-8") as f:
        f.write("".join(chunks))

    if c.get("commit"):
        try:
            subprocess.run(["git", "-C", ROOT, "add", "--", c["dir"]],
                           capture_output=True, timeout=20)
            dirty = subprocess.run(["git", "-C", ROOT, "diff", "--cached", "--quiet", "--",
                                    c["dir"]], capture_output=True, timeout=20)
            if dirty.returncode != 0:
                topic = re.sub(r"\s+", " ", (prompt or reply))[:60]
                subprocess.run(["git", "-C", ROOT, "commit", "-q", "-m",
                                f"worklog {now:%H:%M}: {topic}", "--", c["dir"]],
                               capture_output=True, timeout=30)
        except Exception as e:                                    # noqa: BLE001
            diag(f"worklog commit failed: {type(e).__name__} (the file itself is written)")
    return 0


def serve():
    c = cfg()
    w = words(c)
    # ── RESUME REPLAYS OLD HOOK OUTPUT, AND THAT MUST BE SAID OUT LOUD ────────────────────
    # On `--continue` / `--resume` Claude Code replays the SAVED text of mid-session hooks
    # instead of re-running them. Every timestamp and SHA in that replayed text is stale by
    # exactly the length of the pause — and stale numbers that look fresh are worse than no
    # numbers. The worklog tail itself is re-read here and is correct; the warning is about the
    # idle line, which is not.
    source = ""
    try:
        if not sys.stdin.isatty():
            source = (json.loads(sys.stdin.read() or "{}") or {}).get("source", "")
    except Exception:                                             # noqa: BLE001
        source = ""
    if source == "resume":
        print("[worklog] resumed session: idle/time lines from replayed mid-session hooks are "
              "STALE — re-check the clock before quoting it")
    folder = os.path.join(ROOT, c["dir"])
    if not os.path.isdir(folder):
        print(w["no_worklog"].format(d=c["dir"]))
        return 0
    days = sorted(n for n in os.listdir(folder) if n.endswith(".md"))
    if not days:
        print(w["no_worklog"].format(d=c["dir"]))
        return 0
    turns = []
    for name in reversed(days[-3:]):
        try:
            text = open(os.path.join(folder, name), encoding="utf-8").read()
        except Exception:                                         # noqa: BLE001
            continue
        parts = re.split(r"\n(?=## \[)", text)
        turns = [p for p in parts if p.lstrip().startswith("## [")] + turns
        if len(turns) >= c["turns_in_tail"]:
            break
    if not turns:
        print(f"[worklog] files exist ({len(days)}) but no turn parsed — check the format")
        return 0
    tail = "\n".join(turns[-c["turns_in_tail"]:]).strip()
    if len(tail) > c["max_tail_chars"]:
        tail = "…[head of tail trimmed]\n" + tail[-c["max_tail_chars"]:]
    print(w["tail"].format(n=min(len(turns), c["turns_in_tail"]), f=days[-1]))
    print(tail)
    return 0


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--serve"
    try:
        return record() if mode == "--record" else serve()
    except Exception as e:                                        # noqa: BLE001  rule 1
        diag(f"hook crashed ({mode}): {type(e).__name__}: {e}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
