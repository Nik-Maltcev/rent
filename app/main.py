import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "rent_threads.db"
FREE_LIMIT = 20

app = FastAPI(title="LEAD.RENT // Радар горячих лидов на аренду")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))

TAG_LABELS = {
    "owner": "Без комиссии",
    "no_deposit": "Гибкий залог",
    "pets": "Можно с животными",
    "kids": "Можно с детьми",
    "metro": "Рядом метро",
    "center": "Центр",
    "furniture": "Мебель и техника",
    "daily": "Посуточно",
}


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def format_time_ago(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        diff = datetime.now(timezone.utc) - dt
        hours = int(diff.total_seconds() // 3600)
        if hours < 1:
            return "только что"
        if hours < 24:
            return f"{hours}ч назад"
        days = hours // 24
        return f"{days}д назад"
    except Exception:
        return "недавно"


def enrich_listing(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    tags = json.loads(d.get("tags_json") or "[]")
    d["tags"] = tags
    d["tag_labels"] = [TAG_LABELS[t] for t in tags if t in TAG_LABELS][:4]
    d["time_ago"] = format_time_ago(d.get("posted_at") or "")
    return d


def enrich_seo_page(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["modifiers"] = json.loads(d.get("modifiers_json") or "[]")
    d["lsi_keywords"] = json.loads(d.get("lsi_json") or "[]")
    return d


def enrich_lead(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["tags"] = json.loads(d.get("tags_json") or "[]")
    d["time_ago"] = format_time_ago(d.get("posted_at") or "")
    return d


def get_global_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    total_pages = conn.execute("SELECT COUNT(*) FROM seo_pages").fetchone()[0]
    total_ws = conn.execute("SELECT COALESCE(SUM(cluster_exact_ws), 0) FROM seo_pages").fetchone()[0]
    total_listings = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    total_leads = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    agent_leads = conn.execute("SELECT COUNT(*) FROM leads WHERE agent_friendly = 1").fetchone()[0]
    budget_leads = conn.execute("SELECT COUNT(*) FROM leads WHERE has_budget = 1").fetchone()[0]
    vk_leads = conn.execute("SELECT COUNT(*) FROM leads WHERE source = 'vk'").fetchone()[0]
    th_leads = conn.execute("SELECT COUNT(*) FROM leads WHERE source = 'threads'").fetchone()[0]
    return {
        "total_pages": total_pages,
        "total_ws": total_ws,
        "wordstat_millions": f"{total_ws / 1_000_000:.1f}",
        "total_listings": total_listings,
        "total_leads": total_leads,
        "agent_leads": agent_leads,
        "budget_leads": budget_leads,
        "vk_leads": vk_leads,
        "th_leads": th_leads,
    }


def match_listings_for_page(conn: sqlite3.Connection, page: dict[str, Any]) -> tuple[list[dict], bool]:
    """Match Threads posts to the SEO page facets, with graceful fallback."""
    is_seeker_page = page["intent"] == "Сдать жилье (предложение)"
    rows = conn.execute(
        "SELECT * FROM listings WHERE is_seeker = ? ORDER BY posted_at DESC",
        (1 if is_seeker_page else 0,),
    ).fetchall()
    all_posts = [enrich_listing(r) for r in rows]

    city = page["city"]
    term = page["rent_term"]
    housing = page["housing_type"]
    mods = set(page["modifiers"])

    scored = []
    for p in all_posts:
        score = 0
        if city != "Без гео (общий)":
            if p["city"] == city:
                score += 10
            else:
                continue
        else:
            score += 2

        if term != "Не указан" and p["rent_term"] == term:
            score += 4
        if housing not in ("Квартира", "Жилье (общее)") and p["housing_type"] == housing:
            score += 4
        if "owner" in mods and p["seller_type"] == "owner":
            score += 3
        overlap = len(mods.intersection(set(p["tags"])))
        score += overlap * 2
        scored.append((score, p))

    scored.sort(key=lambda x: x[0], reverse=True)
    matched = [p for _, p in scored]

    if matched:
        return matched[:12], False

    # Fallback: show freshest RF listings so page is always alive
    return all_posts[:9], True


def build_faqs(page: dict[str, Any]) -> list[dict[str, str]]:
    city_prep = page["city_prep"]
    h1_low = page["h1"][0].lower() + page["h1"][1:]
    return [
        {
            "q": f"Как найти реальные объявления по запросу «{h1_low}» без посредников?",
            "a": (
                f"RENT.THREADS автоматически сканирует Threads каждые 3 часа и отбирает живые посты "
                f"собственников {city_prep}. Вы переходите напрямую в профиль автора и пишете в директ — без агентских комиссий."
            ),
        },
        {
            "q": "Насколько актуальны объявления из Threads?",
            "a": (
                "Хорошие варианты от собственников в соцсетях часто сдаются за 1–3 часа. "
                "Чтобы успевать первым, подключите Telegram-радар по этому запросу — бот пришлёт новый пост сразу после публикации."
            ),
        },
        {
            "q": f"Сколько стоит аренда {city_prep} напрямую от собственника?",
            "a": (
                f"Средние цены по свежим постам {city_prep} обновляются автоматически в верхнем виджете страницы. "
                "В Threads владельцы часто готовы разбить залог на 2 месяца и рассмотреть жильцов с питомцами."
            ),
        },
    ]


def build_json_ld(page: dict[str, Any], canonical_url: str, faqs: list[dict[str, str]], listings: list[dict]) -> str:
    graph = [
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Главная", "item": canonical_url.split("/p/")[0] + "/"},
                {"@type": "ListItem", "position": 2, "name": page["city"], "item": canonical_url.split("/p/")[0] + "/directory"},
                {"@type": "ListItem", "position": 3, "name": page["h1"], "item": canonical_url},
            ],
        },
        {
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": f["q"],
                    "acceptedAnswer": {"@type": "Answer", "text": f["a"]},
                }
                for f in faqs
            ],
        },
        {
            "@type": "ItemList",
            "name": page["h1"],
            "numberOfItems": len(listings),
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": idx + 1,
                    "url": item["url"],
                    "name": f"{item['housing_type']} {item['city']} — {item['price_display']}",
                }
                for idx, item in enumerate(listings[:6])
            ],
        },
    ]
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)


@app.get("/", response_class=HTMLResponse)
def home(
    request: Request,
    city: str = Query(default=""),
    source: str = Query(default=""),
    agent_only: bool = Query(default=False),
    budget_only: bool = Query(default=False),
    urgent_only: bool = Query(default=False),
):
    conn = get_db()
    stats = get_global_stats(conn)

    cities_rows = conn.execute(
        "SELECT city, COUNT(*) as cnt FROM leads GROUP BY city ORDER BY (city LIKE 'РФ%') ASC, cnt DESC"
    ).fetchall()
    cities_with_counts = [(r["city"], r["cnt"]) for r in cities_rows]

    where = ["1 = 1"]
    params: list[Any] = []
    if city.strip():
        where.append("city = ?")
        params.append(city.strip())
    if source.strip() in ("vk", "threads"):
        where.append("source = ?")
        params.append(source.strip())
    if agent_only:
        where.append("agent_friendly = 1")
    if budget_only:
        where.append("has_budget = 1")
    if urgent_only:
        where.append("is_urgent = 1")

    lead_rows = conn.execute(
        f"SELECT * FROM leads WHERE {' AND '.join(where)} ORDER BY posted_at DESC",
        params,
    ).fetchall()
    top_seo = conn.execute(
        "SELECT * FROM seo_pages ORDER BY cluster_exact_ws DESC LIMIT 9"
    ).fetchall()
    conn.close()

    leads = [enrich_lead(r) for r in lead_rows]
    free_leads = leads[:FREE_LIMIT]
    locked_leads = leads[FREE_LIMIT:]

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "stats": stats,
            "leads": leads,
            "free_leads": free_leads,
            "locked_leads": locked_leads,
            "free_limit": FREE_LIMIT,
            "selected_city": city.strip(),
            "selected_source": source.strip(),
            "agent_only": agent_only,
            "budget_only": budget_only,
            "urgent_only": urgent_only,
            "cities_with_counts": cities_with_counts,
            "top_seo_pages": [dict(r) for r in top_seo],
        },
    )


@app.get("/p/{slug}", response_class=HTMLResponse)
def seo_page(request: Request, slug: str):
    conn = get_db()
    row = conn.execute("SELECT * FROM seo_pages WHERE slug = ?", (slug,)).fetchone()
    if not row:
        # Try graceful city prefix fallback if a nav link uses canonical city name
        conn.close()
        raise HTTPException(status_code=404, detail="SEO page not found")

    page = enrich_seo_page(row)
    matched, is_fallback = match_listings_for_page(conn, page)

    # Calculate widget metrics
    prices = [p["price_rub"] for p in matched if p.get("price_rub") and p["price_rub"] >= 10000]
    if prices:
        avg_p = int(round(sum(prices) / len(prices), -3))
        avg_price_display = f"{avg_p // 1000}K ₽"
    else:
        avg_price_display = "45K ₽"

    owners = sum(1 for p in matched if p["seller_type"] == "owner")
    owner_share_pct = int(round(owners * 100 / max(1, len(matched))))

    # Related pages (same city first, then same intent)
    rel_rows = conn.execute(
        """
        SELECT * FROM seo_pages
        WHERE slug != ? AND (city = ? OR intent = ?)
        ORDER BY (city = ?) DESC, cluster_exact_ws DESC
        LIMIT 9
        """,
        (slug, page["city"], page["intent"], page["city"]),
    ).fetchall()
    conn.close()

    faqs = build_faqs(page)
    canonical_url = str(request.base_url).rstrip("/") + f"/p/{slug}"
    json_ld = build_json_ld(page, canonical_url, faqs, matched)

    return templates.TemplateResponse(
        request=request,
        name="seo_page.html",
        context={
            "page": page,
            "matched_listings": matched,
            "is_fallback_feed": is_fallback,
            "avg_price_display": avg_price_display,
            "owner_share_pct": owner_share_pct,
            "faqs": faqs,
            "related_pages": [dict(r) for r in rel_rows],
            "canonical_url": canonical_url,
            "json_ld": json_ld,
        },
    )


@app.get("/directory", response_class=HTMLResponse)
def directory(
    request: Request,
    q: str = Query(default=""),
    city: str = Query(default=""),
    intent: str = Query(default=""),
    page: int = Query(default=1, ge=1),
):
    per_page = 36
    conn = get_db()
    total_all = conn.execute("SELECT COUNT(*) FROM seo_pages").fetchone()[0]
    cities = conn.execute(
        "SELECT city, COUNT(*) as cnt FROM seo_pages GROUP BY city ORDER BY cnt DESC"
    ).fetchall()
    intents = conn.execute(
        "SELECT intent, COUNT(*) as cnt FROM seo_pages GROUP BY intent ORDER BY cnt DESC"
    ).fetchall()

    where = []
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip().lower()}%"
        where.append("(LOWER(h1) LIKE ? OR LOWER(slug) LIKE ? OR LOWER(lsi_json) LIKE ?)")
        params.extend([like, like, like])
    if city.strip():
        where.append("city = ?")
        params.append(city.strip())
    if intent.strip():
        where.append("intent = ?")
        params.append(intent.strip())

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    total_filtered = conn.execute(
        f"SELECT COUNT(*) FROM seo_pages {where_sql}", params
    ).fetchone()[0]
    total_pages_num = max(1, math.ceil(total_filtered / per_page))
    page_num = min(page, total_pages_num)
    offset = (page_num - 1) * per_page

    rows = conn.execute(
        f"SELECT * FROM seo_pages {where_sql} ORDER BY cluster_exact_ws DESC LIMIT ? OFFSET ?",
        [*params, per_page, offset],
    ).fetchall()
    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="directory.html",
        context={
            "pages": [dict(r) for r in rows],
            "total_all": total_all,
            "total_filtered": total_filtered,
            "cities": [(r["city"], r["cnt"]) for r in cities],
            "intents": [(r["intent"], r["cnt"]) for r in intents],
            "q": q,
            "selected_city": city,
            "selected_intent": intent,
            "page_num": page_num,
            "total_pages_num": total_pages_num,
        },
    )


@app.get("/api/leads", response_class=JSONResponse)
def api_leads(city: str = "", agent_only: bool = False, budget_only: bool = False, q: str = ""):
    conn = get_db()
    where = ["1 = 1"]
    params: list[Any] = []
    if city:
        where.append("city = ?")
        params.append(city)
    if agent_only:
        where.append("agent_friendly = 1")
    if budget_only:
        where.append("has_budget = 1")
    if q:
        where.append("LOWER(text) LIKE ?")
        params.append(f"%{q.lower()}%")
    rows = conn.execute(
        f"SELECT * FROM leads WHERE {' AND '.join(where)} ORDER BY posted_at DESC LIMIT 100",
        params,
    ).fetchall()
    conn.close()
    return {"count": len(rows), "items": [enrich_lead(r) for r in rows]}


@app.get("/api/listings", response_class=JSONResponse)
def api_listings(city: str = "", owner_only: bool = False, q: str = ""):
    conn = get_db()
    where = ["is_seeker = 0"]
    params: list[Any] = []
    if city:
        where.append("city = ?")
        params.append(city)
    if owner_only:
        where.append("seller_type = 'owner'")
    if q:
        where.append("LOWER(text) LIKE ?")
        params.append(f"%{q.lower()}%")
    rows = conn.execute(
        f"SELECT * FROM listings WHERE {' AND '.join(where)} ORDER BY posted_at DESC LIMIT 50",
        params,
    ).fetchall()
    conn.close()
    return {"count": len(rows), "items": [enrich_listing(r) for r in rows]}


@app.get("/sitemap.xml")
def sitemap(request: Request):
    base = str(request.base_url).rstrip("/")
    conn = get_db()
    slugs = [r[0] for r in conn.execute("SELECT slug FROM seo_pages ORDER BY cluster_exact_ws DESC").fetchall()]
    conn.close()
    urls = [
        f"  <url><loc>{base}/</loc><priority>1.0</priority></url>",
        f"  <url><loc>{base}/directory</loc><priority>0.9</priority></url>",
    ]
    for s in slugs:
        urls.append(f"  <url><loc>{base}/p/{s}</loc><priority>0.8</priority></url>")
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>"
    return Response(content=xml, media_type="application/xml")


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots(request: Request):
    base = str(request.base_url).rstrip("/")
    return f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n"
