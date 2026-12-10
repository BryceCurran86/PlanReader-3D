import sqlite3
from unittest.mock import patch

import pytest

from pb_model_geometry_db import migrate_model_geometry
import pb_planreader_3d_app as app


def test_legacy_migration_preserves_rows_links_indexes_and_sequence(tmp_path):
    conn=sqlite3.connect(tmp_path/"old.db")
    conn.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE workspaces(id INTEGER PRIMARY KEY);
        INSERT INTO workspaces VALUES(1);
        CREATE TABLE mapped_zones(id INTEGER PRIMARY KEY AUTOINCREMENT, wall_height_m REAL DEFAULT 2.7);
        CREATE TABLE model_masses(id INTEGER PRIMARY KEY AUTOINCREMENT, workspace_id INTEGER REFERENCES workspaces(id), x REAL DEFAULT 0,y REAL DEFAULT 0,z REAL DEFAULT 0,width REAL DEFAULT 1,depth REAL DEFAULT 1,height REAL DEFAULT 2.7,confidence TEXT);
        CREATE TABLE model_openings(id INTEGER PRIMARY KEY AUTOINCREMENT, mass_id INTEGER REFERENCES model_masses(id) ON DELETE SET NULL,offset_x REAL DEFAULT 0,offset_z REAL DEFAULT 0,width REAL DEFAULT 0.9,height REAL DEFAULT 2.1);
        CREATE INDEX idx_test_mass ON model_masses(workspace_id);
        INSERT INTO model_masses(workspace_id,confidence) VALUES(1,'Measured');
        INSERT INTO model_masses(id,workspace_id,height) VALUES(50,1,3);
        DELETE FROM model_masses WHERE id=50;
        INSERT INTO model_openings(mass_id) VALUES(1);
        INSERT INTO mapped_zones DEFAULT VALUES;
    """)
    before=[conn.execute(f"SELECT * FROM {t}").fetchall() for t in ("model_masses","model_openings","mapped_zones")]
    migrate_model_geometry(conn)
    migrate_model_geometry(conn)
    for i,t in enumerate(("model_masses","model_openings","mapped_zones")):
        assert conn.execute(f"SELECT * FROM {t}").fetchall()==[r+("unverified",) for r in before[i]]
    assert conn.execute("PRAGMA foreign_keys").fetchone()==(1,)
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='idx_test_mass'").fetchone()
    cursor=conn.execute("INSERT INTO model_masses(workspace_id) VALUES(1)")
    assert cursor.lastrowid>50
    assert conn.execute("SELECT x,y,z,width,depth,height FROM model_masses WHERE id=?", (cursor.lastrowid,)).fetchone()==(None,)*6
    conn.execute("INSERT INTO model_openings(mass_id) VALUES(1)")
    assert conn.execute("SELECT offset_x,offset_z,width,height FROM model_openings ORDER BY id DESC LIMIT 1").fetchone()==(None,)*4
    conn.execute("DELETE FROM model_masses WHERE id=1")
    assert conn.execute("SELECT mass_id FROM model_openings WHERE id=1").fetchone()==(None,)


def test_new_database_and_ai_import_leave_missing_geometry_null(tmp_path):
    with patch.object(app,"DB_PATH",tmp_path/"new.db"):
        app.init_local_db()
        ws=app.create_standalone_workspace("TEST","test","b","")
        app.import_ai_result(ws,{"model_masses":[{"label":"M","confidence":"Measured"}],
            "model_openings":[{"mass_label":"M","label":"O"}]})
        mass=app.lquery("SELECT * FROM model_masses WHERE workspace_id=?",(ws,))[0]
        op=app.lquery("SELECT * FROM model_openings WHERE workspace_id=?",(ws,))[0]
        assert all(mass[k] is None for k in ("x","y","z","width","depth","height"))
        assert mass["confidence"]=="To review"
        assert all(op[k] is None for k in ("offset_x","offset_z","width","height","face"))
        assert op["geometry_provenance"]==mass["geometry_provenance"]=="unverified"


def test_editor_confirmation_and_edit_invalidates_old_provenance(tmp_path):
    with patch.object(app,"DB_PATH",tmp_path/"new.db"):
        app.init_local_db()
        ws=app.create_standalone_workspace("TEST","test","b","")
        row=dict(label="M",x=0,y=0,z=0,width=4,depth=3,height=2.7,confidence="Measured",confirm_geometry=True)
        app.save_building_masses(ws,[row])
        saved=app.lquery("SELECT * FROM model_masses WHERE workspace_id=?",(ws,))[0]
        assert saved["geometry_provenance"]=="user_confirmed"
        app.save_building_masses(ws,[dict(saved,height=3.0)])
        updated=app.lquery("SELECT * FROM model_masses WHERE workspace_id=?",(ws,))[0]
        assert updated["geometry_provenance"]=="unverified"
        assert updated["id"]==saved["id"]


def test_v11_overlay_uses_same_geometry_importer_and_keeps_zero_ai_pricing(tmp_path):
    from types import SimpleNamespace
    from pb_takeoff_v11 import apply
    # A fresh proxy exercises the actual historical startup apply path without
    # permanently changing the shared module used by unrelated tests.
    proxy = SimpleNamespace(**{k:v for k,v in vars(app).items() if not k.startswith("_pb_takeoff_v11_applied")})
    with patch.object(app,"DB_PATH",tmp_path/"overlay.db"):
        app.init_local_db()
        ws=app.create_standalone_workspace("TEST","test","b","")
        apply(proxy)
        counts=proxy.import_ai_result(ws, {
            "model_masses":[{"label":"M","confidence":"Measured"}],
            "model_openings":[{"mass_label":"M","label":"O"}],
            "takeoff_rows":[{"element":"Wall","rate_per_unit":100}],
        })
        assert counts["masses"]==counts["openings"]==counts["takeoff"]==1
        m=app.lquery("SELECT * FROM model_masses WHERE workspace_id=?",(ws,))[0]
        o=app.lquery("SELECT * FROM model_openings WHERE workspace_id=?",(ws,))[0]
        assert all(m[k] is None for k in ("x","y","z","width","depth","height"))
        assert all(o[k] is None for k in ("offset_x","offset_z","width","height","face"))
        assert m["confidence"]=="To review"
        assert o["mass_id"]==m["id"]
        assert app.lquery("SELECT rate_per_unit FROM takeoff_rows WHERE workspace_id=?",(ws,))[0]["rate_per_unit"]==0
