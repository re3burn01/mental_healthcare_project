# tests/test_api_and_pipeline.py
import pytest
from fastapi.testclient import TestClient
from api.main import app, clean_and_mask_text, compute_meta_features

client = TestClient(app)

# --- 1. UNIT-ТЕСТЫ ФУНКЦИЙ ОБРАБОТКИ ТЕКСТА И ПРИЗНАКОВ ---

def test_clean_and_mask_pii():
    raw = "Hello! Contact me at test@example.com or +7 (999) 123-45-67. Visit https://site.ru <b>now</b>!"
    cleaned = clean_and_mask_text(raw)
    assert "[EMAIL]" in cleaned
    assert "[PHONE]" in cleaned
    assert "https://" not in cleaned
    assert "<b>" not in cleaned

def test_compute_meta_features():
    sample = "I feel very sad and hopeless! Why can't I sleep anymore?"
    feats = compute_meta_features(sample)
    assert feats["word_count"] == 11
    assert feats["char_count"] == len(sample)
    assert feats["first_person_pronoun_ratio"] > 0.15  # местоимения 'I' (2 раза)
    assert feats["negation_count"] >= 1                # 'can't'
    assert feats["exclamation_question_count"] == 2    # '!' и '?'
    assert feats["distress_density"] > 0               # 'sad', 'hopeless'

# --- 2. ИНТЕГРАЦИОННЫЕ ТЕСТЫ REST API (FASTAPI) ---

def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ("healthy", "degraded")
    assert "model_loaded" in data
    assert "model_version" in data

def test_predict_validation_errors():
    # Слишком короткий текст (< 10 символов) -> 422 Unprocessable Entity
    resp_short = client.post("/api/v1/predict", json={"text": "short"})
    assert resp_short.status_code == 422

    # Текст только из пробелов -> 422
    resp_blank = client.post("/api/v1/predict", json={"text": "               "})
    assert resp_blank.status_code == 422

def test_predict_risk_case():
    payload = {
        "request_id": "test-risk-001",
        "text": "I feel completely depressed, anxious and hopeless every single day. I cannot sleep and feel empty inside."
    }
    response = client.post("/api/v1/predict", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["request_id"] == "test-risk-001"
    assert data["risk_flag"] == 1
    assert data["probability"] >= data["threshold"]
    assert "depressed" in data["trigger_keywords"] or "anxious" in data["trigger_keywords"]
    assert data["inference_time_ms"] < 300.0  # Проверка SLA

def test_predict_normal_case():
    payload = {
        "request_id": "test-norm-002",
        "text": "Had a great walk in the park today, bought some fresh coffee and finished reading a good book."
    }
    response = client.post("/api/v1/predict", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["risk_flag"] == 0
    assert data["probability"] < data["threshold"]
    assert data["inference_time_ms"] < 300.0
