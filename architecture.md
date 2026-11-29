architecture-beta
    group python_apps(cloud)[Python applications on host]
    service emulator(server)[Vehicle telemetry emulator] in python_apps
    service python_bridge(server)[Python MQTT Kafka bridge option] in python_apps
    service postgres_consumer(server)[Kafka to PostgreSQL consumer] in python_apps
    service csv_data(disk)[Vehicle CSV 5 million rows] in python_apps
    service csv_loader(server)[Streaming CSV loader] in python_apps
    service monitor(server)[Local read-only monitor] in python_apps

    group compose_stack(cloud)[Docker Compose]
    service mosquitto(server)[Mosquitto MQTT port 1883] in compose_stack
    service redpanda(database)[Redpanda Kafka API host 9092 internal 29092] in compose_stack
    service postgres(database)[PostgreSQL port 5432] in compose_stack
    service vector_agent(server)[Vector optional profile] in compose_stack
    service minio(disk)[MinIO S3 and web console] in compose_stack

    emulator:R --> L:mosquitto
    mosquitto:R --> L:python_bridge
    python_bridge:R --> L:redpanda
    redpanda:B --> T:postgres_consumer
    postgres_consumer:R --> L:postgres
    mosquitto:B --> T:vector_agent
    vector_agent:R --> L:redpanda
    csv_data:R --> L:csv_loader
    csv_loader:R --> L:postgres
    postgres:B --> T:monitor