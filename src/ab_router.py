# src/ab_router.py
import hashlib
from typing import Literal, Dict, Any

class ABRouter:
    """
    Детерминированный маршрутизатор трафика для A/B- и A/A-тестирования моделей.
    Обеспечивает консистентное попадание одного пациента в одну и ту же ветку.
    """

    def __init__(self, salt: str = "mental_health_ab_2026", traffic_split_b: int = 50, aa_mode: bool = False):
        if not 0 <= traffic_split_b <= 100:
            raise ValueError("Доля трафика для группы B должна быть от 0 до 100")
        self.salt = salt
        self.traffic_split_b = traffic_split_b
        self.aa_mode = aa_mode

    def get_bucket(self, patient_id: str) -> int:
        """Вычисление детерминированного бакета [0..99] по MD5-хешу patient_id с солью."""
        raw_str = f"{patient_id}:{self.salt}".encode("utf-8")
        digest = hashlib.md5(raw_str).hexdigest()
        return int(digest, 16) % 100

    def assign_group(self, patient_id: str) -> Dict[str, Any]:
        """Распределение пациента в группу A (Control) или B (Treatment)."""
        bucket = self.get_bucket(patient_id)
        group: Literal["A", "B"] = "B" if bucket < self.traffic_split_b else "A"

        # В режиме A/A-теста обе группы обслуживаются базовой моделью v1.0 для проверки SRM
        if self.aa_mode:
            assigned_model = "v1.0-baseline-logreg"
            mode = "A/A_validation"
        else:
            assigned_model = "v2.0-calibrated-svm" if group == "B" else "v1.0-baseline-logreg"
            mode = "A/B_experiment"

        return {
            "patient_id": patient_id,
            "bucket": bucket,
            "group": group,
            "assigned_model": assigned_model,
            "experiment_mode": mode
        }

if __name__ == "__main__":
    # Пример проверки равномерности сплитования (SRM check) на 10 000 виртуальных пациентов
    router = ABRouter(salt="mh_prod_v1", traffic_split_b=50, aa_mode=False)
    counts = {"A": 0, "B": 0}

    for i in range(10000):
        res = router.assign_group(f"patient_{i}")
        counts[res["group"]] += 1

    print(f"Проверка распределения на 10 000 пациентов: A = {counts['A']} ({counts['A']/100:.1f}%), B = {counts['B']} ({counts['B']/100:.1f}%)")
    print("Пример маршрутизации одного пациента:", router.assign_group("patient_42"))
    print("Повторный запрос того же пациента:   ", router.assign_group("patient_42"))
