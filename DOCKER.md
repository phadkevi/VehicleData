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

## Stop

```sh
docker compose down
```

The named volumes retain broker data. To remove the containers and their stored data, use `docker compose down -v`.