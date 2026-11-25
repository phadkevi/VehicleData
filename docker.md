# Local MQTT, Redpanda, and MinIO stack

This Compose stack runs Eclipse Mosquitto as the MQTT broker, Redpanda as a single-node Kafka-compatible broker, and MinIO for S3-compatible object storage.

## Start

From this project directory, run:

```sh
docker compose up -d
```

If `docker compose` is unavailable, install or enable the Docker Compose v2 plugin in Docker Desktop, then retry.

## Endpoints

- MQTT from this computer: `localhost:1883`
- Kafka-compatible clients on this computer: `localhost:9092`
- Kafka-compatible clients in another Compose container: `redpanda:29092`
- Redpanda Admin API: `localhost:9644`
- MinIO S3 API: `http://localhost:9000`
- MinIO Console: `http://localhost:9001`

Mosquitto allows anonymous connections for local development only. Add authentication and access controls before exposing it outside a trusted local environment.

MinIO's development-only default login is `minioadmin` / `minioadmin123`. To override it, create a `.env` file in the project directory with `MINIO_ROOT_USER` and `MINIO_ROOT_PASSWORD`; `.env` is ignored by Git. Do not use the development defaults outside a local environment.

## Publish vehicle telemetry

Start only the MQTT broker:

```sh
docker compose up -d mosquitto
```

Install the Python dependency in the project environment and publish 10 JSON events to `VehicleTelemetry` at one-second intervals:

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python Code/vehicle_telemetry_emulator.py --interval 1 --count 10
```

Use `--count 0` to publish continuously until interrupted with Ctrl+C. The broker host, port, topic, and device ID can be changed with `--host`, `--port`, `--topic`, and `--device-id`.

## Forward MQTT messages to Kafka

Start the MQTT and Kafka-compatible brokers:

```sh
docker compose up -d mosquitto redpanda
```

Choose one forwarder and run it in a separate terminal from the telemetry emulator. Do not run both forwarders simultaneously, because they publish to the same Kafka topic.

### Python bridge

Install the requirements if needed, then start the bridge:

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python Code/mqtt_to_kafka.py
```

The bridge subscribes to MQTT topic `VehicleTelemetry`, preserves the JSON payload, and writes it to Kafka topic `VehicleTelemetry`. It uses QoS 1 and manual MQTT acknowledgements, acknowledging only after Kafka confirms delivery. Configure endpoints or topics with `--mqtt-host`, `--mqtt-port`, `--mqtt-topic`, `--kafka-bootstrap-servers`, and `--kafka-topic`.

### Vector agent

Start the optional Vector profile:

```sh
docker compose --profile vector up -d vector-forwarder
```

Vector uses `docker/vector/vehicle-telemetry.yaml` to parse the MQTT JSON and send it to the Kafka-compatible Redpanda broker. View its logs with:

```sh
docker compose logs -f vector-forwarder
```

Vector's MQTT source is beta and best-effort; it does not acknowledge messages to the MQTT broker. Choose the Python bridge when source acknowledgements matter. Neither mode provides end-to-end exactly-once delivery, so downstream consumers should tolerate duplicates.

Read Kafka records with:

```sh
docker compose exec redpanda rpk topic consume VehicleTelemetry
```

## Stop

```sh
docker compose down
```

The named volumes retain broker data. To remove the containers and their stored data, use `docker compose down -v`.