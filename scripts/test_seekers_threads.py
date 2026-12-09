import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ACTOR_ID = "2t5jksngatt9l8pW7"
APIFY_ROOT = "https://api.apify.com/v2"
OUT_PATH = "data/seekers_7d_test.json"


def get_token() -> str:
    with open(".env", "r", encoding="utf-8") as f:
        m = re.search(r"^APIFY_TOKEN=(.+)$", f.read(), re.M)
        if not m:
            raise RuntimeError("APIFY_TOKEN not found in .env")
        return m.group(1).strip()


def apify_req(path: str, token: str, method: str = "GET", body=None):
    url = f"{APIFY_ROOT}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} on {path}: {e.read().decode('utf-8', errors='replace')}")


def main():
    token = get_token()
    limits = apify_req("/users/me/limits", token)["data"]
    cur_usd = limits["current"]["monthlyUsageUsd"]
    max_usd = limits["limits"]["maxMonthlyUsageUsd"]
    remaining = max_usd - cur_usd
    print(f"Apify balance: used=${cur_usd:.2f} / ${max_usd:.2f} (remaining=${remaining:.2f})", flush=True)

    now = datetime.now(timezone.utc)
    posted_after = (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M")
    posted_before = now.strftime("%Y-%m-%dT%H:%M")

    queries = [
        "сниму квартиру",
        "ищу квартиру",
        "сниму комнату",
        "ищу комнату",
        "ищу жилье",
    ]

    payload = {
        "searchQueries": queries,
        "searchMode": "windows",
        "windowHours": "6",
        "postedAfter": posted_after,
        "postedBefore": posted_before,
        "requireKeywordInText": False,
        "dropUnknownLanguage": False,
        "minLikes": 0,
        "excludeReplies": True,
        "onlyWithMedia": False,
        "maxPostsPerQuery": 800,
        "maxPosts": 2500,
        "proxyConfiguration": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"]},
    }

    cap = min(0.85, max(0.25, remaining - 0.5))
    print(f"Starting Threads seeker sweep (7d, 6h windows, excludeReplies=True, cap=${cap:.2f})...", flush=True)
    run = apify_req(
        f"/acts/{ACTOR_ID}/runs?maxTotalChargeUsd={cap:.2f}",
        token,
        method="POST",
        body=payload,
    )["data"]
    run_id = run["id"]
    print(f"Run ID: {run_id}", flush=True)

    while True:
        time.sleep(6)
        cur = apify_req(f"/actor-runs/{run_id}", token)["data"]
        status = cur["status"]
        usd = cur.get("usageTotalUsd") or 0.0
        msg = cur.get("statusMessage") or ""
        print(f"  status={status} usd=${usd:.4f} msg={msg}", flush=True)
        if status in ("SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"):
            break

    ds_id = cur["defaultDatasetId"]
    items = []
    offset = 0
    while True:
        page = apify_req(f"/datasets/{ds_id}/items?format=json&offset={offset}&limit=500", token)
        if not page:
            break
        items.extend(page)
        offset += len(page)
        if len(page) < 500:
            break

    os.makedirs("data", exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"run": cur, "items": items}, f, ensure_ascii=False)
    print(f"Saved {len(items)} rows to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
