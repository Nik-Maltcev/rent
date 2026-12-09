import json
import os
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

OUT_PATH = "data/vk_ru_leads.json"
VK_API_V = "5.199"

QUERIES = [
    "сниму квартиру москва",
    "ищу квартиру москва",
    "сниму квартиру спб",
    "сниму квартиру питер",
    "сниму квартиру казань",
    "сниму квартиру краснодар",
    "сниму квартиру сочи",
    "сниму квартиру екатеринбург",
    "сниму квартиру новосибирск",
    "сниму комнату москва",
]


def get_vk_token() -> str:
    with open(".env", "r", encoding="utf-8") as f:
        m = re.search(r"^VK_SERVICE_TOKEN=(.+)$", f.read(), re.M)
        if not m:
            raise RuntimeError("VK_SERVICE_TOKEN not found in .env")
        return m.group(1).strip()


def vk_call(method: str, params: dict, token: str) -> dict:
    p = {**params, "access_token": token, "v": VK_API_V}
    url = f"https://api.vk.com/method/{method}?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(url, headers={"User-Agent": "LeadRent/1.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "error" in data:
        raise RuntimeError(f"VK API error {data['error'].get('error_code')}: {data['error'].get('error_msg')}")
    return data["response"]


def main():
    token = get_vk_token()
    start_time = int((datetime.now(timezone.utc) - timedelta(days=7)).timestamp())

    all_items = []
    seen = set()
    profiles_map = {}
    groups_map = {}

    for q in QUERIES:
        try:
            res = vk_call(
                "newsfeed.search",
                {
                    "q": q,
                    "count": 100,
                    "start_time": start_time,
                    "extended": 1,
                },
                token,
            )
        except Exception as e:
            print(f"  [{q}] ERROR: {e}", flush=True)
            continue

        for pr in res.get("profiles", []):
            profiles_map[pr["id"]] = pr
        for gr in res.get("groups", []):
            groups_map[-gr["id"]] = gr

        items = res.get("items", [])
        added = 0
        for it in items:
            key = f"{it.get('owner_id')}_{it.get('id')}"
            if key in seen:
                continue
            seen.add(key)
            it["_source_query"] = q
            oid = it.get("owner_id", 0)
            fid = it.get("from_id", oid)
            if fid > 0 and fid in profiles_map:
                pr = profiles_map[fid]
                it["_author_name"] = f"{pr.get('first_name', '')} {pr.get('last_name', '')}".strip()
                it["_author_screen"] = pr.get("screen_name") or f"id{fid}"
                it["_is_personal"] = True
            elif oid < 0 and oid in groups_map:
                gr = groups_map[oid]
                it["_author_name"] = gr.get("name", "Группа ВК")
                it["_author_screen"] = gr.get("screen_name") or f"club{-oid}"
                it["_is_personal"] = False
            else:
                it["_author_name"] = "Пользователь ВК"
                it["_author_screen"] = f"id{abs(fid)}"
                it["_is_personal"] = fid > 0
            all_items.append(it)
            added += 1

        dates = [it.get("date", 0) for it in items if it.get("date")]
        if dates:
            span_h = (max(dates) - min(dates)) / 3600
            newest = datetime.fromtimestamp(max(dates), timezone.utc).strftime("%Y-%m-%d %H:%M")
            print(f"  [{q:28s}] got={len(items):3d} new={added:3d} | newest={newest} | span={span_h:.1f}h", flush=True)
        else:
            print(f"  [{q:28s}] got=0", flush=True)
        time.sleep(0.4)

    os.makedirs("data", exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"count": len(all_items), "items": all_items}, f, ensure_ascii=False)
    print(f"\nSaved {len(all_items)} unique raw VK posts (last 7 days) to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
