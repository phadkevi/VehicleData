# VehicleData

VehicleData contains a CSV data notebook and a local MQTT telemetry emulator. Docker Compose can also run Redpanda and MinIO for Kafka-compatible messaging and S3-compatible object storage.

## Requirements

- Docker Desktop for Mac, running with Docker Compose v2
- Python 3.15 or compatible, with a project virtual environment

Check Docker Compose with:

```sh
docker compose version
```

## Docker services

| Service | Purpose | Local endpoint |
| --- | --- | --- |
| Mosquitto | MQTT broker | `localhost:1883` |
| Redpanda | Kafka-compatible broker | `localhost:9092` |
| Redpanda Admin API | Broker administration | `localhost:9644` |
| MinIO S3 API | Object storage | `http://localhost:9000` |
| MinIO Console | Object storage web UI | `http://localhost:9001` |

Start the MQTT broker needed by the emulator:

```sh
docker compose up -d mosquitto
```

The full stack can be started with `docker compose up -d`. In the current setup, that command may fail while pulling `quay.io/minio/minio:latest` with a registry `401 UNAUTHORIZED`; start Mosquitto by itself to use the emulator. See [DOCKER.md](DOCKER.md) for stack details and MinIO credential notes.

## Python telemetry emulator

Create and activate a virtual environment if you do not already have `.venv`, then install the dependency:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

With Mosquitto running, publish 10 events to the `VehicleTelemetry` topic at one-second intervals:

```sh
python Code/vehicle_telemetry_emulator.py --interval 1 --count 10
```

Each JSON event includes a device ID, UTC event timestamp, randomized RPM, temperature and vibration metrics, and `OPERATIONAL` status. The publisher uses MQTT QoS 1 and prints each event after broker acknowledgement.

Options include `--host`, `--port`, `--topic`, `--device-id`, `--interval`, and `--count`. Set `--count 0` to publish continuously until Ctrl+C.

To inspect messages from another terminal while the broker is running:

```sh
docker compose exec mosquitto mosquitto_sub -t VehicleTelemetry -v
```

Stop Docker services with:

```sh
docker compose down
```