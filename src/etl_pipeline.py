# src/etl_pipeline.py
import os
import re
import hashlib
import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text

# Настройка подключения к PostgreSQL (можно вынести в .env)
DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://postgres:postgres@localhost:5432/mental_health_db"
)
engine = create_engine(DB_URL)


def load_raw_data(csv_path: str) -> pd.DataFrame:
    """Шаг 1: Загрузка исходного датасета и сохранение в raw_layer."""
    df = pd.read_csv(csv_path)
    
    # Унификация названий колонок (в разных версиях датасета бывают statement/text и status/label)
    text_col = "statement" if "statement" in df.columns else df.columns[0]
    label_col = "status" if "status" in df.columns else df.columns[1]
    
    raw_df = pd.DataFrame({
        "raw_text": df[text_col].astype(str).replace("nan", np.nan),
        "raw_status": df[label_col].astype(str).replace("nan", np.nan),
        "source_file": os.path.basename(csv_path)
    })
    
    raw_df.to_sql(
        "mental_health_raw",
        engine,
        schema="raw_layer",
        if_exists="append",
        index=False
    )
    print(f"[RAW LAYER] Загружено строк: {len(raw_df)}")
    return pd.read_sql("SELECT * FROM raw_layer.mental_health_raw", engine)


def run_eda(df: pd.DataFrame) -> None:
    """Шаг 2: Разведочный анализ данных (EDA) для отчета."""
    print("\n" + "="*50)
    print("ОТЧЕТ EDA (РАЗВЕДОЧНЫЙ АНАЛИЗ ДАННЫХ)")
    print("="*50)
    print(f"Размерность датасета: {df.shape}")
    print("\n1. Пропущенные значения:")
    print(df.isnull().sum())
    
    print("\n2. Распределение исходных классов (баланс таргета):")
    print(df["raw_status"].value_counts(dropna=False))
    print("\nДоли классов (%):")
    print((df["raw_status"].value_counts(normalize=True) * 100).round(2))
    
    # Анализ длины текстов и выбросов
    lengths = df["raw_text"].dropna().apply(len)
    words = df["raw_text"].dropna().apply(lambda x: len(x.split()))
    print("\n3. Статистика длины текстов (в символах):")
    print(lengths.describe(percentiles=[0.01, 0.05, 0.5, 0.95, 0.99]).round(2))
    print("\n4. Статистика количества слов:")
    print(words.describe(percentiles=[0.01, 0.05, 0.5, 0.95, 0.99]).round(2))


def clean_text_and_mask_pii(text_val: str) -> str:
    """Очистка текста от HTML, URL, лишних пробелов и маскирование PII."""
    # Удаление URL и HTML
    text_val = re.sub(r"http\S+|www\.\S+", " ", text_val)
    text_val = re.sub(r"<.*?>", " ", text_val)
    # Маскирование email и телефонов (NFR-4)
    text_val = re.sub(r"\S+@\S+", "[EMAIL]", text_val)
    text_val = re.sub(r"\+?\d[\d\-\(\) ]{7,}\d", "[PHONE]", text_val)
    # Очистка от спецсимволов (оставляем буквы, цифры и базовую пунктуацию)
    text_val = re.sub(r"[^a-zA-Zа-яА-ЯёЁ0-9\s\.\,\!\?\'\-]", " ", text_val)
    text_val = re.sub(r"\s+", " ", text_val).strip()
    return text_val


def process_cleaned_layer(raw_df: pd.DataFrame) -> pd.DataFrame:
    """Шаг 3.1: Очистка данных (пропуски, дубликаты, выбросы) -> cleaned_layer."""
    df = raw_df.dropna(subset=["raw_text", "raw_status"]).copy()
    
    # Очистка текста
    df["cleaned_text"] = df["raw_text"].apply(clean_text_and_mask_pii)
    
    # Удаление слишком коротких (< 10 символов) и экстремально длинных выбросов (> 10 000 символов)
    df = df[(df["cleaned_text"].str.len() >= 10) & (df["cleaned_text"].str.len() <= 10000)]
    
    # Хеширование для удаления дубликатов текстов
    df["text_hash"] = df["cleaned_text"].apply(
        lambda x: hashlib.sha256(x.lower().encode("utf-8")).hexdigest()
    )
    df = df.drop_duplicates(subset=["text_hash"])
    
    # Кодирование целевой переменной: Normal -> 0, любое расстройство -> 1
    df["target_risk"] = df["raw_status"].apply(
        lambda s: 0 if str(s).strip().lower() == "normal" else 1
    )
    
    cleaned_to_save = df[["record_id", "cleaned_text", "raw_status", "target_risk", "text_hash"]].rename(
        columns={"raw_status": "original_status"}
    )
    
    cleaned_to_save.to_sql(
        "mental_health_cleaned",
        engine,
        schema="cleaned_layer",
        if_exists="append",
        index=False
    )
    print(f"\n[CLEANED LAYER] Сохранено очищенных записей: {len(cleaned_to_save)}")
    return cleaned_to_save


def extract_features(cleaned_df: pd.DataFrame) -> pd.DataFrame:
    """Шаг 3.2: Генерация вычисляемых признаков -> features_layer."""
    pronouns_re = re.compile(r"\b(i|me|my|mine|myself)\b", re.IGNORECASE)
    negations_re = re.compile(r"\b(not|no|never|nothing|nowhere|neither|nobody|none|n't)\b", re.IGNORECASE)
    
    features_list = []
    for _, row in cleaned_df.iterrows():
        txt = row["cleaned_text"]
        words = txt.split()
        w_count = max(len(words), 1)
        c_count = len(txt)
        
        pronoun_cnt = len(pronouns_re.findall(txt))
        neg_cnt = len(negations_re.findall(txt))
        punct_cnt = txt.count("!") + txt.count("?")
        upper_cnt = sum(1 for ch in txt if ch.isupper())
        sent_cnt = max(len(re.findall(r"[.!?]+", txt)), 1)
        
        features_list.append({
            "record_id": row["record_id"],
            "char_count": c_count,
            "word_count": w_count,
            "avg_word_length": round(c_count / w_count, 3),
            "sentence_count": sent_cnt,
            "first_person_pronoun_ratio": round(pronoun_cnt / w_count, 4),
            "negation_count": neg_cnt,
            "exclamation_question_count": punct_cnt,
            "uppercase_ratio": round(upper_cnt / max(c_count, 1), 4),
            "target_risk": row["target_risk"]
        })
        
    feat_df = pd.DataFrame(features_list)
    feat_df.to_sql(
        "mental_health_features",
        engine,
        schema="features_layer",
        if_exists="append",
        index=False
    )
    print(f"[FEATURES LAYER] Сгенерировано и сохранено векторов признаков: {len(feat_df)}")
    
    # Вызов SQL-функции для заполнения Enriched Layer
    with engine.begin() as conn:
        res = conn.execute(text("SELECT enriched_layer.populate_enriched_layer();")).scalar()
        print(f"[ENRICHED LAYER] Заполнено обогащенных записей через SQL-функцию: {res}")
        
    return feat_df


if __name__ == "__main__":
    # 1. Инициализация таблиц и SQL-функций
    with engine.begin() as conn:
        with open("sql/schema.sql", "r", encoding="utf-8") as f:
            conn.execute(text(f.read()))
        with open("sql/layers.sql", "r", encoding="utf-8") as f:
            conn.execute(text(f.read()))
            
    # 2. Запуск ETL-конвейера
    raw_data = load_raw_data("data/raw/mental_health.csv")
    run_eda(raw_data)
    cleaned_data = process_cleaned_layer(raw_data)
    features_data = extract_features(cleaned_data)
    
    # 3. Корреляционный анализ признаков с таргетом для отчета
    print("\n5. Корреляция числовых признаков с целевой переменной (target_risk):")
    corr = features_data.drop(columns=["record_id"]).corr()["target_risk"].sort_values(ascending=False)
    print(corr.round(4))
