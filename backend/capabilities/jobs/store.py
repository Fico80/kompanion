"""Job application storage (own tables in memory.db, created on first use).

One row per application; every recognised mail is kept in job_mails (also as
"already scanned" marker, keyed by Message-ID) and linked to its application.

Manual corrections (status, archive, rename, "not an application") are also kept in
job_overrides, keyed by the application's FIRST mail. When the recognition rules
improve, everything is re-read (scanner.rebuild) and the overrides are re-applied.
"""
import threading
from datetime import datetime

import memory

from . import classifier as c

_schema_ready = False
_schema_lock = threading.Lock()
_write_lock = threading.Lock()


def _ensure_schema() -> None:
    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock, memory._conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS job_applications (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                company      TEXT NOT NULL DEFAULT '',
                company_key  TEXT NOT NULL DEFAULT '',
                company_from TEXT NOT NULL DEFAULT 'sender',
                domains      TEXT NOT NULL DEFAULT '',
                position     TEXT NOT NULL DEFAULT '',
                status       TEXT NOT NULL,
                created      TEXT NOT NULL,
                updated      TEXT NOT NULL,
                archived     INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS job_mails (
                message_id TEXT PRIMARY KEY,
                app_id     INTEGER,
                account    TEXT NOT NULL DEFAULT 'main',
                uid        TEXT NOT NULL DEFAULT '',
                date       TEXT NOT NULL DEFAULT '',
                status     TEXT,
                subject    TEXT NOT NULL DEFAULT '',
                sender     TEXT NOT NULL DEFAULT ''
            )
        """)
        conn.execute("CREATE TABLE IF NOT EXISTS job_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS job_overrides (
                anchor   TEXT PRIMARY KEY,
                status   TEXT,
                archived INTEGER,
                company  TEXT,
                position TEXT,
                deleted  INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.commit()
    _schema_ready = True


# -- Meta (last scan) -------------------------------------------------------------

def get_meta(key: str) -> str | None:
    _ensure_schema()
    with memory._conn() as conn:
        row = conn.execute("SELECT value FROM job_meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(key: str, value: str) -> None:
    _ensure_schema()
    with memory._conn() as conn:
        conn.execute("INSERT OR REPLACE INTO job_meta (key, value) VALUES (?, ?)", (key, value))
        conn.commit()


def known_message_ids(ids: list[str]) -> set[str]:
    _ensure_schema()
    if not ids:
        return set()
    known = set()
    with memory._conn() as conn:
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            rows = conn.execute(f"SELECT message_id FROM job_mails WHERE message_id IN ({','.join('?' * len(chunk))})",
                                chunk).fetchall()
            known |= {r["message_id"] for r in rows}
    return known


def mark_ignored(message_id: str) -> None:
    """Remember a mail that is not about an application, so it is never fetched again."""
    _ensure_schema()
    with memory._conn() as conn:
        conn.execute("INSERT OR IGNORE INTO job_mails (message_id, app_id) VALUES (?, NULL)", (message_id,))
        conn.commit()


# -- Matching -------------------------------------------------------------------------

def _domains(row) -> set[str]:
    return {d for d in (row["domains"] or "").split(",") if d}


def _find_application(conn, company: str, domain: str, position: str | None, status: str):
    """Best existing application for a mail, or None (-> new application).

    1. same company (or same company mail domain) AND same position
    2. an open application of that company where one side has no position yet
    3. for answers (not applied/received): the newest application of that company
    """
    rows = conn.execute("SELECT * FROM job_applications ORDER BY updated DESC").fetchall()
    same = [r for r in rows if c.same_company_name(company, r["company"]) or (domain and domain in _domains(r))]
    if not same:
        return None
    if position:
        for r in same:
            if c.same_position(position, r["position"]):
                return r
    for r in same:
        if r["status"] not in c.CLOSED and (not position or not r["position"]):
            return r
    if status not in ("applied", "received") and not position:
        return same[0]
    return None


def record_mail(mail: dict, info: dict) -> int:
    """Store one recognised mail and update/create its application. Returns the application id.

    mail: {message_id, account, uid, date, subject, sender, sender_addr}
    info: {status, company, position, company_from} (status already resolved, never None)
    """
    _ensure_schema()
    status = info["status"]
    company = info.get("company") or ""
    key = c.company_key(company)
    domain = c.sender_domain(mail.get("sender_addr", ""))
    position = info.get("position") or ""
    date = mail.get("date") or datetime.now().astimezone().isoformat(timespec="minutes")
    with _write_lock, memory._conn() as conn:
        app = _find_application(conn, company, domain, position or None, status)
        if app is None:
            cur = conn.execute(
                "INSERT INTO job_applications (company, company_key, company_from, domains, position, status, created, updated)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (company, key, info.get("company_from", "sender"), domain, position, status, date, date))
            app_id = cur.lastrowid
        else:
            app_id = app["id"]
            updates = {}
            # Later stages win; a late "received" never downgrades an interview or rejection.
            if date >= app["updated"] and c.STATUS_RANK[status] >= c.STATUS_RANK.get(app["status"], 0):
                updates["status"] = status
            if date > app["updated"]:
                updates["updated"] = date
            if position and not app["position"]:
                updates["position"] = position
            # A company name from a subject ("Deine Bewerbung bei Siemens") beats one guessed from the sender.
            if company and (not app["company"] or (info.get("company_from") == "subject" and app["company_from"] != "subject")):
                updates.update(company=company, company_key=key, company_from=info.get("company_from", "sender"))
            if domain and domain not in _domains(app):
                updates["domains"] = ",".join(sorted(_domains(app) | {domain}))
            if status in ("interview", "offer", "message") and app["archived"]:
                updates["archived"] = 0   # news on an archived application brings it back
            if updates:
                conn.execute(f"UPDATE job_applications SET {', '.join(f'{k} = ?' for k in updates)} WHERE id = ?",
                             (*updates.values(), app_id))
        conn.execute(
            "INSERT OR REPLACE INTO job_mails (message_id, app_id, account, uid, date, status, subject, sender)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (mail["message_id"], app_id, mail.get("account", "main"), str(mail.get("uid", "")), date, status,
             mail.get("subject", "")[:300], mail.get("sender", "")[:120]))
        conn.commit()
    return app_id


# -- Reading / editing ------------------------------------------------------------------

def list_applications(include_archived: bool = False) -> list[dict]:
    _ensure_schema()
    with memory._conn() as conn:
        apps = conn.execute("SELECT * FROM job_applications" + ("" if include_archived else " WHERE archived = 0")
                            + " ORDER BY updated DESC").fetchall()
        mails = conn.execute("SELECT * FROM job_mails WHERE app_id IS NOT NULL ORDER BY date").fetchall()
    history: dict[int, list[dict]] = {}
    for m in mails:
        history.setdefault(m["app_id"], []).append({
            "message_id": m["message_id"],
            "date": m["date"], "status": m["status"], "status_label": c.STATUS_LABELS.get(m["status"], ""),
            "subject": m["subject"], "sender": m["sender"], "uid": m["uid"], "account": m["account"],
        })
    result = []
    for a in apps:
        hist = history.get(a["id"], [])
        result.append({
            "id": a["id"], "company": a["company"] or "Unbekannte Firma", "position": a["position"],
            "status": a["status"], "status_label": c.STATUS_LABELS.get(a["status"], a["status"]),
            "created": a["created"], "updated": a["updated"], "archived": bool(a["archived"]),
            "history": hist,
            "last_mail": hist[-1] if hist else None,
        })
    return result


def _anchor(conn, app_id: int) -> str | None:
    row = conn.execute("SELECT message_id FROM job_mails WHERE app_id = ? ORDER BY date, message_id LIMIT 1",
                       (app_id,)).fetchone()
    return row["message_id"] if row else None


def _remember_override(conn, app_id: int, **fields) -> None:
    """Keep a manual correction so a rebuild can re-apply it (merged with earlier ones)."""
    anchor = _anchor(conn, app_id)
    if anchor is None:
        return
    conn.execute("INSERT OR IGNORE INTO job_overrides (anchor) VALUES (?)", (anchor,))
    conn.execute(f"UPDATE job_overrides SET {', '.join(f'{k} = ?' for k in fields)} WHERE anchor = ?",
                 (*fields.values(), anchor))


def update_application(app_id: int, status: str | None = None, archived: bool | None = None,
                       company: str | None = None, position: str | None = None,
                       _remember: bool = True) -> bool:
    """Manual corrections from the dashboard (wrong status, hide, rename)."""
    _ensure_schema()
    updates = {}
    override = {}
    if status is not None:
        if status not in c.STATUS_RANK:
            raise ValueError("invalid status")
        updates["status"] = override["status"] = status
    if archived is not None:
        updates["archived"] = override["archived"] = int(archived)
    if company is not None:
        company = company.strip()[:60]
        updates.update(company=company, company_key=c.company_key(company), company_from="subject")
        override["company"] = company
    if position is not None:
        updates["position"] = override["position"] = position.strip()[:120]
    if not updates:
        return True
    with _write_lock, memory._conn() as conn:
        cur = conn.execute(f"UPDATE job_applications SET {', '.join(f'{k} = ?' for k in updates)} WHERE id = ?",
                           (*updates.values(), app_id))
        if cur.rowcount and _remember:
            _remember_override(conn, app_id, **override)
        conn.commit()
    return cur.rowcount > 0


def delete_application(app_id: int, _remember: bool = True) -> bool:
    """Remove an application that isn't one (its mails stay marked as scanned, so it won't come back)."""
    _ensure_schema()
    with _write_lock, memory._conn() as conn:
        if _remember:
            _remember_override(conn, app_id, deleted=1)
        cur = conn.execute("DELETE FROM job_applications WHERE id = ?", (app_id,))
        conn.execute("UPDATE job_mails SET app_id = NULL WHERE app_id = ?", (app_id,))
        conn.commit()
    return cur.rowcount > 0


# -- Rebuild (after the recognition rules changed) -------------------------------------------

def reset_for_rebuild() -> str | None:
    """Forget applications and scanned mails (overrides stay). Returns the oldest known mail date."""
    _ensure_schema()
    with _write_lock, memory._conn() as conn:
        row = conn.execute("SELECT MIN(date) AS d FROM job_mails WHERE date != ''").fetchone()
        conn.execute("DELETE FROM job_applications")
        conn.execute("DELETE FROM job_mails")
        conn.execute("DELETE FROM job_meta WHERE key = 'last_scan'")
        conn.commit()
    return row["d"] if row else None


def apply_overrides() -> int:
    """Re-apply manual corrections to the rebuilt applications. Returns how many were applied."""
    _ensure_schema()
    with memory._conn() as conn:
        overrides = conn.execute("SELECT * FROM job_overrides").fetchall()
        targets = {o["anchor"]: conn.execute("SELECT app_id FROM job_mails WHERE message_id = ?",
                                             (o["anchor"],)).fetchone() for o in overrides}
    applied = 0
    for o in overrides:
        row = targets.get(o["anchor"])
        if not row or row["app_id"] is None:
            continue
        if o["deleted"]:
            delete_application(row["app_id"], _remember=False)
        else:
            update_application(row["app_id"], status=o["status"],
                               archived=None if o["archived"] is None else bool(o["archived"]),
                               company=o["company"], position=o["position"], _remember=False)
        applied += 1
    return applied
