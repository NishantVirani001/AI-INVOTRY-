import json
import os
import sys
import unittest
import uuid
import zlib
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi.testclient import TestClient
from backend.database import SessionLocal
from backend.main import app
import backend.models.core as models
from backend.services.agent import get_agent_logs
from backend.services.billing_ai import score_invoice_risk
from backend.services.forecasting import _evaluate_and_select_model


def _make_sample_pdf(lines):
    ops = ["BT", "/F1 12 Tf", "50 750 Td"]
    for idx, line in enumerate(lines):
        esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx > 0:
            ops.append("0 -16 Td")
        ops.append(f"({esc}) Tj")
    ops.append("ET")
    stream = zlib.compress("\n".join(ops).encode("latin-1"))
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(stream)).encode() + b" /Filter /FlateDecode >>\nstream\n" + stream + b"\nendstream\nendobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offs = [0]
    for obj in objs:
        offs.append(len(buf))
        buf.extend(obj)
    xref = len(buf)
    buf.extend(f"xref\n0 {len(offs)}\n0000000000 65535 f \n".encode())
    for off in offs[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode())
    buf.extend(f"trailer\n<< /Size {len(offs)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return bytes(buf)


class TestStockPilotAIModules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._ctx = TestClient(app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls._ctx.__exit__(None, None, None)

    def test_01_forecasting_models_and_endpoints(self):
        # Multi-model selection on synthetic trend
        series = [2, 3, 2, 4, 5, 4, 6, 5, 7, 8, 7, 9, 10, 9, 11, 12, 11, 13, 14, 15]
        model, fb, preds, sigma, evals = _evaluate_and_select_model(
            series=series,
            total_sold=sum(series),
            active_sale_days=len(series),
            reorder_level=15,
            category_avg_velocity=2.0,
            horizon=14,
        )
        self.assertFalse(fb)
        self.assertIn(model, ("ewma", "holt_linear", "linear_trend", "croston_sba"))
        self.assertEqual(len(evals), 4)
        self.assertTrue(all(p >= 0 for p in preds))

        # Cold-start fallback on sparse SKU history
        fb_model, is_fb, _, _, _ = _evaluate_and_select_model(
            series=[0, 1, 0, 0, 0, 0],
            total_sold=1,
            active_sale_days=1,
            reorder_level=10,
            category_avg_velocity=0.4,
            horizon=14,
        )
        self.assertTrue(is_fb)
        self.assertEqual(fb_model, "cold_start_fallback")

        # Seeded product forecast endpoint
        r = self.client.get("/api/ai/forecast/PWR-2201")
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(len(data["dailyForecast"]), 14)
        self.assertEqual(len(data["weeklyForecast"]), 4)
        for pt in data["dailyForecast"] + data["weeklyForecast"]:
            self.assertLessEqual(0.0, pt["p10"])
            self.assertLessEqual(pt["p10"], pt["p50"])
            self.assertLessEqual(pt["p50"], pt["p90"])
        self.assertGreaterEqual(data["stockoutRisk"]["riskScore"], 0)
        self.assertLessEqual(data["stockoutRisk"]["riskScore"], 100)

        # Catalog risks endpoint
        r_risks = self.client.get("/api/ai/inventory-risks")
        self.assertEqual(r_risks.status_code, 200, r_risks.text)
        risks = r_risks.json()
        self.assertGreater(risks["summary"]["totalProductsAnalyzed"], 0)
        self.assertIn("deadStockCount", risks["summary"])

    def test_02_billing_ai_and_cashflow(self):
        # Risk scoring on isolated overdue & paid customer invoices
        db = SessionLocal()
        temp_inv_id = f"bill_tst_{uuid.uuid4().hex[:6]}"
        temp_paid_id = f"bill_tst_pd_{uuid.uuid4().hex[:6]}"
        now = datetime.utcnow()
        try:
            overdue_inv = models.Invoice(
                id=temp_inv_id,
                invoice_number=f"BILL-TST-{uuid.uuid4().hex[:4].upper()}",
                bill_type="customer_receivable",
                customer_id="cu2",
                customer_name="Harlow Renovations",
                issue_date=now - timedelta(days=25),
                due_date=now - timedelta(days=10),
                subtotal=300.0,
                tax_rate=18.0,
                tax_amount=54.0,
                discount_amount=0.0,
                total_amount=354.0,
                amount_paid=0.0,
                status="overdue",
                ai_risk_score=65,
            )
            paid_inv = models.Invoice(
                id=temp_paid_id,
                invoice_number=f"BILL-PD-{uuid.uuid4().hex[:4].upper()}",
                bill_type="customer_receivable",
                customer_id="cu4",
                customer_name="Riverside Contractors",
                issue_date=now - timedelta(days=15),
                due_date=now - timedelta(days=5),
                subtotal=100.0,
                tax_rate=0.0,
                tax_amount=0.0,
                discount_amount=0.0,
                total_amount=100.0,
                amount_paid=100.0,
                status="paid",
                ai_risk_score=0,
            )
            db.add_all([overdue_inv, paid_inv])
            db.commit()

            overdue_score = score_invoice_risk(overdue_inv, db)
            paid_score = score_invoice_risk(paid_inv, db)
            self.assertGreater(overdue_score.riskScore, paid_score.riskScore)
            self.assertIn(overdue_score.riskLabel, ("Medium", "High"))
            self.assertEqual(paid_score.riskScore, 0)

            # PDF parse + order reconciliation
            pdf_bytes = _make_sample_pdf([
                "Invoice No: INV-10245",
                "Customer: Riverside Contractors",
                "Issue Date: 2026-07-31",
                "4x 18V Cordless Drill (PWR-2201) @ 95.00 = 380.00",
                "Subtotal: 380.00",
                "Total Amount: 380.00",
            ])
            r_pdf = self.client.post(
                "/api/ai/billing/parse-invoice",
                files={"file": ("test_inv.pdf", pdf_bytes, "application/pdf")},
            )
            self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
            parsed = r_pdf.json()
            self.assertEqual(parsed["invoiceNumber"], "INV-10245")
            self.assertEqual(parsed["matchedRecordType"], "order")
            self.assertEqual(parsed["reconciliationStatus"], "discrepancy_found")

            # Cashflow 30/60/90 & Billing Anomalies (with guaranteed open overdue invoice present)
            r_cf = self.client.get("/api/ai/billing/cashflow-forecast")
            self.assertEqual(r_cf.status_code, 200, r_cf.text)
            cf = r_cf.json()
            self.assertEqual([b["horizonDays"] for b in cf["buckets"]], [30, 60, 90])
            self.assertGreater(cf["totalOpenReceivables"], 0)

            r_ba = self.client.get("/api/ai/billing/anomalies")
            self.assertEqual(r_ba.status_code, 200, r_ba.text)
            self.assertIn("anomalies", r_ba.json())
        finally:
            db.query(models.Invoice).filter(models.Invoice.id.in_([temp_inv_id, temp_paid_id])).delete(synchronize_session=False)
            db.commit()
            db.close()

    def test_03_general_anomalies_and_insights_summary(self):
        # Inject temporary negative adjustment to verify shrinkage detection
        db = SessionLocal()
        temp_tx_id = f"tx_test_{uuid.uuid4().hex[:6]}"
        try:
            tx = models.InventoryTransaction(
                id=temp_tx_id,
                product_id="p1",
                type="adjustment",
                quantity_change=-15,
                timestamp=datetime.utcnow(),
                notes="QA shrinkage test",
            )
            db.add(tx)
            db.commit()

            r_sum = self.client.get("/api/ai/insights/summary")
            self.assertEqual(r_sum.status_code, 200, r_sum.text)
            summary = r_sum.json()
            self.assertIn("inventoryRisk", summary)
            self.assertIn("billingHealth", summary)
            self.assertIn("anomalyCounts", summary)
            self.assertGreaterEqual(summary["anomalyCounts"]["inventoryShrinkage"], 1)
            self.assertTrue(any(a["category"] == "inventory_shrinkage" for a in summary["alerts"]))
        finally:
            db.query(models.InventoryTransaction).filter(models.InventoryTransaction.id == temp_tx_id).delete()
            db.commit()
            db.close()

    def test_04_agent_tools_streaming_and_logging(self):
        # Ensure an open overdue customer invoice exists during this test
        db = SessionLocal()
        temp_inv_id = f"bill_agent_{uuid.uuid4().hex[:6]}"
        temp_inv_num = f"BILL-AG-{uuid.uuid4().hex[:4].upper()}"
        now = datetime.utcnow()
        try:
            db.add(
                models.Invoice(
                    id=temp_inv_id,
                    invoice_number=temp_inv_num,
                    bill_type="customer_receivable",
                    customer_id="cu2",
                    customer_name="Harlow Renovations",
                    issue_date=now - timedelta(days=20),
                    due_date=now - timedelta(days=8),
                    subtotal=250.0,
                    tax_rate=18.0,
                    tax_amount=45.0,
                    discount_amount=0.0,
                    total_amount=295.0,
                    amount_paid=0.0,
                    status="overdue",
                    ai_risk_score=62,
                )
            )
            db.commit()

            # 1. Non-streaming overdue & cashflow query
            r_ov = self.client.post("/api/ai/chat", json={"prompt": "Show overdue invoices and 30-day cashflow", "stream": False})
            self.assertEqual(r_ov.status_code, 200, r_ov.text)
            ov_data = r_ov.json()
            self.assertIn(temp_inv_num, ov_data["message"])
            self.assertIn("latencyMs", ov_data)

            # 2. Dunning email draft + interactive SEND_PAYMENT_REMINDER execution
            r_dun = self.client.post("/api/ai/chat", json={"prompt": f"Draft a dunning reminder email for {temp_inv_num}", "stream": False})
            self.assertEqual(r_dun.status_code, 200, r_dun.text)
            dun_data = r_dun.json()
            self.assertIn("Harlow Renovations", dun_data["message"])
            dun_action = dun_data.get("action")
            self.assertIsNotNone(dun_action)
            self.assertEqual(dun_action["type"], "SEND_PAYMENT_REMINDER")
            self.assertEqual(dun_action["invoiceNumber"], temp_inv_num)

            r_dun_exec = self.client.post("/api/ai/chat", json={"prompt": "", "action": dun_action, "stream": False})
            self.assertEqual(r_dun_exec.status_code, 200, r_dun_exec.text)
            dun_exec_data = r_dun_exec.json()
            self.assertTrue(dun_exec_data.get("success"))
            self.assertEqual(dun_exec_data.get("invoiceNumber"), temp_inv_num)
        finally:
            db.query(models.Invoice).filter(models.Invoice.id == temp_inv_id).delete()
            db.commit()
            db.close()

        # 3. Stockout risks & dead-stock markdowns
        r_sr = self.client.post("/api/ai/chat", json={"prompt": "Show stockout risk scores", "stream": False})
        self.assertEqual(r_sr.status_code, 200, r_sr.text)
        self.assertIn("Risk", r_sr.json()["message"])

        r_ds = self.client.post("/api/ai/chat", json={"prompt": "Show dead-stock markdown recommendations", "stream": False})
        self.assertEqual(r_ds.status_code, 200, r_ds.text)
        self.assertIn("Off", r_ds.json()["message"])

        # 4. Draft PO confirmation card -> Execute APPROVE_PO -> Cleanup created PO
        r_draft = self.client.post("/api/ai/chat", json={"prompt": "Draft PO for 10 units of PWR-2201", "stream": False})
        self.assertEqual(r_draft.status_code, 200, r_draft.text)
        draft_action = r_draft.json().get("action")
        self.assertIsNotNone(draft_action)
        self.assertEqual(draft_action["type"], "APPROVE_PO")

        r_exec = self.client.post("/api/ai/chat", json={"prompt": "", "action": draft_action, "stream": False})
        self.assertEqual(r_exec.status_code, 200, r_exec.text)
        exec_data = r_exec.json()
        self.assertTrue(exec_data.get("success"))
        created_po_num = exec_data.get("poNumber")
        self.assertIsNotNone(created_po_num)

        # Clean up created PO
        db = SessionLocal()
        try:
            po = db.query(models.PurchaseOrder).filter(models.PurchaseOrder.po_number == created_po_num).first()
            if po:
                db.query(models.PurchaseOrderItem).filter(models.PurchaseOrderItem.po_id == po.id).delete()
                db.delete(po)
                db.commit()
        finally:
            db.close()

        # 5. SSE Streaming check
        with self.client.stream("POST", "/api/ai/chat", json={"prompt": "Show overdue invoices and 30-day cashflow", "stream": True}) as resp:
            self.assertEqual(resp.status_code, 200)
            self.assertIn("text/event-stream", resp.headers.get("content-type", ""))
            body = "".join(resp.iter_text())
            self.assertIn("event: meta", body)
            self.assertIn("event: token", body)
            self.assertIn("event: done", body)

        # 6. Request logging check
        logs = get_agent_logs(limit=10)
        self.assertGreaterEqual(len(logs), 5)
        self.assertTrue(any(entry["stream"] is True for entry in logs))
        self.assertTrue(all("latencyMs" in entry and "toolsCalled" in entry for entry in logs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
