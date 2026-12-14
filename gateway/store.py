import sqlite3
import time
from contextlib import closing
from pathlib import Path

from cryptography.fernet import Fernet

from .schema import Character, Provider


class Store:
    def __init__(self, path, master, registry):
        self.path = path
        self.revisions = {}
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.cipher = Fernet((master + "=").encode())
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS providers(name TEXT PRIMARY KEY, config TEXT, secret BLOB);
            CREATE TABLE IF NOT EXISTS characters(id INTEGER PRIMARY KEY AUTOINCREMENT, config TEXT);
            CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, character INTEGER, session TEXT, question TEXT, answer TEXT);
            CREATE INDEX IF NOT EXISTS sessions ON history(character,session,id);
            CREATE TABLE IF NOT EXISTS requests(ts INTEGER,provider TEXT,model TEXT,status INTEGER,ms INTEGER,input INTEGER,output INTEGER,cost REAL,attempts INTEGER, measured INTEGER);
            CREATE INDEX IF NOT EXISTS recent ON requests(ts);
            """)
            for i, (name, (_, model)) in enumerate(registry.items(), 1):
                config = Provider(model=model, enabled=name == "ollama", priority=i)
                db.execute(
                    "INSERT OR IGNORE INTO providers VALUES(?,?,NULL)",
                    (name, config.model_dump_json()),
                )
            for (secret,) in db.execute(
                "SELECT secret FROM providers WHERE secret IS NOT NULL"
            ):
                self.cipher.decrypt(secret)
            db.commit()

    def query(self, sql, *params):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(sql, params)]

    def providers(self):
        rows = [
            dict(
                name=r["name"],
                configured=bool(r["secret"]) or r["name"] == "ollama",
                **Provider.model_validate_json(r["config"]).model_dump(exclude={"key"}),
            )
            for r in self.query("SELECT * FROM providers")
        ]
        return sorted(rows, key=lambda r: (r["priority"], r["name"]))

    def secret(self, name):
        value = self.query("SELECT secret FROM providers WHERE name=?", name)[0][
            "secret"
        ]
        return self.cipher.decrypt(value).decode() if value else None

    def save(self, name, config):
        raw = config.model_dump_json(exclude={"key"})
        if config.key is None:
            self.query("UPDATE providers SET config=? WHERE name=?", raw, name)
        else:
            key = config.key.get_secret_value()
            self.query(
                "UPDATE providers SET config=?,secret=? WHERE name=?",
                raw,
                self.cipher.encrypt(key.encode()) if key else None,
                name,
            )

    def characters(self):
        return [
            dict(id=r["id"], **Character.model_validate_json(r["config"]).model_dump())
            for r in self.query("SELECT * FROM characters")
        ]

    def trim(self, character, turns):
        # Invalidate pending replies before they can repopulate cleared memory.
        self.revisions[character] = self.revisions.get(character, 0) + 1
        self.query(
            """DELETE FROM history WHERE id IN (
          SELECT id FROM (
            SELECT id, row_number() OVER (PARTITION BY session ORDER BY id DESC) AS position
            FROM history WHERE character=?
          ) WHERE position>?
        )""",
            character,
            turns,
        )

    def remember(self, character, session, question, answer, turns, revision):
        if self.revisions.get(character, 0) != revision:
            return
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO history(character,session,question,answer) SELECT id,?,?,? FROM characters WHERE id=?",
                (session, question, answer, character),
            )
            db.execute(
                "DELETE FROM history WHERE id IN (SELECT id FROM history WHERE character=? AND session=? ORDER BY id DESC LIMIT -1 OFFSET ?)",
                (character, session, turns),
            )

    def stats(self, hours):
        since = (int(time.time()) // 3600 - hours + 1) * 3600
        base = " FROM requests WHERE ts>=?"
        return dict(
            start=since,
            series=self.query(
                "SELECT ts/3600*3600 AS hour,count(*) AS requests,sum(input+output) AS tokens"
                + base
                + " GROUP BY hour",
                since,
            ),
            totals=self.query(
                "SELECT count(*) AS requests,sum(input+output) AS tokens,sum(cost) AS cost,avg(ms) AS latency,sum(status!=200) AS errors,sum(measured=0) AS missing,sum(attempts-1) AS retries"
                + base,
                since,
            )[0],
            recent=self.query(
                "SELECT *" + base + " ORDER BY ts DESC,rowid DESC LIMIT 20", since
            ),
        )
