import argparse
import json
import logging
import sys

import paho.mqtt.client as mqtt
from kafka import KafkaProducer
from kafka.errors import KafkaError


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Forward JSON messages from MQTT to a Kafka topic."
    )
    parser.add_argument("--mqtt-host", default="localhost")
    parser.add_argument("--mqtt-port", type=int, default=1883)
    parser.add_argument("--mqtt-topic", default="VehicleTelemetry")
    parser.add_argument("--mqtt-client-id", default="vehicledata-mqtt-kafka-bridge")
    parser.add_argument("--kafka-bootstrap-servers", default="localhost:9092")
    parser.add_argument("--kafka-topic", default="VehicleTelemetry")
    parser.add_argument("--delivery-timeout", type=float, default=10.0)
    args = parser.parse_args()

    if not 1 <= args.mqtt_port <= 65535:
        parser.error("--mqtt-port must be between 1 and 65535")
    if args.delivery_timeout <= 0:
        parser.error("--delivery-timeout must be greater than zero")

    return args


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    args = parse_args()
    state = {"failed": False}

    try:
        producer = KafkaProducer(
            bootstrap_servers=args.kafka_bootstrap_servers,
            acks="all",
            retries=5,
            max_in_flight_requests_per_connection=1,
            request_timeout_ms=int(args.delivery_timeout * 1000),
        )
    except KafkaError as error:
        logging.error("Could not create Kafka producer: %s", error)
        return 1

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=args.mqtt_client_id,
        clean_session=False,
        manual_ack=True,
    )

    def acknowledge(message: mqtt.MQTTMessage) -> bool:
        if message.qos == 0:
            return True
        result = client.ack(message.mid, message.qos)
        if result != mqtt.MQTT_ERR_SUCCESS:
            logging.error("Could not acknowledge MQTT message %s", message.mid)
            state["failed"] = True
            client.disconnect()
            return False
        return True

    def on_connect(
        mqtt_client: mqtt.Client,
        userdata: object,
        flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        properties: mqtt.Properties | None,
    ) -> None:
        if reason_code.is_failure:
            logging.error("MQTT connection rejected: %s", reason_code)
            return

        result, _ = mqtt_client.subscribe(args.mqtt_topic, qos=1)
        if result != mqtt.MQTT_ERR_SUCCESS:
            logging.error("Could not subscribe to MQTT topic %s", args.mqtt_topic)
            state["failed"] = True
            mqtt_client.disconnect()
            return
        logging.info("Subscribed to MQTT topic %s", args.mqtt_topic)

    def on_message(
        mqtt_client: mqtt.Client,
        userdata: object,
        message: mqtt.MQTTMessage,
    ) -> None:
        try:
            event = json.loads(message.payload)
            if not isinstance(event, dict):
                raise ValueError("MQTT payload must be a JSON object")
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            logging.error("Discarding invalid JSON on %s: %s", message.topic, error)
            acknowledge(message)
            return

        device_id = event.get("device_id")
        key = str(device_id).encode("utf-8") if device_id is not None else None

        try:
            record = producer.send(
                args.kafka_topic,
                key=key,
                value=message.payload,
            )
            metadata = record.get(timeout=args.delivery_timeout)
        except (KafkaError, TimeoutError) as error:
            logging.error("Kafka delivery failed; leaving MQTT message unacknowledged: %s", error)
            state["failed"] = True
            mqtt_client.disconnect()
            return

        logging.info(
            "Forwarded MQTT topic %s to Kafka topic %s partition %s offset %s",
            message.topic,
            metadata.topic,
            metadata.partition,
            metadata.offset,
        )
        acknowledge(message)

    client.on_connect = on_connect
    client.on_message = on_message

    exit_code = 0
    try:
        client.connect(args.mqtt_host, args.mqtt_port, keepalive=60)
        client.loop_forever(retry_first_connection=True)
    except (KafkaError, OSError, TimeoutError) as error:
        logging.error("MQTT-to-Kafka bridge stopped: %s", error)
        exit_code = 1
    except KeyboardInterrupt:
        logging.info("Stopping MQTT-to-Kafka bridge")
    finally:
        client.disconnect()
        producer.flush(timeout=args.delivery_timeout)
        producer.close()

    return 1 if state["failed"] else exit_code


if __name__ == "__main__":
    sys.exit(main())