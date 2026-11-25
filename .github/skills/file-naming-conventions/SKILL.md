---
name: file-naming-conventions
description: "Use when choosing, creating, renaming, or reviewing filenames; apply consistent Python, notebook, documentation, configuration, and directory naming."
---

# File Naming Conventions

Use the conventions of each ecosystem rather than forcing one style onto every file type.

## Conventions

| File or directory type | Convention | Examples |
| --- | --- | --- |
| Python modules and scripts | `snake_case` | `mqtt_to_kafka.py`, `vehicle_telemetry_emulator.py` |
| Jupyter notebooks | `snake_case` | `read_data.ipynb` |
| General documentation and configuration files | lowercase `kebab-case` | `docker-setup.md`, `vehicle-telemetry.yaml` |
| General directories | lowercase `kebab-case` | `raw-data/`, `docker/` |
| Importable Python package directories | `snake_case` | `vehicle_data/` |

Keep established ecosystem names and tool-required names as-is, including `README.md`, `LICENSE`, `Dockerfile`, `Makefile`, `.gitignore`, `requirements.txt`, `docker-compose.yml`, and `SKILL.md`.

## Rules

- Prefer clear, descriptive names and lowercase extensions.
- Avoid camelCase, PascalCase, ALLCAPS, spaces, and unexplained abbreviations for new files.
- Follow ecosystem conventions when they override the general documentation/configuration rule.
- Do not rename existing files solely to normalize their names unless the user asks or the task requires it.
- When renaming is requested, update imports, links, scripts, Compose mounts, and other references; check paths with their exact case.
- On case-insensitive filesystems, use an intermediate name for a case-only Git rename and verify the resulting diff.

## Procedure

1. Identify the file's ecosystem and purpose.
2. Select the corresponding convention from the table, preserving standard or tool-required names.
3. Check nearby files for an established compatible pattern.
4. For a rename, locate and update references before validating the project.