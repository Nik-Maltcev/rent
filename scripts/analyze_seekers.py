import json
import re
from collections import Counter, defaultdict

DATA_PATH = "data/seekers_fast_test.json"

CITY_PATTERNS = [
    ("Москва", re.compile(r"\b(москв\w*|мск|бутово|химк\w*|митино|тушино|хамовник\w*|сокольник\w*|цао|сзао|свао|юао|ювао|юзао|зао|вао|сао|мцд|мцк|подмосков\w*)\b", re.I)),
    ("Санкт-Петербург", re.compile(r"\b(петербург\w*|спб|питер\w*|петроградк\w*|васильевск\w*|мурино|кудрово|парнас|комендантск\w*|невск\w*)\b", re.I)),
    ("Казань", re.compile(r"\b(казан\w*|иннополис\w*)\b", re.I)),
    ("Краснодар", re.compile(r"\b(краснодар\w*|фмр|юмр|гмр)\b", re.I)),
    ("Сочи", re.compile(r"\b(сочи|адлер\w*|сириус\w*)\b", re.I)),
    ("Екатеринбург", re.compile(r"\b(екатеринбург\w*|екб)\b", re.I)),
    ("Новосибирск", re.compile(r"\b(новосибирск\w*|нск)\b", re.I)),
    ("Минск", re.compile(r"\b(минск\w*|минск-мир|немиг\w*)\b", re.I)),
    ("Алматы / Астана", re.compile(r"\b(алмат\w*|астан\w*|шымкент\w*|казахстан\w*)\b", re.I)),
    ("Тбилиси / Батуми / Ереван", re.compile(r"\b(тбилиси|батуми|ереван\w*)\b", re.I)),
    ("Другой город РФ/СНГ", re.compile(r"\b(уф[аеу]|самар\w*|ростов\w*|нижн\w*\s+новгород\w*|воронеж\w*|перм\w*|челябинск\w*|омск\w*|калининград\w*|тюмен\w*|красноярск\w*|иркутск\w*|владивосток\w*|саратов\w*|волгоград\w*|ярославл\w*|киев\w*|одесс\w*|варшав\w*|берлин\w*|дуба[йеи]|ташкент\w*|бишкек\w*)\b", re.I)),
]

REAL_SEEKER_RE = re.compile(
    r"(сниму\s+(?:1|2|3|одно|двух|трех|трёх|квартир|комнат|студи|жиль|дом|койко)|"
    r"ищу\s+(?:1|2|3|одно|двух|трех|трёх|квартир|комнат|студи|жиль|дом|сосед|на\s+подселен)|"
    r"ищем\s+(?:квартир|комнат|студи|жиль|дом)|"
    r"нужна\s+квартир|нужно\s+жиль|помогите\s+найти\s+(?:квартир|комнат|жиль)|"
    r"хочу\s+снять\s+(?:квартир|комнат|студи|жиль)|"
    r"снимем\s+(?:квартир|комнат|студи|жиль))",
    re.I,
)
OFFER_RE = re.compile(r"\b(сдам\s+|сда[её]тся|сдаю\s+|продам\s+|прода[её]тся|риэлтор|риелтор|агентство|подберу\s+квартир)\b", re.I)
BUDGET_RE = re.compile(r"(?:до|бюджет|около|примерно|от)?\s*\d{2,3}[\s.,]?\d{3}|\d{2,3}\s*(?:тыс|к\b|k\b|\$|usd|€|eur|тг|byn)", re.I)
PETS_RE = re.compile(r"(животн|кошк|кот\b|котик|собак|п[её]с|питомц)", re.I)
NO_AGENT_RE = re.compile(r"(без\s+посредник|без\s+комисс|без\s+риэлтор|без\s+риелтор|от\s+собственник|только\s+собственник)", re.I)
ROOMMATE_RE = re.compile(r"(соседк|соседа|подселен|вместе\s+снять|на\s+двоих)", re.I)


def detect_city(text: str) -> str:
    for name, pat in CITY_PATTERNS:
        if pat.search(text):
            return name
    return "Город не указан"


def main():
    raw = json.load(open(DATA_PATH, encoding="utf-8"))
    run = raw["run"]
    items = raw["items"]

    print(f"=== RUN SUMMARY ===")
    print(f"Status: {run.get('status')} | Cost: ${run.get('usageTotalUsd', 0):.4f}")
    print(f"Message: {run.get('statusMessage')}")

    cov = defaultdict(Counter)
    seen = set()
    posts = []
    for it in items:
        t = it.get("type", "post")
        if t == "coverage":
            cov[it.get("sourceQuery", "?")][it.get("status", "?")] += 1
        elif t == "post":
            pid = it.get("postId") or it.get("url")
            if pid and pid not in seen:
                seen.add(pid)
                posts.append(it)

    print("\n=== COVERAGE BY QUERY ===")
    for q, c in cov.items():
        print(f"  {q:20s}: {dict(c)}")

    by_query = Counter()
    real_seekers = []
    offers_noise = 0
    other_noise = 0

    for p in posts:
        text = (p.get("text") or "").strip()
        q = p.get("sourceQuery") or "?"
        by_query[q] += 1
        if REAL_SEEKER_RE.search(text) and not OFFER_RE.search(text):
            real_seekers.append(p)
        elif OFFER_RE.search(text):
            offers_noise += 1
        else:
            other_noise += 1

    print(f"\n=== OVERALL (7 DAYS) ===")
    print(f"Total unique raw posts: {len(posts)}")
    print(f"  REAL TENANT LEADS (seekers): {len(real_seekers)} ({len(real_seekers)*100/max(1,len(posts)):.1f}%) -> ~{len(real_seekers)/7:.1f} leads/day")
    print(f"  Offers/Agents mixed in:      {offers_noise}")
    print(f"  Discussion/Noise:            {other_noise}")
    print(f"Raw posts by query: {dict(by_query)}")

    city_cnt = Counter()
    city_budget = Counter()
    with_budget = 0
    with_pets = 0
    no_agent = 0
    roommate = 0

    for p in real_seekers:
        txt = p.get("text") or ""
        c = detect_city(txt)
        city_cnt[c] += 1
        if BUDGET_RE.search(txt):
            with_budget += 1
            city_budget[c] += 1
        if PETS_RE.search(txt):
            with_pets += 1
        if NO_AGENT_RE.search(txt):
            no_agent += 1
        if ROOMMATE_RE.search(txt):
            roommate += 1

    print(f"\n=== REAL SEEKER LEADS BY CITY (7 DAYS) ===")
    for c, n in city_cnt.most_common():
        print(f"  {c:26s}: {n:4d} leads ({n/7:4.1f}/day) | with budget: {city_budget[c]}")

    print(f"\n=== LEAD QUALITY SIGNALS ===")
    tot = max(1, len(real_seekers))
    print(f"  Specified budget:       {with_budget} ({with_budget*100/tot:.1f}%)")
    print(f"  Mentions pets:          {with_pets} ({with_pets*100/tot:.1f}%)")
    print(f"  Explicitly no agents:   {no_agent} ({no_agent*100/tot:.1f}%)")
    print(f"  Looking for roommate:   {roommate} ({roommate*100/tot:.1f}%)")

    print("\n=== TOP 10 SAMPLE REAL LEADS (MOSCOW / SPB / OTHER) ===")
    shown = 0
    for p in real_seekers:
        txt = (p.get("text") or "").replace("\n", " ")
        c = detect_city(txt)
        if c in ("Москва", "Санкт-Петербург", "Казань", "Краснодар") or shown >= 6:
            print(f"  [{c}] @{p.get('authorUsername')} ({p.get('postedAt','')[:10]}): {txt[:180]}")
            shown += 1
            if shown >= 10:
                break


if __name__ == "__main__":
    main()
