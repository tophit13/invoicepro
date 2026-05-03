import sqlite3
import uuid
from datetime import datetime

DB_PATH = "invoices.db"


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    c = _conn()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS documents (
        id               TEXT PRIMARY KEY,
        number           TEXT NOT NULL,
        doc_type         TEXT NOT NULL DEFAULT 'invoice',
        client_name      TEXT DEFAULT '',
        client_email     TEXT DEFAULT '',
        date             TEXT DEFAULT '',
        due_date         TEXT DEFAULT '',
        status           TEXT DEFAULT 'draft',
        project_overview TEXT DEFAULT '',
        payment_terms    TEXT DEFAULT 'Due on receipt',
        tax_rate         REAL DEFAULT 0,
        notes            TEXT DEFAULT '',
        token            TEXT UNIQUE,
        stripe_session_id TEXT DEFAULT '',
        created_at       TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at       TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS line_items (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        doc_id      TEXT NOT NULL,
        description TEXT DEFAULT '',
        qty         REAL DEFAULT 1,
        rate        REAL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS settings (
        key   TEXT PRIMARY KEY,
        value TEXT DEFAULT ''
    );

    INSERT OR IGNORE INTO settings VALUES
        ('business_name',    'My Business'),
        ('business_email',   ''),
        ('business_phone',   ''),
        ('business_address', ''),
        ('logo_url',         ''),
        ('primary_color',    '#0d9488'),
        ('next_invoice_num', '1'),
        ('next_proposal_num','1'),
        ('default_tax',      '0'),
        ('admin_password',        'admin123'),
        ('payment_instructions',  ''),
        ('stripe_pk',             ''),
        ('stripe_sk',             ''),
        ('stripe_webhook',        '');
    """)
    c.commit()
    c.close()


def get_settings():
    c = _conn()
    rows = c.execute("SELECT key, value FROM settings").fetchall()
    c.close()
    return {r['key']: r['value'] for r in rows}


def save_setting(key, value):
    c = _conn()
    c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
    c.commit()
    c.close()


def _next_number(doc_type):
    key = 'next_invoice_num' if doc_type == 'invoice' else 'next_proposal_num'
    prefix = 'INV' if doc_type == 'invoice' else 'PRO'
    c = _conn()
    val = int(c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()['value'])
    c.execute("UPDATE settings SET value=? WHERE key=?", (str(val + 1), key))
    c.commit()
    c.close()
    return f"{prefix}-{val:04d}"


def create_document(doc_type):
    doc_id = str(uuid.uuid4())
    number = _next_number(doc_type)
    token = uuid.uuid4().hex
    today = datetime.now().strftime('%Y-%m-%d')
    c = _conn()
    c.execute(
        "INSERT INTO documents (id, number, doc_type, date, token) VALUES (?, ?, ?, ?, ?)",
        (doc_id, number, doc_type, today, token)
    )
    c.commit()
    c.close()
    return doc_id


def get_document(doc_id):
    c = _conn()
    doc = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        c.close()
        return None, []
    items = c.execute("SELECT * FROM line_items WHERE doc_id=? ORDER BY id", (doc_id,)).fetchall()
    c.close()
    return dict(doc), [dict(i) for i in items]


def get_by_token(token):
    c = _conn()
    doc = c.execute("SELECT * FROM documents WHERE token=?", (token,)).fetchone()
    if not doc:
        c.close()
        return None, []
    items = c.execute("SELECT * FROM line_items WHERE doc_id=? ORDER BY id", (doc['id'],)).fetchall()
    c.close()
    return dict(doc), [dict(i) for i in items]


def update_document(doc_id, data):
    c = _conn()
    c.execute("""
        UPDATE documents SET
            client_name=?, client_email=?, date=?, due_date=?,
            project_overview=?, payment_terms=?, tax_rate=?, notes=?,
            status=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=?
    """, (
        data.get('client_name', ''),
        data.get('client_email', ''),
        data.get('date', ''),
        data.get('due_date', ''),
        data.get('project_overview', ''),
        data.get('payment_terms', ''),
        float(data.get('tax_rate', 0) or 0),
        data.get('notes', ''),
        data.get('status', 'draft'),
        doc_id,
    ))
    c.execute("DELETE FROM line_items WHERE doc_id=?", (doc_id,))
    for item in data.get('line_items', []):
        c.execute(
            "INSERT INTO line_items (doc_id, description, qty, rate) VALUES (?, ?, ?, ?)",
            (doc_id, item.get('description', ''), float(item.get('qty', 1) or 1),
             float(item.get('rate', 0) or 0))
        )
    c.commit()
    c.close()


def list_documents(doc_type, limit=200):
    c = _conn()
    rows = c.execute(
        "SELECT * FROM documents WHERE doc_type=? ORDER BY created_at DESC LIMIT ?",
        (doc_type, limit)
    ).fetchall()
    c.close()
    return [dict(r) for r in rows]


def delete_document(doc_id):
    c = _conn()
    c.execute("DELETE FROM line_items WHERE doc_id=?", (doc_id,))
    c.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    c.commit()
    c.close()


def mark_paid(doc_id, stripe_session_id=''):
    c = _conn()
    c.execute(
        "UPDATE documents SET status='paid', stripe_session_id=? WHERE id=?",
        (stripe_session_id, doc_id)
    )
    c.commit()
    c.close()


def mark_approved(doc_id):
    c = _conn()
    doc = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    items = c.execute("SELECT * FROM line_items WHERE doc_id=? ORDER BY id", (doc_id,)).fetchall()
    c.execute("UPDATE documents SET status='approved' WHERE id=?", (doc_id,))
    c.commit()
    c.close()

    new_id = str(uuid.uuid4())
    number = _next_number('invoice')
    token = uuid.uuid4().hex
    today = datetime.now().strftime('%Y-%m-%d')

    c = _conn()
    c.execute("""
        INSERT INTO documents
            (id, number, doc_type, client_name, client_email, date,
             project_overview, payment_terms, tax_rate, notes, token, status)
        SELECT ?, ?, 'invoice', client_name, client_email, ?,
               project_overview, payment_terms, tax_rate, notes, ?, 'draft'
        FROM documents WHERE id=?
    """, (new_id, number, today, token, doc_id))
    for item in items:
        c.execute(
            "INSERT INTO line_items (doc_id, description, qty, rate) VALUES (?, ?, ?, ?)",
            (new_id, item['description'], item['qty'], item['rate'])
        )
    c.commit()
    c.close()
    return new_id


def calc_totals(items, tax_rate):
    subtotal = sum(float(i.get('qty', 1)) * float(i.get('rate', 0)) for i in items)
    tax = subtotal * float(tax_rate or 0) / 100
    return subtotal, tax, subtotal + tax
