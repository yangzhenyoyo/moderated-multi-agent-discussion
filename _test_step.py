#!/usr/bin/env python3
"""Test step_discussion — call step multiple times."""
import subprocess, json, sys

did = "2026-05-25_202626_完整步进测试"
engine = "/Users/yangzhen/Desktop/coding-space/moderated-multi-agent-discussion/mmd_engine.py"

for i in range(1, 20):
    print(f"\n=== Step {i} ===")
    r = subprocess.run(
        ["python3", engine, "step", did],
        capture_output=True, text=True, timeout=300
    )
    data = json.loads(r.stdout)
    a = data["action"]
    print(f"action={a}")
    if a == "response":
        print(f"  round={data['round']}/{data['max_rounds']}  participant={data['participant']}  round_start={data['round_start']}")
        print(f"  response[:80]={data['response'][:80]}")
    elif a == "round_complete":
        print(f"  round={data['round']}  discussion_complete={data['discussion_complete']}")
        if data.get('summary'):
            print(f"  summary: consensus={data['summary'].get('consensus','')[:80]}")
    elif a == "complete":
        print(f"  report_path={data.get('report_path')}")
        break
