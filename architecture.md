# VehicleData Architecture

```mermaid
architecture-beta
    group python_apps(cloud)[Python applications on host]
    service emulator(server)[Vehicle telemetry emulator] in python_apps
    service python_bridge(server)[Python MQTT Kafka bridge option] in python_apps

    group compose_stack(cloud)[Docker Compose]
    service mosquitto(server)[Mosquitto MQTT port 1883] in compose_stack
    service redpanda(database)[Redpanda Kafka API host 9092 internal 29092] in compose_stack
    service vector_agent(server)[Vector optional profile] in compose_stack
    service minio(disk)[MinIO S3 and web console] in compose_stack

    emulator{python_apps}:R --> L:mosquitto{compose_stack}
    mosquitto{compose_stack}:R --> L:python_bridge{python_apps}
    python_bridge{python_apps}:R --> L:redpanda{compose_stack}
    mosquitto{compose_stack}:B --> T:vector_agent{compose_stack}
    vector_agent{compose_stack}:R --> L:redpanda{compose_stack}
```

The telemetry emulator publishes JSON messages to the MQTT topic `VehicleTelemetry`. Choose one forwarding route at a time:

- The Python bridge subscribes at QoS 1, writes the original JSON payload to Kafka topic `VehicleTelemetry`, and acknowledges MQTT only after Kafka confirms delivery.
- The optional Vector profile parses the MQTT JSON and sends it to the same Kafka topic. Vector's MQTT source is beta and best-effort, without source acknowledgements.

Redpanda provides the Kafka-compatible broker. Host applications connect through `localhost:9092`; containers on the Compose network use `redpanda:29092`. MinIO is available for object storage but is not currently connected to the telemetry flow.