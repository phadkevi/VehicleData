import argparse
import json
import logging
import os
from collections.abc import Callable
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import psycopg
from psycopg.rows import dict_row


DASHBOARD_DIR = Path(__file__).parent / "dashboard"


def open_database() -> psycopg.Connection[dict[str, object]]:
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "vehicledata"),
        user=os.getenv("POSTGRES_USER", "vehicledata"),
        password=os.getenv("POSTGRES_PASSWORD", "vehicledata-local"),
        connect_timeout=3,
        row_factory=dict_row,
    )


def relation_estimate(
    connection: psycopg.Connection[dict[str, object]], table_name: str
) -> int | None:
    row = connection.execute(
        """
        SELECT GREATEST(COALESCE(c.reltuples, 0), COALESCE(s.n_live_tup, 0))::BIGINT AS rows
        FROM pg_class AS c
        LEFT JOIN pg_stat_user_tables AS s ON s.relid = c.oid
        WHERE c.oid = to_regclass(%s)
        """,
        (table_name,),
    ).fetchone()
    if row is None:
        return None
    return max(0, row["rows"])


def get_overview() -> dict[str, object]:
    with open_database() as connection:
        telemetry_estimate = relation_estimate(connection, "vehicle_telemetry")
        observation_estimate = relation_estimate(connection, "vehicle_observations")

        recent_events: list[dict[str, object]] = []
        minute_activity: list[dict[str, object]] = []
        if telemetry_estimate is not None:
            recent_events = connection.execute(
                """
                SELECT device_id, event_time, rpm, temp_c, vibration, status,
                       ingested_at, source_topic, source_partition, source_offset
                FROM vehicle_telemetry
                ORDER BY ingested_at DESC
                LIMIT 20
                """
            ).fetchall()
            minute_activity = connection.execute(
                """
                SELECT date_trunc('minute', ingested_at) AS bucket, COUNT(*) AS events
                FROM vehicle_telemetry
                WHERE ingested_at >= CURRENT_TIMESTAMP - INTERVAL '60 minutes'
                GROUP BY 1
                ORDER BY 1
                """
            ).fetchall()

        return {
            "database": "connected",
            "telemetry": {
                "available": telemetry_estimate is not None,
                "estimated_rows": telemetry_estimate,
                "recent_events": recent_events,
                "minute_activity": minute_activity,
            },
            "observations": {
                "available": observation_estimate is not None,
                "estimated_rows": observation_estimate,
            },
            "checked_at": datetime.now().astimezone(),
        }


def get_observations(query: dict[str, list[str]]) -> dict[str, object]:
    vehicle_value = query.get("vehicle_id", [""])[0].strip()
    trip_value = query.get("trip_id", [""])[0].strip()
    try:
        vehicle_id = int(vehicle_value) if vehicle_value else None
        trip_id = int(trip_value) if trip_value else None
    except ValueError as error:
        raise ValueError("vehicle_id and trip_id must be whole numbers") from error

    try:
        limit = int(query.get("limit", ["30"])[0])
    except ValueError as error:
        raise ValueError("limit must be a whole number") from error
    limit = min(max(limit, 1), 100)

    conditions: list[str] = []
    parameters: list[object] = []
    if vehicle_id is not None:
        conditions.append("vehicle_id = %s")
        parameters.append(vehicle_id)
    if trip_id is not None:
        conditions.append("trip_id = %s")
        parameters.append(trip_id)
    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    order_by = "timestamp_ms DESC" if conditions else "source_row_number DESC"
    parameters.append(limit)

    with open_database() as connection:
        available = relation_estimate(connection, "vehicle_observations") is not None
        if not available:
            return {"available": False, "rows": []}
        rows = connection.execute(
            f"""
            SELECT source_row_number, vehicle_id, trip_id, timestamp_ms,
                   vehicle_speed_kmh, engine_rpm, latitude_deg, longitude_deg,
                   speed_limit_label, focus_point_types
            FROM vehicle_observations
            {where_clause}
            ORDER BY {order_by}
            LIMIT %s
            """,
            parameters,
        ).fetchall()
        return {"available": True, "rows": rows}


def json_default(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"Cannot JSON-serialize {type(value).__name__}")


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "VehicleDataMonitor/1.0"

    def send_bytes(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload, default=json_default).encode("utf-8")
        self.send_bytes(status, "application/json; charset=utf-8", body)

    def do_GET(self) -> None:
        request = urlsplit(self.path)
        if request.path == "/":
            self.send_static("index.html", "text/html; charset=utf-8")
            return
        if request.path == "/styles.css":
            self.send_static("styles.css", "text/css; charset=utf-8")
            return
        if request.path == "/dashboard.js":
            self.send_static("dashboard.js", "text/javascript; charset=utf-8")
            return
        if request.path == "/api/overview":
            self.handle_api(get_overview)
            return
        if request.path == "/api/observations":
            self.handle_api(lambda: get_observations(parse_qs(request.query)))
            return
        self.send_json(404, {"error": "Not found"})

    def send_static(self, filename: str, content_type: str) -> None:
        try:
            body = (DASHBOARD_DIR / filename).read_bytes()
        except OSError:
            self.send_json(404, {"error": "Dashboard asset not found"})
            return
        self.send_bytes(200, content_type, body)

    def handle_api(self, action: Callable[[], dict[str, object]]) -> None:
        try:
            self.send_json(200, action())
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
        except psycopg.Error as error:
            logging.error("Dashboard database query failed: %s", error)
            self.send_json(503, {"error": "Database unavailable; check PostgreSQL"})

    def log_message(self, format_string: str, *args: object) -> None:
        logging.info("%s - %s", self.address_string(), format_string % args)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve the local VehicleData monitor.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("dashboard host must be a loopback address")
    return args


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args()
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    server.daemon_threads = True
    logging.info("VehicleData monitor available at http://%s:%s", args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info("Stopping VehicleData monitor")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()