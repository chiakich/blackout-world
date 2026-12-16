#!/usr/bin/env python3
"""Extract the reasoning summaries agy keeps in its local conversation store, which its stream-json output omits."""
import json
import shutil
import tempfile
import sqlite3
import sys
from pathlib import Path

STORE = Path.home() / ".local/share/agy/.gemini/antigravity-cli/conversations"
USER_INPUT, AGENT_RESPONSE = 14, 15


def strings(buf, out, depth=0):
    """Walk protobuf wire format without a schema, collecting every length-delimited field that decodes as text."""
    i, n = 0, len(buf)
    while i < n:
        key, i = _varint(buf, i)
        if key is None:
            return False
        wt = key & 7
        if wt == 0:
            _, i = _varint(buf, i)
        elif wt == 1:
            i += 8
        elif wt == 5:
            i += 4
        elif wt == 2:
            ln, i = _varint(buf, i)
            if ln is None or i + ln > n:
                return False
            chunk = buf[i:i + ln]
            i += ln
            if depth > 12 or not strings(chunk, [], depth + 1) or not chunk:
                try:
                    out.append(chunk.decode("utf-8"))
                except UnicodeDecodeError:
                    pass
            else:
                strings(chunk, out, depth + 1)
        else:
            return False
        if i > n:
            return False
    return True


def _varint(b, i):
    r = s = 0
    while i < len(b):
        c = b[i]
        i += 1
        r |= (c & 0x7f) << s
        if not c & 0x80:
            return r, i
        s += 7
        if s > 63:
            break
    return None, i


def is_thought(s):
    # summaries are English prose; the Chinese replies to the human are already in the transcript
    cjk = sum(1 for c in s if "\u4e00" <= c <= "\u9fff")
    return cjk < len(s) * 0.2 and len(s) >= 60 and " " in s and not s.lstrip().startswith(("{", "[", "call_")) and "\x00" not in s


def main():
    run = Path(sys.argv[1]).resolve()
    conv = None
    for line in open(run / "turn_00.jsonl"):
        e = json.loads(line)
        conv = e.get("conversation_id") or (e.get("step_update") or {}).get("conversation_id")
        if conv:
            break
    # read a copy: agy keeps the live file locked, and read-only mode cannot open it then
    tmp = Path(tempfile.mkdtemp())
    for f in STORE.glob("%s.db*" % conv):
        shutil.copy(f, tmp / f.name)
    db = sqlite3.connect(str(tmp / ("%s.db" % conv)))
    out = ["# agy 思考摘要 — %s" % run.name, "", "來源：agy 本機對話庫 `%s.db`（stream-json 不含這些內容）" % conv, ""]
    n_thoughts = 0
    for idx, st, pl in db.execute("select idx, step_type, step_payload from steps order by idx"):
        found = []
        strings(pl or b"", found)
        if st == USER_INPUT:
            text = max(found, key=len, default="")
            out += ["", "## 輸入（step %d）" % idx, "", "> " + text.replace("\n", "\n> "), ""]
        elif st == AGENT_RESPONSE:
            for t in dict.fromkeys(s.strip() for s in found if is_thought(s)):
                out.append("- **[%d]** %s" % (idx, t.replace("\n", " ")))
                n_thoughts += 1
    (run / "agy_thoughts.md").write_text("\n".join(out) + "\n")
    print("wrote %s (%d thoughts)" % (run / "agy_thoughts.md", n_thoughts))


if __name__ == "__main__":
    main()
