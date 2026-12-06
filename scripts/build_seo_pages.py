import csv
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict

CSV_PATH = "rental_keys_full.csv"
DB_PATH = "data/rent_threads.db"
JSON_OUT = "data/seo_pages.json"

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "",
    "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

STOP_PATTERNS = re.compile(
    r"(многоквартирн|приватизац|налог|жкх|капремонт|прописк|ипотек|материнск|купл|продаж|купить|продать|застройщик|новостройк|субсиди|реестр|кадастр|наследств)",
    re.I,
)

MODIFIER_PATTERNS = [
    ("owner", re.compile(r"(собственник|без\s+посредник|без\s+комисс|без\s+агент|от\s+хозяин)", re.I)),
    ("no_deposit", re.compile(r"(без\s+залог|без\s+депозит)", re.I)),
    ("cheap", re.compile(r"(недорог|дешев|бюджет|эконом)", re.I)),
    ("center", re.compile(r"(в\s+центр|центр)", re.I)),
    ("metro", re.compile(r"(метро|рядом\s+с\s+метро|у\s+метро)", re.I)),
    ("pets", re.compile(r"(животн|кошк|собак|питомц)", re.I)),
    ("kids", re.compile(r"(дет[ьяе]|семь[еяю]|ребенк|ребёнк)", re.I)),
    ("students", re.compile(r"(студент)", re.I)),
    ("furniture", re.compile(r"(мебел|техник|ремонт|евроремонт|свеж)", re.I)),
    ("contract", re.compile(r"(договор|образец|бланк|расписк|документ|акт\s+прием)", re.I)),
    ("check_scam", re.compile(r"(провер|мошенник|обман|риск|росреестр|фейк)", re.I)),
    ("price_info", re.compile(r"(сколько\s+стоит|цена|стоимость|цены)", re.I)),
    ("avito", re.compile(r"(авито|avito)", re.I)),
    ("cian", re.compile(r"(циан|cian)", re.I)),
    ("domclick", re.compile(r"(домклик|яндекс\s+недвижимост|юла|суточно)", re.I)),
    ("social", re.compile(r"(вк|вконтакте|телеграм|telegram|тг|бот|канал|threads|тредс|соцсет|инстаграм)", re.I)),
]

CITY_PREP = {
    "Москва": "в Москве",
    "Санкт-Петербург": "в Санкт-Петербурге",
    "Подмосковье": "в Подмосковье",
    "Сочи": "в Сочи",
    "Казань": "в Казани",
    "Новосибирск": "в Новосибирске",
    "Екатеринбург": "в Екатеринбурге",
    "Краснодар": "в Краснодаре",
    "Минск": "в Минске",
    "Крым": "в Крыму",
    "Ростов-на-Дону": "в Ростове-на-Дону",
    "Нижний Новгород": "в Нижнем Новгороде",
    "Красноярск": "в Красноярске",
    "Самара": "в Самаре",
    "Уфа": "в Уфе",
    "Воронеж": "в Воронеже",
    "Пермь": "в Перми",
    "Челябинск": "в Челябинске",
    "Омск": "в Омске",
    "Калининград": "в Калининграде",
    "Тюмень": "в Тюмени",
    "Иркутск": "в Иркутске",
    "Владивосток": "во Владивостоке",
    "Саратов": "в Саратове",
    "Волгоград": "в Волгограде",
    "Ярославль": "в Ярославле",
    "Томск": "в Томске",
    "Алматы": "в Алматы",
    "Астана": "в Астане",
    "Тбилиси": "в Тбилиси",
    "Батуми": "в Батуми",
    "Ереван": "в Ереване",
    "Дубай": "в Дубае",
}


def slugify(text: str) -> str:
    s = text.lower().strip()
    out = []
    for ch in s:
        if ch in TRANSLIT:
            out.append(TRANSLIT[ch])
        elif ch.isascii() and ch.isalnum():
            out.append(ch)
        else:
            out.append("-")
    slug = re.sub(r"-+", "-", "".join(out)).strip("-")
    return slug[:85].rstrip("-")


def extract_modifiers(query: str) -> tuple[str, ...]:
    found = []
    for key, pat in MODIFIER_PATTERNS:
        if pat.search(query):
            found.append(key)
    return tuple(sorted(found))


def score_display_query(query: str, exact: int) -> tuple:
    """Prefer natural Russian phrasing starting with verb/noun and high exact freq."""
    q = query.strip().lower()
    good_start = 1 if re.match(r"^(снять|аренда|сдам|сдать|договор|как\s+|проверить|сколько\s+|жилье|квартиры)", q) else 0
    word_count = len(q.split())
    reasonable_len = 1 if 2 <= word_count <= 7 else 0
    return (good_start, reasonable_len, exact, -abs(word_count - 4))


def humanize_h1(primary_query: str, city: str, intent: str) -> str:
    q = re.sub(r"\b(\w+)\s+\1\b", r"\1", primary_query.strip(), flags=re.I)
    if not q:
        return "Аренда жилья из Threads"
    return q[0].upper() + q[1:]


def make_meta_title(h1: str, city: str, intent: str) -> str:
    if intent == "Гайды: как снять / документы":
        return f"{h1} — инструкция и актуальный шаблон 2026 | RentThreads"
    if intent == "Риски и проверки (мошенники)":
        return f"{h1} — чек-лист безопасности арендатора | RentThreads"
    if intent == "Сдать жилье (предложение)":
        return f"{h1} — живые запросы арендаторов из Threads | RentThreads"
    return f"{h1} — реальные посты от собственников из Threads | RentThreads"


def make_meta_desc(h1: str, city: str, intent: str, cluster_vol: int) -> str:
    city_txt = CITY_PREP.get(city, f"в {city}") if city != "Без гео (общий)" else "по РФ и СНГ"
    if intent in ("Гайды: как снять / документы", "Риски и проверки (мошенники)"):
        return (
            f"{h1}: практический разбор, частые ошибки и как безопасно снять квартиру {city_txt} "
            f"напрямую у собственника через соцсети."
        )
    return (
        f"{h1}: свежая подборка реальных объявлений {city_txt}, собранных из Threads. "
        f"Прямые контакты собственников, без фейков и навязанных комиссий."
    )


def build():
    os.makedirs("data", exist_ok=True)
    clusters = defaultdict(list)
    total_rows = 0
    kept_rows = 0

    with open(CSV_PATH, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=";")
        for row in reader:
            total_rows += 1
            q = (row.get("Запрос") or "").strip()
            if not q or len(q) < 4:
                continue
            prio = (row.get("Приоритет страницы") or "4").strip()
            intent = (row.get("Тип страницы / Интент") or "").strip()
            if prio == "4" or intent == "Информация о жилье (прочее)":
                continue
            if STOP_PATTERNS.search(q):
                continue

            try:
                base_ws = int(row.get("Wordstat (Базовая)") or 0)
            except ValueError:
                base_ws = 0
            try:
                exact_ws = int(row.get("!Wordstat (Точная)") or 0)
            except ValueError:
                exact_ws = 0

            city = (row.get("Город / Гео") or "Без гео (общий)").strip()
            if city == "Без гео (общий)":
                ql = q.lower()
                if "геленджик" in ql:
                    city = "Геленджик"
                elif "анап" in ql:
                    city = "Анапа"
                elif "адлер" in ql:
                    city = "Адлер"
                elif "севастопол" in ql:
                    city = "Севастополь"
                elif "ялт" in ql:
                    city = "Ялта"
            housing = (row.get("Тип жилья") or "Квартира").strip()
            term = (row.get("Срок аренды") or "Не указан").strip()
            price_seg = (row.get("Ценовой сегмент") or "").strip()
            mods = extract_modifiers(q)

            # Build canonical cluster key
            cluster_key = (city, housing, intent, term, price_seg, mods)
            clusters[cluster_key].append({
                "query": q,
                "base_ws": base_ws,
                "exact_ws": exact_ws,
                "prio": int(prio) if prio.isdigit() else 3,
                "seed": (row.get("Зерно (семантическое ядро)") or "").strip(),
            })
            kept_rows += 1

    pages = []
    used_slugs = set()

    for (city, housing, intent, term, price_seg, mods), items in clusters.items():
        total_exact = sum(i["exact_ws"] for i in items)
        max_exact = max(i["exact_ws"] for i in items)
        total_base = max(i["base_ws"] for i in items)
        min_prio = min(i["prio"] for i in items)

        # Keep strong clusters (>= 30 combined exact wordstat or high-priority social intent)
        if total_exact < 30 and intent != "Поиск через соцсети / боты / каналы":
            continue

        # Choose best primary query
        items_sorted = sorted(items, key=lambda x: x["exact_ws"], reverse=True)
        top_candidates = items_sorted[:8]
        primary = max(top_candidates, key=lambda x: score_display_query(x["query"], x["exact_ws"]))

        # Deduplicate LSI keywords
        seen_q = {primary["query"].lower()}
        lsi = []
        for it in items_sorted:
            ql = it["query"].lower()
            if ql not in seen_q:
                seen_q.add(ql)
                lsi.append({"query": it["query"], "exact": it["exact_ws"]})
            if len(lsi) >= 12:
                break

        clean_primary = re.sub(r"\b(\w+)\s+\1\b", r"\1", primary["query"].strip(), flags=re.I)
        base_slug = slugify(clean_primary)
        if not base_slug:
            continue
        slug = base_slug
        if slug in used_slugs:
            suffix = slugify(city) if city != "Без гео (общий)" else str(len(pages))
            slug = f"{base_slug}-{suffix}"[:90]
            idx = 2
            while slug in used_slugs:
                slug = f"{base_slug}-{idx}"
                idx += 1
        used_slugs.add(slug)

        h1 = humanize_h1(primary["query"], city, intent)
        pages.append({
            "slug": slug,
            "primary_query": primary["query"],
            "h1": h1,
            "title": make_meta_title(h1, city, intent),
            "description": make_meta_desc(h1, city, intent, total_exact),
            "city": city,
            "city_prep": CITY_PREP.get(city, f"в {city}" if city != "Без гео (общий)" else "по РФ и СНГ"),
            "housing_type": housing,
            "intent": intent,
            "rent_term": term,
            "price_segment": price_seg,
            "modifiers": list(mods),
            "priority": min_prio,
            "cluster_exact_ws": total_exact,
            "primary_exact_ws": max_exact,
            "base_ws": total_base,
            "merged_count": len(items),
            "lsi_keywords": lsi,
        })

    # Sort by cluster exact volume descending, cap at 1500 strongest pages
    pages.sort(key=lambda p: (p["priority"] <= 2, p["cluster_exact_ws"]), reverse=True)
    pages = pages[:1500]

    with open(JSON_OUT, "w", encoding="utf-8") as f:
        json.dump(pages, f, ensure_ascii=False, indent=2)

    # Save to SQLite
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS seo_pages")
    cur.execute("""
        CREATE TABLE seo_pages (
            slug TEXT PRIMARY KEY,
            primary_query TEXT NOT NULL,
            h1 TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            city TEXT NOT NULL,
            city_prep TEXT NOT NULL,
            housing_type TEXT NOT NULL,
            intent TEXT NOT NULL,
            rent_term TEXT NOT NULL,
            price_segment TEXT,
            modifiers_json TEXT NOT NULL,
            priority INTEGER NOT NULL,
            cluster_exact_ws INTEGER NOT NULL,
            primary_exact_ws INTEGER NOT NULL,
            base_ws INTEGER NOT NULL,
            merged_count INTEGER NOT NULL,
            lsi_json TEXT NOT NULL
        )
    """)
    cur.execute("CREATE INDEX idx_seo_city ON seo_pages(city)")
    cur.execute("CREATE INDEX idx_seo_intent ON seo_pages(intent)")
    cur.execute("CREATE INDEX idx_seo_ws ON seo_pages(cluster_exact_ws DESC)")

    cur.executemany(
        """
        INSERT INTO seo_pages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                p["slug"], p["primary_query"], p["h1"], p["title"], p["description"],
                p["city"], p["city_prep"], p["housing_type"], p["intent"], p["rent_term"],
                p["price_segment"], json.dumps(p["modifiers"], ensure_ascii=False),
                p["priority"], p["cluster_exact_ws"], p["primary_exact_ws"], p["base_ws"],
                p["merged_count"], json.dumps(p["lsi_keywords"], ensure_ascii=False),
            )
            for p in pages
        ],
    )
    conn.commit()
    conn.close()

    # Print summary
    city_counts = Counter(p["city"] for p in pages)
    intent_counts = Counter(p["intent"] for p in pages)
    print(f"Total CSV rows: {total_rows} | Relevant rows: {kept_rows} | Raw clusters: {len(clusters)}")
    print(f"Final clean SEO pages: {len(pages)}")
    print(f"Total merged keywords covered: {sum(p['merged_count'] for p in pages)}")
    print(f"Total exact Wordstat volume covered: {sum(p['cluster_exact_ws'] for p in pages):,}")
    print("Top 10 cities:", city_counts.most_common(10))
    print("By intent:", intent_counts.most_common())
    print("\nSample 10 top pages:")
    for p in pages[:10]:
        print(f"  /p/{p['slug']}  [{p['city']} | {p['intent']}]  ws={p['cluster_exact_ws']} (merged {p['merged_count']})")


if __name__ == "__main__":
    build()
