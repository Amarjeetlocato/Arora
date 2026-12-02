import sqlite3
import json
import pathlib
import datetime
import threading

class MemoryManager:
    def __init__(self, db_path="memory.db"):
        self.db_path = pathlib.Path(db_path)
        self._local = threading.local()
        self.init_db()

    def get_connection(self):
        """Returns a thread-local SQLite connection to prevent cross-thread blocking in GUI apps."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path, timeout=10.0)
            self._local.conn.row_factory = sqlite3.Row
            # Enable WAL mode for high concurrency and zero locks
            self._local.conn.execute("PRAGMA journal_mode=WAL;")
        return self._local.conn

    def init_db(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        # User profile & preferences
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_profile (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT
            )
        ''')

        # Long-term factual memory
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT,
                content TEXT,
                importance INTEGER DEFAULT 3,
                created_at TEXT
            )
        ''')

        # Project-specific memory & technical decisions
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS project_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_name TEXT,
                key TEXT,
                value TEXT,
                updated_at TEXT
            )
        ''')

        # Bugs, errors and successful fixes
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS bugs_and_fixes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                error_signature TEXT,
                cause TEXT,
                solution TEXT,
                verified BOOLEAN DEFAULT 0,
                created_at TEXT
            )
        ''')

        # Task history and unfinished tasks
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT,
                status TEXT DEFAULT 'pending',
                created_at TEXT,
                updated_at TEXT
            )
        ''')

        # Structured conversation history
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT,
                content TEXT,
                timestamp TEXT
            )
        ''')

        conn.commit()

    def set_profile(self, key, value):
        conn = self.get_connection()
        now = datetime.datetime.now().isoformat()
        conn.execute('INSERT OR REPLACE INTO user_profile (key, value, updated_at) VALUES (?, ?, ?)', (key, value, now))
        conn.commit()

    def get_profile(self, key):
        conn = self.get_connection()
        row = conn.execute('SELECT value FROM user_profile WHERE key = ?', (key,)).fetchone()
        return row['value'] if row else None

    def get_all_profile(self):
        conn = self.get_connection()
        rows = conn.execute('SELECT key, value FROM user_profile ORDER BY updated_at DESC').fetchall()
        return {row['key']: row['value'] for row in rows}

    def add_fact(self, category, content, importance=3):
        conn = self.get_connection()
        now = datetime.datetime.now().isoformat()
        conn.execute('INSERT INTO facts (category, content, importance, created_at) VALUES (?, ?, ?, ?)',
                     (category, content, importance, now))
        conn.commit()

    def add_or_update_rule(self, content, importance=5):
        """Stores a permanent user behavioral rule without creating exact duplicates."""
        conn = self.get_connection()
        now = datetime.datetime.now().isoformat()
        existing = conn.execute(
            "SELECT id FROM facts WHERE category = 'user_rule' AND content = ?",
            (content,),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE facts SET importance = ?, created_at = ? WHERE id = ?",
                (importance, now, existing["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO facts (category, content, importance, created_at) VALUES ('user_rule', ?, ?, ?)",
                (content, importance, now),
            )
        conn.commit()

    def get_user_rules(self, limit=15):
        conn = self.get_connection()
        rows = conn.execute(
            "SELECT category, content, importance, created_at FROM facts WHERE category = 'user_rule' ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_facts(self, min_importance=2):
        conn = self.get_connection()
        rows = conn.execute('SELECT category, content, importance FROM facts WHERE importance >= ? ORDER BY importance DESC, id DESC', (min_importance,)).fetchall()
        return [dict(row) for row in rows]

    def add_bug_fix(self, error_signature, cause, solution, verified=True):
        conn = self.get_connection()
        now = datetime.datetime.now().isoformat()
        conn.execute('INSERT INTO bugs_and_fixes (error_signature, cause, solution, verified, created_at) VALUES (?, ?, ?, ?, ?)',
                     (error_signature, cause, solution, 1 if verified else 0, now))
        conn.commit()

    def verify_bug_fix(self, error_signature, solution):
        """Marks the latest matching unverified bug_fix as verified, or records a new verified fix."""
        conn = self.get_connection()
        row = conn.execute(
            'SELECT id FROM bugs_and_fixes WHERE error_signature = ? AND verified = 0 ORDER BY id DESC LIMIT 1',
            (error_signature,),
        ).fetchone()
        if row:
            conn.execute(
                'UPDATE bugs_and_fixes SET solution = ?, verified = 1 WHERE id = ?',
                (solution, row['id']),
            )
            conn.commit()
        else:
            self.add_bug_fix(error_signature, cause="User-verified correction", solution=solution, verified=True)

    def get_recent_verified_fixes(self, limit=5):
        conn = self.get_connection()
        rows = conn.execute(
            'SELECT error_signature, cause, solution FROM bugs_and_fixes WHERE verified = 1 ORDER BY id DESC LIMIT ?',
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_bug_fix(self, error_signature):
        conn = self.get_connection()
        row = conn.execute('SELECT cause, solution FROM bugs_and_fixes WHERE error_signature LIKE ? AND verified = 1', (f'%{error_signature}%',)).fetchone()
        return dict(row) if row else None

    def add_task(self, description):
        conn = self.get_connection()
        now = datetime.datetime.now().isoformat()
        cursor = conn.cursor()
        cursor.execute('INSERT INTO tasks (description, status, created_at, updated_at) VALUES (?, ?, ?, ?)',
                       (description, 'pending', now, now))
        conn.commit()
        return cursor.lastrowid

    def get_pending_tasks(self):
        conn = self.get_connection()
        rows = conn.execute('SELECT id, description, created_at FROM tasks WHERE status = "pending"').fetchall()
        return [dict(row) for row in rows]

    def complete_task(self, task_id):
        conn = self.get_connection()
        now = datetime.datetime.now().isoformat()
        conn.execute('UPDATE tasks SET status = "completed", updated_at = ? WHERE id = ?', (now, task_id))
        conn.commit()

    def log_message(self, role, content):
        conn = self.get_connection()
        now = datetime.datetime.now().isoformat()
        conn.execute('INSERT INTO conversations (role, content, timestamp) VALUES (?, ?, ?)', (role, content, now))
        conn.commit()

    def get_recent_conversations(self, limit=20):
        conn = self.get_connection()
        rows = conn.execute('SELECT role, content FROM conversations ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    def close(self):
        if hasattr(self._local, "conn") and self._local.conn:
            self._local.conn.close()
            self._local.conn = None
