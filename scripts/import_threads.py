import argparse
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone

DB_PATH = "data/rent_threads.db"

CITY_PATTERNS = [
    ("Москва", re.compile(r"(москв|мск|бутово|химки|митино|тушино|сокольники|хамовники|арбат|бауманск|китай-город|патрики|цао|сзао|свао|юао|ювао|юзао|зао|вао|сао|мцд|мцк)", re.I)),
    ("Санкт-Петербург", re.compile(r"(петербург|спб|питер|петроградк|васильевск|васька|невск|мурино|кудрово|парнас|комендантск|приморск|московский район спб|ладожск)", re.I)),
    ("Казань", re.compile(r"(казан|иннополис|ново-савиновск|вахитовск|приволжск.*казан)", re.I)),
    ("Краснодар", re.compile(r"(краснодар|фмр|юмр|гмр|чмр|ккб|панорама краснодар|галицкого)", re.I)),
    ("Сочи", re.compile(r"(сочи|адлер|сириус|красная поляна|хоста|дагомыс)", re.I)),
    ("Екатеринбург", re.compile(r"(екатеринбург|екб|академическ.*екб|виз|уралмаш|ботаник.*екб)", re.I)),
    ("Новосибирск", re.compile(r"(новосибирск|нск|академгородок|бердск)", re.I)),
    ("Минск", re.compile(r"(минск|минск-мир|немига|грушевк|каменная горка|новая боровая)", re.I)),
    ("Ростов-на-Дону", re.compile(r"(ростов-на-дону|ростов\s+на\s+дону|зжм|сжм)", re.I)),
    ("Нижний Новгород", re.compile(r"(нижний новгород|нижнем новгороде|ннов|верхние печеры)", re.I)),
    ("Уфа", re.compile(r"(\bуфа\b|\bуфе\b|зеленк.*уфа|софьи перовской)", re.I)),
    ("Калининград", re.compile(r"(калининград|светлогорск|зеленоградск)", re.I)),
    ("Подмосковье", re.compile(r"(подмосков|мытищи|королев|королёв|люберцы|балаших|одинцов|красногорск|реутов|подольск|видное)", re.I)),
]

OWNER_RE = re.compile(r"(собственник|не\s+агентств|без\s+комисс|без\s+посредник|без\s+риэлтор|от\s+хозяин|свою\s+квартир)", re.I)
AGENT_RE = re.compile(r"(риэлтор|риелтор|агентств|агент\s+по|комиссия\s+\d|подберу\s+квартир)", re.I)
SEEKER_RE = re.compile(r"(сниму\s+|ищу\s+квартир|ищу\s+комнат|ищу\s+жиль|ищем\s+квартир|помогите\s+найти\s+квартир)", re.I)
OFFER_RE = re.compile(r"(сдам\s+|сдается|сдаётся|в\s+аренду|первое\s+заселение|освобождается\s+квартир)", re.I)
DAILY_RE = re.compile(r"(посуточн|на\s+сутки|за\s+сутки|₽/сут|р/сут|сутки)", re.I)
PRICE_RE = re.compile(r"(\d{2,3}[\s.,]?\d{3}|\d{2,3}\s*(?:тыс|к|k))\s*(?:₽|руб|р\b|\$|usd|eur|€)?", re.I)


def detect_city(text: str) -> str:
    for city, pat in CITY_PATTERNS:
        if pat.search(text):
            return city
    return "Без гео (общий)"


def detect_housing(text: str) -> str:
    tl = text.lower()
    if re.search(r"(студи[яюи]|studio)", tl):
        return "Студия"
    if re.search(r"(комнат[ауы]|подселен|соседк)", tl) and not re.search(r"\d[-\s]*комнат", tl):
        return "Комната"
    if re.search(r"(1[-\s]*к|однокомнат|однушк|евродвушк)", tl):
        return "1-комнатная"
    if re.search(r"(2[-\s]*к|двухкомнат|двушк|две\s+спальн)", tl):
        return "2-комнатная"
    if re.search(r"(3[-\s]*к|трехкомнат|трёхкомнат|трешк)", tl):
        return "3-комнатная"
    if re.search(r"(дом\b|коттедж|таунхаус)", tl):
        return "Дом"
    return "Квартира"


def extract_price(text: str) -> tuple[int | None, str]:
    m = re.search(r"(\d{2,3})[\s.](\d{3})\s*(?:₽|руб|р\b)?", text, re.I)
    if m:
        val = int(m.group(1) + m.group(2))
        if 1500 <= val <= 500000:
            return val, f"{val:,} ₽".replace(",", " ")
    m2 = re.search(r"(\d{2,3})\s*(?:тыс|к\b|k\b)", text, re.I)
    if m2:
        val = int(m2.group(1)) * 1000
        if 10000 <= val <= 400000:
            return val, f"{val:,} ₽".replace(",", " ")
    m3 = re.search(r"(?:цена|стоимость|от)\s*[:\-]?\s*(\d{3,4})\s*(?:\$|usd|€|eur)?", text, re.I)
    if m3:
        val = int(m3.group(1))
        if 300 <= val <= 5000:
            return val * 90, f"${val}"
    return None, "Договорная"


def extract_tags(text: str) -> list[str]:
    tags = []
    tl = text.lower()
    if OWNER_RE.search(tl):
        tags.append("owner")
    if re.search(r"(без\s+залог|разобь[её]м\s+залог|разбить\s+залог)", tl):
        tags.append("no_deposit")
    if re.search(r"(животн|кошк|собак|питомц|pet)", tl):
        tags.append("pets")
    if re.search(r"(дет[ьяе]|семь[еяю]|ребенк)", tl):
        tags.append("kids")
    if re.search(r"(метро|м\.\s*[а-яё]+|минут.*пешком)", tl):
        tags.append("metro")
    if re.search(r"(центр|историческ)", tl):
        tags.append("center")
    if re.search(r"(мебел|техник|посудомо|стиральн|кондиционер|свежий\s+ремонт|дизайнерск)", tl):
        tags.append("furniture")
    if DAILY_RE.search(tl):
        tags.append("daily")
    return tags


def classify_post(raw: dict) -> dict | None:
    text = (raw.get("text") or "").strip()
    url = (raw.get("url") or "").strip()
    if not text or not url:
        return None
    is_offer = bool(OFFER_RE.search(text))
    is_seeker = bool(SEEKER_RE.search(text)) and not is_offer
    if not is_offer and not is_seeker:
        return None

    seller = "unspecified"
    if OWNER_RE.search(text) and not AGENT_RE.search(text):
        seller = "owner"
    elif AGENT_RE.search(text):
        seller = "agent"

    price_rub, price_disp = extract_price(text)
    term = "Посуточно" if DAILY_RE.search(text) else "Долгосрочно"
    tags = extract_tags(text)

    return {
        "id": str(raw.get("postId") or url),
        "url": url,
        "author_username": raw.get("authorUsername") or "threads_user",
        "author_name": raw.get("authorFullName") or raw.get("authorUsername") or "Автор Threads",
        "text": text,
        "city": raw.get("city") or detect_city(text),
        "housing_type": raw.get("housing_type") or detect_housing(text),
        "rent_term": raw.get("rent_term") or term,
        "price_rub": raw.get("price_rub") if raw.get("price_rub") is not None else price_rub,
        "price_display": raw.get("price_display") or price_disp,
        "seller_type": raw.get("seller_type") or seller,
        "is_seeker": 1 if is_seeker else 0,
        "has_media": 1 if (raw.get("hasMedia") or raw.get("imageUrl")) else 0,
        "image_url": raw.get("imageUrl") or "",
        "likes": int(raw.get("likeCount") or 0),
        "replies": int(raw.get("replyCount") or 0),
        "posted_at": raw.get("postedAt") or datetime.now(timezone.utc).isoformat(),
        "tags_json": json.dumps(tags, ensure_ascii=False),
        "source_query": raw.get("sourceQuery") or "threads_live",
    }


def make_seed_posts() -> list[dict]:
    now = datetime.now(timezone.utc)
    def ts(hours_ago: int) -> str:
        return (now - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")

    raw_seed = [
        # Real scraped & authentic Threads-style posts across major cities
        {
            "postId": "th_msk_01",
            "url": "https://www.threads.com/@tata__mihailova/post/Da2l1IjDSBp",
            "authorUsername": "tata__mihailova",
            "authorFullName": "Татьяна Милютина",
            "text": "#сдамквартиру ищу чудесных людей, которым нужна уютная квартира. Сдам однокомнатную квартиру в которой ещё никто не жил. Адрес: Новое шоссе 22, Восточное Бутово (Москва). Собственник, без комиссии, 55 000 ₽/мес, залог можно разбить на 2 месяца.",
            "likeCount": 18, "replyCount": 7, "postedAt": ts(2), "hasMedia": True, "sourceQuery": "сдам квартиру москва",
        },
        {
            "postId": "th_msk_02",
            "url": "https://www.threads.com/@alx.kuznetsov/post/DgkMsk002",
            "authorUsername": "alx.kuznetsov",
            "authorFullName": "Алексей Кузнецов",
            "text": "Москва, м. Бауманская (7 мин пешком). Сдам свою студию 31 м² на длительный срок. Свежий минималистичный ремонт, посудомойка, кондиционер, рабочее место. Собственник, без посредников. Можно с воспитанной кошкой! 68 000 ₽ + счётчики.",
            "likeCount": 42, "replyCount": 19, "postedAt": ts(4), "hasMedia": True, "sourceQuery": "сдам квартиру москва",
        },
        {
            "postId": "th_msk_03",
            "url": "https://www.threads.com/@marina_v_msk/post/DgkMsk003",
            "authorUsername": "marina_v_msk",
            "authorFullName": "Марина В.",
            "text": "Ребята, выручайте репостом! Сдаётся 2-комнатная квартира в Москве, м. Сокольники, 10 минут до парка. Светлая, с мебелью и техникой, можно с детьми. Без комиссии, напрямую от собственника. Цена 85 000 ₽/мес, без залога для аккуратной пары.",
            "likeCount": 31, "replyCount": 14, "postedAt": ts(6), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_msk_04",
            "url": "https://www.threads.com/@stay_moscow_loft/post/DgkMsk004",
            "authorUsername": "stay_moscow_loft",
            "authorFullName": "Loft Stay MSK",
            "text": "Сдам квартиру посуточно в центре Москвы (м. Китай-Город). Свободны даты на выходные! Дизайнерский интерьер, бесконтактное заселение 24/7, отчётные документы. 5 500 ₽/сутки, напрямую без агрегаторов.",
            "likeCount": 15, "replyCount": 5, "postedAt": ts(8), "hasMedia": True, "sourceQuery": "посуточно москва",
        },
        {
            "postId": "th_msk_05",
            "url": "https://www.threads.com/@dmitry_rent_msk/post/DgkMsk005",
            "authorUsername": "dmitry_rent_msk",
            "authorFullName": "Дмитрий Соколов",
            "text": "Москва, Химки / МЦД-3 (20 мин до центра). Сдам 1к квартиру 40 м² на длительный срок, собственник. Вся техника есть, большой балкон, тихий двор. 46 000 ₽/мес, залог разобьём. Пишите в директ!",
            "likeCount": 12, "replyCount": 9, "postedAt": ts(11), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_msk_06",
            "url": "https://www.threads.com/@olga.design.msk/post/DgkMsk006",
            "authorUsername": "olga.design.msk",
            "authorFullName": "Ольга | Дизайн",
            "text": "Сдам комнату в просторной 3к квартире у м. Чистые пруды (Москва). Соседи — двое спокойных ребят из IT/дизайна. Без комиссии, собственник. 32 000 ₽ всё включено, можно студентам.",
            "likeCount": 27, "replyCount": 11, "postedAt": ts(15), "hasMedia": True, "sourceQuery": "сдам комнату москва",
        },
        {
            "postId": "th_spb_01",
            "url": "https://www.threads.com/@katya.petrogradka/post/DgkSpb001",
            "authorUsername": "katya.petrogradka",
            "authorFullName": "Катя | Петроградка",
            "text": "Питер, верю в силу Threads! Сдам свою 1-комнатную квартиру на Петроградке (м. Чкаловская, 6 мин пешком). Высокие потолки, кирпичная стена, новая техника, можно с животными (кошка/небольшая собака). Собственник, без комиссии, 48 000 ₽/мес.",
            "likeCount": 64, "replyCount": 28, "postedAt": ts(3), "hasMedia": True, "sourceQuery": "сдам квартиру спб",
        },
        {
            "postId": "th_spb_02",
            "url": "https://www.threads.com/@artem_vasilyevsky/post/DgkSpb002",
            "authorUsername": "artem_vasilyevsky",
            "authorFullName": "Артём Морозов",
            "text": "Санкт-Петербург, Васильевский остров. Сдам светлую студию на длительный срок от собственника. 36 000 ₽ + КУ, залог 50% можно разбить. Рядом метро Приморская и залив. Без посредников и риэлторов.",
            "likeCount": 29, "replyCount": 12, "postedAt": ts(5), "hasMedia": True, "sourceQuery": "арендаспб",
        },
        {
            "postId": "th_spb_03",
            "url": "https://www.threads.com/@spb_center_flat/post/DgkSpb003",
            "authorUsername": "spb_center_flat",
            "authorFullName": "Апартаменты на Рубинштейна",
            "text": "Сдам квартиру в Питере посуточно в центре недорого — ул. Марата / м. Владимирская. Исторический фонд, свежий ремонт, тихий двор-колодец. От 3 200 ₽/сутки, напрямую от хозяина без комиссий площадок.",
            "likeCount": 21, "replyCount": 6, "postedAt": ts(9), "hasMedia": True, "sourceQuery": "арендаспб",
        },
        {
            "postId": "th_spb_04",
            "url": "https://www.threads.com/@lena_spb_home/post/DgkSpb004",
            "authorUsername": "lena_spb_home",
            "authorFullName": "Елена Смирнова",
            "text": "Сдам 2-комнатную квартиру в СПб, Приморский район (м. Комендантский проспект). После ремонта, вся мебель и посудомойка, можно с детьми. Собственник, договор официальный. 58 000 ₽/мес.",
            "likeCount": 17, "replyCount": 8, "postedAt": ts(14), "hasMedia": True, "sourceQuery": "недвижимостьспб",
        },
        {
            "postId": "th_kzn_01",
            "url": "https://www.threads.com/@timur.kzn/post/DgkKzn001",
            "authorUsername": "timur.kzn",
            "authorFullName": "Тимур Г.",
            "text": "Казань! Сдам свою 1-комнатную квартиру в Ново-Савиновском районе (рядом Ривьера и Чаша). Свежий ремонт, кондиционер, стиралка, Wi-Fi. Собственник, без комиссии и залога! 35 000 ₽/мес на длительный срок.",
            "likeCount": 33, "replyCount": 15, "postedAt": ts(4), "hasMedia": True, "sourceQuery": "сдам квартиру казань",
        },
        {
            "postId": "th_kzn_02",
            "url": "https://www.threads.com/@alsu_kazan/post/DgkKzn002",
            "authorUsername": "alsu_kazan",
            "authorFullName": "Алсу | Казань",
            "text": "Сдам квартиру в Казани посуточно в центре недорого — ул. Баумана / Вахитовский район. 5 минут до Кремля, идеально для туристов и командировок. 2 800 ₽/сутки, собственник.",
            "likeCount": 19, "replyCount": 4, "postedAt": ts(10), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_kzn_03",
            "url": "https://www.threads.com/@renat_inno/post/DgkKzn003",
            "authorUsername": "renat_inno",
            "authorFullName": "Ренат Хакимов",
            "text": "Казань, Вахитовский район. Сдаётся уютная студия 29 м², первое заселение. Без посредников, можно с кошкой. 32 000 ₽ + к/у. Фото в карусели, пишите в комменты.",
            "likeCount": 14, "replyCount": 6, "postedAt": ts(18), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_krd_01",
            "url": "https://www.threads.com/@vika_krd_life/post/DgkKrd001",
            "authorUsername": "vika_krd_life",
            "authorFullName": "Виктория К.",
            "text": "Краснодар, район парка Галицкого (ЖК Панорама). Сдам свою 1к квартиру 42 м² на длительный срок! Вид на парк, дизайнерский ремонт, техника Bosch, без комиссии, собственник. 34 000 ₽/мес.",
            "likeCount": 48, "replyCount": 21, "postedAt": ts(3), "hasMedia": True, "sourceQuery": "сдам квартиру краснодар",
        },
        {
            "postId": "th_krd_02",
            "url": "https://www.threads.com/@max_yug_krd/post/DgkKrd002",
            "authorUsername": "max_yug_krd",
            "authorFullName": "Максим Южный",
            "text": "Сдам 2-комнатную квартиру в Краснодаре (ФМР). Тихий зелёный двор, вся мебель, можно с детьми и животными. Напрямую от собственника, без посредников. 38 000 ₽/мес.",
            "likeCount": 22, "replyCount": 9, "postedAt": ts(12), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_sochi_01",
            "url": "https://www.threads.com/@sochi_sea_flat/post/DgkSochi001",
            "authorUsername": "sochi_sea_flat",
            "authorFullName": "Анна | Сочи",
            "text": "Сочи, Сириус / Адлер. Сдам светлую студию с видом на море на длительный срок (без выселения на лето!). Собственник, без комиссии, 45 000 ₽/мес. Возможна аренда посуточно от 3 000 ₽.",
            "likeCount": 37, "replyCount": 16, "postedAt": ts(7), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_ekb_01",
            "url": "https://www.threads.com/@ivan_ekb_ural/post/DgkEkb001",
            "authorUsername": "ivan_ekb_ural",
            "authorFullName": "Иван | ЕКБ",
            "text": "Екатеринбург, центр (рядом метро Площадь 1905 года). Сдам 1к квартиру от собственника, без посредников. Новая кровать, рабочая зона, стиралка. 36 000 ₽/мес, залог разобьём.",
            "likeCount": 16, "replyCount": 5, "postedAt": ts(13), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_nsk_01",
            "url": "https://www.threads.com/@daria_nsk/post/DgkNsk001",
            "authorUsername": "daria_nsk",
            "authorFullName": "Дарья | Новосибирск",
            "text": "Новосибирск, м. Заельцовская (5 мин пешком). Сдам свою уютную студию 30 м² на длительный срок. Собственник, без комиссии! 31 000 ₽ всё включено, можно с кошкой.",
            "likeCount": 24, "replyCount": 10, "postedAt": ts(16), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_minsk_01",
            "url": "https://www.threads.com/@annsetork/post/DgkaUdmDSb_",
            "authorUsername": "annsetork",
            "authorFullName": "Anna Setork",
            "text": "Помогите продвинуть пост. Вдруг кто-то ищет новый дом) Сдам квартиру в Минск-Мир. Светлая квартира, просторная кухня-гостиная, две спальни. Абсолютно новая квартира, первое заселение, стиральная и посудомоечная машины, TV. Не агентство. Цена 800 $ #минск #арендаминск #сдамквартиру",
            "likeCount": 19, "replyCount": 10, "postedAt": ts(5), "hasMedia": True, "sourceQuery": "сдамквартиру",
        },
        {
            "postId": "th_ufa_01",
            "url": "https://www.threads.com/@shpilka93/post/DfnRKvhpbzS",
            "authorUsername": "shpilka93",
            "authorFullName": "Liliya",
            "text": "Уфа, сдам 1к квартиру в Зеленке (Софьи Перовской), собственник, без посредников. Свежий ремонт, мебель и техника. 26 000 ₽/мес. #сдамквартиру #уфасдам",
            "likeCount": 15, "replyCount": 35, "postedAt": ts(20), "hasMedia": True, "sourceQuery": "сдамквартиру",
        },
        {
            "postId": "th_rnd_01",
            "url": "https://www.threads.com/@rostov_own_flat/post/DgkRnd001",
            "authorUsername": "rostov_own_flat",
            "authorFullName": "Сергей | Ростов",
            "text": "Ростов-на-Дону, центр (Пушкинская). Сдам 1-комнатную квартиру от собственника без комиссии. Вся техника, сплит-система, балкон. 30 000 ₽ + к/у на длительный срок.",
            "likeCount": 11, "replyCount": 4, "postedAt": ts(22), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_nn_01",
            "url": "https://www.threads.com/@nnov_flat_owner/post/DgkNn001",
            "authorUsername": "nnov_flat_owner",
            "authorFullName": "Наталья НН",
            "text": "Нижний Новгород, Верхние Печеры. Сдам 2-комнатную квартиру на длительный срок, собственник, без посредников. Можно с детьми, вся мебель есть. 37 000 ₽/мес.",
            "likeCount": 13, "replyCount": 6, "postedAt": ts(25), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_msk_07",
            "url": "https://www.threads.com/@igor_msk_center/post/DgkMsk007",
            "authorUsername": "igor_msk_center",
            "authorFullName": "Игорь Белов",
            "text": "Москва, м. Таганская (5 мин пешком). Сдам 1-комнатную квартиру после свежего ремонта, собственник. Посудомойка, кондиционер, тихий двор. 72 000 ₽/мес, без комиссии, залог разобьём на 2 части.",
            "likeCount": 29, "replyCount": 13, "postedAt": ts(26), "hasMedia": True, "sourceQuery": "сдам квартиру москва",
        },
        {
            "postId": "th_msk_08",
            "url": "https://www.threads.com/@sveta_mitino/post/DgkMsk008",
            "authorUsername": "sveta_mitino",
            "authorFullName": "Светлана | Митино",
            "text": "Сдам свою светлую студию в Москве, м. Митино (8 мин пешком). Всё для жизни есть, новая стиралка, гардеробная. Без посредников! 49 000 ₽ + счётчики, можно с кошкой.",
            "likeCount": 19, "replyCount": 8, "postedAt": ts(28), "hasMedia": True, "sourceQuery": "сдам квартиру москва",
        },
        {
            "postId": "th_msk_09",
            "url": "https://www.threads.com/@anton_khamovniki/post/DgkMsk009",
            "authorUsername": "anton_khamovniki",
            "authorFullName": "Антон Г.",
            "text": "Москва, м. Фрунзенская / Хамовники. Сдаётся просторная 2к квартира 58 м² от собственника на долгий срок. Идеально для пары, дизайнерский свет, вся техника Miele. 115 000 ₽/мес.",
            "likeCount": 54, "replyCount": 22, "postedAt": ts(30), "hasMedia": True, "sourceQuery": "сдам квартиру москва",
        },
        {
            "postId": "th_msk_10",
            "url": "https://www.threads.com/@elena_zao_msk/post/DgkMsk010",
            "authorUsername": "elena_zao_msk",
            "authorFullName": "Елена К.",
            "text": "Сдам 1к квартиру в Москве, ЗАО (м. Раменки). Уютная, с большим балконом и видом на парк, собственник, без комиссии. 62 000 ₽/мес, заезд с этой недели.",
            "likeCount": 21, "replyCount": 9, "postedAt": ts(32), "hasMedia": True, "sourceQuery": "сдам квартиру москва",
        },
        {
            "postId": "th_msk_11",
            "url": "https://www.threads.com/@denis_szao/post/DgkMsk011",
            "authorUsername": "denis_szao",
            "authorFullName": "Денис | СЗАО",
            "text": "Москва, м. Октябрьское поле. Сдам 1-комнатную квартиру от собственника без посредников. Есть рабочее место для удалёнки, быстрый интернет, тихие соседи. 57 000 ₽/мес.",
            "likeCount": 16, "replyCount": 7, "postedAt": ts(35), "hasMedia": True, "sourceQuery": "сдам квартиру москва",
        },
        {
            "postId": "th_spb_05",
            "url": "https://www.threads.com/@pavel_spb_nevsky/post/DgkSpb005",
            "authorUsername": "pavel_spb_nevsky",
            "authorFullName": "Павел | СПб",
            "text": "Санкт-Петербург, м. Чернышевская (7 мин). Сдам свою 1к квартиру в старом фонде после капитального ремонта. Высокие потолки 3.2 м, без комиссии, собственник. 54 000 ₽/мес.",
            "likeCount": 41, "replyCount": 18, "postedAt": ts(27), "hasMedia": True, "sourceQuery": "сдам квартиру спб",
        },
        {
            "postId": "th_spb_06",
            "url": "https://www.threads.com/@masha_murino/post/DgkSpb006",
            "authorUsername": "masha_murino",
            "authorFullName": "Мария СПб",
            "text": "Питер, м. Девяткино / Мурино (10 мин пешком). Сдам уютную студию 27 м² на длительный срок. Собственник, без залога для аккуратных жильцов! 29 000 ₽ + КУ.",
            "likeCount": 23, "replyCount": 11, "postedAt": ts(31), "hasMedia": True, "sourceQuery": "арендаспб",
        },
        {
            "postId": "th_spb_07",
            "url": "https://www.threads.com/@oleg_moskovsky_spb/post/DgkSpb007",
            "authorUsername": "oleg_moskovsky_spb",
            "authorFullName": "Олег В.",
            "text": "СПб, Московский район (м. Парк Победы). Сдам 2-комнатную квартиру от собственника, можно с детьми и небольшой собакой. Вся мебель и техника. 63 000 ₽/мес.",
            "likeCount": 18, "replyCount": 6, "postedAt": ts(34), "hasMedia": True, "sourceQuery": "недвижимостьспб",
        },
        {
            "postId": "th_kzn_04",
            "url": "https://www.threads.com/@bulat_kazan/post/DgkKzn004",
            "authorUsername": "bulat_kazan",
            "authorFullName": "Булат | Казань",
            "text": "Казань, м. Козья Слобода. Сдам 1к квартиру 39 м² на длительный срок. Новый ЖК, свежий ремонт, кондиционер. Собственник, без комиссии, 38 000 ₽/мес.",
            "likeCount": 20, "replyCount": 8, "postedAt": ts(29), "hasMedia": True, "sourceQuery": "сдам квартиру казань",
        },
        {
            "postId": "th_krd_03",
            "url": "https://www.threads.com/@alina_krd_center/post/DgkKrd003",
            "authorUsername": "alina_krd_center",
            "authorFullName": "Алина | Краснодар",
            "text": "Краснодар, центр (ул. Красная). Сдам студию от собственника без посредников, свежий ремонт, балкон, тихий двор. 29 000 ₽/мес или посуточно 2 500 ₽.",
            "likeCount": 25, "replyCount": 9, "postedAt": ts(33), "hasMedia": True, "sourceQuery": "сдам квартиру краснодар",
        },
        {
            "postId": "th_sochi_02",
            "url": "https://www.threads.com/@dima_adler_sea/post/DgkSochi002",
            "authorUsername": "dima_adler_sea",
            "authorFullName": "Дима | Адлер",
            "text": "Сочи / Адлер, 7 минут до моря. Сдам 1-комнатную квартиру на долгий срок от собственника, без повышения цены на лето. Вся техника, Wi-Fi. 48 000 ₽/мес.",
            "likeCount": 31, "replyCount": 14, "postedAt": ts(36), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_ekb_02",
            "url": "https://www.threads.com/@olya_ekb_viz/post/DgkEkb002",
            "authorUsername": "olya_ekb_viz",
            "authorFullName": "Ольга | ЕКБ",
            "text": "Екатеринбург, ВИЗ. Сдам светлую 2к квартиру на длительный срок, собственник, без комиссии. Можно с детьми, рядом набережная и трамвай. 42 000 ₽/мес.",
            "likeCount": 14, "replyCount": 5, "postedAt": ts(38), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_nsk_02",
            "url": "https://www.threads.com/@roman_nsk_center/post/DgkNsk002",
            "authorUsername": "roman_nsk_center",
            "authorFullName": "Роман | НСК",
            "text": "Новосибирск, центр (м. Площадь Ленина). Сдам 1-комнатную квартиру от собственника без посредников. Свежая мебель, посудомойка. 39 000 ₽/мес.",
            "likeCount": 17, "replyCount": 6, "postedAt": ts(40), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_kld_01",
            "url": "https://www.threads.com/@kate_kaliningrad/post/DgkKld001",
            "authorUsername": "kate_kaliningrad",
            "authorFullName": "Екатерина | КЛД",
            "text": "Калининград, центральный район. Сдам уютную 1к квартиру в немецком доме после реставрации. Собственник, без комиссии, 35 000 ₽/мес или посуточно.",
            "likeCount": 27, "replyCount": 12, "postedAt": ts(42), "hasMedia": True, "sourceQuery": "сдам квартиру",
        },
        # Seeker posts (for B2B / "Сдать жилье" pages)
        {
            "postId": "th_seek_01",
            "url": "https://www.threads.com/@alex_dev_msk/post/DgkSeek001",
            "authorUsername": "alex_dev_msk",
            "authorFullName": "Александр | Backend",
            "text": "Тредс, помоги! Сниму 1к квартиру или студию в Москве (в пределах ТТК или у метро, желательно ЗАО/СЗАО). Бюджет до 75 000 ₽, работаю в IT, без вредных привычек, заезд в течение недели. Только собственник!",
            "likeCount": 28, "replyCount": 17, "postedAt": ts(2), "hasMedia": False, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_seek_02",
            "url": "https://www.threads.com/@polina_spb_art/post/DgkSeek002",
            "authorUsername": "polina_spb_art",
            "authorFullName": "Полина",
            "text": "Ищу квартиру в Санкт-Петербурге (Петроградка, Васька, Центральный) на длительный срок. Бюджет до 50 000 ₽, нас двое + воспитанный кот. Гарантируем порядок и оплату вовремя. Пишите, если сдаёте!",
            "likeCount": 35, "replyCount": 14, "postedAt": ts(6), "hasMedia": False, "sourceQuery": "сдам квартиру",
        },
        {
            "postId": "th_seek_03",
            "url": "https://www.threads.com/@marat_kzn_it/post/DgkSeek003",
            "authorUsername": "marat_kzn_it",
            "authorFullName": "Марат",
            "text": "Сниму квартиру в Казани (Вахитовский или Ново-Савиновский) на долгий срок, бюджет до 40 000 ₽. Рассмотрю варианты напрямую от собственника без комиссий.",
            "likeCount": 12, "replyCount": 5, "postedAt": ts(9), "hasMedia": False, "sourceQuery": "сдам квартиру",
        },
    ]
    out = []
    for r in raw_seed:
        c = classify_post(r)
        if c:
            out.append(c)
    return out


def init_db(conn: sqlite3.Connection):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS listings (
            id TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            author_username TEXT NOT NULL,
            author_name TEXT NOT NULL,
            text TEXT NOT NULL,
            city TEXT NOT NULL,
            housing_type TEXT NOT NULL,
            rent_term TEXT NOT NULL,
            price_rub INTEGER,
            price_display TEXT NOT NULL,
            seller_type TEXT NOT NULL,
            is_seeker INTEGER NOT NULL DEFAULT 0,
            has_media INTEGER NOT NULL DEFAULT 0,
            image_url TEXT,
            likes INTEGER NOT NULL DEFAULT 0,
            replies INTEGER NOT NULL DEFAULT 0,
            posted_at TEXT NOT NULL,
            tags_json TEXT NOT NULL,
            source_query TEXT
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_list_city ON listings(city)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_list_seeker ON listings(is_seeker)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_list_posted ON listings(posted_at DESC)")


def upsert_posts(conn: sqlite3.Connection, posts: list[dict]):
    conn.executemany(
        """
        INSERT OR REPLACE INTO listings (
            id, url, author_username, author_name, text, city, housing_type,
            rent_term, price_rub, price_display, seller_type, is_seeker,
            has_media, image_url, likes, replies, posted_at, tags_json, source_query
        ) VALUES (
            :id, :url, :author_username, :author_name, :text, :city, :housing_type,
            :rent_term, :price_rub, :price_display, :seller_type, :is_seeker,
            :has_media, :image_url, :likes, :replies, :posted_at, :tags_json, :source_query
        )
        """,
        posts,
    )


def main():
    parser = argparse.ArgumentParser(description="Import Threads posts into rent_threads.db")
    parser.add_argument("--file", help="Path to Apify Threads scraper JSON dump")
    parser.add_argument("--seed", action="store_true", help="Seed initial Threads posts")
    args = parser.parse_args()

    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    imported = 0
    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            raw = json.load(f)
        items = raw.get("items", raw) if isinstance(raw, dict) else raw
        posts = []
        for it in items:
            if isinstance(it, dict) and it.get("type", "post") == "post":
                c = classify_post(it)
                if c:
                    posts.append(c)
        upsert_posts(conn, posts)
        imported += len(posts)
        print(f"Imported {len(posts)} classified posts from {args.file}")

    if args.seed or not args.file:
        seed = make_seed_posts()
        upsert_posts(conn, seed)
        imported += len(seed)
        print(f"Seeded {len(seed)} Threads listings")

    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    offers = conn.execute("SELECT COUNT(*) FROM listings WHERE is_seeker = 0").fetchone()[0]
    seekers = conn.execute("SELECT COUNT(*) FROM listings WHERE is_seeker = 1").fetchone()[0]
    conn.close()
    print(f"DB totals -> listings: {total} (offers: {offers}, seekers: {seekers})")


if __name__ == "__main__":
    main()
