# streaming/consumer.py
import os
import json
import re
import hashlib
from kafka import KafkaConsumer
from sqlalchemy import create_engine, text

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
TOPIC_NAME = "anamnesis_raw"
GROUP_ID = "mental_health_etl_group"
DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://postgres:postgres@localhost:5432/mental_health_db"
)

def clean_text(val: str) -> str:
    val = re.sub(r"http\S+|www\.\S+", " ", val)
    val = re.sub(r"<.*?>", " ", val)
    val = re.sub(r"\S+@\S+", "[EMAIL]", val)
    val = re.sub(r"\+?\d[\d\-\(\) ]{7,}\d", "[PHONE]", val)
    return re.sub(r"\s+", " ", val).strip()

def run_consumer():
    """Распределенный потребитель с ручным коммитом offset после транзакции в PostgreSQL."""
    engine = create_engine(DB_URL)

    # Таблица для потоковых событий
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS cleaned_layer.streaming_events (
                event_id SERIAL PRIMARY KEY,
                source_record_id INT,
                cleaned_text TEXT NOT NULL,
                text_hash VARCHAR(64) UNIQUE NOT NULL,
                kafka_partition INT,
                kafka_offset BIGINT,
                processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """))

    consumer = KafkaConsumer(
        TOPIC_NAME,
        bootstrap_servers=KAFKA_BOOTSTRAP,
        group_id=GROUP_ID,
        auto_offset_reset="earliest",
        enable_auto_commit=False,           # Отключаем автокоммит для атомарности!
        value_deserializer=lambda m: json.loads(m.decode("utf-8"))
    )

    print(f"[Consumer] Запущен в группе '{GROUP_ID}', ожидание сообщений из '{TOPIC_NAME}'...")
    try:
        for msg in consumer:
            data = msg.value
            cleaned = clean_text(data.get("text", ""))
            if len(cleaned) < 10:
                consumer.commit()
                continue

            t_hash = hashlib.sha256(cleaned.lower().encode("utf-8")).hexdigest()

            # 1. Атомарная транзакционная запись в PostgreSQL
            with engine.begin() as conn:
                conn.execute(text("""
                    INSERT INTO cleaned_layer.streaming_events
                        (source_record_id, cleaned_text, text_hash, kafka_partition, kafka_offset)
                    VALUES (:rid, :txt, :thash, :part, :off)
                    ON CONFLICT (text_hash) DO NOTHING;
                """), {
                    "rid": data.get("record_id"),
                    "txt": cleaned,
                    "thash": t_hash,
                    "part": msg.partition,
                    "off": msg.offset
                })

            # 2. Фиксация смещения (offset) СТРОГО после успешной записи в хранилище
            consumer.commit()
            print(f"[Committed] partition={msg.partition} offset={msg.offset} record_id={data.get('record_id')}")
    except KeyboardInterrupt:
        print("[Consumer] Остановка потребителя...")
    finally:
        consumer.close()

if __name__ == "__main__":
    run_consumer()
