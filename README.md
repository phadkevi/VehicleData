# VehicleData

VehicleData contains a CSV data notebook and a local MQTT telemetry emulator. Docker Compose can also run Redpanda and MinIO for Kafka-compatible messaging and S3-compatible object storage.

See [architecture.md](architecture.md) for the live telemetry pipeline and CSV import path.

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

## Pipeline monitor

Run the local read-only dashboard after PostgreSQL is available:

```sh
python Code/monitor_dashboard.py
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). It refreshes every five seconds and shows the database connection, recent committed telemetry, minute-level activity, and the estimated size of the CSV observation table. Use the vehicle and trip filters to inspect imported CSV rows. The dashboard binds to loopback only; PostgreSQL connection settings use the same `POSTGRES_*` environment variables as the other utilities.

## CSV data model and import

`RawData/vehicle_data.csv` contains 5,000,000 records and 35 columns. The loader stores one source record per row in `vehicle_observations`. It assigns the CSV record a one-based `source_row_number` primary key because the file has no explicit row ID and a natural key has not been established. The table keeps vehicle/trip IDs and relative `timestamp_ms` separately; `timestamp_ms` is not interpreted as a Unix timestamp.

Measurements and matched coordinates use nullable numeric columns. `vehicle_id`, `trip_id`, sample time, and raw GPS coordinates are required. The mixed `Speed Limit[km/h]` field is stored as `speed_limit_label` text because it contains both numbers and range labels such as `40-48`. `Intersection` and `Bus Stops` become nullable booleans. Semicolon-delimited `Focus Points` values become a `TEXT[]`; the observed `nan;` sentinel maps to `NULL`.

Start PostgreSQL and load the default CSV path with the streaming `COPY` utility:

```sh
docker compose up -d postgres
python Code/load_vehicle_csv_to_postgres.py
```

The utility creates `vehicle_observations` and an index on `(vehicle_id, trip_id, timestamp_ms)`. It refuses to append into a non-empty table. To reload it, pass `--replace`; truncation and the new load happen in one transaction, so a failed load rolls back the replacement. The CSV path can be supplied as the first argument.

Query a vehicle trip after loading:

```sh
docker compose exec -T postgres psql -U vehicledata -d vehicledata -c "SELECT timestamp_ms, vehicle_speed_kmh, engine_rpm, latitude_deg, longitude_deg FROM vehicle_observations WHERE vehicle_id = 402 AND trip_id = 738 ORDER BY timestamp_ms LIMIT 25;"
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

## Kafka to PostgreSQL ingestion

The host-run consumer in `Code/kafka_to_postgres.py` reads the `VehicleTelemetry` topic and stores events in PostgreSQL. Start Redpanda and PostgreSQL if they are not already running:

```sh
docker compose up -d redpanda postgres
```

Start the consumer in its own terminal after starting one MQTT-to-Kafka forwarder:

```sh
python Code/kafka_to_postgres.py
```

The consumer creates the `vehicle_telemetry` table at startup. It stores the device ID, event timestamp, RPM, temperature, vibration, status, and original JSON payload. Kafka topic, partition, and offset form the row's unique source key. A database transaction commits before the Kafka offset, so a replay after a crash is safe and duplicate source records are ignored.

Connection settings can be overridden with `KAFKA_BOOTSTRAP_SERVERS`, `KAFKA_TOPIC`, `KAFKA_CONSUMER_GROUP`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD`. Defaults match the local Compose services. A new consumer group starts from the earliest retained Kafka record; subsequent runs resume from its committed offset.

Inspect stored events with:

```sh
docker compose exec -T postgres psql -U vehicledata -d vehicledata -c "SELECT device_id, event_time, rpm, temp_c, vibration, status FROM vehicle_telemetry ORDER BY ingested_at DESC LIMIT 10;"
```

If an event is invalid or PostgreSQL/Kafka processing fails, the consumer logs the failing record and exits without committing that record's offset. Resolve the cause and decide how to handle a poison record before restarting; the same consumer group will encounter it again.

To inspect messages from another terminal while the broker is running:

```sh
docker compose exec mosquitto mosquitto_sub -t VehicleTelemetry -v
```

Stop Docker services with:

```sh
docker compose down
```