# streaming/producer.py
import os
import json
import time
import hashlib
import pandas as pd
from kafka import KafkaProducer
from sqlalchemy import create_engine

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
TOPIC_NAME = "anamnesis_raw"
DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://postgres:postgres@localhost:5432/mental_health_db"
)

def create_producer() -> KafkaProducer:
    """Инициализация Kafka Producer с подтверждением записи (acks='all') и повторами."""
    return KafkaProducer(
        bootstrap_servers=KAFKA_BOOTSTRAP,
        acks="all",                         # Гарантия доставки всеми репликами
        retries=5,                          # Повторы при временных сбоях
        retry_backoff_ms=300,
        linger_ms=10,                       # Батчинг для высокой пропускной способности
        key_serializer=lambda k: k.encode("utf-8"),
        value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8")
    )

def stream_from_db(limit: int = 50):
    """Чтение обращений из БД и асинхронная отправка в Kafka с маршрутизацией по ключу."""
    engine = create_engine(DB_URL)
    df = pd.read_sql(
        f"SELECT record_id, raw_text, raw_status FROM raw_layer.mental_health_raw WHERE raw_text IS NOT NULL LIMIT {limit}",
        engine
    )

    producer = create_producer()

    def on_success(record_metadata):
        print(f"[Delivered] topic={record_metadata.topic} partition={record_metadata.partition} offset={record_metadata.offset}")

    def on_error(excp):
        print(f"[Error] Ошибка доставки сообщения: {excp}")

    for _, row in df.iterrows():
        # Ключ партиционирования гарантирует порядок обработки для одного пациента/текста
        routing_key = hashlib.md5(str(row["record_id"]).encode("utf-8")).hexdigest()[:8]
        message = {
            "record_id": int(row["record_id"]),
            "text": str(row["raw_text"]),
            "status": str(row["raw_status"]),
            "timestamp": time.time()
        }
        producer.send(TOPIC_NAME, key=routing_key, value=message).add_callback(on_success).add_errback(on_error)

    producer.flush()
    producer.close()
    print(f"[Producer] Успешно отправлено {len(df)} сообщений в топик '{TOPIC_NAME}'.")

if __name__ == "__main__":
    stream_from_db(limit=20)
