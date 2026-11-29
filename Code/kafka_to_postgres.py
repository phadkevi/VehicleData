import argparse
import json
import logging
import math
import os
import sys
from datetime import datetime

import psycopg
from kafka import KafkaConsumer, TopicPartition
from kafka.errors import KafkaError
from kafka.structs import OffsetAndMetadata
from psycopg.types.json import Jsonb


CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS vehicle_telemetry (
    source_topic TEXT NOT NULL,
    source_partition INTEGER NOT NULL,
    source_offset BIGINT NOT NULL,
    device_id TEXT NOT NULL,
    event_time TIMESTAMPTZ NOT NULL,
    rpm DOUBLE PRECISION NOT NULL,
    temp_c DOUBLE PRECISION NOT NULL,
    vibration DOUBLE PRECISION NOT NULL,
    status TEXT NOT NULL,
    payload JSONB NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (source_topic, source_partition, source_offset)
)
"""

INSERT_EVENT = """
INSERT INTO vehicle_telemetry (
    source_topic,
    source_partition,
    source_offset,
    device_id,
    event_time,
    rpm,
    temp_c,
    vibration,
    status,
    payload
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (source_topic, source_partition, source_offset) DO NOTHING
"""

CREATE_INGESTED_AT_INDEX = """
CREATE INDEX IF NOT EXISTS vehicle_telemetry_ingested_at_idx
ON vehicle_telemetry (ingested_at DESC)
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Consume vehicle telemetry from Kafka and store it in PostgreSQL."
    )
    parser.add_argument(
        "--bootstrap-servers",
        default=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
    )
    parser.add_argument(
        "--topic", default=os.getenv("KAFKA_TOPIC", "VehicleTelemetry")
    )
    parser.add_argument(
        "--group-id",
        default=os.getenv("KAFKA_CONSUMER_GROUP", "vehicle-telemetry-postgres"),
    )
    parser.add_argument(
        "--postgres-host", default=os.getenv("POSTGRES_HOST", "localhost")
    )
    parser.add_argument(
        "--postgres-port",
        type=int,
        default=os.getenv("POSTGRES_PORT", "5432"),
    )
    parser.add_argument(
        "--database", default=os.getenv("POSTGRES_DB", "vehicledata")
    )
    parser.add_argument("--user", default=os.getenv("POSTGRES_USER", "vehicledata"))
    args = parser.parse_args()
    if not 1 <= args.postgres_port <= 65535:
        parser.error("--postgres-port must be between 1 and 65535")
    return args


def require_text(event: dict[str, object], field: str) -> str:
    value = event.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def require_number(metrics: dict[str, object], field: str) -> float:
    value = metrics.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"metrics.{field} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"metrics.{field} must be finite")
    return number


def parse_event(payload: bytes) -> tuple[str, datetime, float, float, float, str, dict[str, object]]:
    try:
        event = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"payload is not valid JSON: {error}") from error

    if not isinstance(event, dict):
        raise ValueError("payload must be a JSON object")

    device_id = require_text(event, "device_id")
    status = require_text(event, "status")
    event_time_value = event.get("event_time")
    if not isinstance(event_time_value, str):
        raise ValueError("event_time must be an ISO 8601 timestamp string")
    try:
        event_time = datetime.fromisoformat(event_time_value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"event_time is not a valid ISO 8601 timestamp: {error}") from error
    if event_time.utcoffset() is None:
        raise ValueError("event_time must include a timezone")

    metrics_value = event.get("metrics")
    if not isinstance(metrics_value, dict):
        raise ValueError("metrics must be a JSON object")

    return (
        device_id,
        event_time,
        require_number(metrics_value, "rpm"),
        require_number(metrics_value, "temp_c"),
        require_number(metrics_value, "vibration"),
        status,
        event,
    )


def ensure_table(connection: psycopg.Connection[object]) -> None:
    with connection.cursor() as cursor:
        cursor.execute(CREATE_TABLE)
        cursor.execute(CREATE_INGESTED_AT_INDEX)
    connection.commit()


def store_record(
    connection: psycopg.Connection[object], consumer: KafkaConsumer, record: object
) -> bool:
    device_id, event_time, rpm, temp_c, vibration, status, event = parse_event(
        record.value
    )
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                INSERT_EVENT,
                (
                    record.topic,
                    record.partition,
                    record.offset,
                    device_id,
                    event_time,
                    rpm,
                    temp_c,
                    vibration,
                    status,
                    Jsonb(event),
                ),
            )
            inserted = cursor.rowcount == 1

    partition = TopicPartition(record.topic, record.partition)
    consumer.commit(
        offsets={partition: OffsetAndMetadata(record.offset + 1, "", -1)}
    )
    return inserted


def run_consumer(args: argparse.Namespace) -> int:
    connection = None
    consumer = None
    try:
        connection = psycopg.connect(
            host=args.postgres_host,
            port=args.postgres_port,
            dbname=args.database,
            user=args.user,
            password=os.getenv("POSTGRES_PASSWORD", "vehicledata-local"),
        )
        ensure_table(connection)

        consumer = KafkaConsumer(
            args.topic,
            bootstrap_servers=args.bootstrap_servers,
            group_id=args.group_id,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
            max_poll_records=1,
        )
        logging.info(
            "Consuming Kafka topic %s into PostgreSQL database %s",
            args.topic,
            args.database,
        )

        while True:
            batches = consumer.poll(timeout_ms=1000, max_records=1)
            for records in batches.values():
                for record in records:
                    try:
                        inserted = store_record(connection, consumer, record)
                    except (KafkaError, psycopg.Error, ValueError) as error:
                        logging.error(
                            "Could not process Kafka record %s[%s]@%s: %s",
                            record.topic,
                            record.partition,
                            record.offset,
                            error,
                        )
                        return 1

                    action = "Inserted" if inserted else "Skipped duplicate"
                    logging.info(
                        "%s %s[%s]@%s for device %s",
                        action,
                        record.topic,
                        record.partition,
                        record.offset,
                        record.key.decode("utf-8") if record.key else "unknown",
                    )
    except KeyboardInterrupt:
        logging.info("Stopping Kafka-to-PostgreSQL consumer")
        return 0
    except (KafkaError, OSError, psycopg.Error) as error:
        logging.error("Kafka-to-PostgreSQL consumer stopped: %s", error)
        return 1
    finally:
        if consumer is not None:
            consumer.close()
        if connection is not None:
            connection.close()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    return run_consumer(parse_args())


if __name__ == "__main__":
    sys.exit(main())