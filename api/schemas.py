# api/schemas.py
from pydantic import BaseModel, Field, ConfigDict, field_validator
from typing import List, Optional

class PredictRequest(BaseModel):
    request_id: Optional[str] = Field(default=None, description="Уникальный ID запроса или пациента")
    text: str = Field(
        ...,
        min_length=10,
        max_length=10000,
        description="Текст анамнеза или жалоб пациента (от 10 до 10 000 символов)"
    )

    @field_validator("text")
    @classmethod
    def check_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Текст анамнеза не может состоять только из пробелов")
        return v

class PredictResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    request_id: Optional[str]
    risk_flag: int = Field(..., description="0 — норма, 1 — выявлен риск расстройства")
    probability: float = Field(..., description="Откалиброванная вероятность наличия расстройства [0.0, 1.0]")
    threshold: float = Field(..., description="Рабочий порог классификации (tau*)")
    confidence_level: str = Field(..., description="Уровень уверенности: low / medium / high")
    feature_source: str = Field(..., description="Источник признаков: redis_cache или computed_realtime")
    trigger_keywords: List[str] = Field(default_factory=list, description="Обнаруженные лексические маркеры риска")
    inference_time_ms: float = Field(..., description="Время обработки запроса в миллисекундах")
    model_version: str = Field(..., description="Версия развернутой модели")

class HealthResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    status: str
    model_loaded: bool
    model_version: str
    redis_connected: bool
