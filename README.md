# Система скрининга ментального здоровья (Mental Health Screening System)

Итоговый проект по курсу **«Инженер-архитектор в сфере искусственного интеллекта»** (Вариант Г: Здравоохранение).  
Система предназначена для экспресс-оценки текстового анамнеза пациента в режиме реального времени и выявления группы риска ментальных расстройств.

## Ключевые показатели и соответствие бизнес-требованиям

| Метрика / Требование | Целевой порог | Достигнутый результат (`Linear SVM + Meta`) |
| :--- | :---: | :---: |
| **Recall (Полнота)** | $\ge 0.85$ | **0.9823** (порог $\tau^* = 0.2750$) |
| **False Positive Rate (FPR)** | $< 0.15$ | **0.1418** |
| **PR-AUC / ROC-AUC** | $> 0.85$ | **0.9946 / 0.9878** |
| **Inference Latency ($p_{95}$)** | $< 300\text{ ms}$ | **3.17 ms** (mean $2.37\text{ ms}$) |

## Архитектура и стек технологий
- **Хранилище данных (PostgreSQL):** 4 логических слоя (`raw_layer`, `cleaned_layer`, `features_layer`, `enriched_layer`) с SQL-функциями и маскированием PII.
- **Feature Store & Streaming:** Offline Store (PostgreSQL) + Online Store (Redis) + потоковая шина Apache Kafka (Producer/Consumer с атомарным коммитом смещений).
- **ML-пайплайн:** `TF-IDF (20 000 n-grams)` + 9 психолингвистических и структурных признаков $\rightarrow$ калиброванный `LinearSVC` ($\tau^* = 0.2750$).
- **Сервинг и инфраструктура:** FastAPI + Pydantic v2 + Docker Compose.

## Быстрый старт

### 1. Подготовка окружения
```bash
cp .env.example .env
# При необходимости укажите свой пароль POSTGRES_PASSWORD в .env
```

### 2. Запуск всей инфраструктуры в Docker
```bash
docker compose -f deployment/docker-compose.yml --env-file .env up --build -d
```
После запуска Swagger UI доступен по адресу: `http://localhost:8000/docs`.

### 3. Запуск тестов и проверка покрытия
```bash
pytest --cov=api --cov-report=term-missing
```

## Структура репозитория
- `api/` — REST API на FastAPI и Pydantic-схемы валидации;
- `deployment/` — `Dockerfile` и `docker-compose.yml`;
- `notebooks/` — поэтапные ноутбуки (EDA, Baseline, Эксперименты, Финальная модель);
- `sql/` — DDL-скрипты логических слоев и SQL-функции;
- `src/` — ETL-пайплайн, Online Feature Store (Redis), обогащение словаря и артефакты модели;
- `streaming/` — Kafka Producer и Consumer;
- `tests/` — модульные и интеграционные тесты (`pytest`);
- `docs/` — архитектурная схема, PDF-отчет и презентация.
