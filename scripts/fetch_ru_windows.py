import json
import os
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone

ACTOR_ID = "2t5jksngatt9l8pW7"
APIFY_ROOT = "https://api.apify.com/v2"
OUT_PATH = "data/seekers_ru_3d.json"


def get_token() -> str:
    with open(".env", "r", encoding="utf-8") as f:
        return re.search(r"^APIFY_TOKEN=(.+)$", f.read(), re.M).group(1).strip()


def apify_req(path: str, token: str, method: str = "GET", body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(4):
        try:
            req = urllib.request.Request(f"{APIFY_ROOT}{path}", data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=45) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            print(f"  retry {attempt+1}: {e}", flush=True)
            time.sleep(4)
    raise RuntimeError(f"Failed {method} {path}")


def main():
    token = get_token()
    now = datetime.now(timezone.utc)
    posted_after = (now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
    posted_before = now.strftime("%Y-%m-%dT%H:%M")

    payload = {
        "searchQueries": ["сниму квартиру", "ищу квартиру"],
        "searchMode": "windows",
        "windowHours": "6",
        "postedAfter": posted_after,
        "postedBefore": posted_before,
        "requireKeywordInText": False,
        "dropUnknownLanguage": False,
        "minLikes": 0,
        "excludeReplies": True,
        "onlyWithMedia": False,
        "maxPostsPerQuery": 400,
        "maxPosts": 800,
        "proxyConfiguration": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"]},
    }
    run = apify_req(f"/acts/{ACTOR_ID}/runs?maxTotalChargeUsd=0.45", token, method="POST", body=payload)["data"]
    run_id = run["id"]
    print(f"Started 3-day windows sweep {run_id} (2 queries x 12 windows, cap=$0.45)", flush=True)

    while True:
        time.sleep(6)
        cur = apify_req(f"/actor-runs/{run_id}", token)["data"]
        st = cur["status"]
        usd = cur.get("usageTotalUsd") or 0.0
        msg = cur.get("statusMessage") or ""
        print(f"  status={st} usd=${usd:.4f} msg={msg}", flush=True)
        if st in ("SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"):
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
