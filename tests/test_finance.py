"""Testes do controle de receita: sem duplicação por transição de status."""
from pathlib import Path
import tempfile
import unittest

from cortesbylrm.studio_finance import PublicationLedger, cents


class FinanceLedgerTests(unittest.TestCase):
    def test_create_approve_pay_without_double_count(self):
        with tempfile.TemporaryDirectory() as td:
            ledger = PublicationLedger(Path(td) / "ledger.sqlite3")
            row = ledger.create(
                platform="youtube", url="https://youtube.com/watch?v=abc",
                campaign="Campanha teste", amount_brl="12.34",
                views_total=1000, views_eligible=700,
            )
            self.assertEqual(row["status"], "estimated")
            self.assertEqual(ledger.summary()["by_status"]["estimated"]["amount_brl"], "12.34")
            row = ledger.update(
                row["id"], "approved", 2000, 1400, "15.50"
            )
            self.assertEqual(row["amount_brl"], "15.50")
            paid = ledger.update(
                row["id"], "paid", 2100, 1400, "15.50", "recebido em extrato"
            )
            self.assertEqual(paid["status"], "paid")
            summary = ledger.summary()
            self.assertEqual(summary["records"], 1)
            self.assertEqual(summary["received_brl"], "15.50")
            self.assertEqual(summary["by_status"]["estimated"]["amount_brl"], "0.00")
            self.assertEqual(summary["by_status"]["approved"]["amount_brl"], "0.00")
            with self.assertRaises(ValueError):
                ledger.update(row["id"], "estimated", 2100, 1400, "15.50")

    def test_conflicts_proofs_and_invalid_urls(self):
        with tempfile.TemporaryDirectory() as td:
            ledger = PublicationLedger(Path(td) / "finance.sqlite3")
            one = ledger.create(platform="tiktok", url="https://example.org/post", amount_brl="2")
            with self.assertRaises(ValueError):
                ledger.create(platform="tiktok", url="https://example.org/post")
            with self.assertRaises(ValueError):
                ledger.update(one["id"], "paid", 100, 50, "2")
            with self.assertRaises(ValueError):
                ledger.create(platform="other", url="javascript:alert(1)")
            with self.assertRaises(ValueError):
                ledger.create(platform="youtube", url="https://example.com",
                              views_total=10, views_eligible=20)
            with self.assertRaises(ValueError):
                cents("-2")
            with self.assertRaises(ValueError):
                cents("nan")

    def test_http_endpoints(self):
        from fastapi.testclient import TestClient
        from cortesbylrm.studio import create_app
        with tempfile.TemporaryDirectory() as td:
            with TestClient(create_app(Path(td))) as client:
                blocked = client.post(
                    "/api/publications",
                    headers={"Origin": "https://outro-site.example"},
                    json={"platform":"youtube", "url":"https://example.com/other"},
                )
                self.assertEqual(blocked.status_code, 403)
                new = client.post("/api/publications", json={
                    "platform":"instagram", "url":"https://example.com/video",
                    "campaign":"Cliente A", "amount_brl":"89.90",
                    "status":"approved", "views_total":300, "views_eligible":240,
                })
                self.assertEqual(new.status_code, 201, new.text)
                id_ = new.json()["id"]
                self.assertEqual(client.get("/api/revenue").json()["records"], 1)
                self.assertEqual(client.get("/api/revenue").json()["received_brl"], "0.00")
                paid = client.put("/api/publications/" + id_, json={
                    "status":"paid", "views_total":300, "views_eligible":240,
                    "amount_brl":"89.90", "payment_reference":"extrato local",
                })
                self.assertEqual(paid.status_code, 200, paid.text)
                self.assertEqual(client.get("/api/revenue").json()["received_brl"], "89.90")
                self.assertEqual(len(client.get("/api/publications").json()), 1)
                missing = client.put("/api/publications/" + "c"*32, json={
                    "status":"paid", "views_total":0, "views_eligible":0,
                    "amount_brl":"0", "payment_reference":"x",
                })
                self.assertEqual(missing.status_code, 404)


if __name__ == "__main__":
    unittest.main()
