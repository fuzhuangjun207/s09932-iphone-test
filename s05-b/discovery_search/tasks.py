"""S05-B2/B2.1 persistent search-task queue with crash recovery.

Tasks are checkpointed in SQLite.  Each task_key is a deterministic
hash of (channel, mode, normalized query) so re-enqueueing the same
keyword/platform/mode never duplicates.  Claiming is atomic:
BEGIN IMMEDIATE + conditional UPDATE ... WHERE status='pending', so
concurrent workers (separate connections/processes) can never claim
the same task twice.  A worker claim stamps worker_id + heartbeat +
lease; recover_stale() returns expired-heartbeat running tasks to
pending with exponential backoff (or failed when attempts are
exhausted) while completed tasks are never re-run.  Login-takeover
tickets are persisted in takeover_tickets bound 1:1 to a task, so a
restart loses neither the ticket nor its verification/pause state;
login expiry supersedes the ticket and re-parks the same task.
Login may only be confirmed with page-state verification evidence
(state=logged_in_accessible) -- a user reply alone never resumes.
"""
import hashlib, json, re, sqlite3, time, uuid
from .dual_mode import choose_mode, DIRECT, LOGIN_TAKEOVER

SCHEMA = """
CREATE TABLE IF NOT EXISTS search_tasks(
 task_key TEXT PRIMARY KEY, channel_id TEXT, mode TEXT, query_text TEXT,
 status TEXT, attempts INTEGER DEFAULT 0, max_attempts INTEGER DEFAULT 3,
 heartbeat_at REAL, next_retry_at REAL DEFAULT 0,
 result_json TEXT, failure_reason TEXT,
 created_at REAL, updated_at REAL,
 worker_id TEXT, lease_expires_at REAL, takeover_ticket_id TEXT,
 pause_reason TEXT);
CREATE TABLE IF NOT EXISTS takeover_tickets(
 ticket_id TEXT PRIMARY KEY, task_key TEXT NOT NULL,
 channel_id TEXT, query_text TEXT, state TEXT,
 created_at REAL, expires_at REAL, verified_at REAL,
 verification_json TEXT, pause_reason TEXT, result_json TEXT,
 superseded_by TEXT, updated_at REAL);
CREATE INDEX IF NOT EXISTS idx_tickets_task
 ON takeover_tickets(task_key, created_at);
"""

_TASK_COLUMNS = {"worker_id": "TEXT", "lease_expires_at": "REAL",
                 "takeover_ticket_id": "TEXT", "pause_reason": "TEXT"}


def normalize_query(query):
    return re.sub(r"\s+", " ", str(query)).strip()


def task_key(channel_id, mode, query):
    return hashlib.sha256(
        f"{channel_id}|{mode}|{normalize_query(query)}"
        .encode()).hexdigest()[:24]


def backoff_seconds(attempts):
    """Exponential backoff: 60, 120, 240, ... capped at 3600."""
    return min(3600, 60 * (2 ** max(0, int(attempts) - 1)))


class TaskQueue:
    def __init__(self, db_path=":memory:"):
        # isolation_level=None: explicit BEGIN IMMEDIATE for claims;
        # busy_timeout lets concurrent workers serialize instead of
        # erroring or double-claiming.
        self.conn = sqlite3.connect(str(db_path), timeout=30,
                                    isolation_level=None,
                                    check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout=10000")
        if str(db_path) != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        cols = {r[1] for r in self.conn.execute(
            "PRAGMA table_info(search_tasks)")}
        for name, typ in _TASK_COLUMNS.items():
            if name not in cols:  # migrate pre-B2.1 databases in place
                self.conn.execute(
                    f"ALTER TABLE search_tasks ADD COLUMN {name} {typ}")

    def enqueue(self, channel_id, query, mode=None, max_attempts=3):
        mode = choose_mode(channel_id, mode)
        query = normalize_query(query)
        if not query:
            raise ValueError("empty_query")
        key = task_key(channel_id, mode, query)
        now = time.time()
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO search_tasks(task_key,channel_id,"
            "mode,query_text,status,attempts,max_attempts,heartbeat_at,"
            "next_retry_at,result_json,failure_reason,created_at,"
            "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (key, channel_id, mode, query, "pending", 0, max_attempts,
             None, 0, None, None, now, now))
        return {"task_key": key, "channel_id": channel_id, "mode": mode,
                "query": query, "created": cur.rowcount == 1}

    def enqueue_batch(self, items):
        return [self.enqueue(i["channel_id"], i["query"], i.get("mode"))
                for i in items]

    def get_task(self, key):
        row = self.conn.execute(
            "SELECT * FROM search_tasks WHERE task_key=?",
            (key,)).fetchone()
        return dict(row) if row else None

    def claim_next(self, now=None, worker_id=None, lease_seconds=600):
        """Atomically claim one due pending task for this worker.
        BEGIN IMMEDIATE takes the write lock before SELECT, and the
        UPDATE is conditional on status='pending'; a second worker
        therefore either blocks (busy_timeout) or sees the task as
        already running -- duplicate claims are impossible.
        Takeover tasks park in awaiting_user_login instead."""
        now = now or time.time()
        worker_id = worker_id or ("worker-" + uuid.uuid4().hex[:12])
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.conn.execute(
                "SELECT * FROM search_tasks WHERE status='pending' "
                "AND next_retry_at<=? ORDER BY created_at,task_key "
                "LIMIT 1", (now,)).fetchone()
            if not row:
                self.conn.execute("COMMIT")
                return None
            if row["mode"] == LOGIN_TAKEOVER:
                cur = self.conn.execute(
                    "UPDATE search_tasks SET "
                    "status='awaiting_user_login',worker_id=?,"
                    "updated_at=? WHERE task_key=? AND status='pending'",
                    (worker_id, now, row["task_key"]))
                if cur.rowcount != 1:
                    self.conn.execute("ROLLBACK")
                    return None
                self.conn.execute("COMMIT")
                return {**dict(row), "status": "awaiting_user_login",
                        "worker_id": worker_id,
                        "action":
                            "create_takeover_ticket_and_wait_for_user"}
            cur = self.conn.execute(
                "UPDATE search_tasks SET status='running',"
                "heartbeat_at=?,lease_expires_at=?,worker_id=?,"
                "attempts=attempts+1,updated_at=? WHERE task_key=? "
                "AND status='pending' AND next_retry_at<=?",
                (now, now + lease_seconds, worker_id, now,
                 row["task_key"], now))
            if cur.rowcount != 1:
                self.conn.execute("ROLLBACK")
                return None
            self.conn.execute("COMMIT")
            return {**dict(row), "status": "running",
                    "worker_id": worker_id, "heartbeat_at": now,
                    "lease_expires_at": now + lease_seconds,
                    "attempts": row["attempts"] + 1}
        except Exception:
            try:
                self.conn.execute("ROLLBACK")
            except Exception:
                pass
            raise

    def heartbeat(self, key, now=None, worker_id=None):
        now = now or time.time()
        sql = ("UPDATE search_tasks SET heartbeat_at=?,"
               "lease_expires_at=? WHERE task_key=? "
               "AND status='running'")
        args = [now, now + 600, key]
        if worker_id:
            sql += " AND worker_id=?"
            args.append(worker_id)
        self.conn.execute(sql, args)

    def complete(self, key, result):
        cur = self.conn.execute(
            "UPDATE search_tasks SET status='completed',result_json=?,"
            "failure_reason=NULL,pause_reason=NULL,updated_at=? "
            "WHERE task_key=? AND status='running'",
            (json.dumps(result, ensure_ascii=False), time.time(), key))
        if cur.rowcount != 1:
            raise ValueError(f"cannot_complete_task:{key}")
        return "completed"

    def fail(self, key, reason, retryable=True, now=None):
        now = now or time.time()
        row = self.get_task(key)
        if not row:
            raise ValueError(f"unknown_task:{key}")
        if row["status"] == "completed":
            raise ValueError(f"cannot_fail_completed_task:{key}")
        if retryable and row["attempts"] < row["max_attempts"]:
            cur = self.conn.execute(
                "UPDATE search_tasks SET status='pending',"
                "next_retry_at=?,failure_reason=?,worker_id=NULL,"
                "updated_at=? WHERE task_key=? AND status IN "
                "('running','awaiting_user_login','paused')",
                (now + backoff_seconds(row["attempts"]), reason, now,
                 key))
            if cur.rowcount != 1:
                raise ValueError(f"cannot_fail_task:{key}")
            return "pending_retry_scheduled"
        cur = self.conn.execute(
            "UPDATE search_tasks SET status='failed',failure_reason=?,"
            "worker_id=NULL,updated_at=? WHERE task_key=? AND status "
            "IN ('running','awaiting_user_login','paused','pending')",
            (reason, now, key))
        if cur.rowcount != 1:
            raise ValueError(f"cannot_fail_task:{key}")
        return "failed"

    def bind_takeover_ticket(self, key, ticket_id, channel_id, query,
                             expires_at):
        now = time.time()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            task = self.get_task(key)
            if not task:
                raise ValueError(f"unknown_task:{key}")
            if task["status"] == "completed":
                raise ValueError("completed_task_never_rerun")
            self.conn.execute(
                "INSERT INTO takeover_tickets(ticket_id,task_key,"
                "channel_id,query_text,state,created_at,expires_at,"
                "updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (ticket_id, key, channel_id, query,
                 "awaiting_user_login", now, expires_at, now))
            cur = self.conn.execute(
                "UPDATE search_tasks SET status='awaiting_user_login',"
                "takeover_ticket_id=?,pause_reason=NULL,updated_at=? "
                "WHERE task_key=? AND status IN ('pending',"
                "'awaiting_user_login','paused','running')",
                (ticket_id, now, key))
            if cur.rowcount != 1:
                raise ValueError(f"cannot_bind_ticket_to_task:{key}")
            self.conn.execute("COMMIT")
        except Exception:
            try:
                self.conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        return self.get_ticket(ticket_id)

    def get_ticket(self, ticket_id):
        row = self.conn.execute(
            "SELECT * FROM takeover_tickets WHERE ticket_id=?",
            (ticket_id,)).fetchone()
        return dict(row) if row else None

    def tickets_for_task(self, key):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM takeover_tickets WHERE task_key=? "
            "ORDER BY created_at", (key,))]

    def active_ticket_for_task(self, key):
        row = self.conn.execute(
            "SELECT * FROM takeover_tickets WHERE task_key=? AND state "
            "NOT IN ('completed','expired','cancelled','failed') "
            "ORDER BY created_at DESC LIMIT 1", (key,)).fetchone()
        return dict(row) if row else None

    def update_ticket(self, ticket_id, state, pause_reason=None,
                      result_json=None, superseded_by=None):
        cur = self.conn.execute(
            "UPDATE takeover_tickets SET state=?,pause_reason=?,"
            "result_json=COALESCE(?,result_json),"
            "superseded_by=COALESCE(?,superseded_by),updated_at=? "
            "WHERE ticket_id=?",
            (state, pause_reason, result_json, superseded_by,
             time.time(), ticket_id))
        if cur.rowcount != 1:
            raise ValueError(f"unknown_takeover_ticket:{ticket_id}")
        return state

    def confirm_login_verified(self, key, ticket_id, verification,
                               now=None):
        """Resume a parked task ONLY with page-state evidence."""
        now = now or time.time()
        if not verification or verification.get("state") != \
                "logged_in_accessible":
            raise ValueError(
                "login_verification_required_page_evidence_not_user_"
                "reply")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            cur = self.conn.execute(
                "UPDATE search_tasks SET status='running',"
                "heartbeat_at=?,lease_expires_at=?,attempts=attempts+1,"
                "pause_reason=NULL,updated_at=? WHERE task_key=? AND "
                "status IN ('awaiting_user_login','paused') AND "
                "takeover_ticket_id=?",
                (now, now + 600, now, key, ticket_id))
            if cur.rowcount != 1:
                raise ValueError(f"task_not_awaiting_login:{key}")
            self.conn.execute(
                "UPDATE takeover_tickets SET state='user_logged_in',"
                "verified_at=?,verification_json=?,pause_reason=NULL,"
                "updated_at=? WHERE ticket_id=?",
                (now, json.dumps(verification, ensure_ascii=False),
                 now, ticket_id))
            self.conn.execute("COMMIT")
        except Exception:
            try:
                self.conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        return "running"

    def confirm_login_and_resume(self, key, verification=None,
                                 ticket_id=None):
        """Back-compat name; now REQUIRES verification evidence."""
        task = self.get_task(key)
        if not task:
            raise ValueError(f"unknown_task:{key}")
        return self.confirm_login_verified(
            key, ticket_id or task.get("takeover_ticket_id"),
            verification)

    def pause_task(self, key, reason):
        cur = self.conn.execute(
            "UPDATE search_tasks SET status='paused',pause_reason=?,"
            "updated_at=? WHERE task_key=? AND status IN ('running',"
            "'awaiting_user_login')",
            (reason, time.time(), key))
        if cur.rowcount != 1:
            raise ValueError(f"cannot_pause_task:{key}")
        return "paused"

    def resume_paused_to_running(self, key, now=None):
        now = now or time.time()
        cur = self.conn.execute(
            "UPDATE search_tasks SET status='running',heartbeat_at=?,"
            "lease_expires_at=?,pause_reason=NULL,updated_at=? WHERE "
            "task_key=? AND status='paused'",
            (now, now + 600, now, key))
        if cur.rowcount != 1:
            raise ValueError(f"task_not_paused:{key}")
        return "running"

    def resume_task(self, key, now=None):
        """Paused -> pending (due immediately); completed untouched."""
        now = now or time.time()
        cur = self.conn.execute(
            "UPDATE search_tasks SET status='pending',next_retry_at=?,"
            "pause_reason=NULL,worker_id=NULL,updated_at=? WHERE "
            "task_key=? AND status='paused'", (now, now, key))
        if cur.rowcount != 1:
            raise ValueError(f"task_not_paused:{key}")
        return "pending"

    def cancel_task(self, key):
        cur = self.conn.execute(
            "UPDATE search_tasks SET status='cancelled',worker_id=NULL,"
            "updated_at=? WHERE task_key=? AND status IN ('pending',"
            "'running','awaiting_user_login','paused')",
            (time.time(), key))
        if cur.rowcount != 1:
            raise ValueError(f"cannot_cancel_task:{key}")
        return "cancelled"

    def mark_login_expired(self, key, ticket_id=None):
        """Session expired: re-park the same task for re-takeover."""
        cur = self.conn.execute(
            "UPDATE search_tasks SET status='awaiting_user_login',"
            "pause_reason='login_expired',worker_id=NULL,updated_at=? "
            "WHERE task_key=? AND status IN ('running','paused',"
            "'awaiting_user_login')", (time.time(), key))
        if cur.rowcount != 1:
            raise ValueError(f"cannot_mark_login_expired:{key}")
        return "awaiting_user_login"

    def recover_stale(self, stale_after_seconds=600, now=None):
        """Crash recovery: stale running -> pending with exponential
        backoff (attempts already counted at claim); exhausted ->
        failed; completed/paused/awaiting untouched.  Each update is
        conditional on the row still being stale-running."""
        now = now or time.time()
        cutoff = now - stale_after_seconds
        rows = self.conn.execute(
            "SELECT task_key,attempts,max_attempts FROM search_tasks "
            "WHERE status='running' AND heartbeat_at<?",
            (cutoff,)).fetchall()
        recovered, exhausted = [], []
        for r in rows:
            if r["attempts"] >= r["max_attempts"]:
                cur = self.conn.execute(
                    "UPDATE search_tasks SET status='failed',"
                    "failure_reason='worker_crash_attempts_exhausted',"
                    "worker_id=NULL,updated_at=? WHERE task_key=? AND "
                    "status='running' AND heartbeat_at<?",
                    (now, r["task_key"], cutoff))
                if cur.rowcount == 1:
                    exhausted.append(r["task_key"])
            else:
                cur = self.conn.execute(
                    "UPDATE search_tasks SET status='pending',"
                    "failure_reason='recovered_after_worker_crash',"
                    "next_retry_at=?,worker_id=NULL,updated_at=? "
                    "WHERE task_key=? AND status='running' AND "
                    "heartbeat_at<?",
                    (now + backoff_seconds(r["attempts"]), now,
                     r["task_key"], cutoff))
                if cur.rowcount == 1:
                    recovered.append(r["task_key"])
        return {"recovered_to_pending": recovered,
                "failed_exhausted": exhausted,
                "completed_untouched": self.stats()["completed"]}

    def stats(self):
        by = {r[0]: r[1] for r in self.conn.execute(
            "SELECT status,COUNT(*) FROM search_tasks GROUP BY status")}
        return {"total_tasks": sum(by.values()),
                "pending": by.get("pending", 0),
                "running": by.get("running", 0),
                "awaiting_user_login": by.get("awaiting_user_login", 0),
                "completed": by.get("completed", 0),
                "failed": by.get("failed", 0),
                "by_status": by}
