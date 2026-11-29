import argparse
import csv
import logging
import math
import os
import sys
from collections.abc import Callable
from pathlib import Path

import psycopg


def parse_float(value: str | None) -> float | None:
    if value is None or value.strip() == "":
        return None
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("value must be finite")
    return number


def parse_integer(value: str | None) -> int | None:
    number = parse_float(value)
    if number is None:
        return None
    if not number.is_integer():
        raise ValueError("value must be a whole number")
    return int(number)


def parse_text(value: str | None) -> str | None:
    if value is None or value.strip() == "":
        return None
    return value.strip()


def parse_flag(value: str | None) -> bool | None:
    number = parse_float(value)
    if number is None:
        return None
    if number == 1:
        return True
    if number == 0:
        return False
    raise ValueError("flag value must be 0 or 1")


def parse_focus_points(value: str | None) -> list[str] | None:
    if value is None or value.strip() == "" or value.strip().lower() == "nan;":
        return None
    points = [point.strip() for point in value.split(";") if point.strip()]
    return points or None


ValueParser = Callable[[str | None], object]
ColumnSpec = tuple[str, str, str, ValueParser, bool]

COLUMN_SPECS: tuple[ColumnSpec, ...] = (
    ("DayNum", "day_num", "DOUBLE PRECISION", parse_float, True),
    ("VehId", "vehicle_id", "INTEGER", parse_integer, True),
    ("Trip", "trip_id", "INTEGER", parse_integer, True),
    ("Timestamp(ms)", "timestamp_ms", "BIGINT", parse_integer, True),
    ("Latitude[deg]", "latitude_deg", "DOUBLE PRECISION", parse_float, True),
    ("Longitude[deg]", "longitude_deg", "DOUBLE PRECISION", parse_float, True),
    ("Vehicle Speed[km/h]", "vehicle_speed_kmh", "DOUBLE PRECISION", parse_float, False),
    ("MAF[g/sec]", "maf_g_per_sec", "DOUBLE PRECISION", parse_float, False),
    ("Engine RPM[RPM]", "engine_rpm", "INTEGER", parse_integer, False),
    ("Absolute Load[%]", "absolute_load_pct", "DOUBLE PRECISION", parse_float, False),
    ("OAT[DegC]", "oat_deg_c", "DOUBLE PRECISION", parse_float, False),
    ("Fuel Rate[L/hr]", "fuel_rate_l_per_hr", "DOUBLE PRECISION", parse_float, False),
    (
        "Air Conditioning Power[kW]",
        "air_conditioning_power_kw",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    (
        "Air Conditioning Power[Watts]",
        "air_conditioning_power_watts",
        "INTEGER",
        parse_integer,
        False,
    ),
    ("Heater Power[Watts]", "heater_power_watts", "INTEGER", parse_integer, False),
    (
        "HV Battery Current[A]",
        "hv_battery_current_a",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    (
        "HV Battery SOC[%]",
        "hv_battery_soc_pct",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    (
        "HV Battery Voltage[V]",
        "hv_battery_voltage_v",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    (
        "Short Term Fuel Trim Bank 1[%]",
        "short_term_fuel_trim_bank_1_pct",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    (
        "Short Term Fuel Trim Bank 2[%]",
        "short_term_fuel_trim_bank_2_pct",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    (
        "Long Term Fuel Trim Bank 1[%]",
        "long_term_fuel_trim_bank_1_pct",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    (
        "Long Term Fuel Trim Bank 2[%]",
        "long_term_fuel_trim_bank_2_pct",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    ("Elevation Raw[m]", "elevation_raw_m", "DOUBLE PRECISION", parse_float, False),
    (
        "Elevation Smoothed[m]",
        "elevation_smoothed_m",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    ("Gradient", "gradient", "DOUBLE PRECISION", parse_float, False),
    (
        "Energy_Consumption",
        "energy_consumption",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    (
        "Matchted Latitude[deg]",
        "matched_latitude_deg",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    (
        "Matched Longitude[deg]",
        "matched_longitude_deg",
        "DOUBLE PRECISION",
        parse_float,
        False,
    ),
    ("Match Type", "match_type", "SMALLINT", parse_integer, False),
    (
        "Class of Speed Limit",
        "class_of_speed_limit",
        "SMALLINT",
        parse_integer,
        False,
    ),
    ("Speed Limit[km/h]", "speed_limit_label", "TEXT", parse_text, False),
    (
        "Speed Limit with Direction[km/h]",
        "speed_limit_with_direction_kmh",
        "SMALLINT",
        parse_integer,
        False,
    ),
    ("Intersection", "intersection", "BOOLEAN", parse_flag, False),
    ("Bus Stops", "bus_stops", "BOOLEAN", parse_flag, False),
    ("Focus Points", "focus_point_types", "TEXT[]", parse_focus_points, False),
)

TABLE_NAME = "vehicle_observations"
CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS vehicle_observations_vehicle_trip_time_idx
ON vehicle_observations (vehicle_id, trip_id, timestamp_ms)
"""


def expected_headers() -> list[str]:
    return [spec[0] for spec in COLUMN_SPECS]


def create_table(connection: psycopg.Connection[object]) -> None:
    definitions = ["source_row_number BIGINT PRIMARY KEY"]
    for _, column_name, postgres_type, _, required in COLUMN_SPECS:
        not_null = " NOT NULL" if required else ""
        definitions.append(f"{column_name} {postgres_type}{not_null}")
    create_statement = (
        f"CREATE TABLE IF NOT EXISTS {TABLE_NAME} (\n    "
        + ",\n    ".join(definitions)
        + "\n)"
    )
    with connection.cursor() as cursor:
        cursor.execute(create_statement)
    connection.commit()


def convert_row(row: dict[str, str | None], source_row_number: int) -> tuple[object, ...]:
    if None in row:
        raise ValueError("record has more fields than the CSV header")

    values: list[object] = [source_row_number]
    for source_name, _, _, parser, required in COLUMN_SPECS:
        try:
            value = parser(row[source_name])
        except (TypeError, ValueError) as error:
            raise ValueError(f"column {source_name}: {error}") from error
        if required and value is None:
            raise ValueError(f"required column {source_name} is blank")
        values.append(value)
    return tuple(values)


def load_csv(
    connection: psycopg.Connection[object], csv_path: Path, replace: bool
) -> int:
    columns = ["source_row_number", *(spec[1] for spec in COLUMN_SPECS)]
    copy_statement = (
        f"COPY {TABLE_NAME} ({', '.join(columns)}) FROM STDIN"
    )

    with csv_path.open("r", newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != expected_headers():
            raise ValueError("CSV headers do not match the expected vehicle data schema")

        row_count = 0
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute(f"SELECT EXISTS (SELECT 1 FROM {TABLE_NAME} LIMIT 1)")
                has_rows = cursor.fetchone()[0]
                if has_rows and not replace:
                    raise ValueError(
                        f"{TABLE_NAME} already contains rows; pass --replace to reload it"
                    )
                if replace:
                    cursor.execute(f"TRUNCATE TABLE {TABLE_NAME}")

            with connection.cursor() as cursor:
                with cursor.copy(copy_statement) as copy:
                    for row_count, row in enumerate(reader, start=1):
                        try:
                            values = convert_row(row, row_count)
                            copy.write_row(values)
                        except (TypeError, ValueError) as error:
                            raise ValueError(
                                f"CSV record {row_count}: {error}"
                            ) from error
                        if row_count % 100_000 == 0:
                            logging.info("Read %s CSV records", row_count)

            if row_count == 0:
                raise ValueError("CSV contains no data records")

    with connection.cursor() as cursor:
        cursor.execute(CREATE_INDEX)
        cursor.execute(f"ANALYZE {TABLE_NAME}")
    connection.commit()
    return row_count


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Stream the vehicle telemetry CSV into PostgreSQL."
    )
    parser.add_argument(
        "csv_path",
        nargs="?",
        type=Path,
        default=Path("RawData/vehicle_data.csv"),
        help="CSV input file (default: RawData/vehicle_data.csv)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="replace existing rows in vehicle_observations atomically",
    )
    parser.add_argument(
        "--postgres-host", default=os.getenv("POSTGRES_HOST", "localhost")
    )
    parser.add_argument(
        "--postgres-port",
        type=int,
        default=os.getenv("POSTGRES_PORT", "5432"),
    )
    parser.add_argument("--database", default=os.getenv("POSTGRES_DB", "vehicledata"))
    parser.add_argument("--user", default=os.getenv("POSTGRES_USER", "vehicledata"))
    args = parser.parse_args()
    if not 1 <= args.postgres_port <= 65535:
        parser.error("--postgres-port must be between 1 and 65535")
    return args


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    args = parse_args()
    try:
        with psycopg.connect(
            host=args.postgres_host,
            port=args.postgres_port,
            dbname=args.database,
            user=args.user,
            password=os.getenv("POSTGRES_PASSWORD", "vehicledata-local"),
        ) as connection:
            create_table(connection)
            row_count = load_csv(connection, args.csv_path, args.replace)
    except (OSError, csv.Error, psycopg.Error, ValueError) as error:
        logging.error("CSV load failed: %s", error)
        return 1

    logging.info("Loaded %s records into %s", row_count, TABLE_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())