# src/feature_store/online_store.py
import os
import json
import redis
import pandas as pd
from typing import Optional, Dict, Any
from sqlalchemy import create_engine, text

class FeatureStoreClient:
    """Python API для работы с Offline (PostgreSQL) и Online (Redis) Feature Store."""

    def __init__(
        self,
        pg_url: Optional[str] = None,
        redis_host: Optional[str] = None,
        redis_port: int = 6379,
        ttl_seconds: int = 86400
    ):
        self.pg_url = pg_url or os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg2://postgres:postgres@localhost:5432/mental_health_db"
        )
        self.redis_host = redis_host or os.getenv("REDIS_HOST", "localhost")
        self.redis_port = int(os.getenv("REDIS_PORT", redis_port))
        self.ttl = ttl_seconds

        self.engine = create_engine(self.pg_url)
        self.redis_client = redis.Redis(
            host=self.redis_host,
            port=self.redis_port,
            db=0,
            decode_responses=True
        )

    def materialize_to_online(self, limit: int = 5000) -> int:
        """Материализация признаков из Offline Store (PostgreSQL) в Online Store (Redis)."""
        query = text("""
            SELECT 
                f.record_id,
                c.text_hash,
                f.char_count,
                f.word_count,
                f.avg_word_length,
                f.sentence_count,
                f.first_person_pronoun_ratio,
                f.negation_count,
                f.exclamation_question_count,
                f.uppercase_ratio,
                COALESCE(e.distress_density, 0.0) AS distress_density
            FROM features_layer.mental_health_features f
            JOIN cleaned_layer.mental_health_cleaned c ON f.record_id = c.record_id
            LEFT JOIN enriched_layer.mental_health_enriched e ON f.record_id = e.record_id
            LIMIT :limit
        """)
        df = pd.read_sql(query, self.engine, params={"limit": limit})

        pipe = self.redis_client.pipeline()
        for _, row in df.iterrows():
            key = f"features:hash:{row['text_hash']}"
            payload = row.drop(labels=["text_hash"]).to_dict()
            pipe.setex(key, self.ttl, json.dumps(payload))
        pipe.execute()

        print(f"[Feature Store] Материализовано записей в Redis: {len(df)}")
        return len(df)

    def get_online_features(self, text_hash: str) -> Optional[Dict[str, Any]]:
        """Чтение вектора признаков из Online Feature Store (Redis) за O(1)."""
        raw = self.redis_client.get(f"features:hash:{text_hash}")
        return json.loads(raw) if raw else None

    def set_online_features(self, text_hash: str, features: Dict[str, Any]) -> None:
        """Кэширование вычисленных онлайн-признаков в Redis."""
        self.redis_client.setex(
            f"features:hash:{text_hash}",
            self.ttl,
            json.dumps(features)
        )


if __name__ == "__main__":
    fs = FeatureStoreClient()
    count = fs.materialize_to_online(limit=1000)
    print(f"Проверка выполнена: в Redis загружено {count} векторов признаков.")
