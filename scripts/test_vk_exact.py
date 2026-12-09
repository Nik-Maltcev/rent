import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

OUT_PATH = "data/vk_ru_exact.json"
VK_API_V = "5.199"

TEST_QUERIES = [
    '"сниму квартиру" -сдам -сдается -сдаётся -риэлтор',
    '"ищу квартиру" -сдам -сдается -сдаётся',
    '"сниму комнату" -сдам -сдается -сдаётся',
    '"сниму студию" -сдам -сдается -сдаётся',
    '"сниму 1-комнатную" -сдам -сдается',
    '"сниму квартиру" москва -сдам -сдается',
    '"сниму квартиру" спб -сдам -сдается',
    '"сниму квартиру" питер -сдам -сдается',
    '"сниму квартиру" казань -сдам -сдается',
    '"сниму квартиру" краснодар -сдам -сдается',
    '"сниму квартиру" сочи -сдам -сдается',
    '"сниму квартиру" екатеринбург -сдам -сдается',
    '"сниму квартиру" новосибирск -сдам -сдается',
]

OFFER_RE = re.compile(
    r"\b(сдам\b|сда[её]тся|сдаю\b|сдадим\b|сда[её]м\b|продам\b|прода[её]тся|подберу\s+квартир|помогу\s+снять|агентство\s+недвижимости|залог\s+\d|комиссия\s+\d)\b",
    re.I,
)
SEEKER_RE = re.compile(
    r"(сниму\s+(?:1|2|3|одно|двух|трех|трёх|квартир|комнат|студи|жиль|дом)|"
    r"ищу\s+(?:1|2|3|одно|двух|трех|трёх|квартир|комнат|студи|жиль|дом|сосед)|"
    r"ищем\s+(?:квартир|комнат|студи|жиль)|снимем\s+(?:квартир|комнат|студи|жиль)|хочу\s+снять)",
    re.I,
)


def get_vk_token() -> str:
    with open(".env", "r", encoding="utf-8") as f:
        return re.search(r"^VK_SERVICE_TOKEN=(.+)$", f.read(), re.M).group(1).strip()


def vk_call(method: str, params: dict, token: str) -> dict:
    p = {**params, "access_token": token, "v": VK_API_V}
    url = f"https://api.vk.com/method/{method}?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(url, headers={"User-Agent": "LeadRent/1.0"})
    return json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))


def main():
    token = get_vk_token()
    start_time = int((datetime.now(timezone.utc) - timedelta(days=7)).timestamp())
    seen = set()
    all_items = []
    profiles_map = {}
    groups_map = {}

    for q in TEST_QUERIES:
        res = vk_call(
            "newsfeed.search",
            {"q": q, "count": 100, "start_time": start_time, "extended": 1},
            token,
        )
        if "error" in res:
            print(f"  [{q}] ERR: {res['error'].get('error_msg')}", flush=True)
            continue
        resp = res["response"]
        for pr in resp.get("profiles", []):
            profiles_map[pr["id"]] = pr
        for gr in resp.get("groups", []):
            groups_map[-gr["id"]] = gr

        items = resp.get("items", [])
        real_cnt = 0
        for it in items:
            key = f"{it.get('owner_id')}_{it.get('id')}"
            txt_clean = re.sub(r"#\S+", "", it.get("text") or "").strip()
            is_real = bool(SEEKER_RE.search(txt_clean) and not OFFER_RE.search(txt_clean))
            if is_real:
                real_cnt += 1
            if key in seen:
                continue
            seen.add(key)
            it["_source_query"] = q
            it["_is_real_seeker"] = is_real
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

        dates = [it.get("date", 0) for it in items if it.get("date")]
        span_h = (max(dates) - min(dates)) / 3600 if dates else 0
        print(f"  {q:48s} -> raw={len(items):3d} | REAL={real_cnt:3d} | span={span_h:5.1f}h", flush=True)
        time.sleep(0.35)

    real_all = [x for x in all_items if x["_is_real_seeker"]]
    os.makedirs("data", exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"count": len(all_items), "real_count": len(real_all), "items": all_items}, f, ensure_ascii=False)

    print(f"\nTOTAL unique raw={len(all_items)} | REAL SEEKERS={len(real_all)} ({len(real_all)*100/max(1,len(all_items)):.1f}%)")
    print("\n=== 10 REAL VK SEEKER EXAMPLES ===")
    for it in real_all[:10]:
        txt = re.sub(r"\s+", " ", (it.get("text") or "")).strip()
        oid, pid = it.get("owner_id"), it.get("id")
        print(f"  [{it['_author_name']}] https://vk.com/wall{oid}_{pid} -> {txt[:160]}")


if __name__ == "__main__":
    main()
