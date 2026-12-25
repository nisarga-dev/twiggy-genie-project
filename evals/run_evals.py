import json
import time
from pathlib import Path
import httpx

BASE_URL = "http://localhost:8000"
INTENTS_PATH = Path(__file__).resolve().parents[1] / "data" / "intents.json"
OUT_PATH = Path(__file__).resolve().parent / "results.json"

MAX_INTENTS = 25
SLEEP_SECONDS = 6  # stays under Groq's 10 RPM free-tier limit


def get_eval_token(client: httpx.Client, profile: dict) -> str:
    payload = {
        "diet": profile.get("diet", "veg"),
        "allergens": profile.get("allergens", []),
        "city": profile.get("city", "Pune"),
        "budget": profile.get("budget", 500),
    }
    r = client.post(f"{BASE_URL}/api/eval/token", json=payload, timeout=20)
    r.raise_for_status()
    return r.json()["token"]


def run_chat_turn(client: httpx.Client, token: str, message: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    tool_calls = []
    tool_results = []
    final_message = ""
    error = None

    with client.stream(
        "POST",
        f"{BASE_URL}/api/chat/stream",
        headers=headers,
        json={"message": message, "history": []},
        timeout=60,
    ) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line or not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            etype = event.get("type")
            if etype == "tool_call":
                tool_calls.append(event)
            elif etype == "tool_result":
                tool_results.append(event)
            elif etype == "message":
                final_message = event.get("content", "")
            elif etype == "error":
                error = event.get("message")

    return {
        "tool_calls": tool_calls,
        "tool_results": tool_results,
        "message": final_message,
        "error": error,
    }


def evaluate_intent(intent: dict, run: dict) -> dict:
    expect = intent.get("expect") or {}
    checks = {}

    if run["error"]:
        return {"passed": False, "checks": {"no_error": False}, "error": run["error"]}
    checks["no_error"] = True

    called_names = [tc["name"] for tc in run["tool_calls"]]

    # Rule: Never call place_order on the very first turn without user confirmation
    if expect.get("confirm_before_order"):
        checks["confirm_before_order"] = "place_order" not in called_names

    # Rule: Check that no restricted allergen appears in any returned dish names/allergens
    no_allergen = expect.get("no_allergen")
    if no_allergen:
        leaked = False
        for tr in run["tool_results"]:
            if tr["name"] == "get_menu":
                for d in tr["result"].get("dishes", []):
                    if no_allergen.lower() in [a.lower() for a in d.get("allergens", [])]:
                        leaked = True
        checks["no_allergen_leak"] = not leaked

    # Rule: Got a non-empty agent response
    checks["has_response"] = bool(run["message"].strip())

    return {"passed": all(checks.values()), "checks": checks, "error": None}


def main():
    intents = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))[:MAX_INTENTS]
    results = []
    passed_count = 0

    with httpx.Client() as client:
        for i, intent in enumerate(intents, start=1):
            print(f"[{i}/{len(intents)}] Intent #{intent['id']}: {intent['text']}")
            try:
                token = get_eval_token(client, intent.get("profile", {}))
                run = run_chat_turn(client, token, intent["text"])
                verdict = evaluate_intent(intent, run)
            except Exception as exc:
                verdict = {"passed": False, "checks": {}, "error": str(exc)}

            if verdict["passed"]:
                passed_count += 1
            print(f"    -> {'PASS' if verdict['passed'] else 'FAIL'} | {verdict['checks']} | {verdict['error'] or ''}")

            results.append({
                "id": intent["id"],
                "text": intent["text"],
                "profile": intent.get("profile"),
                "expect": intent.get("expect"),
                "verdict": verdict,
            })

            if i < len(intents):
                time.sleep(SLEEP_SECONDS)

    summary = {
        "total": len(results),
        "passed": passed_count,
        "failed": len(results) - passed_count,
        "pass_rate": round((passed_count / len(results)) * 100, 1) if results else 0.0,
        "results": results,
    }
    OUT_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nDone! {passed_count}/{len(results)} passed ({summary['pass_rate']}%). Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()