# api/main.py
import os
import re
import time
import json
import hashlib
import joblib
import redis
import numpy as np
import pandas as pd
from scipy.sparse import hstack, csr_matrix
from fastapi import FastAPI, HTTPException
from api.schemas import PredictRequest, PredictResponse, HealthResponse

app = FastAPI(
    title="Mental Health Screening API",
    description="Система автоматического скрининга ментального здоровья по текстовому анамнезу (Вариант Г)",
    version="2.0.0"
)

MODEL_PATH = os.getenv("MODEL_PATH", "src/models/mental_health_pipeline.joblib")
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))

# Регулярные выражения (идентичные Блоку 2)
PRONOUNS_RE = re.compile(r"\b(i|me|my|mine|myself)\b", re.IGNORECASE)
NEGATIONS_RE = re.compile(r"(\b(?:not|no|never|nothing|nowhere|neither|nobody|none)\b|n't\b)", re.IGNORECASE)

DISTRESS_RE = re.compile(
    r"\b(anxious|anxiety|depressed|depression|stress|panic|lonely|hopeless|tired|suicidal|pain|fear|sad|empty)\b",
    re.IGNORECASE
)

# Загрузка артефактов модели при старте приложения
artifacts = joblib.load(MODEL_PATH) if os.path.exists(MODEL_PATH) else None

# Подключение к Redis (с graceful degradation при сбое кэша по NFR-2)
try:
    redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0, decode_responses=True, socket_connect_timeout=1)
    redis_client.ping()
    REDIS_AVAILABLE = True
except Exception:
    redis_client = None
    REDIS_AVAILABLE = False

def clean_and_mask_text(text_val: str) -> str:
    text_val = re.sub(r"http\S+|www\.\S+", " ", text_val)
    text_val = re.sub(r"<.*?>", " ", text_val)
    text_val = re.sub(r"\S+@\S+", "[EMAIL]", text_val)
    text_val = re.sub(r"\+?\d[\d\-\(\) ]{7,}\d", "[PHONE]", text_val)
    text_val = re.sub(r"[^a-zA-Zа-яА-ЯёЁ0-9\s\.\,\!\?\'\-\[\]]", " ", text_val)
    return re.sub(r"\s+", " ", text_val).strip()

def compute_meta_features(cleaned_text: str) -> dict:
    words = cleaned_text.split()
    w_count = max(len(words), 1)
    c_count = len(cleaned_text)
    pronoun_cnt = len(PRONOUNS_RE.findall(cleaned_text))
    neg_cnt = len(NEGATIONS_RE.findall(cleaned_text))
    punct_cnt = cleaned_text.count("!") + cleaned_text.count("?")
    upper_cnt = sum(1 for c in cleaned_text if c.isupper())
    sent_cnt = max(len(re.findall(r"[.!?]+", cleaned_text)), 1)
    distress_cnt = len(DISTRESS_RE.findall(cleaned_text))

    return {
        "char_count": c_count,
        "word_count": w_count,
        "avg_word_length": round(c_count / w_count, 3),
        "sentence_count": sent_cnt,
        "first_person_pronoun_ratio": round(pronoun_cnt / w_count, 4),
        "negation_count": neg_cnt,
        "exclamation_question_count": punct_cnt,
        "uppercase_ratio": round(upper_cnt / max(c_count, 1), 4),
        "distress_density": round((distress_cnt / w_count) * 100, 4)
    }

@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check():
    redis_ok = False
    if redis_client:
        try:
            redis_ok = bool(redis_client.ping())
        except Exception:
            redis_ok = False
    return HealthResponse(
        status="healthy" if artifacts else "degraded",
        model_loaded=artifacts is not None,
        model_version=artifacts["model_version"] if artifacts else "none",
        redis_connected=redis_ok
    )

@app.post("/api/v1/predict", response_model=PredictResponse, tags=["Prediction"])
def predict_risk(payload: PredictRequest):
    if not artifacts:
        raise HTTPException(status_code=503, detail="Модель не загружена на сервере")

    t_start = time.perf_counter()

    # 1. Очистка текста и расчет SHA-256 хеша
    cleaned = clean_and_mask_text(payload.text)
    if len(cleaned) < 5:
        raise HTTPException(status_code=422, detail="После очистки текст слишком короткий для анализа")

    text_hash = hashlib.sha256(cleaned.lower().encode("utf-8")).hexdigest()
    feature_source = "computed_realtime"
    meta_dict = None

    # 2. Попытка чтения признаков из Online Feature Store (Redis)
    if redis_client:
        try:
            cached = redis_client.get(f"features:hash:{text_hash}")
            if cached:
                meta_dict = json.loads(cached)
                feature_source = "redis_cache"
        except Exception:
            pass

    # 3. Если в кэше нет — вычисляем признаки и сохраняем в Redis (TTL 24ч)
    if meta_dict is None:
        meta_dict = compute_meta_features(cleaned)
        if redis_client:
            try:
                redis_client.setex(f"features:hash:{text_hash}", 86400, json.dumps(meta_dict))
            except Exception:
                pass

    # 4. Формирование матрицы признаков и инференс
    meta_cols = artifacts["meta_cols"]
    meta_df = pd.DataFrame([{col: meta_dict[col] for col in meta_cols}])

    v_tfidf = artifacts["tfidf"].transform([cleaned])
    v_meta = artifacts["scaler"].transform(meta_df)
    v_comb = hstack([v_tfidf, csr_matrix(v_meta)]).tocsr()

    prob = float(artifacts["model"].predict_proba(v_comb)[0, 1])
    threshold = float(artifacts["threshold"])
    risk_flag = int(prob >= threshold)

    # 5. Интерпретация ответа (поиск ключевых маркеров дистресса в тексте)
    triggers = sorted(list(set(m.lower() for m in DISTRESS_RE.findall(cleaned))))[:5]
    dist = abs(prob - threshold)
    confidence = "high" if dist >= 0.25 else ("medium" if dist >= 0.10 else "low")

    elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)

    return PredictResponse(
        request_id=payload.request_id,
        risk_flag=risk_flag,
        probability=round(prob, 4),
        threshold=round(threshold, 4),
        confidence_level=confidence,
        feature_source=feature_source,
        trigger_keywords=triggers,
        inference_time_ms=elapsed_ms,
        model_version=artifacts["model_version"]
    )
