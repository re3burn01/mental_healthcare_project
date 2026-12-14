# Для запуска:
# docker compose -f deployment/docker-compose.yml run --rm -v "${PWD}/tests:/app/tests" -e API_URL=http://api:8000/api/v1/predict api python -c "import tests.load_test as lt; lt.API_URL='http://api:8000/api/v1/predict'; lt.run_load_test(500, 20)"
# tests/load_test.py
import time
import random
import httpx
import numpy as np
from concurrent.futures import ThreadPoolExecutor, as_completed

API_URL = "http://localhost:8000/api/v1/predict"

SAMPLE_TEXTS = [
    "I feel completely depressed and anxious every day, I cannot sleep anymore and feel empty.",
    "Had a wonderful morning walk, drank coffee and finished my work tasks on time.",
    "Lately I have been having panic attacks and feel hopeless about my future.",
    "Going to the grocery store to buy apples, milk and bread for dinner tonight.",
    "I am exhausted, stressed and cannot stop crying for the past two weeks."
]

def send_request(req_id: int) -> tuple[int, float, str]:
    payload = {
        "request_id": f"load-{req_id}",
        "text": random.choice(SAMPLE_TEXTS)
    }
    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(API_URL, json=payload)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            source = resp.json().get("feature_source", "unknown") if resp.status_code == 200 else "error"
            return resp.status_code, elapsed_ms, source
    except Exception:
        return 500, (time.perf_counter() - t0) * 1000, "exception"

def run_load_test(total_requests: int = 500, concurrency: int = 20):
    print(f"Запуск нагрузочного теста: {total_requests} запросов в {concurrency} параллельных потоков...")
    latencies = []
    statuses = []
    sources = []

    t_start_all = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(send_request, i) for i in range(total_requests)]
        for future in as_completed(futures):
            code, lat, src = future.result()
            statuses.append(code)
            latencies.append(lat)
            sources.append(src)

    total_time = time.perf_counter() - t_start_all
    rps = total_requests / total_time
    success_rate = (statuses.count(200) / total_requests) * 100
    cache_hits = (sources.count("redis_cache") / total_requests) * 100

    print("\n" + "=" * 55)
    print("РЕЗУЛЬТАТЫ НАГРУЗОЧНОГО ТЕСТИРОВАНИЯ (FASTAPI + REDIS)")
    print("=" * 55)
    print(f"Всего запросов:            {total_requests}")
    print(f"Успешных ответов (200 OK): {success_rate:.1f}% ({statuses.count(200)}/{total_requests})")
    print(f"Пропускная способность:    {rps:.1f} RPS (цель >= 50 RPS)")
    print(f"Cache Hit Rate (Redis):    {cache_hits:.1f}%")
    print(f"Latency Mean (среднее):    {np.mean(latencies):.2f} ms")
    print(f"Latency p50 (медиана):     {np.percentile(latencies, 50):.2f} ms")
    print(f"Latency p95 (95-й перц.):  {np.percentile(latencies, 95):.2f} ms (SLA < 300 ms)")
    print(f"Latency p99 (99-й перц.):  {np.percentile(latencies, 99):.2f} ms")
    print("=" * 55)

if __name__ == "__main__":
    run_load_test(total_requests=500, concurrency=20)
