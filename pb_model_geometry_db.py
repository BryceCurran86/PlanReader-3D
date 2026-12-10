"""Non-destructive SQLite migration for model geometry defaults.

Legacy numeric values are retained verbatim: equality to an old default cannot
prove whether an estimator entered the value. New writes omit missing geometry.
"""
from __future__ import annotations
import math
import re

_FIELDS = {
    "mapped_zones": ("wall_height_m",),
    "model_masses": ("x","y","z","width","depth","height"),
    "model_openings": ("offset_x","offset_z","width","height"),
}
# Match only the known old simple REAL column defaults.
_DEFAULT = r"\s+DEFAULT\s+(?:\([+-]?[0-9]+(?:\.[0-9]+)?\)|[+-]?[0-9]+(?:\.[0-9]+)?)"


def optional_geometry(value, *, positive=False, nonnegative=False):
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(v) or (positive and v <= 0) or (nonnegative and v < 0):
        return None
    return v


def migrate_model_geometry(conn):
    """Remove SQL defaults atomically while retaining rows, IDs and FKs.

    Call after initial schema creation and before other pending migrations.
    Never infer which historical numeric values were defaults.
    """
    conn.commit()
    fk = int(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    plans = []
    for table, fields in _FIELDS.items():
        info = list(conn.execute(f"PRAGMA table_info({table})"))
        if not info:
            raise ValueError(f"missing model table {table}")
        old_defaults = [r[1] for r in info if r[1] in fields and r[4] is not None]
        if old_defaults:
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()[0]
            for field in old_defaults:
                sql, n = re.subn(rf"(\b{field}\s+REAL){_DEFAULT}", r"\1", sql, count=1, flags=re.I)
                if n != 1:
                    raise ValueError(f"unrecognized geometry default: {table}.{field}")
            tmp = f"_geometry_migration_{table}"
            sql, n = re.subn(rf"^CREATE TABLE (?:IF NOT EXISTS )?[\"\[]?{table}[\"\]]?", f"CREATE TABLE {tmp}", sql, count=1, flags=re.I)
            if n != 1:
                raise ValueError(f"unrecognized table definition: {table}")
            objects = list(conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL", (table,)))
            seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (table,)).fetchone()
            plans.append((table,tmp,sql,[r[1] for r in info],objects,seq))
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        for table,tmp,sql,columns,objects,seq in plans:
            quoted = ",".join('"' + c.replace('"','""') + '"' for c in columns)
            conn.execute(sql)
            conn.execute(f"INSERT INTO {tmp} ({quoted}) SELECT {quoted} FROM {table}")
            conn.execute(f"DROP TABLE {table}")
            conn.execute(f"ALTER TABLE {tmp} RENAME TO {table}")
            for obj in objects:
                conn.execute(obj[0])
            if seq:
                cursor = conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name=?", (seq[0],table))
                if cursor.rowcount == 0:
                    conn.execute("INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", (table,seq[0]))
        for table in _FIELDS:
            columns = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            if "geometry_provenance" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN geometry_provenance TEXT NOT NULL DEFAULT 'unverified'")
        # Existing unrelated foreign-key defects must not be silently erased.
        if plans and list(conn.execute("PRAGMA foreign_key_check")):
            raise ValueError("model geometry migration: foreign key check failed")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.execute(f"PRAGMA foreign_keys={fk}")


def import_ai_model_geometry(workspace_id, data, lexecute, now_stamp):
    """Shared importer used by both base app and historical startup overlay."""
    counts = {"masses": 0, "openings": 0}
    mass_label_to_ids: dict[str, list[int]] = {}
    for row in (data.get("model_masses") or []):
        mass_id = lexecute(
            """INSERT INTO model_masses(workspace_id,label,level_name,x,y,z,width,depth,height,finish,source_reference,confidence,notes,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                workspace_id,
                row.get("label", "Building mass"),
                row.get("level_name", "Ground"),
                optional_geometry(row.get("x")), optional_geometry(row.get("y")), optional_geometry(row.get("z")),
                optional_geometry(row.get("width"), positive=True), optional_geometry(row.get("depth"), positive=True), optional_geometry(row.get("height"), positive=True),
                row.get("finish", ""), row.get("source_reference", ""), "To review", row.get("notes", ""), now_stamp(),
            ),
        )
        label = str(row.get("label") or "").strip().casefold()
        if label:
            mass_label_to_ids.setdefault(label, []).append(mass_id)
        counts["masses"] += 1
    for row in (data.get("model_openings") or []):
        hosts = mass_label_to_ids.get(str(row.get("mass_label") or "").strip().casefold(), [])
        mass_id = hosts[0] if len(hosts) == 1 else None
        lexecute(
            """INSERT INTO model_openings(workspace_id,mass_id,label,opening_type,face,offset_x,offset_z,width,height,count,notes,source_reference,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                workspace_id, mass_id, row.get("label", "Opening"), row.get("opening_type", "Unknown"), row.get("face"),
                optional_geometry(row.get("offset_x"), nonnegative=True), optional_geometry(row.get("offset_z"), nonnegative=True), optional_geometry(row.get("width"), positive=True), optional_geometry(row.get("height"), positive=True), row.get("count", 1),
                row.get("notes", ""), row.get("source_reference", ""), now_stamp(),
            ),
        )
        counts["openings"] += 1
    return counts
