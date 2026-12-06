"""Real SQLite query counts and exact register output parity."""
import json
import sqlite3

import pb_page_registration_v1225 as reg


class App:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.reads = 0
        self.db.executescript("""
        CREATE TABLE documents(id INTEGER, file_name TEXT);
        CREATE TABLE pages(id INTEGER, workspace_id INTEGER, document_id INTEGER, page_no INTEGER,
          page_label TEXT, page_type TEXT, scale_text TEXT);
        CREATE TABLE workspace_settings(workspace_id INTEGER, key TEXT, value TEXT,
          PRIMARY KEY(workspace_id,key));
        CREATE TABLE register_items(id INTEGER PRIMARY KEY, workspace_id INTEGER, register_name TEXT,
          item_no TEXT,title TEXT,detail TEXT,priority TEXT,source_reference TEXT,status TEXT,created_at TEXT);
        INSERT INTO documents VALUES(1,'plans.pdf'),(2,'plans.pdf');
        INSERT INTO register_items VALUES(1,1,'drawing_register','old','old','','','plans.pdf p1','','old');
        INSERT INTO register_items VALUES(2,1,'drawing_register','dup','dup','','','plans.pdf p1','','old');
        INSERT INTO register_items VALUES(3,2,'drawing_register','other','other','','','plans.pdf p1','','old');
        """)
        for i in range(1,101):
            self.db.execute("INSERT INTO pages VALUES(?,1,1,?,?,?,?)",
                            (i,i,f"A-{i}", "Floor Plan","1:100"))
            self.db.execute("INSERT INTO workspace_settings VALUES(1,?,?)",
                            (reg._meta_key(i),json.dumps({"title":f"Title {i}","manual":True})))
        self.db.execute("INSERT INTO pages VALUES(101,1,2,1,'B-1','Other','1:50')")
        self.db.execute("INSERT INTO workspace_settings VALUES(1,?,?)",
                        (reg._meta_key(101),json.dumps({"title":"Manual duplicate","manual":True})))
        self.db.execute("INSERT INTO workspace_settings VALUES(2,?,?)",
                        (reg._meta_key(1),'{"title":"Wrong workspace"}'))
    def lquery(self,sql,params=()):
        self.reads += 1
        return [dict(r) for r in self.db.execute(sql,params)]
    def lexecute(self,sql,params=()):
        return self.db.execute(sql,params).lastrowid
    def workspace_setting(self,workspace_id,key,default=""):
        rows=self.lquery("SELECT value FROM workspace_settings WHERE workspace_id=? AND key=?",
                         (workspace_id,key))
        return rows[0]["value"] if rows else default
    def now_stamp(self):
        return "fixed"


def test_real_sqlite_batch_preserves_duplicate_order_and_workspace():
    app=App()
    assert reg.sync_drawing_register(app,1)==101
    assert app.reads==5  # pages, settings, register, two ambiguous source reads
    rows=app.lquery("SELECT * FROM register_items ORDER BY id")
    owned=[r for r in rows if r["workspace_id"]==1]
    assert len(owned)==100
    assert owned[0]["id"]==1
    assert owned[0]["item_no"]=="B-1"
    assert owned[0]["title"]=="Manual duplicate"
    assert owned[0]["priority"]=="1:50"
    assert owned[0]["status"]=="To classify"
    assert next(r for r in rows if r["id"]==3)["title"]=="other"
    before=[dict(r) for r in rows]
    app.reads=0
    assert reg.sync_drawing_register(app,1)==101
    assert app.reads==5
    assert app.lquery("SELECT * FROM register_items ORDER BY id")==before
