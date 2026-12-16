#!/usr/bin/env python3
"""Copy an agy conversation under a new id, keeping only the steps before a given user turn (agy has no fork)."""
import shutil
import sqlite3
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agy_thoughts import strings  # noqa: E402

CLI = Path.home() / ".local/share/agy/.gemini/antigravity-cli"


def branch(src_db, src_brain, cut_step, new_id=None):
    new_id = new_id or str(uuid.uuid4())
    dst = CLI / "conversations" / ("%s.db" % new_id)
    shutil.copy(src_db, dst)
    c = sqlite3.connect(dst)
    old_id = c.execute("select cascade_id from trajectory_meta").fetchone()[0]
    # an executor record is one agent run; drop those whose steps start at or after the cut
    gone = []
    for idx, data in c.execute("select idx, data from executor_metadata").fetchall():
        f = []
        strings(data, f)
        run_id = f[0].encode()
        first = next((s for s, pl in c.execute("select idx, step_payload from steps order by idx") if pl and run_id in pl), None)
        if first is not None and first >= cut_step:
            gone.append((idx, run_id))
    for idx, run_id in gone:
        c.execute("delete from executor_metadata where idx = ?", (idx,))
        for g, data in c.execute("select idx, data from gen_metadata").fetchall():
            if run_id in data:
                c.execute("delete from gen_metadata where idx = ?", (g,))
    c.execute("delete from steps where idx >= ?", (cut_step,))
    c.execute("update trajectory_meta set cascade_id = ?, trajectory_id = ?", (new_id, str(uuid.uuid4())))
    c.commit()
    c.execute("vacuum")
    c.close()
    if src_brain.exists():
        shutil.copytree(src_brain, CLI / "brain" / new_id)
        steps = CLI / "brain" / new_id / ".system_generated" / "steps"
        for p in steps.iterdir() if steps.exists() else []:
            if p.name.isdigit() and int(p.name) >= cut_step:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
    return new_id, old_id, len(gone)


if __name__ == "__main__":
    src = Path(sys.argv[1])
    nid, oid, n = branch(src, Path(sys.argv[2]), int(sys.argv[3]))
    print("branch %s from %s (dropped %d runs)" % (nid, oid, n))
