import json
from pathlib import Path
from locust import HttpUser, LoadTestShape, between, events, task

REPORT_PATH = Path("artifacts/locust_sla_report.json")
MAX_ERROR_RATE_PERCENT = 1.0
MAX_P95_RESPONSE_MS = 500.0


class StepLoadShape(LoadTestShape):
    """계단식 부하 모델: 10s(10유저) -> 20s(25유저) -> 30s(40유저) 종료"""
    stages = [
        {"duration": 10, "users": 10, "spawn_rate": 5},
        {"duration": 20, "users": 25, "spawn_rate": 5},
        {"duration": 30, "users": 40, "spawn_rate": 10},
    ]

    def tick(self):
        run_time = self.get_run_time()
        for stage in self.stages:
            if run_time < stage["duration"]:
                return (stage["users"], stage["spawn_rate"])
        return None


class QualityGateUser(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self):
        res = self.client.post(
            "/api/auth/login",
            json={"email": "qa@qualitygate.io", "password": "qa1234"},
            name="/api/auth/login",
        )
        if res.status_code == 200:
            self.token = res.json().get("access_token")
        else:
            self.token = None

    @task(5)
    def browse_products(self):
        self.client.get("/api/products", name="/api/products")

    @task(2)
    def check_health(self):
        self.client.get("/api/health", name="/api/health")

    @task(1)
    def view_my_orders(self):
        if self.token:
            self.client.get(
                "/api/orders/me",
                headers={"Authorization": f"Bearer {self.token}"},
                name="/api/orders/me",
            )


@events.quitting.add_listener
def evaluate_sla_gate(environment, **kwargs):
    stats = environment.stats.total
    total_requests = stats.num_requests
    total_failures = stats.num_failures
    error_rate = round((total_failures / total_requests) * 100, 2) if total_requests > 0 else 0.0
    p95_ms = round(stats.get_response_time_percentile(0.95) or 0.0, 2)
    avg_ms = round(stats.avg_response_time or 0.0, 2)

    passed = (error_rate <= MAX_ERROR_RATE_PERCENT) and (p95_ms <= MAX_P95_RESPONSE_MS)

    report = {
        "total_requests": total_requests,
        "total_failures": total_failures,
        "error_rate_percent": error_rate,
        "avg_response_ms": avg_ms,
        "p95_response_ms": p95_ms,
        "sla_threshold": {
            "max_error_rate_percent": MAX_ERROR_RATE_PERCENT,
            "max_p95_response_ms": MAX_P95_RESPONSE_MS,
        },
        "status": "PASS" if passed else "FAIL",
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if not passed:
        environment.process_exit_code = 1
