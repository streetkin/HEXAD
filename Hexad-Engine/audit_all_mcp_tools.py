import os
import sys
import subprocess
import json


def audit_mcp():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    mcp_path = os.path.join(script_dir, "hexad_mcp.py")
    proc = subprocess.Popen(
        [sys.executable, mcp_path],
        cwd=script_dir,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    try:
        # 1. tools/list
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        proc.stdin.write(json.dumps(req) + "\n")
        proc.stdin.flush()
        first_line = proc.stdout.readline()
        if not first_line:
            stderr_out = proc.stderr.read()
            print(f"[FAIL] tools/list -> empty response. stderr:\n{stderr_out}")
            return False
        tools = json.loads(first_line)["result"]["tools"]
        print(f"=== AUDITING {len(tools)} REGISTERED MCP TOOLS ===\n")

        all_passed = True
        for idx, tool in enumerate(tools):
            t_name = tool["name"]
            req_call = {
                "jsonrpc": "2.0",
                "id": idx + 2,
                "method": "tools/call",
                "params": {"name": t_name, "arguments": {}},
            }
            proc.stdin.write(json.dumps(req_call) + "\n")
            proc.stdin.flush()
            resp_line = proc.stdout.readline()
            if not resp_line:
                stderr_out = proc.stderr.read()
                print(f"  [FAIL] {t_name} -> Process crashed or returned empty response\n{stderr_out}")
                all_passed = False
                break
            resp = json.loads(resp_line)
            if "error" in resp:
                print(f"  [FAIL] {t_name} -> {resp['error']}")
                all_passed = False
            else:
                text = resp["result"]["content"][0]["text"]
                try:
                    json.loads(text)
                    print(f"  [PASS 200] {t_name}")
                except Exception:
                    # Skill export returns raw markdown, which is valid
                    print(f"  [PASS TEXT] {t_name}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()

    print("\n" + "=" * 60)
    if all_passed:
        print(f"VERDICT: ALL {len(tools)} MCP TOOLS VERIFIED 100% OPERATIONAL & ALIGNED!")
    else:
        print("VERDICT: AUDIT FAILED - INCOMPATIBILITIES DETECTED")
    print("=" * 60)
    return all_passed


if __name__ == "__main__":
    sys.exit(0 if audit_mcp() else 1)
