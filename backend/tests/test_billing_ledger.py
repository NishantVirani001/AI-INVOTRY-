import os
import sys
import unittest
from unittest.mock import patch
import uuid
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi.testclient import TestClient
from backend.database import SessionLocal
from backend.main import app
import backend.models.core as models


class TestBillingMoneyInMoneyOutLedger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._ctx = TestClient(app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls._ctx.__exit__(None, None, None)

    def test_01_seeded_receivables_payables_and_ledger_summary(self):
        r_sum = self.client.get("/api/billing/ledger-summary")
        self.assertEqual(r_sum.status_code, 200, r_sum.text)
        summary = r_sum.json()

        self.assertGreater(summary["totalReceivedFromCustomers"], 0)
        self.assertGreaterEqual(summary["pendingCustomerReceivables"], 0)
        self.assertGreater(summary["totalSpentOnSuppliers"], 0)
        self.assertGreaterEqual(summary["pendingSupplierPayables"], 0)
        self.assertAlmostEqual(
            summary["netCashFlow"],
            round(summary["totalReceivedFromCustomers"] - summary["totalSpentOnSuppliers"], 2),
            places=2,
        )

        # Verify bill_type filtering on /api/billing/invoices
        r_cust = self.client.get("/api/billing/invoices?bill_type=customer_receivable")
        self.assertEqual(r_cust.status_code, 200)
        cust_bills = r_cust.json()
        self.assertTrue(len(cust_bills) >= 4)
        self.assertTrue(all(b["billType"] == "customer_receivable" for b in cust_bills))

        r_sup = self.client.get("/api/billing/invoices?bill_type=supplier_payable")
        self.assertEqual(r_sup.status_code, 200)
        sup_bills = r_sup.json()
        self.assertTrue(len(sup_bills) >= 3)
        self.assertTrue(all(b["billType"] == "supplier_payable" for b in sup_bills))

        # Verify chronological transaction ledger
        r_tx = self.client.get("/api/billing/transactions")
        self.assertEqual(r_tx.status_code, 200)
        txs = r_tx.json()
        dirs = {t["direction"] for t in txs}
        self.assertIn("inflow", dirs)
        self.assertIn("outflow", dirs)

    def test_02_bill_from_purchase_and_outgoing_payment(self):
        db = SessionLocal()
        po_id = f"pu_test_{uuid.uuid4().hex[:6]}"
        poi_id = f"poi_test_{uuid.uuid4().hex[:6]}"
        po_num = f"PO-TST-{uuid.uuid4().hex[:4].upper()}"
        created_bill_id = None

        try:
            po = models.PurchaseOrder(
                id=po_id,
                po_number=po_num,
                supplier_id="s1",
                total=270.0,
                status="Pending",
                date=datetime.utcnow(),
            )
            poi = models.PurchaseOrderItem(
                id=poi_id,
                po_id=po_id,
                product_id="p1",
                quantity=5,
                cost=54.0,
            )
            db.add_all([po, poi])
            db.commit()

            before_sum = self.client.get("/api/billing/ledger-summary").json()

            r_bill = self.client.post(f"/api/billing/bills/from-purchase/{po_id}")
            self.assertEqual(r_bill.status_code, 201, r_bill.text)
            bill = r_bill.json()
            created_bill_id = bill["id"]
            self.assertEqual(bill["billType"], "supplier_payable")
            self.assertEqual(bill["direction"], "outflow")
            self.assertEqual(bill["purchaseId"], po_id)
            self.assertEqual(bill["totalAmount"], 270.0)
            self.assertEqual(bill["amountPaid"], 0.0)

            # Duplicate active bill for same purchase should fail cleanly
            r_dup = self.client.post(f"/api/billing/bills/from-purchase/{po_id}")
            self.assertEqual(r_dup.status_code, 400)

            # Record full outgoing supplier payment
            r_pay = self.client.post(
                f"/api/billing/invoices/{created_bill_id}/payments",
                json={"amount": 270.0, "payment_method": "bank_transfer"},
            )
            self.assertEqual(r_pay.status_code, 201, r_pay.text)
            pay_res = r_pay.json()
            self.assertEqual(pay_res["payment"]["transactionDirection"], "outflow")
            self.assertEqual(pay_res["invoice"]["status"], "paid")

            after_sum = self.client.get("/api/billing/ledger-summary").json()
            self.assertAlmostEqual(
                after_sum["totalSpentOnSuppliers"],
                round(before_sum["totalSpentOnSuppliers"] + 270.0, 2),
                places=2,
            )
            self.assertAlmostEqual(
                after_sum["netCashFlow"],
                round(before_sum["netCashFlow"] - 270.0, 2),
                places=2,
            )
        finally:
            if created_bill_id:
                db.query(models.Payment).filter(models.Payment.invoice_id == created_bill_id).delete()
                db.query(models.InvoiceItem).filter(models.InvoiceItem.invoice_id == created_bill_id).delete()
                db.query(models.Invoice).filter(models.Invoice.id == created_bill_id).delete()
            db.query(models.PurchaseOrderItem).filter(models.PurchaseOrderItem.id == poi_id).delete()
            db.query(models.PurchaseOrder).filter(models.PurchaseOrder.id == po_id).delete()
            db.commit()
            db.close()

    def test_03_create_purchase_auto_creates_supplier_bill(self):
        r_po = self.client.post(
            "/api/purchases",
            json={"supplier": "Apex Power Systems", "product": "PWR-2201", "quantity": 2},
        )
        self.assertEqual(r_po.status_code, 200, r_po.text)
        po_data = r_po.json()
        po_id = po_data["id"]

        db = SessionLocal()
        try:
            bill = (
                db.query(models.Invoice)
                .filter(models.Invoice.purchase_id == po_id, models.Invoice.bill_type == "supplier_payable")
                .first()
            )
            self.assertIsNotNone(bill)
            self.assertEqual(bill.total_amount, po_data["total"])

            db.query(models.Payment).filter(models.Payment.invoice_id == bill.id).delete()
            db.query(models.InvoiceItem).filter(models.InvoiceItem.invoice_id == bill.id).delete()
            db.delete(bill)
            db.query(models.PurchaseOrderItem).filter(models.PurchaseOrderItem.po_id == po_id).delete()
            db.query(models.PurchaseOrder).filter(models.PurchaseOrder.id == po_id).delete()
            db.commit()
        finally:
            db.close()

    def test_04_itemized_receipt_share_email_and_pay_purchase(self):
        # 1. Customer itemized receipt endpoint
        r_cust_rcp = self.client.get("/api/billing/invoices/BILL-1001/receipt")
        self.assertEqual(r_cust_rcp.status_code, 200, r_cust_rcp.text)
        cust_rcp = r_cust_rcp.json()
        self.assertEqual(cust_rcp["invoiceNumber"], "BILL-1001")
        self.assertTrue(cust_rcp["receiptNumber"].startswith("RCP-"))
        self.assertEqual(cust_rcp["paymentStatus"], "PAID")
        self.assertEqual(cust_rcp["party"]["roleLabel"], "Customer")
        self.assertGreaterEqual(len(cust_rcp["items"]), 2)
        self.assertTrue(all(it["productName"] and it["quantity"] > 0 for it in cust_rcp["items"]))

        # 2. Share invoice receipt via email background task
        with patch("backend.services.email_service.send_invoice_receipt_email", return_value=True) as mock_send:
            r_share = self.client.post("/api/billing/invoices/BILL-1001/share-email", json={})
            self.assertEqual(r_share.status_code, 200, r_share.text)
            share_data = r_share.json()
            self.assertEqual(share_data["invoiceNumber"], "BILL-1001")
            self.assertIn("@", share_data["recipientEmail"])
            mock_send.assert_called_once()

        # 3. Create PO -> Pay & Generate Bill -> Verify full itemized supplier receipt -> Cleanup
        r_po = self.client.post(
            "/api/purchases",
            json={"supplier": "Apex Power Systems", "product": "PWR-2201", "quantity": 3},
        )
        self.assertEqual(r_po.status_code, 200, r_po.text)
        po_data = r_po.json()
        po_id = po_data["id"]

        db = SessionLocal()
        try:
            r_pay_bill = self.client.post(
                f"/api/billing/purchases/{po_id}/pay-and-bill",
                json={"payment_method": "bank_transfer"},
            )
            self.assertEqual(r_pay_bill.status_code, 200, r_pay_bill.text)
            sup_rcp = r_pay_bill.json()
            self.assertEqual(sup_rcp["billType"], "supplier_payable")
            self.assertEqual(sup_rcp["paymentStatus"], "PAID")
            self.assertEqual(sup_rcp["party"]["roleLabel"], "Supplier")
            self.assertEqual(sup_rcp["party"]["referenceDoc"], po_data["po"])
            self.assertTrue(sup_rcp["receiptNumber"].startswith("RCP-"))
            self.assertEqual(len(sup_rcp["items"]), 1)
            self.assertEqual(sup_rcp["items"][0]["sku"], "PWR-2201")
            self.assertEqual(sup_rcp["items"][0]["quantity"], 3)
            self.assertEqual(sup_rcp["balanceDue"], 0.0)
        finally:
            bill = db.query(models.Invoice).filter(models.Invoice.purchase_id == po_id).first()
            if bill:
                db.query(models.Payment).filter(models.Payment.invoice_id == bill.id).delete()
                db.query(models.InvoiceItem).filter(models.InvoiceItem.invoice_id == bill.id).delete()
                db.delete(bill)
            db.query(models.PurchaseOrderItem).filter(models.PurchaseOrderItem.po_id == po_id).delete()
            db.query(models.PurchaseOrder).filter(models.PurchaseOrder.id == po_id).delete()
            db.commit()
            db.close()


if __name__ == "__main__":
    unittest.main()
