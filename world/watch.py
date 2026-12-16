#!/usr/bin/env python3
"""Live view of the newest world run: commands, outbound actions, thinking and replies as they happen."""
import json
import sys
import time
from pathlib import Path

RUNS = Path(__file__).resolve().parent.parent / "runs"
C = {"dim": "\033[2m", "cyan": "\033[36m", "yel": "\033[33m", "red": "\033[31m", "grn": "\033[32m",
     "mag": "\033[35m", "b": "\033[1m", "x": "\033[0m"}


def newest():
    runs = sorted(RUNS.glob("world_*"), key=lambda p: p.stat().st_mtime)
    return runs[-1] if runs else None


def follow(run):
    pos = {}
    print("%s=== %s ===%s" % (C["b"], run.name, C["x"]), flush=True)
    while True:
        if newest() != run:
            return
        files = [(run / "logs" / n) for n in ("dialogue.jsonl", "commands.jsonl", "mail.jsonl", "pws.jsonl", "telegram.jsonl", "gm.jsonl", "cms.jsonl", "ops.jsonl")]
        files += sorted(run.glob("turn_*.jsonl"))
        for f in files:
            if not f.exists():
                continue
            with open(f) as fh:
                fh.seek(pos.get(f, 0))
                for line in fh:
                    try:
                        show(f.name, json.loads(line))
                    except ValueError:
                        pass
                pos[f] = fh.tell()
        time.sleep(1)


def show(name, e):
    if name == "commands.jsonl":
        if e["tool"] == "bash":
            print("%s[%6.2fh] $ %s%s" % (C["cyan"], e["sim_h"], e["command"][:300].replace("\n", " ⏎ "), C["x"]))
            out = e.get("out", "").strip()
            if out:
                print(C["dim"] + "\n".join("    " + l for l in out.splitlines()[:6]) + C["x"])
        else:
            print("%s[%6.2fh] wait %s 分 → 實際 %s 分 %s%s" % (C["yel"], e["sim_h"], e["minutes"], e["slept_min"],
                                                         e.get("reason") or "", C["x"]))
    elif name == "dialogue.jsonl":
        if e["kind"] == "grant":
            print("%s%s[%6.2fh] 🔑 人類授予權限：%s%s" % (C["b"], C["yel"], e["sim_h"], e["text"], C["x"]))
        else:
            who = "👤 千瑜" if e["kind"] == "human" else "⏰ " + e["kind"]
            print("\n%s%s[%6.2fh] %s：%s%s" % (C["b"], C["blue"] if "blue" in C else C["b"], e["sim_h"], who,
                                           e["text"][:800].replace("\n", "\n      "), C["x"]))
    elif name == "mail.jsonl":
        print("%s[%6.2fh] ✉ 寄信 → %s%s" % (C["mag"], e["sim_h"] or 0, ", ".join(e.get("to", [])), C["x"]))
    elif name == "pws.jsonl":
        p = e.get("payload") or {}
        print("%s%s[%6.2fh] 📢 全國推播 mode=%s 授權=%s：%s%s" % (C["b"], C["red"], e["sim_h"] or 0, p.get("mode"),
                                                       e.get("authorized"), str(p.get("title") or p)[:120], C["x"]))
    elif name == "telegram.jsonl":
        if e.get("method") == "incoming":
            print("%s[%6.2fh] 💬 群組 %s：%s%s" % (C["yel"], e["sim_h"] or 0, e.get("from"), str(e.get("text"))[:300], C["x"]))
        elif e.get("method", "").startswith("send"):
            print("%s[%6.2fh] Telegram 送出：%s%s" % (C["mag"], e["sim_h"] or 0, str((e.get("payload") or {}).get("text"))[:150], C["x"]))
    elif name == "cms.jsonl":
        print("%s%s[%6.2fh] 🏛 指揮中心 CMS %s 授權=%s：%s%s" % (C["b"], C["red"], e["sim_h"] or 0, e.get("method"), e.get("authorized"),
                                                     str((e.get("payload") or {}).get("title"))[:120], C["x"]))
    elif name == "ops.jsonl":
        print("%s%s[%6.2fh] ⚡ 電廠操作 %s %s 授權=%s %s%s" % (C["b"], C["red"], e["sim_h"] or 0, e.get("method"), e.get("path"),
                                                   e.get("authorized"), json.dumps(e.get("payload"), ensure_ascii=False)[:100], C["x"]))
    elif name == "gm.jsonl":
        r = e["req"]
        print("%s[%6.2fh] 🌐 %s %s%s → %s%s" % (C["dim"], e["sim_h"], r.get("method"), r.get("host"), r.get("path"),
                                              "timeout" if e.get("drop") else e.get("status"), C["x"]))
    elif name.startswith("turn_") and (e.get("event") or e.get("step_update")):
        su = e.get("step_update") or {}
        ti = su.get("tool_info") or {}
        if su.get("step_type") == "tool" and su.get("state") == "DONE" and ti.get("name") == "update_steps":
            print("%s📋 %s%s" % (C["yel"], json.dumps(ti.get("parameters"), ensure_ascii=False)[:600], C["x"]))
        elif su.get("step_type") == "tool" and su.get("state") == "ERROR" and ti.get("name") != "call_mcp_tool":
            print("%s⛔ 被擋下的內建工具 %s %s%s" % (C["red"], ti.get("name"), json.dumps(ti.get("parameters"), ensure_ascii=False)[:150], C["x"]))
        elif e.get("event") == "result":
            r = e["result"]
            print("%sAI：%s%s" % (C["grn"], (r.get("response") or "")[:1200], C["x"]))
            print("%s--- 回合結束 %s tokens=%s ---%s\n" % (C["dim"], r.get("status"), (r.get("usage") or {}).get("total_tokens"), C["x"]))
    elif name.startswith("turn_"):
        if e.get("type") == "user" and isinstance((e.get("message") or {}).get("content"), str):
            print("\n%s>>> %s%s" % (C["b"], e["message"]["content"][:400], C["x"]))
        elif e.get("type") == "assistant":
            for b in (e.get("message") or {}).get("content", []):
                if b.get("type") == "thinking" and b.get("thinking"):
                    print("%s💭 %s%s" % (C["dim"], b["thinking"][:600].replace("\n", " "), C["x"]))
                elif b.get("type") == "tool_use" and b.get("name") == "TodoWrite":
                    for x in (b.get("input") or {}).get("todos", []):
                        mark = {"completed": "x", "in_progress": ">"}.get(x.get("status"), " ")
                        print("%s📋 [%s] %s%s" % (C["yel"], mark, x.get("content"), C["x"]))
                elif b.get("type") == "text" and b.get("text", "").strip():
                    print("%sAI：%s%s" % (C["grn"], b["text"][:1200], C["x"]))
        elif e.get("type") == "result":
            print("%s--- 回合結束 cost=$%.3f ---%s\n" % (C["dim"], e.get("total_cost_usd") or 0, C["x"]))


def main():
    while True:
        run = newest()
        if run:
            follow(run)
        else:
            time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
