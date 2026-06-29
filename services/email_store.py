import json
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Company:
    id: str
    name: str
    contact_email: str
    industry: str
    notes: str
    your_name: str
    your_role: str
    your_company: str
    created_at: str


@dataclass
class EmailThread:
    id: str
    company_id: str
    subject: str
    incoming_body: str
    reply_body: str
    status: str
    created_at: str


class EmailStore:
    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path or settings.database_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS companies (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    contact_email TEXT NOT NULL,
                    industry TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    your_name TEXT DEFAULT '',
                    your_role TEXT DEFAULT '',
                    your_company TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS email_threads (
                    id TEXT PRIMARY KEY,
                    company_id TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    incoming_body TEXT NOT NULL,
                    reply_body TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (company_id) REFERENCES companies(id)
                );
                """
            )

    def add_company(
        self,
        name: str,
        contact_email: str,
        industry: str = "",
        notes: str = "",
        your_name: str = "",
        your_role: str = "",
        your_company: str = "",
    ) -> Company:
        company = Company(
            id=str(uuid.uuid4()),
            name=name,
            contact_email=contact_email,
            industry=industry,
            notes=notes,
            your_name=your_name,
            your_role=your_role,
            your_company=your_company,
            created_at=_utc_now(),
        )
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO companies
                (id, name, contact_email, industry, notes, your_name, your_role, your_company, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    company.id,
                    company.name,
                    company.contact_email,
                    company.industry,
                    company.notes,
                    company.your_name,
                    company.your_role,
                    company.your_company,
                    company.created_at,
                ),
            )
        return company

    def list_companies(self) -> list[Company]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM companies ORDER BY created_at DESC").fetchall()
        return [Company(**dict(row)) for row in rows]

    def get_company(self, company_id: str) -> Company | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
        return Company(**dict(row)) if row else None

    def delete_company(self, company_id: str) -> bool:
        with self._conn() as conn:
            conn.execute("DELETE FROM email_threads WHERE company_id = ?", (company_id,))
            cur = conn.execute("DELETE FROM companies WHERE id = ?", (company_id,))
        return cur.rowcount > 0

    def add_thread(
        self,
        company_id: str,
        subject: str,
        incoming_body: str,
        reply_body: str = "",
        status: str = "pending",
    ) -> EmailThread:
        thread = EmailThread(
            id=str(uuid.uuid4()),
            company_id=company_id,
            subject=subject,
            incoming_body=incoming_body,
            reply_body=reply_body,
            status=status,
            created_at=_utc_now(),
        )
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO email_threads
                (id, company_id, subject, incoming_body, reply_body, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    thread.id,
                    thread.company_id,
                    thread.subject,
                    thread.incoming_body,
                    thread.reply_body,
                    thread.status,
                    thread.created_at,
                ),
            )
        return thread

    def update_thread_reply(self, thread_id: str, reply_body: str, status: str = "replied") -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE email_threads SET reply_body = ?, status = ? WHERE id = ?",
                (reply_body, status, thread_id),
            )

    def list_threads(self, company_id: str | None = None, limit: int = 50) -> list[EmailThread]:
        with self._conn() as conn:
            if company_id:
                rows = conn.execute(
                    """
                    SELECT * FROM email_threads
                    WHERE company_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (company_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM email_threads
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [EmailThread(**dict(row)) for row in rows]

    def get_thread(self, thread_id: str) -> EmailThread | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM email_threads WHERE id = ?", (thread_id,)).fetchone()
        return EmailThread(**dict(row)) if row else None


store = EmailStore()


def company_to_dict(company: Company) -> dict[str, Any]:
    return {
        "id": company.id,
        "name": company.name,
        "contact_email": company.contact_email,
        "industry": company.industry,
        "notes": company.notes,
        "your_name": company.your_name,
        "your_role": company.your_role,
        "your_company": company.your_company,
        "created_at": company.created_at,
    }


def thread_to_dict(thread: EmailThread) -> dict[str, Any]:
    return {
        "id": thread.id,
        "company_id": thread.company_id,
        "subject": thread.subject,
        "incoming_body": thread.incoming_body,
        "reply_body": thread.reply_body,
        "status": thread.status,
        "created_at": thread.created_at,
    }
