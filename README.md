# LEAD.RENT (`leadrent.ru`)

B2B-радар горячих клиентов (арендаторов) по **России** для риэлторов, агентств аренды и собственников в стиле **Nothing OS Light**.

## Возможности
- **Два живых источника лидов по РФ**:
  - **ВКонтакте** (`scripts/fetch_vk_city_leads.py`) — бесплатный официальный VK API (обсуждения «Сниму жильё» + стены городских пабликов Москвы, СПб, Казани, Краснодара, Сочи, Екб, Новосибирска и регионов РФ).
  - **Threads** (`scripts/fetch_ru_windows.py`) — Apify Threads Search Scraper (высокоплатёжеспособная аудитория, ~90% открыты агентам).
- **Выбор города РФ + B2B-фильтры**: источник (`VK` / `Threads`), `Открыты агентам`, `С бюджетом`, `Срочно`, живой поиск по метро и условиям.
- **Freemium 20 лидов + B2B Paywall**: первые **20 свежих лидов бесплатно**, остальные под Nothing OS Paywall (1 990 ₽ / мес — 1 город, 3 990 ₽ / мес — все города РФ + TG-бот) с демо-переключателем PRO.
- **Programmatic SEO**: 1 500 чистых SEO-страниц (`/p/{slug}`, `/directory`, `/sitemap.xml`, `/robots.txt`, JSON-LD) из 36 308 ключей `rental_keys_full.csv`.

## Быстрый старт

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 1. Настрой .env (VK_SERVICE_TOKEN=... и APIFY_TOKEN=...)
# 2. Собрать свежие лиды из ВК и пересобрать базу SQLite:
python scripts/fetch_vk_city_leads.py
python scripts/import_leads.py

# 3. Запустить сервер:
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- Главная (Радар лидов): http://127.0.0.1:8000/
- JSON API лидов: http://127.0.0.1:8000/api/leads
- SEO-каталог (1 500 страниц): http://127.0.0.1:8000/directory
