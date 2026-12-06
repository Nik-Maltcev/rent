# RENT.THREADS // OS

Минималистичный сервис-радар реальных объявлений аренды квартир из **Threads** в стиле **Nothing OS** (светлая тема по умолчанию + переключатель в тёмную).

## Возможности
- **Выбор города + список объявлений** с фильтром «Только собственники» и живым поиском по тексту.
- **Freemium-модель**: первые **20 объявлений** открыты бесплатно, остальные скрыты за Nothing OS Paywall (тарифы 290 ₽ / 7 дней и 490 ₽ / месяц + демо-переключатель PRO).
- **Programmatic SEO**: кластеризация `rental_keys_full.csv` (36 308 ключей → **1 500 чистых SEO-страниц** без дублей и каннибализации, `/p/{slug}`, `/directory`, `/sitemap.xml`, `/robots.txt`, JSON-LD).
- **Импорт из Apify Threads Scraper**: скрипт `scripts/import_threads.py` с автоопределением города, цены, комнат, собственника/агента и условий.

## Быстрый старт

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt

# (Опционально) пересобрать SEO-кластеры и базу объявлений:
python scripts/build_seo_pages.py
python scripts/import_threads.py --seed

# Запуск сервера:
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

После запуска:
- Главная: http://127.0.0.1:8000/
- Каталог 1 500 SEO-страниц: http://127.0.0.1:8000/directory
- Sitemap: http://127.0.0.1:8000/sitemap.xml

## Импорт свежего дампа из Apify

```bash
python scripts/import_threads.py --file path/to/apify_threads_dump.json
```
