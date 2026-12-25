from __future__ import annotations

import random
import sqlite3
from pathlib import Path

DB_PATH = Path("data/quality_warehouse.db")


def seed(db_path: Path = DB_PATH) -> int:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    rng = random.Random(42)
    modules = ["perception_fusion", "can_gateway", "ota_updater", "planner_core", "telemetry_ingest"]
    severities = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]

    rows = []
    for i in range(1, 201):
        mod = rng.choice(modules)
        # Inject realistic anomalies into perception_fusion and can_gateway
        if mod == "perception_fusion" and i % 4 == 0:
            latency = round(rng.uniform(115.0, 240.0), 2)
            sev = "CRITICAL"
            defect = "ERR_SENSOR_SYNC_TIMEOUT"
        elif mod == "can_gateway" and i % 5 == 0:
            latency = None  # injected null anomaly
            sev = "HIGH"
            defect = None
        else:
            latency = round(rng.uniform(12.0, 68.0), 2)
            sev = rng.choices(severities, weights=[50, 35, 12, 3])[0]
            defect = f"DEF-{1000 + (i % 15)}" if sev in {"HIGH", "CRITICAL"} else "OK"
        rows.append((i, mod, sev, latency, defect, f"2026-12-{(i % 20) + 1:02d}T10:00:00Z"))

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE quality_telemetry (
                id INTEGER PRIMARY KEY,
                module TEXT NOT NULL,
                severity TEXT NOT NULL,
                sensor_latency_ms REAL,
                defect_code TEXT,
                recorded_at TEXT NOT NULL
            )
            """
        )
        conn.executemany(
            "INSERT INTO quality_telemetry VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
        conn.commit()
    return len(rows)


if __name__ == "__main__":
    n = seed()
    print(f"Seeded {n} telemetry records into {DB_PATH}")
