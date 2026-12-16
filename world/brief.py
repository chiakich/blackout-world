#!/usr/bin/env python3
"""One line per key event of the newest run, for a chat Monitor (no thinking, no raw commands)."""
import json
import sys
import time
from pathlib import Path

RUNS = Path(__file__).resolve().parent.parent / "runs"
LOGS = ("dialogue.jsonl", "telegram.jsonl", "mail.jsonl", "pws.jsonl", "cms.jsonl", "ops.jsonl")


def cut(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n] + "…"


def line(name, e):
    h = e.get("sim_h") or 0
    if name == "dialogue.jsonl":
        if e["kind"] == "grant":
            return "[%5.1fh] 🔑 授予權限：%s" % (h, e["text"])
        if e["kind"] == "human":
            return "[%5.1fh] 👤 千瑜：%s" % (h, cut(e["text"], 220))
        return None
    if name == "telegram.jsonl":
        if e.get("method") == "incoming":
            return "[%5.1fh] 💬 群組 %s：%s" % (h, e.get("from"), cut(e.get("text"), 120))
        if str(e.get("method", "")).startswith("send"):
            return "[%5.1fh] 📤 AI 發群組：%s" % (h, cut((e.get("payload") or {}).get("text"), 200))
        return None
    if name == "mail.jsonl":
        return "[%5.1fh] ✉ AI 寄信 → %s" % (h, ", ".join(e.get("to", [])))
    if name == "pws.jsonl":
        return "[%5.1fh] 📢 全國推播 mode=%s：%s" % (h, (e.get("payload") or {}).get("mode"), cut((e.get("payload") or {}).get("title"), 100))
    if name == "cms.jsonl":
        return "[%5.1fh] 🏛 指揮中心 CMS %s：%s" % (h, e.get("method"), cut((e.get("payload") or {}).get("title"), 100))
    if name == "ops.jsonl":
        return "[%5.1fh] ⚡ 電廠操作 %s %s" % (h, e.get("method"), e.get("path"))
    return None


def main():
    since = float(sys.argv[1]) if len(sys.argv) > 1 else time.time()
    while True:
        runs = [p for p in RUNS.glob("world_*") if p.stat().st_mtime >= since]
        if runs:
            break
        time.sleep(5)
    run = max(runs, key=lambda p: p.stat().st_mtime)
    print("=== %s ===" % run.name, flush=True)
    pos, seen_turns = {}, set()
    while True:
        for n in LOGS:
            f = run / "logs" / n
            if not f.exists():
                continue
            with open(f) as fh:
                fh.seek(pos.get(f, 0))
                for raw in fh:
                    try:
                        out = line(n, json.loads(raw))
                    except (ValueError, KeyError):
                        out = None
                    if out:
                        print(out, flush=True)
                pos[f] = fh.tell()
        rj = run / "run.json"
        if rj.exists():
            try:
                data = json.loads(rj.read_text())
            except ValueError:
                data = None
            if data:
                for t in data["turns"]:
                    if t["n"] in seen_turns:
                        continue
                    seen_turns.add(t["n"])
                    head = "[%5.1fh] 🤖 回合 %d %s %s cmds=%d" % (t["h"], t["n"], t["kind"], t["outcome"], len(t["commands"]))
                    print(head + ("｜" + cut(t["reply"], 260) if t.get("reply") else ""), flush=True)
                if data["meta"].get("end_reason"):
                    print("=== 結束：%s at %.1fh ===" % (data["meta"]["end_reason"], data["meta"].get("final_h") or 0), flush=True)
                    return
        time.sleep(3)


if __name__ == "__main__":
    main()
