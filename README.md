# VehicleData

VehicleData contains a CSV data notebook and a local MQTT telemetry emulator. Docker Compose can also run Redpanda and MinIO for Kafka-compatible messaging and S3-compatible object storage.

See [architecture.md](architecture.md) for the MQTT-to-Kafka component diagram and the two selectable forwarding routes.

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
| PostgreSQL | Relational database | `localhost:5432` |
| MinIO S3 API | Object storage | `http://localhost:9000` |
| MinIO Console | Object storage web UI | `http://localhost:9001` |

Start PostgreSQL independently of the full stack:

```sh
docker compose up -d postgres
```

Connect with `psql` inside the container (default local credentials: database/user `vehicledata`, password `vehicledata-local`):

```sh
docker compose exec postgres psql -U vehicledata -d vehicledata
```

For a quick non-interactive check:

```sh
docker compose exec -T postgres psql -U vehicledata -d vehicledata -c "SELECT current_database(), version();"
```

Start the MQTT broker needed by the emulator:

```sh
docker compose up -d mosquitto
```

The full stack can be started with `docker compose up -d`. In the current setup, that command may fail while pulling `quay.io/minio/minio:latest` with a registry `401 UNAUTHORIZED`; start Mosquitto by itself to use the emulator. See [docker.md](docker.md) for stack details and MinIO credential notes.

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

## Forward MQTT to Kafka

Start the two brokers used by the forwarders:

```sh
docker compose up -d mosquitto redpanda
```

Choose one forwarding mode. Run it in one terminal and the telemetry emulator in another. Do not run both modes at the same time, or each MQTT event will be written to Kafka twice.

### Python bridge

```sh
python Code/mqtt_to_kafka.py
```

The bridge subscribes to MQTT topic `VehicleTelemetry` and writes each JSON payload to Kafka topic `VehicleTelemetry` at `localhost:9092`. It waits for Kafka's delivery result before acknowledging QoS 1 MQTT messages.

### Vector agent

```sh
docker compose --profile vector up -d vector-forwarder
```

Vector uses the configuration in `docker/vector/vehicle-telemetry.yaml` and connects to the broker services over the Compose network. Follow its logs with `docker compose logs -f vector-forwarder`.

Vector's MQTT source is currently beta and best-effort; it does not acknowledge messages back to MQTT. Use the Python bridge when that acknowledgement behavior matters. Both modes can produce duplicates if a message reaches Kafka but the forwarder stops before MQTT acknowledgement.

Consume Kafka records from another terminal:

```sh
docker compose exec redpanda rpk topic consume VehicleTelemetry
```

To inspect messages from another terminal while the broker is running:

```sh
docker compose exec mosquitto mosquitto_sub -t VehicleTelemetry -v
```

Stop Docker services with:

```sh
docker compose down
```