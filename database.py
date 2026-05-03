import sqlite3

DB_PATH = "chats.db"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role       TEXT NOT NULL,
            content    TEXT NOT NULL,
            timestamp  DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def log_message(session_id, role, content):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO conversations (session_id, role, content) VALUES (?, ?, ?)",
        (session_id, role, content)
    )
    conn.commit()
    conn.close()


def get_sessions(limit=50):
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("""
        SELECT session_id,
               COUNT(*) as msg_count,
               MIN(timestamp) as started,
               MAX(timestamp) as last_msg
        FROM conversations
        GROUP BY session_id
        ORDER BY last_msg DESC
        LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return rows


def get_session_messages(session_id):
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT role, content, timestamp FROM conversations WHERE session_id = ? ORDER BY timestamp",
        (session_id,)
    ).fetchall()
    conn.close()
    return rows
