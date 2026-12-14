# src/feature_store/enrich_lexicon.py
import os
import re
import requests
from bs4 import BeautifulSoup
from sqlalchemy import create_engine, text

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://postgres:123@localhost:5432/mental_health_db"
)

def scrape_mental_health_terms(url: str = "https://wikipedia.org") -> list[str]:
    """Парсинг профильных клинических терминов по теме датасета."""
    try:
        resp = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        paragraphs = " ".join(p.get_text(" ", strip=True) for p in soup.select("p")[:15])
        tokens = set(re.findall(r"\b[a-z]{5,15}\b", paragraphs.lower()))
        domain_terms = sorted([
            t for t in tokens if any(
                root in t for root in ("depress", "anxiet", "psych", "stress", "trauma", "bipolar", "panic", "suicid", "disorder")
            )
        ])
        if domain_terms:
            print(f"[WebScraping] Извлечено {len(domain_terms)} доменных терминов с {url}")
            return domain_terms
    except Exception as e:
        print(f"[WebScraping] Внешний ресурс недоступен ({e}), используем резервный словарь.")

    return ["depression", "anxiety", "panic", "trauma", "bipolar", "psychosis", "insomnia", "distress"]

def enrich_database_with_scraped_terms():
    terms = scrape_mental_health_terms()
    pattern = r"\m(" + "|".join(re.escape(t) for t in terms) + r")\M"

    engine = create_engine(DB_URL)
    with engine.begin() as conn:
        conn.execute(text("""
            ALTER TABLE enriched_layer.mental_health_enriched
            ADD COLUMN IF NOT EXISTS wiki_clinical_term_count INT DEFAULT 0;
        """))
        updated = conn.execute(text("""
            UPDATE enriched_layer.mental_health_enriched e
            SET wiki_clinical_term_count = (
                SELECT COUNT(*)
                FROM regexp_matches(c.cleaned_text, :pattern, 'gi')
            )
            FROM cleaned_layer.mental_health_cleaned c
            WHERE e.record_id = c.record_id;
        """), {"pattern": pattern}).rowcount
        print(f"[Enrichment] Обогащено записей в PostgreSQL: {updated}")
if __name__ == "__main__":
    enrich_database_with_scraped_terms()
