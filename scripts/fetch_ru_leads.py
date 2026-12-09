import json
import os
import re
import time
import urllib.request

ACTOR_ID = "2t5jksngatt9l8pW7"
APIFY_ROOT = "https://api.apify.com/v2"
OUT_PATH = "data/seekers_ru_test.json"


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
    queries = [
        "сниму квартиру москва",
        "ищу квартиру москва",
        "сниму квартиру спб",
        "ищу квартиру питер",
        "сниму квартиру казань",
        "сниму квартиру краснодар",
        "сниму квартиру сочи",
        "сниму квартиру екатеринбург",
        "сниму квартиру новосибирск",
        "ищу комнату москва",
    ]
    payload = {
        "searchQueries": queries,
        "searchMode": "top_and_recent",
        "requireKeywordInText": False,
        "dropUnknownLanguage": False,
        "minLikes": 0,
        "excludeReplies": True,
        "onlyWithMedia": False,
        "maxPostsPerQuery": 60,
        "maxPosts": 800,
        "proxyConfiguration": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"]},
    }
    run = apify_req(f"/acts/{ACTOR_ID}/runs?maxTotalChargeUsd=0.40", token, method="POST", body=payload)["data"]
    run_id = run["id"]
    print(f"Started Russia-only seeker run {run_id} (10 RU queries, cap=$0.40)", flush=True)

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
