"""SQLite persistence for RFQs, line items, and review state."""
import json,sqlite3
from pathlib import Path
from typing import Any
class Database:
    def __init__(self,path:str|Path|None=None):
        self.path=Path(path or Path(__file__).resolve().parents[1]/"data/database/valve_assistant.db"); self.path.parent.mkdir(parents=True,exist_ok=True); self.initialize()
    def connect(self):
        connection=sqlite3.connect(self.path); connection.row_factory=sqlite3.Row; return connection
    def initialize(self):
        with self.connect() as conn:
            conn.executescript("""CREATE TABLE IF NOT EXISTS rfqs(id INTEGER PRIMARY KEY AUTOINCREMENT,filename TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,page_count INTEGER NOT NULL DEFAULT 0,processing_seconds REAL NOT NULL DEFAULT 0,extracted_text TEXT NOT NULL DEFAULT '',scanned_likely INTEGER NOT NULL DEFAULT 0); CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY AUTOINCREMENT,rfq_id INTEGER NOT NULL REFERENCES rfqs(id) ON DELETE CASCADE,item_number TEXT NOT NULL,tag_number TEXT NOT NULL DEFAULT '',description TEXT NOT NULL,original_text TEXT NOT NULL,quantity INTEGER NOT NULL DEFAULT 1,source_page INTEGER,specifications_json TEXT NOT NULL DEFAULT '[]',manually_edited INTEGER NOT NULL DEFAULT 0,customer_fields_json TEXT NOT NULL DEFAULT '{}');""")
            columns={row["name"] for row in conn.execute("PRAGMA table_info(items)")}
            if "manually_edited" not in columns:
                conn.execute("ALTER TABLE items ADD COLUMN manually_edited INTEGER NOT NULL DEFAULT 0")
            if "customer_fields_json" not in columns:
                conn.execute("ALTER TABLE items ADD COLUMN customer_fields_json TEXT NOT NULL DEFAULT '{}'")
    def save_rfq(self,filename:str,page_count:int,elapsed:float,pages:list[dict[str,Any]],items:list[dict[str,Any]],scanned_likely:bool=False)->int:
        text="\n".join(p.get("text","") for p in pages)
        with self.connect() as conn:
            cur=conn.execute("INSERT INTO rfqs(filename,page_count,processing_seconds,extracted_text,scanned_likely) VALUES(?,?,?,?,?)",(filename,page_count,elapsed,text,int(scanned_likely))); rid=cur.lastrowid
            for item in items: conn.execute("INSERT INTO items(rfq_id,item_number,tag_number,description,original_text,quantity,source_page,specifications_json,manually_edited,customer_fields_json) VALUES(?,?,?,?,?,?,?,?,?,?)",(rid,str(item.get("item_number","")),item.get("tag_number",""),item.get("description",""),item.get("original_text",""),int(item.get("quantity",1)),item.get("source_page"),json.dumps(item.get("specifications",[])),int(bool(item.get("manually_edited",False))),json.dumps(item.get("customer_fields",{}))))
            return int(rid)
    def add_item(self,rfq_id:int,item:dict[str,Any])->int:
        with self.connect() as conn:
            cur=conn.execute("INSERT INTO items(rfq_id,item_number,tag_number,description,original_text,quantity,source_page,specifications_json,manually_edited,customer_fields_json) VALUES(?,?,?,?,?,?,?,?,?,?)",(rfq_id,str(item.get("item_number","")),item.get("tag_number",""),item.get("description",""),item.get("original_text",item.get("description","")),int(item.get("quantity",1)),item.get("source_page"),json.dumps(item.get("specifications",[])),int(bool(item.get("manually_edited",False))),json.dumps(item.get("customer_fields",{}))))
            return int(cur.lastrowid)
    def delete_item(self,item_id:int)->None:
        with self.connect() as conn: conn.execute("DELETE FROM items WHERE id=?",(item_id,))
    def update_item(self,item:dict[str,Any])->None:
        with self.connect() as conn: conn.execute("UPDATE items SET item_number=?,tag_number=?,description=?,original_text=?,quantity=?,specifications_json=?,manually_edited=?,customer_fields_json=? WHERE id=?",(str(item.get("item_number","")),item.get("tag_number",""),item.get("description",""),item.get("original_text",item.get("description","")),int(item.get("quantity",1)),json.dumps(item.get("specifications",[])),int(bool(item.get("manually_edited",False))),json.dumps(item.get("customer_fields",{})),item["id"]))
    def list_rfqs(self,limit:int=100)->list[dict[str,Any]]:
        with self.connect() as conn: return [dict(r) for r in conn.execute("SELECT * FROM rfqs ORDER BY id DESC LIMIT ?",(limit,))]
    def get_rfq(self,rfq_id:int)->dict[str,Any]|None:
        with self.connect() as conn:
            row=conn.execute("SELECT * FROM rfqs WHERE id=?",(rfq_id,)).fetchone()
            return dict(row) if row else None
    def get_items(self,rfq_id:int)->list[dict[str,Any]]:
        with self.connect() as conn:
            result=[]
            for row in conn.execute("SELECT * FROM items WHERE rfq_id=? ORDER BY id",(rfq_id,)):
                item=dict(row); item["specifications"]=json.loads(item.pop("specifications_json")); item["customer_fields"]=json.loads(item.pop("customer_fields_json","{}")); result.append(item)
            return result
    def dashboard_stats(self)->dict[str,int|float]:
        with self.connect() as conn:
            rfqs,items,avg=conn.execute("SELECT COUNT(*),(SELECT COUNT(*) FROM items),COALESCE(AVG(processing_seconds),0) FROM rfqs").fetchone(); specs=reviews=0
            for row in conn.execute("SELECT specifications_json FROM items"):
                for spec in json.loads(row[0]): specs+=bool(spec.get("normalized_value")); reviews+=spec.get("status") in {"Needs Review","Conflicting","Missing"}
            return {"rfqs":rfqs,"items":items,"specifications":specs,"review":reviews,"avg_processing_seconds":round(avg,2)}
