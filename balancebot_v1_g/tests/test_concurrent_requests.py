import concurrent.futures
import http.cookiejar
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_URL = "http://127.0.0.1:8000"
RESULT_PATH = Path("experiments/concurrency_result.txt")


def make_client():
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    def req(method: str, path: str, payload: dict | None = None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data else {}
        request = urllib.request.Request(
            BASE_URL + path, data=data, headers=headers, method=method
        )
        try:
            with opener.open(request, timeout=15) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    return req


def main() -> int:
    lines: list[str] = []

    def log(msg: str = "") -> None:
        print(msg)
        lines.append(msg)

    req = make_client()
    log(f"=== Y2.2 Concurrency Test ({datetime.now(timezone.utc).isoformat()}) ===")

    # 1. Authenticate as Administrator
    try:
        status, body = req("POST", "/api/login", {"username": "admin", "password": "admin"})
    except Exception as exc:
        log(f"ERROR: Could not connect to {BASE_URL}. Start the backend first (.\\start.ps1). Details: {exc}")
        return 1

    if status != 200:
        log(f"ERROR: Login failed ({status}): {body}")
        return 1

    stations = req("GET", "/api/stations")[1]["stations"]
    if len(stations) < 2:
        log("ERROR: Need at least 2 stations on the map.")
        return 1

    deadline = (datetime.now().astimezone() + timedelta(hours=2)).isoformat(timespec="minutes")
    create_payload = {
        "pickupId": stations[0]["id"],
        "destinationId": stations[1]["id"],
        "liquid": "Water",
        "quantityMl": 250,
        "priority": "Normal",
        "deadline": deadline,
    }

    # 2. Fire 20 simultaneous POST /api/deliveries requests
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        create_results = list(
            pool.map(lambda _: req("POST", "/api/deliveries", create_payload), range(20))
        )

    created_ids = [body["id"] for status, body in create_results if status == 201]
    create_errors = [(status, body) for status, body in create_results if status != 201]
    log(f"[TEST 1] 20 Simultaneous CREATE: {len(created_ids)}/20 created | Unique IDs: {len(set(created_ids))}")
    if create_errors:
        log(f"         Errors: {create_errors[:3]}")
    assert len(created_ids) == 20 and len(set(created_ids)) == 20, "Duplicate or dropped creation detected!"

    # 3. Fire 20 simultaneous POST /api/deliveries/{id}/dispatch requests on the same delivery
    target_id = created_ids[0]
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        dispatch_results = list(
            pool.map(lambda _: req("POST", f"/api/deliveries/{target_id}/dispatch"), range(20))
        )

    ok_count = sum(1 for status, _ in dispatch_results if status == 200)
    conflict_count = sum(1 for status, _ in dispatch_results if status == 409)
    other_errors = [(status, body) for status, body in dispatch_results if status not in (200, 409)]
    log(f"[TEST 2] 20 Simultaneous DISPATCH on {target_id}: 200 OK = {ok_count} | 409 Conflict = {conflict_count}")
    if other_errors:
        log(f"         Unexpected responses: {other_errors[:3]}")
    assert ok_count == 1 and conflict_count == 19, "Duplicate dispatch detected!"

    # 4. Audit stored database transitions to verify zero duplicate state entries
    all_requests = req("GET", "/api/deliveries")[1]["requests"]
    target_record = next(r for r in all_requests if r["id"] == target_id)
    transitions = [t["to"] for t in target_record["transitions"]]
    log(f"[DB AUDIT] Stored transitions for {target_id}: {transitions}")
    assert sorted(transitions) == ["Dispatched", "Queued"], f"Unexpected transitions: {transitions}"

    log("RESULT: PASS - Zero duplicate requests or duplicate dispatches.")

    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"Saved result log to: {RESULT_PATH.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
