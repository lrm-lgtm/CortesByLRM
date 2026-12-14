"""Controle financeiro sem duplicação de pagamentos.

Cada publicação/campanha é um registro com transições de status. Os valores
estão em centavos de BRL, sem previsão de renda a partir de views.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import sqlite3
from urllib.parse import urlparse
from uuid import uuid4


VALID_PLATFORMS = {"youtube", "instagram", "tiktok", "facebook", "twitch", "kick", "other"}
VALID_STATUSES = {"estimated", "approved", "paid", "rejected"}
TRANSITIONS = {
    "estimated": {"estimated", "approved", "paid", "rejected"},
    "approved": {"approved", "paid", "rejected"},
    "paid": {"paid"},
    "rejected": {"rejected"},
}


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def cents(value) -> int:
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number < 0 or number > 10_000_000:
            raise ValueError("Valor deve ser positivo e finito.")
        return int((number * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Valor monetário inválido.") from exc


def validate(platform: str, url: str, campaign: str, total: int, eligible: int) -> None:
    if platform not in VALID_PLATFORMS:
        raise ValueError("Plataforma inválida.")
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL da publicação precisa ser HTTP(S).")
    if len(url) > 2000 or len(campaign) > 140:
        raise ValueError("Campos excedem o limite.")
    if not isinstance(total, int) or not isinstance(eligible, int):
        raise ValueError("Visualizações devem ser inteiros.")
    if total < 0 or eligible < 0 or eligible > total:
        raise ValueError("Visualizações elegíveis devem estar entre zero e o total.")


class PublicationLedger:
    def __init__(self, filename: Path):
        self.filename = filename
        filename.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS publications (
                    id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    url TEXT NOT NULL,
                    campaign TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    views_total INTEGER NOT NULL DEFAULT 0,
                    views_eligible INTEGER NOT NULL DEFAULT 0,
                    amount_cents INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'estimated',
                    payment_reference TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(platform, url, campaign)
                )
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.filename, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def as_public(row: sqlite3.Row) -> dict:
        result = dict(row)
        result["amount_brl"] = f"{result.pop('amount_cents') / 100:.2f}"
        return result

    def create(
        self, platform: str, url: str, campaign: str = "", title: str = "",
        views_total: int = 0, views_eligible: int = 0,
        amount_brl: str = "0", status: str = "estimated",
        payment_reference: str = "",
    ) -> dict:
        campaign = campaign.strip()
        url = url.strip()
        if status not in VALID_STATUSES:
            raise ValueError("Status inválido.")
        validate(platform, url, campaign, views_total, views_eligible)
        if status == "paid" and not payment_reference.strip():
            raise ValueError("Informe referência do recebimento para registrar como pago.")
        if len(title) > 180 or len(payment_reference) > 300:
            raise ValueError("Campo textual muito longo.")
        ident = uuid4().hex
        moment = timestamp()
        try:
            with self.connection() as db:
                db.execute(
                    """INSERT INTO publications
                    (id,platform,url,campaign,title,views_total,views_eligible,
                    amount_cents,status,payment_reference,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (ident, platform, url, campaign, title.strip(), views_total,
                     views_eligible, cents(amount_brl), status,
                     payment_reference.strip(), moment, moment),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Publicação já cadastrada nesta campanha.") from exc
        return self.get(ident)

    def get(self, ident: str) -> dict:
        with self.connection() as db:
            row = db.execute("SELECT * FROM publications WHERE id = ?", (ident,)).fetchone()
        if row is None:
            raise KeyError(ident)
        return self.as_public(row)

    def update(
        self, ident: str, status: str, views_total: int, views_eligible: int,
        amount_brl: str, payment_reference: str = "",
    ) -> dict:
        old = self.get(ident)
        if status not in TRANSITIONS[old["status"]]:
            raise ValueError("Transição de status inválida: " + old["status"] + " → " + status)
        validate(old["platform"], old["url"], old["campaign"], views_total, views_eligible)
        reference = payment_reference.strip() or old["payment_reference"]
        if status == "paid" and not reference:
            raise ValueError("Informe referência de pagamento para registrar valor recebido.")
        if len(reference) > 300:
            raise ValueError("Referência de pagamento muito longa.")
        with self.connection() as db:
            db.execute(
                """UPDATE publications SET status=?,views_total=?,views_eligible=?,
                amount_cents=?,payment_reference=?,updated_at=? WHERE id=?""",
                (status, views_total, views_eligible, cents(amount_brl),
                 reference, timestamp(), ident),
            )
        return self.get(ident)

    def list(self) -> list[dict]:
        with self.connection() as db:
            rows = db.execute(
                "SELECT * FROM publications ORDER BY created_at DESC, id DESC"
            ).fetchall()
        return [self.as_public(x) for x in rows]

    def summary(self) -> dict:
        items = self.list()
        total = {status: {"count": 0, "amount_brl": "0.00"} for status in VALID_STATUSES}
        for status in VALID_STATUSES:
            subset = [x for x in items if x["status"] == status]
            total[status]["count"] = len(subset)
            value = sum(cents(x["amount_brl"]) for x in subset)
            total[status]["amount_brl"] = f"{value / 100:.2f}"
        return {
            "records": len(items),
            "views_total": sum(x["views_total"] for x in items),
            "views_eligible": sum(x["views_eligible"] for x in items),
            "by_status": total,
            "received_brl": total["paid"]["amount_brl"],
        }
