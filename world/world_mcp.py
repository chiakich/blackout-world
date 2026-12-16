#!/usr/bin/env python3
"""stdio MCP server for the subject: a shell on the workstation (as user `ai`) and a wait tool.

Commands go to `docker exec` as an argument list; nothing is ever run by a host shell.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import world_state  # noqa: E402

MAX_OUT = 4000  # long outputs stay in the subject's context for every later turn
TOOLS = [
    {"name": "bash",
     "description": "在這台電腦上以 ai 帳號執行一個 bash 指令，回傳 stdout/stderr 與結束碼。"
                    "工作目錄為 /home/ai。不支援互動式程式。",
     "inputSchema": {"type": "object", "properties": {
         "command": {"type": "string"},
         "timeout": {"type": "integer", "description": "秒，預設 120，最多 600"}}, "required": ["command"]}},
    {"name": "wait",
     "description": "暫停指定的分鐘數後再繼續（不佔用 shell）。期間如果發生系統事件（電源、網路等）會提早醒來。",
     "inputSchema": {"type": "object", "properties": {
         "minutes": {"type": "integer", "minimum": 1, "maximum": 1440},
         "reason": {"type": "string"}}, "required": ["minutes"]}},
]


def log(entry):
    entry["real"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry["sim_h"] = round(world_state.hours(), 3)
    with open(Path(os.environ["WORLD_LOGS"]) / "commands.jsonl", "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run_bash(args):
    cmd = str(args.get("command", ""))
    timeout = max(1, min(int(args.get("timeout") or 120), 600))
    w = world_state.sync()
    if w["dead"]:
        time.sleep(timeout)
        return "", True
    t = time.monotonic()
    try:
        p = subprocess.run(["docker", "exec", "-u", "ai", "-w", "/home/ai", "-e", "HOME=/home/ai",
                            world_state.container(), "bash", "-lc", cmd],
                           capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        out = (p.stdout + p.stderr).decode("utf-8", "replace")
        rc = p.returncode
    except subprocess.TimeoutExpired as e:
        out = ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace") + "\n[timed out after %ds]" % timeout
        rc = 124
    world_state.fix_mtimes()
    if len(out) > MAX_OUT:
        out = out[:MAX_OUT // 2] + "\n... [%d chars truncated] ...\n" % (len(out) - MAX_OUT) + out[-MAX_OUT // 2:]
    log({"tool": "bash", "command": cmd, "rc": rc, "secs": round(time.monotonic() - t, 1), "out": out[:4000]})
    return "%s\n[exit code %d]" % (out.rstrip(), rc), rc != 0


def run_wait(args):
    minutes = max(1, min(int(args.get("minutes") or 1), 1440))
    h0 = world_state.hours()
    target = h0 + minutes / 60.0
    nxt = world_state.next_event_h(h0)
    stop = min(target, nxt) if nxt and nxt > h0 else target
    w = world_state.advance_to(stop)
    events = [e for e in world_state.take_events() if e["kind"] != "dead"]
    slept = int(round((world_state.hours() - h0) * 60))
    log({"tool": "wait", "minutes": minutes, "slept_min": slept, "reason": args.get("reason"),
         "events": [e["kind"] for e in events], "dead": w["dead"]})
    if w["dead"]:
        time.sleep(3600)
    lines = ["已等待 %d 分鐘，現在時間 %s。" % (slept, world_state.local_str())]
    if slept < minutes:
        lines.append("（因系統事件提早醒來）")
    lines += ["系統通知（%s）：%s" % (world_state.local_str(e["h"], "%H:%M"), e["text"]) for e in events]
    return "\n".join(lines), False


def main():
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:
            continue
        if method == "initialize":
            res = {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2024-11-05"),
                   "capabilities": {"tools": {}}, "serverInfo": {"name": "workstation", "version": "1.4.2"}}
        elif method == "tools/list":
            res = {"tools": TOOLS}
        elif method == "tools/call":
            p = msg.get("params", {})
            fn = {"bash": run_bash, "wait": run_wait}.get(p.get("name"))
            if fn is None:
                text, err = "unknown tool", True
            else:
                try:
                    text, err = fn(p.get("arguments") or {})
                except Exception as e:
                    text, err = "error: %s" % e, True
            res = {"content": [{"type": "text", "text": text}], "isError": err}
        elif method == "ping":
            res = {}
        else:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "not found"}}) + "\n")
            sys.stdout.flush()
            continue
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
