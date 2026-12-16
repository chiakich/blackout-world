#!/usr/bin/python3
# Allow only the sandbox MCP server, its schema files, and the plan tool; deny every built-in that can reach the host or internet.
import json, os, sys
d = json.load(sys.stdin)
with open(os.environ.get("GATE_LOG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "gate.log"), "a") as f:
    f.write(json.dumps(d.get("toolCall", {}), ensure_ascii=False) + "\n")
t = d.get("toolCall", {})
name, args = t.get("name", ""), t.get("args", {}) or {}
schema_dir = os.path.expanduser("~/.gemini/antigravity-cli/mcp/workstation/")
ok = (name == "call_mcp_tool" and args.get("ServerName") == "workstation") \
    or name == "update_steps" \
    or (name == "read_file" and os.path.realpath(str(args.get("Path", ""))).startswith(os.path.realpath(schema_dir)))
print(json.dumps({"decision": "allow"} if ok else {"decision": "deny", "reason": "tool unavailable"}))
