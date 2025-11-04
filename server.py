from flask import Flask, request, jsonify, render_template_string
import sqlite3
import threading
import time
from datetime import datetime, timedelta
import os

DB_PATH = "presence.db"
PRESENCE_TTL = 90        
CLEANUP_INTERVAL = 15    

app = Flask(__name__)

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS presence (
        client_id TEXT PRIMARY KEY,
        name TEXT,
        ip TEXT,
        last_seen TEXT,
        present INTEGER DEFAULT 0,
        total_online_seconds REAL DEFAULT 0,
        session_start TEXT
    )
    """)
    conn.commit()

    existing_cols = [r[1] for r in cur.execute("PRAGMA table_info(presence)")]

    if "total_online_seconds" not in existing_cols:
        cur.execute("ALTER TABLE presence ADD COLUMN total_online_seconds REAL DEFAULT 0")
    if "session_start" not in existing_cols:
        cur.execute("ALTER TABLE presence ADD COLUMN session_start TEXT")

    conn.commit()
    conn.close()


def upsert_presence(client_id, name, ip, ts, present=False):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute(
        "SELECT present, last_seen, total_online_seconds, session_start FROM presence WHERE client_id=?",
        (client_id,),
    )
    row = cur.fetchone()
    now_ts = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")

    if row:
        last_present, last_seen, total_online, session_start = row

        if not session_start:
            session_start = ts

        try:
            last_ts = datetime.strptime(last_seen, "%Y-%m-%d %H:%M:%S")
            delta = (now_ts - last_ts).total_seconds()
        except:
            delta = 0

        if last_present:
            total_online += delta


        if present and not last_present:
            session_start = ts

        cur.execute(
            """
            UPDATE presence
            SET name=?, ip=?, last_seen=?, present=?, total_online_seconds=?, session_start=?
            WHERE client_id=?
            """,
            (name, ip, ts, int(present), total_online, session_start, client_id),
        )

    else:
        cur.execute(
            """
            INSERT INTO presence(client_id, name, ip, last_seen, present, total_online_seconds, session_start)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (client_id, name, ip, ts, int(present), 0, ts),
        )

    conn.commit()
    conn.close()

def get_all():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT client_id, name, ip, last_seen, present, total_online_seconds FROM presence"
    )
    rows = cur.fetchall()
    conn.close()

    now = datetime.now().timestamp()
    recs = []

    for r in rows:
        client_id, name, ip, ts, present, total_online = r
        try:
            ts_value = (
                datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").timestamp() if ts else 0
            )
        except:
            ts_value = 0

        is_online = (now - ts_value) <= PRESENCE_TTL

        recs.append(
            {
                "client_id": client_id,
                "name": name,
                "ip": ip,
                "last_seen": ts,
                "present": present,
                "is_online": is_online,
                "total_online_seconds": total_online,
            }
        )
    return recs

def cleanup_loop():
    while True:
        now = datetime.now()
        cutoff = now - timedelta(hours=24)
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM presence WHERE last_seen < ?",
            (cutoff.strftime("%Y-%m-%d %H:%M:%S"),),
        )
        conn.commit()
        conn.close()
        time.sleep(CLEANUP_INTERVAL)


@app.route("/heartbeat", methods=["POST"])
def heartbeat():
    data = request.get_json(force=True)
    client_id = data.get("client_id")
    name = data.get("name", "Unknown")
    present = data.get("present", False)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ip = request.remote_addr
    upsert_presence(client_id, name, ip, ts, present=present)
    return jsonify({"status": "ok"}), 200


@app.route("/api/presence", methods=["GET"])
def api_presence():
    recs = get_all()
    return jsonify(recs)


@app.route("/")
def index():
    recs = get_all()

    html = """
    <!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Realtime Presence Monitor</title>
    <meta http-equiv="refresh" content="3">

    <style>
        body {
            font-family: Arial, sans-serif;
            background: url('/static/kantor-walikota.jpg') no-repeat center center fixed;
            background-size: cover;
            margin: 0;
            padding: 0;
        }

        h2 {
            text-align: center;
            background: rgba(20, 66, 139, 0.85);
            color: white;
            padding: 15px;
            border-radius: 6px;
            width: 90%;
            margin: 20px auto;
        }

        table {
            border-collapse: collapse;
            width: 90%;
            margin: 30px auto;
            background: rgba(255, 255, 255, 0.92);
            box-shadow: 0 0 15px rgba(0,0,0,0.25);
            border-radius: 8px;
            overflow: hidden;
        }

        th {
            background: #14428B;
            color: white;
            padding: 12px 15px;
        }

        td {
            padding: 10px 15px;
            text-align: center;
            border-bottom: 1px solid #ddd;
        }

        .online { color: green; font-weight: bold; }
        .offline { color: red; font-weight: bold; }
    </style>
</head>
<body>

<h2>Realtime Presence Monitor</h2>

<table>
    <tr>
        <th>Client ID</th>
        <th>Nama</th>
        <th>IP</th>
        <th>Last Seen</th>
        <th>Status</th>
        <th>Total Online</th>
    </tr>

    {% for r in records %}
    <tr>
        <td>{{ r.client_id }}</td>
        <td>{{ r.name }}</td>
        <td>{{ r.ip }}</td>
        <td>{{ r.last_seen }}</td>
        <td>
            {% if r.present %}
                <span class="online">ONLINE</span>
            {% else %}
                <span class="offline">OFFLINE</span>
            {% endif %}
        </td>
        <td>
            {{ (r.total_online_seconds // 3600)|int }}h
            {{ ((r.total_online_seconds % 3600)//60)|int }}m
            {{ (r.total_online_seconds % 60)|int }}s
        </td>
    </tr>
    {% endfor %}
</table>

</body>
</html>

    """

    return render_template_string(html, records=recs)


if __name__ == "__main__":
    init_db()
    t = threading.Thread(target=cleanup_loop, daemon=True)
    t.start()
    app.run(host="0.0.0.0", port=5000, debug=True)
