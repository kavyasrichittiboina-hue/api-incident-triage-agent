"""Live end-to-end run against a running backend. Prints no secrets."""

import sys
import time

import httpx

API = "http://127.0.0.1:8000"
TARGET = "http://127.0.0.1:9000"
PROMPT = "Investigate why POST /api/users returns HTTP 500 when I submit valid user data."
BODY = {"name": "Ann", "email": "ann@example.com", "nickname": "annie"}


def main() -> int:
    with httpx.Client(base_url=API, timeout=30) as c:
        r = c.post(
            "/api/investigations",
            json={
                "prompt": PROMPT,
                "target_base_url": TARGET,
                "openapi_url": f"{TARGET}/openapi.json",
                "allow_post_probes": True,
                "sample_request_body": BODY,
            },
        )
        if r.status_code != 201:
            print("create failed:", r.status_code, r.text[:300])
            return 1
        data = r.json()
        inv_id = data["id"]
        headers = {"X-Investigation-Token": data["access_token"]}
        url = f"/api/investigations/{inv_id}"
        print("created", inv_id)

        last, detail = None, {}
        for _ in range(150):
            detail = c.get(url, headers=headers).json()
            if detail["status"] != last:
                print("status:", detail["status"])
                last = detail["status"]
            if detail["status"] in ("AWAITING_APPROVAL", "FAILED"):
                break
            time.sleep(2)

        plan = detail.get("plan") or {}
        print("plan used fallback:", plan.get("used_fallback"))
        for s in detail["steps"]:
            print(f"  {s['step_order']:>2} {s['status']:<9} {s['step_name']} - {s['progress_message']}")
        if detail["status"] == "FAILED":
            print("FAILED:", detail.get("failure_reason"))
            return 1

        rep = detail["report"]
        print("\nREPORT:", rep["title"], "| severity:", rep["severity"])
        print("verified findings:", len(rep["verified_findings"]))
        for f in rep["verified_findings"]:
            print("  -", str(f)[:160])
        print("hypotheses:", len(rep["hypotheses"]))
        print("issue repo:", detail["issue_draft"]["repo"])

        answer = input("\nType YES to approve and create the GitHub issue: ")
        decision = "APPROVED" if answer.strip() == "YES" else "REJECTED"
        r = c.post(
            f"{url}/approval",
            headers=headers,
            json={
                "decision": decision,
                "report_version": rep["version"],
                "report_hash": rep["report_hash"],
            },
        )
        print("approval:", r.status_code, r.text[:200])
        if decision == "REJECTED":
            return 0

        for _ in range(30):
            detail = c.get(url, headers=headers).json()
            if detail["status"] in ("ISSUE_CREATED", "FAILED"):
                break
            time.sleep(2)
        print("final status:", detail["status"])
        print("dispatch:", detail.get("dispatch"))
        return 0


sys.exit(main())
