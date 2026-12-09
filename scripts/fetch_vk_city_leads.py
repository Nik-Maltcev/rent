import json
import os
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

OUT_PATH = "data/vk_city_leads.json"
VK_API_V = "5.199"

# Seed queries to discover active city rental groups via newsfeed.search
DISCOVERY_QUERIES = [
    ("Москва", "сдам квартиру москва без посредников"),
    ("Санкт-Петербург", "сдам квартиру спб без посредников"),
    ("Казань", "сдам квартиру казань"),
    ("Краснодар", "сдам квартиру краснодар"),
    ("Сочи", "сдам квартиру сочи"),
    ("Екатеринбург", "сдам квартиру екатеринбург"),
    ("Новосибирск", "сдам квартиру новосибирск"),
    ("Нижний Новгород", "сдам квартиру нижний новгород"),
    ("Ростов-на-Дону", "сдам квартиру ростов на дону"),
    ("Самара", "сдам квартиру самара"),
    ("Уфа", "сдам квартиру уфа"),
]

# Known high-volume city rental groups already verified
SEED_GROUPS = {
    45655286: ("Екатеринбург", "Драже — Снять квартиру в Екатеринбурге"),
    70190054: ("Казань", "Аренда Недвижимость Казань"),
    22580415: ("Казань", "Снять квартиру в Казани"),
    46095871: ("Казань", "Сниму, аренда в Казани"),
    7341037: ("Санкт-Петербург", "СДАМ / СНИМУ квартиру в СПб"),
    241725142: ("Новосибирск", "Снять квартиру Новосибирск"),
    226582584: ("Краснодар", "Краснодар: сдать/снять квартиру"),
}

OFFER_RE = re.compile(
    r"\b(сдам\b|сда[её]тся|сдаю\b|сдадим\b|сда[её]м\b|продам\b|прода[её]тся|"
    r"подберу\s+квартир|помогу\s+снять|поможем\s+снять|агентство\s+недвижимости|"
    r"услуги\s+риэлтор|залог\s+\d|комиссия\s+\d|посуточно\s+от\s+\d|свободн[аы]\s+с\b)\b",
    re.I,
)
SEEKER_RE = re.compile(
    r"(сниму\s+(?:1|2|3|одно|двух|трех|трёх|квартир|комнат|студи|жиль|дом)|"
    r"ищу\s+(?:1|2|3|одно|двух|трех|трёх|квартир|комнат|студи|жиль|дом|сосед)|"
    r"ищем\s+(?:квартир|комнат|студи|жиль|дом)|"
    r"снимем\s+(?:квартир|комнат|студи|жиль|дом)|"
    r"снимет\s+(?:квартир|комнат|студи|жиль)|"
    r"хочу\s+снять|нужна\s+квартир)",
    re.I,
)
TOPIC_SEEKER_RE = re.compile(r"(сниму|снять|ищу|ищем|поиск\s+жиль|арендатор)", re.I)
TOPIC_OFFER_RE = re.compile(r"(сдам|сдать|отзыв|черный\s+список|чёрный\s+список|правила)", re.I)


def get_vk_token() -> str:
    with open(".env", "r", encoding="utf-8") as f:
        return re.search(r"^VK_SERVICE_TOKEN=(.+)$", f.read(), re.M).group(1).strip()


def vk_call(method: str, params: dict, token: str) -> dict:
    p = {**params, "access_token": token, "v": VK_API_V}
    url = f"https://api.vk.com/method/{method}?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(url, headers={"User-Agent": "LeadRent/1.0"})
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
        return data
    except Exception as e:
        return {"error": {"error_msg": str(e)}}


def is_clean_seeker(text: str) -> bool:
    clean = re.sub(r"#\S+", "", text or "").strip()
    if len(clean) < 20:
        return False
    # Ignore replies like "[id123|Name], сдам..."
    if re.match(r"^\[id\d+\|", clean):
        return False
    return bool(SEEKER_RE.search(clean) and not OFFER_RE.search(clean))


def main():
    token = get_vk_token()
    cutoff_ts = int((datetime.now(timezone.utc) - timedelta(days=30)).timestamp())
    discovered: dict[int, tuple[str, str]] = dict(SEED_GROUPS)

    print("1) Discovering active Russian rental groups via VK API...", flush=True)
    for city, q in DISCOVERY_QUERIES:
        res = vk_call("newsfeed.search", {"q": q, "count": 40, "extended": 1}, token)
        if "response" not in res:
            continue
        resp = res["response"]
        gmap = {g["id"]: g.get("name", "") for g in resp.get("groups", [])}
        cnt = Counter()
        for it in resp.get("items", []):
            oid = it.get("owner_id", 0)
            if oid < 0:
                cnt[-oid] += 1
        for gid, _ in cnt.most_common(4):
            if gid not in discovered:
                discovered[gid] = (city, gmap.get(gid, f"club{gid}"))
        time.sleep(0.35)

    print(f"   Total target Russian rental groups: {len(discovered)}", flush=True)

    leads = []
    seen_ids = set()

    print("2) Scanning group discussions ('Сниму жилье') + walls...", flush=True)
    for gid, (city, gname) in discovered.items():
        # A) Check board topics
        tres = vk_call("board.getTopics", {"group_id": gid, "count": 20}, token)
        topics = tres.get("response", {}).get("items", []) if "response" in tres else []
        for t in topics:
            title = t.get("title") or ""
            if TOPIC_SEEKER_RE.search(title) and not TOPIC_OFFER_RE.search(title):
                cres = vk_call(
                    "board.getComments",
                    {"group_id": gid, "topic_id": t["id"], "count": 30, "sort": "desc", "extended": 1},
                    token,
                )
                if "response" not in cres:
                    continue
                cresp = cres["response"]
                pmap = {p["id"]: p for p in cresp.get("profiles", [])}
                for cm in cresp.get("items", []):
                    ts = cm.get("date", 0)
                    if ts < cutoff_ts:
                        continue
                    txt = (cm.get("text") or "").strip()
                    if not is_clean_seeker(txt):
                        continue
                    fid = cm.get("from_id", 0)
                    if fid <= 0:
                        continue
                    lid = f"vk_board_{gid}_{t['id']}_{cm['id']}"
                    if lid in seen_ids:
                        continue
                    seen_ids.add(lid)
                    pr = pmap.get(fid, {})
                    name = f"{pr.get('first_name', '')} {pr.get('last_name', '')}".strip() or f"Пользователь VK"
                    screen = pr.get("screen_name") or f"id{fid}"
                    leads.append({
                        "id": lid,
                        "source": "vk",
                        "url": f"https://vk.com/{screen}",
                        "post_url": f"https://vk.com/topic-{gid}_{t['id']}?post={cm['id']}",
                        "author_username": screen,
                        "author_name": name,
                        "text": txt,
                        "city_hint": city,
                        "group_name": gname,
                        "likes": 0,
                        "replies": 0,
                        "posted_at": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    })
                time.sleep(0.35)

        # B) Check recent wall posts (top 25)
        wres = vk_call("wall.get", {"owner_id": -gid, "count": 25, "extended": 1}, token)
        if "response" in wres:
            wresp = wres["response"]
            pmap = {p["id"]: p for p in wresp.get("profiles", [])}
            for post in wresp.get("items", []):
                ts = post.get("date", 0)
                if ts < cutoff_ts:
                    continue
                txt = (post.get("text") or "").strip()
                if not is_clean_seeker(txt):
                    continue
                lid = f"vk_wall_{gid}_{post['id']}"
                if lid in seen_ids:
                    continue
                seen_ids.add(lid)
                sid = post.get("signer_id") or post.get("from_id") or 0
                if sid > 0 and sid in pmap:
                    pr = pmap[sid]
                    name = f"{pr.get('first_name', '')} {pr.get('last_name', '')}".strip() or gname
                    screen = pr.get("screen_name") or f"id{sid}"
                else:
                    name = gname[:36]
                    screen = f"club{gid}"
                leads.append({
                    "id": lid,
                    "source": "vk",
                    "url": f"https://vk.com/wall-{gid}_{post['id']}",
                    "post_url": f"https://vk.com/wall-{gid}_{post['id']}",
                    "author_username": screen,
                    "author_name": name,
                    "text": txt,
                    "city_hint": city,
                    "group_name": gname,
                    "likes": post.get("likes", {}).get("count", 0),
                    "replies": post.get("comments", {}).get("count", 0),
                    "posted_at": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                })
        time.sleep(0.35)

    os.makedirs("data", exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"count": len(leads), "groups_scanned": len(discovered), "items": leads}, f, ensure_ascii=False)

    print(f"\nSaved {len(leads)} CLEAN Russia VK tenant leads from {len(discovered)} groups to {OUT_PATH}", flush=True)
    print("VK leads by city:", Counter(l["city_hint"] for l in leads).most_common(), flush=True)


if __name__ == "__main__":
    main()
