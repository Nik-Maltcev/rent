import json
import os
import re
import sqlite3
from collections import Counter

DB_PATH = "data/rent_threads.db"
THREADS_FILES = [
    "data/seekers_ru_3d.json",
    "data/seekers_ru_test.json",
    "data/seekers_fast_test.json",
    "data/seekers_7d_test.json",
]
VK_FILES = [
    "data/vk_city_leads.json",
]

NON_RUSSIA_RE = re.compile(
    r"(минск|беларус|белорус|брест|гродно|гомел|витебск|могил[её]в|kufar|byn|"
    r"алмат|астан|шымкент|караганд|актобе|павлодар|костанай|атырау|актау|казахстан|тенге|\bтг\b|kzt|"
    r"тбилиси|батуми|грузи|лари|gel|ереван|армени|драм|"
    r"ташкент|самарканд|узбекистан|бишкек|кыргызстан|киргиз|"
    r"киев|одесс|харьков|львов|днепр|украин|грн|uah|"
    r"пхукет|бали|раваи|паттай|самуи|таиланд|тайланд|вьетнам|нячанг|данан|индонези|бат\b|"
    r"дуба|оаэ|dubai|abu\s*dhabi|абу-даби|aed|"
    r"стамбул|антал|алань|мерсин|измир|турци|лир\b|"
    r"варшав|краков|польш|берлин|мюнхен|германи|праг|чехи|барселон|мадрид|испани|лиссабон|португал|"
    r"белград|нови-сад|серби|черногор|будв|подгориц|кипр|лимассол|пафос|лондон|париж|милан|рим\b|сша|нью-йорк|майами|канада|торонто|израил|тель-авив)",
    re.I,
)

RU_CITY_PATTERNS = [
    ("Москва", re.compile(r"(москв|мск|бутово|химк|митино|котельник|тушино|хамовник|сокольник|бауманск|арбат|таганск|раменк|печатник|марьино|люблино|медведково|отрадное|строгино|чертаново|ясенево|коньково|беляево|мцд|мцк|цао|зао|сзао|юао|юзао|вао|сао|свао|ювао)", re.I)),
    ("Санкт-Петербург", re.compile(r"(петербург|спб|питер|петроградк|васильевск|васьк|мурино|кудрово|парнас|комендантск|невск|приморск.*спб|купчино|девяткино|озерки|просвещени|гражданк|ладожск)", re.I)),
    ("Подмосковье", re.compile(r"(подмосков|мытищ|королёв|королев|люберц|балаших|одинцов|красногорск|реутов|подольск|видное|домодедов|долгопрудн|жуковск|пушкино|щелково|зеленоград)", re.I)),
    ("Казань", re.compile(r"(казан|иннополис|вахитовск|ново-савиновск|козья\s+слобода)", re.I)),
    ("Краснодар", re.compile(r"(краснодар|фмр|юмр|гмр|чмр|ккб|галицкого)", re.I)),
    ("Сочи", re.compile(r"(сочи|адлер|сириус|красная\s+поляна|хоста|дагомыс)", re.I)),
    ("Екатеринбург", re.compile(r"(екатеринбург|екб|уралмаш|виз\b)", re.I)),
    ("Новосибирск", re.compile(r"(новосибирск|нск|академгородок|бердск)", re.I)),
    ("Нижний Новгород", re.compile(r"(нижний\s+новгород|нижнем\s+новгороде|ннов|верхние\s+печеры)", re.I)),
    ("Ростов-на-Дону", re.compile(r"(ростов-на-дону|ростов\s+на\s+дону|ростове|зжм|сжм)", re.I)),
    ("Самара", re.compile(r"(самар|тольятти)", re.I)),
    ("Уфа", re.compile(r"(\bуфа\b|\bуфе\b|\bуфу\b)", re.I)),
    ("Калининград", re.compile(r"(калининград|светлогорск|зеленоградск)", re.I)),
    ("Воронеж", re.compile(r"(воронеж)", re.I)),
    ("Пермь", re.compile(r"(перм[ьи]|пермск)", re.I)),
    ("Челябинск", re.compile(r"(челябинск)", re.I)),
    ("Красноярск", re.compile(r"(красноярск)", re.I)),
    ("Тюмень", re.compile(r"(тюмен)", re.I)),
    ("Владивосток", re.compile(r"(владивосток|хабаровск)", re.I)),
    ("Волгоград / Саратов", re.compile(r"(волгоград|саратов)", re.I)),
    ("Крым / Курорты РФ", re.compile(r"(крым|севастопол|симферопол|ялт|алушт|геленджик|анап|новороссийск|кисловодск|пятигорск)", re.I)),
    ("Другой город РФ", re.compile(r"(омск|иркутск|ярославл|томск|барнаул|ижевск|ульяновск|рязан|тула|туле|калуг|твер[ьи]|липецк|пенз|ставропол|махачкал|грозн|мурманск|архангельск|белгород|курск|брянск|владимир|костром|чебоксар|киров)", re.I)),
]

REAL_SEEKER_RE = re.compile(
    r"(сниму\s+|ищу\s+(?:1|2|3|одно|двух|трех|трёх|квартир|комнат|студи|жиль|дом|сосед|на\s+подселен)|"
    r"ищем\s+(?:квартир|комнат|студи|жиль|дом|сосед)|нужна\s+квартир|нужно\s+жиль|"
    r"помогите\s+найти\s+(?:квартир|комнат|жиль)|хочу\s+снять|снимем\s+|снимет\s+)",
    re.I,
)
OFFER_RE = re.compile(r"\b(сдам\s+|сда[её]тся|сдаю\s+|продам\s+|прода[её]тся|подберу\s+квартир)\b", re.I)
URGENT_RE = re.compile(r"(срочно|прямо\s+сейчас|на\s+днях|завтра|сегодня|помогите|🚨|‼️|!!!)", re.I)
NO_AGENT_RE = re.compile(r"(без\s+посредник|без\s+комисс|без\s+риэлтор|без\s+риелтор|от\s+собственник|только\s+собственник)", re.I)
PETS_RE = re.compile(r"(животн|кошк|кот\b|котик|собак|п[её]с|питомц)", re.I)
KIDS_RE = re.compile(r"(дет[ьяе]|реб[её]нк|семь[еяю])", re.I)
DAILY_RE = re.compile(r"(посуточн|на\s+сутки|на\s+недел|с\s+\d{1,2}\.\d{2}\s+по\s+\d{1,2}\.\d{2}|на\s+\d+\s+дн)", re.I)
ROOMMATE_RE = re.compile(r"(соседк|соседа|подселен|вместе\s+снять|на\s+двоих)", re.I)
METRO_RE = re.compile(r"(метро|м\.\s*[а-яё]+|пешей\s+доступност)", re.I)


def detect_ru_city(text: str, hint: str = "") -> str | None:
    if NON_RUSSIA_RE.search(text):
        return None
    for name, pat in RU_CITY_PATTERNS:
        if pat.search(text):
            return name
    if hint:
        for name, pat in RU_CITY_PATTERNS:
            if pat.search(hint) or hint == name:
                return name
    if re.search(r"(₽|\bруб\b|тыс\.?\s*р\b)", text, re.I):
        return "РФ (город в директ)"
    return None


def extract_budget(text: str) -> tuple[int, str]:
    m_range = re.search(r"(\d{2,3})[\s.]?(\d{3})\s*[-–—]\s*(\d{2,3})[\s.]?(\d{3})", text)
    if m_range:
        hi = int(m_range.group(3) + m_range.group(4))
        lo = int(m_range.group(1) + m_range.group(2))
        if 10000 <= hi <= 500000:
            return hi, f"{lo//1000}–{hi//1000}K ₽"
    m_rub = re.search(r"(?:до|бюджет|около)?\s*(\d{2,3})[\s.](\d{3})\s*(?:₽|руб|р\b)?", text, re.I)
    if m_rub:
        val = int(m_rub.group(1) + m_rub.group(2))
        if 10000 <= val <= 500000:
            return val, f"до {val:,} ₽".replace(",", " ")
    m_k = re.search(r"(?:до|бюджет)?\s*(\d{2,3})\s*(?:тыс|к\b|k\b|т\.?\s*р)", text, re.I)
    if m_k:
        val = int(m_k.group(1)) * 1000
        if 10000 <= val <= 500000:
            return val, f"до {val:,} ₽".replace(",", " ")
    return 0, "Бюджет в директ"


def detect_housing(text: str) -> str:
    tl = text.lower()
    if ROOMMATE_RE.search(tl):
        return "Подселение / сосед"
    if re.search(r"(комнат[ауы])", tl) and not re.search(r"\d[-\s]*комнат", tl):
        return "Комната"
    if re.search(r"(студи[яюи])", tl):
        return "Студия"
    if re.search(r"(1[-\s]*к|однокомнат|однушк)", tl):
        return "1-комнатная"
    if re.search(r"(2[-\s]*к|двухкомнат|двушк)", tl):
        return "2-комнатная"
    if re.search(r"(дом\b|коттедж)", tl):
        return "Дом"
    return "Квартира"


def build_lead_record(
    lid: str,
    source: str,
    url: str,
    author_username: str,
    author_name: str,
    text: str,
    city: str,
    likes: int,
    replies: int,
    posted_at: str,
    source_query: str,
) -> dict:
    budget_num, budget_disp = extract_budget(text)
    housing = detect_housing(text)
    is_urgent = 1 if URGENT_RE.search(text) else 0
    agent_friendly = 0 if NO_AGENT_RE.search(text) else 1
    rent_term = "Посуточно" if DAILY_RE.search(text) else "Долгосрочно"

    tags = []
    if is_urgent:
        tags.append("Срочно")
    if PETS_RE.search(text):
        tags.append("С животными")
    if KIDS_RE.search(text):
        tags.append("С детьми")
    if METRO_RE.search(text):
        tags.append("У метро")
    if ROOMMATE_RE.search(text):
        tags.append("Подселение")
    tags.append(rent_term)

    return {
        "id": lid,
        "source": source,
        "url": url,
        "author_username": author_username,
        "author_name": author_name,
        "text": text,
        "city": city,
        "housing_type": housing,
        "rent_term": rent_term,
        "budget_num": budget_num,
        "budget_display": budget_disp,
        "has_budget": 1 if budget_num > 0 else 0,
        "is_urgent": is_urgent,
        "agent_friendly": agent_friendly,
        "likes": likes,
        "replies": replies,
        "posted_at": posted_at,
        "tags_json": json.dumps(tags, ensure_ascii=False),
        "source_query": source_query,
    }


def main():
    os.makedirs("data", exist_ok=True)
    seen = set()
    leads = []

    # 1) Threads leads
    for fp in THREADS_FILES:
        if not os.path.exists(fp):
            continue
        raw = json.load(open(fp, encoding="utf-8"))
        for it in raw.get("items", []):
            if it.get("type", "post") != "post":
                continue
            pid = str(it.get("postId") or it.get("url") or "")
            text = (it.get("text") or "").strip()
            url = (it.get("url") or "").strip()
            if not pid or not text or not url or pid in seen:
                continue
            seen.add(pid)
            if not REAL_SEEKER_RE.search(text) or OFFER_RE.search(text):
                continue
            city = detect_ru_city(text, it.get("sourceQuery") or "")
            if not city:
                continue
            leads.append(
                build_lead_record(
                    lid=f"th_{pid}",
                    source="threads",
                    url=url,
                    author_username=it.get("authorUsername") or "threads_user",
                    author_name=it.get("authorFullName") or it.get("authorUsername") or "Арендатор",
                    text=text,
                    city=city,
                    likes=int(it.get("likeCount") or 0),
                    replies=int(it.get("replyCount") or 0),
                    posted_at=it.get("postedAt") or "",
                    source_query=it.get("sourceQuery") or "threads",
                )
            )

    # 2) VK leads
    for fp in VK_FILES:
        if not os.path.exists(fp):
            continue
        raw = json.load(open(fp, encoding="utf-8"))
        for it in raw.get("items", []):
            lid = str(it.get("id") or "")
            text = (it.get("text") or "").strip()
            url = (it.get("url") or "").strip()
            if not lid or not text or not url or lid in seen:
                continue
            seen.add(lid)
            city = detect_ru_city(text, it.get("city_hint") or "")
            if not city:
                continue
            leads.append(
                build_lead_record(
                    lid=lid,
                    source="vk",
                    url=url,
                    author_username=it.get("author_username") or "vk_user",
                    author_name=it.get("author_name") or "Пользователь VK",
                    text=text,
                    city=city,
                    likes=int(it.get("likes") or 0),
                    replies=int(it.get("replies") or 0),
                    posted_at=it.get("posted_at") or "",
                    source_query=it.get("group_name") or "vk",
                )
            )

    conn = sqlite3.connect(DB_PATH)
    conn.execute("DROP TABLE IF EXISTS leads")
    conn.execute("""
        CREATE TABLE leads (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL DEFAULT 'threads',
            url TEXT NOT NULL,
            author_username TEXT NOT NULL,
            author_name TEXT NOT NULL,
            text TEXT NOT NULL,
            city TEXT NOT NULL,
            housing_type TEXT NOT NULL,
            rent_term TEXT NOT NULL,
            budget_num INTEGER NOT NULL DEFAULT 0,
            budget_display TEXT NOT NULL,
            has_budget INTEGER NOT NULL DEFAULT 0,
            is_urgent INTEGER NOT NULL DEFAULT 0,
            agent_friendly INTEGER NOT NULL DEFAULT 1,
            likes INTEGER NOT NULL DEFAULT 0,
            replies INTEGER NOT NULL DEFAULT 0,
            posted_at TEXT NOT NULL,
            tags_json TEXT NOT NULL,
            source_query TEXT
        )
    """)
    conn.execute("CREATE INDEX idx_leads_city ON leads(city)")
    conn.execute("CREATE INDEX idx_leads_source ON leads(source)")
    conn.execute("CREATE INDEX idx_leads_posted ON leads(posted_at DESC)")

    conn.executemany(
        """
        INSERT OR REPLACE INTO leads VALUES (
            :id, :source, :url, :author_username, :author_name, :text, :city, :housing_type,
            :rent_term, :budget_num, :budget_display, :has_budget, :is_urgent,
            :agent_friendly, :likes, :replies, :posted_at, :tags_json, :source_query
        )
        """,
        leads,
    )
    conn.commit()
    conn.close()

    print(f"Imported {len(leads)} RUSSIA-ONLY leads into {DB_PATH}")
    print("By source:", Counter(l["source"] for l in leads).most_common())
    print("By city:", Counter(l["city"] for l in leads).most_common(12))
    print(f"With budget: {sum(l['has_budget'] for l in leads)} | Urgent: {sum(l['is_urgent'] for l in leads)} | Agent-friendly: {sum(l['agent_friendly'] for l in leads)}")


if __name__ == "__main__":
    main()
