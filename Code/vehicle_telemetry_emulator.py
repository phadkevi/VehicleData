import argparse
import itertools
import json
import random
import sys
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt


def build_event(device_id: str) -> dict[str, object]:
    return {
        "device_id": device_id,
        "event_time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "metrics": {
            "rpm": round(random.uniform(800.0, 2500.0), 1),
            "temp_c": round(random.uniform(65.0, 95.0), 1),
            "vibration": round(random.uniform(0.01, 0.25), 2),
        },
        "status": "OPERATIONAL",
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Publish simulated vehicle telemetry as JSON over MQTT."
    )
    parser.add_argument("--host", default="localhost", help="MQTT broker host")
    parser.add_argument("--port", type=int, default=1883, help="MQTT broker port")
    parser.add_argument(
        "--topic", default="VehicleTelemetry", help="MQTT topic to publish to"
    )
    parser.add_argument("--device-id", default="SN-9042", help="Vehicle device ID")
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="Seconds between events; must be greater than zero",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=10,
        help="Number of events to send; use 0 to publish until interrupted",
    )
    args = parser.parse_args()

    if args.port < 1 or args.port > 65535:
        parser.error("--port must be between 1 and 65535")
    if args.interval <= 0:
        parser.error("--interval must be greater than zero")
    if args.count < 0:
        parser.error("--count cannot be negative")

    return args


def publish_events(args: argparse.Namespace) -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect(args.host, args.port, keepalive=60)
    client.loop_start()

    try:
        for sequence in itertools.count(1):
            if args.count and sequence > args.count:
                break

            event = build_event(args.device_id)
            payload = json.dumps(event, separators=(",", ":"))
            result = client.publish(args.topic, payload, qos=1)
            if result.rc != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError(mqtt.error_string(result.rc))

            result.wait_for_publish(timeout=10)
            if not result.is_published():
                raise TimeoutError("Timed out waiting for the MQTT broker to acknowledge an event")

            print(f"Published to {args.topic}: {json.dumps(event)}", flush=True)
            if args.count == 0 or sequence < args.count:
                time.sleep(args.interval)
    finally:
        client.disconnect()
        client.loop_stop()


def main() -> int:
    args = parse_args()
    try:
        publish_events(args)
    except (OSError, RuntimeError, TimeoutError) as error:
        print(f"MQTT publish failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nTelemetry publishing stopped.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())