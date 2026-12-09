import json
import os
import re
import sys
import time
import urllib.request

APIFY_ROOT = "https://api.apify.com/v2"
RUN_ID = sys.argv[1] if len(sys.argv) > 1 else "DsUkfH6YtAhAvNxNB"
OUT_PATH = sys.argv[2] if len(sys.argv) > 2 else "data/seekers_7d_test.json"


def get_token() -> str:
    with open(".env", "r", encoding="utf-8") as f:
        return re.search(r"^APIFY_TOKEN=(.+)$", f.read(), re.M).group(1).strip()


def apify_get(path: str, token: str):
    for attempt in range(5):
        try:
            req = urllib.request.Request(f"{APIFY_ROOT}{path}", headers={"Authorization": f"Bearer {token}"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            print(f"  retry {attempt+1} on {path}: {e}", flush=True)
            time.sleep(5)
    raise RuntimeError(f"Failed GET {path}")


def main():
    token = get_token()
    while True:
        cur = apify_get(f"/actor-runs/{RUN_ID}", token)["data"]
        status = cur["status"]
        usd = cur.get("usageTotalUsd") or 0.0
        msg = cur.get("statusMessage") or ""
        print(f"  status={status} usd=${usd:.4f} msg={msg}", flush=True)
        if status in ("SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"):
            break
        time.sleep(10)

    ds_id = cur["defaultDatasetId"]
    items = []
    offset = 0
    while True:
        page = apify_get(f"/datasets/{ds_id}/items?format=json&offset={offset}&limit=500", token)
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
