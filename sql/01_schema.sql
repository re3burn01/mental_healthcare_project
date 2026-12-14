-- sql/schema.sql

-- Создание логических схем (Medallion Architecture)
CREATE SCHEMA IF NOT EXISTS raw_layer;
CREATE SCHEMA IF NOT EXISTS cleaned_layer;
CREATE SCHEMA IF NOT EXISTS features_layer;
CREATE SCHEMA IF NOT EXISTS enriched_layer;

-- 1. RAW LAYER: неизмененные исходные данные
DROP TABLE IF EXISTS raw_layer.mental_health_raw CASCADE;
CREATE TABLE raw_layer.mental_health_raw (
    record_id SERIAL PRIMARY KEY,
    raw_text TEXT,
    raw_status VARCHAR(100),
    source_file VARCHAR(255) DEFAULT 'mental_health.csv',
    loaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. CLEANED LAYER: очищенные тексты, дедупликация, маскирование PII, бинарный таргет
DROP TABLE IF EXISTS cleaned_layer.mental_health_cleaned CASCADE;
CREATE TABLE cleaned_layer.mental_health_cleaned (
    record_id INT PRIMARY KEY REFERENCES raw_layer.mental_health_raw(record_id),
    cleaned_text TEXT NOT NULL,
    original_status VARCHAR(100) NOT NULL,
    target_risk INT NOT NULL CHECK (target_risk IN (0, 1)), -- 0: Normal, 1: Disorder/Risk
    text_hash VARCHAR(64) UNIQUE NOT NULL,
    cleaned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. FEATURES LAYER: базовые числовые и психолингвистические признаки для ML
DROP TABLE IF EXISTS features_layer.mental_health_features CASCADE;
CREATE TABLE features_layer.mental_health_features (
    record_id INT PRIMARY KEY REFERENCES cleaned_layer.mental_health_cleaned(record_id),
    char_count INT NOT NULL,
    word_count INT NOT NULL,
    avg_word_length FLOAT NOT NULL,
    sentence_count INT NOT NULL,
    first_person_pronoun_ratio FLOAT NOT NULL, -- доля местоимений I/me/my/myself
    negation_count INT NOT NULL,             -- количество отрицаний (not, never, no, nothing)
    exclamation_question_count INT NOT NULL, -- эмоциональная пунктуация (! и ?)
    uppercase_ratio FLOAT NOT NULL,
    target_risk INT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 4. ENRICHED LAYER (дополнительно): обогащенные данные (лексические индексы + сплит выборки)
DROP TABLE IF EXISTS enriched_layer.mental_health_enriched CASCADE;
CREATE TABLE enriched_layer.mental_health_enriched (
    record_id INT PRIMARY KEY REFERENCES features_layer.mental_health_features(record_id),
    distress_keyword_count INT NOT NULL,     -- частота триггерных слов (anxiety, depressed, pain, help и др.)
    distress_density FLOAT NOT NULL,         -- плотность триггерных слов на 100 слов
    split_group VARCHAR(10) NOT NULL CHECK (split_group IN ('train', 'val', 'test')),
    enriched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Индексы для ускорения выборок
CREATE INDEX idx_cleaned_target ON cleaned_layer.mental_health_cleaned(target_risk);
CREATE INDEX idx_enriched_split ON enriched_layer.mental_health_enriched(split_group);
