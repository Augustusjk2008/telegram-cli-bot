"""Writes a database as SQL."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import render
from .catalog import Catalog, ColumnInfo, ReferenceInfo, TableInfo
from .transactions import Transaction

if TYPE_CHECKING:
    from .database import Database


def dump(database: Database) -> str:
    """A script that makes the same tables, rows and indexes in an empty database."""
    catalog = database.catalog
    reader = Transaction(0, database.commits, catalog)
    lines = ["BEGIN;"]
    for table in catalog.tables.values():  # A table comes after those that it references.
        lines.append(_create(catalog, table))
        rows = [table.complete(values) for _, values in database.data[table.id].scan(reader, 0)]
        if rows:
            columns = render.names(column.name for column in table.columns)
            # One statement for all rows, because they may reference each other.
            values = ",\n".join("(" + ", ".join(render.value(row[column.slot]) for column in table.columns) + ")"
                                for row in rows)
            lines.append(f"INSERT INTO {render.name(table.name)} ({columns}) VALUES\n{values};")
        lines += [_index(table, index) for index in table.indexes if index.constraint is None]
    return "\n".join([*lines, "COMMIT;", ""])


def _create(catalog: Catalog, table: TableInfo) -> str:
    parts = [_column(column) for column in table.columns]
    for index in table.indexes:
        if index.constraint is not None:
            kind = "PRIMARY KEY" if index.constraint == "primary" else "UNIQUE"
            parts.append(f"{kind} ({render.names(table.names(index.slots))})")
    parts += [f"CHECK ({render.expression(check)})" for check in table.checks]
    parts += [_reference(catalog, table, reference) for reference in table.references]
    return f"CREATE TABLE {render.name(table.name)} (\n  " + ",\n  ".join(parts) + "\n);"


def _column(column: ColumnInfo) -> str:
    text = f"{render.name(column.name)} {column.kind}"
    if column.not_null:
        text += " NOT NULL"
    if column.default is not None:
        text += f" DEFAULT ({render.expression(column.default)})"
    return text


def _reference(catalog: Catalog, table: TableInfo, reference: ReferenceInfo) -> str:
    parent = catalog.tables[reference.table]
    return (f"FOREIGN KEY ({render.names(table.names(reference.slots))}) REFERENCES {render.name(parent.name)} "
            f"({render.names(parent.names(reference.targets))}) ON DELETE {reference.on_delete.upper()} "
            f"ON UPDATE {reference.on_update.upper()}")


def _index(table: TableInfo, index) -> str:
    where = f" WHERE {render.expression(index.where)}" if index.where is not None else ""
    return (f"CREATE {'UNIQUE ' * index.unique}INDEX {render.name(index.name)} ON {render.name(table.name)} "
            f"({render.names(table.names(index.slots))}){where};")
