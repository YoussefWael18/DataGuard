# Dataset formats and schemas (V4)

## Accepted formats

| Format | Extensions | Requirements |
|---|---|---|
| CSV | `.csv` | UTF-8. Header row required. |
| JSON | `.json` | A top-level list of flat records, or an object `{"records": [...]}`. Nested objects or lists inside a record are refused. |
| Parquet | `.parquet`, `.pq` | `pyarrow` installed. |

Rejected with a message and no run created: empty files; tables with no rows or no columns; empty or duplicate column names; malformed content; nested JSON values; files over the size limit (50 MB by default in the dashboard). Files with an unknown extension are refused.

## Duplicate, null and type policy

- **Duplicate column names:** rejected at load time.
- **Duplicate rows:** the loader does not remove them. There is no de-duplication step.
- **Nulls:** kept as nulls (nullable dtypes). Schema conversion failures are counted per column; values are not printed.
- **Types:** inferred unless a schema is given. Declared `str` columns are read as text so leading zeros survive.

## Explicit schema

A schema file is YAML or JSON, passed with `--schema` on the `run` command. It declares required and optional columns and their types (`int`, `float`, `str`, `bool`, `datetime`). Unexpected columns are listed by name; they are refused unless `allow_extra` is set. A schema change is also reported by detector rule R8.

The dashboard does not expose the schema option in V4.

## Third schema in tests

A synthetic sensor dataset with its own column names and types runs through the full pipeline in all three formats. It is used to show the interface is not tied to the customer-support or penguins schemas. It is synthetic and does not represent a real sensor dataset.

## Errors

Schema errors are reported as `Not run: ...` (CLI, exit 2) or as an error in the dashboard. They name columns and counts only.
