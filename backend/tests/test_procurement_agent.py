import os
import sys
import unittest
import uuid
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi.testclient import TestClient
from backend.auth_utils import create_access_token
from backend.database import SessionLocal
from backend.main import app
import backend.models.core as models


class TestAutonomousProcurementAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._ctx = TestClient(app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls._ctx.__exit__(None, None, None)

    def _admin_headers(self):
        tok = create_access_token(data={"sub": "u_admin_proc", "email": "admin@stockpilot.io", "role": "Admin"})
        return {"Authorization": f"Bearer {tok}"}

    def _customer_headers(self):
        tok = create_access_token(data={"sub": "u_cust_proc", "email": "cust@example.com", "role": "Customer"})
        return {"Authorization": f"Bearer {tok}"}

    def test_scan_approve_and_pay_reject_and_order_hook(self):
        uid = uuid.uuid4().hex[:6]
        cat_id = f"c_proc_{uid}"
        sup_id = f"s_proc_{uid}"
        prod1_id = f"p_proc1_{uid}"
        prod2_id = f"p_proc2_{uid}"
        cust_user_id = f"u_cust_proc_{uid}"
        admin_user_id = f"u_admin_proc_{uid}"
        order_id = None

        db = SessionLocal()
        try:
            admin_user = models.User(
                id=admin_user_id,
                name=f"ProcAdmin_{uid}",
                email=f"proc_admin_{uid}@example.com",
                hashed_password="x",
                role="Admin",
            )
            cust_user = models.User(
                id=cust_user_id,
                name=f"ProcCust_{uid}",
                email=f"proc_cust_{uid}@example.com",
                hashed_password="x",
                role="Customer",
            )
            cat = models.Category(id=cat_id, name=f"ProcTestCat_{uid}", description="test")
            sup = models.Supplier(
                id=sup_id,
                name=f"ProcSupplier_{uid}",
                email=f"vendor_{uid}@example.com",
                phone="9999999999",
                rating=4.9,
            )
            p1 = models.Product(
                id=prod1_id,
                sku=f"PRC1-{uid.upper()}",
                name=f"Depleted Servo {uid}",
                category_id=cat_id,
                supplier_id=sup_id,
                price=120.0,
                cost=75.0,
                quantity=2,
                reorder_level=15,
                safety_stock=5,
            )
            p2 = models.Product(
                id=prod2_id,
                sku=f"PRC2-{uid.upper()}",
                name=f"Stocked Valve {uid}",
                category_id=cat_id,
                supplier_id=sup_id,
                price=80.0,
                cost=40.0,
                quantity=50,
                reorder_level=10,
                safety_stock=4,
            )
            db.add_all([admin_user, cust_user, cat, sup, p1, p2])
            db.commit()

            admin_tok = create_access_token(data={"sub": admin_user_id, "email": admin_user.email, "role": "Admin"})
            cust_tok = create_access_token(data={"sub": cust_user_id, "email": cust_user.email, "role": "Customer"})
            admin_headers = {"Authorization": f"Bearer {admin_tok}"}
            cust_headers = {"Authorization": f"Bearer {cust_tok}"}

            ledger_before = self.client.get("/api/billing/ledger-summary").json()

            # 1) Scoped scan drafts request for p1 (low stock) and skips p2 (healthy)
            r_scan = self.client.post(
                "/api/ai/procurement-agent/run-scan",
                json={"product_ids": [prod1_id, prod2_id]},
                headers=admin_headers,
            )
            self.assertEqual(r_scan.status_code, 200, r_scan.text)
            scan_data = r_scan.json()
            self.assertEqual(scan_data["createdCount"], 1)
            created_req = scan_data["createdRequests"][0]
            self.assertEqual(created_req["productId"], prod1_id)
            self.assertEqual(created_req["status"], "pending_admin_approval")
            self.assertEqual(created_req["poStatus"], "awaiting_payment_approval")
            self.assertEqual(created_req["billStatus"], "pending_approval")
            self.assertGreater(created_req["taxAmount"], 0.0)
            self.assertGreater(created_req["totalAmount"], created_req["unitCost"] * created_req["recommendedQty"])
            self.assertIn("ROP", created_req["aiReasoning"])

            # 2) Second scan must NOT duplicate open pending_admin_approval request
            r_scan2 = self.client.post(
                "/api/ai/procurement-agent/run-scan",
                json={"product_ids": [prod1_id, prod2_id]},
                headers=admin_headers,
            )
            self.assertEqual(r_scan2.status_code, 200)
            self.assertEqual(r_scan2.json()["createdCount"], 0)
            self.assertGreaterEqual(r_scan2.json()["skippedExistingCount"], 1)

            # 3) Notifications should contain urgent Admin procurement alert
            r_notif = self.client.get("/api/notifications", headers=admin_headers)
            self.assertEqual(r_notif.status_code, 200)
            proc_notifs = [n for n in r_notif.json() if n.get("type") == "procurement_approval"]
            self.assertTrue(any(n.get("requestId") == created_req["id"] for n in proc_notifs))

            # 4) Customer role is forbidden from approving
            r_forbid = self.client.post(
                f"/api/ai/procurement-agent/requests/{created_req['id']}/approve-and-pay",
                json={"payment_method": "bank_transfer"},
                headers=cust_headers,
            )
            self.assertEqual(r_forbid.status_code, 403)

            # 5) Admin approves & pays supplier (receive_stock_immediately=True)
            with patch("backend.services.email_service.send_invoice_receipt_email", return_value=True) as mock_mail:
                r_app = self.client.post(
                    f"/api/ai/procurement-agent/requests/{created_req['id']}/approve-and-pay",
                    json={"payment_method": "bank_transfer", "receive_stock_immediately": True},
                    headers=admin_headers,
                )
            self.assertEqual(r_app.status_code, 200, r_app.text)
            app_res = r_app.json()
            self.assertEqual(app_res["request"]["status"], "approved_and_paid")
            self.assertEqual(app_res["request"]["billStatus"], "paid")
            self.assertEqual(app_res["request"]["poStatus"], "Received")
            self.assertIsNotNone(app_res["receipt"])
            self.assertEqual(app_res["receipt"]["paymentStatus"], "PAID")
            mock_mail.assert_called_once()

            # Money Spent & Net Cash Flow updated cleanly
            ledger_after = self.client.get("/api/billing/ledger-summary").json()
            self.assertAlmostEqual(
                ledger_after["totalSpentOnSuppliers"],
                round(ledger_before["totalSpentOnSuppliers"] + created_req["totalAmount"], 2),
                places=2,
            )

            # 6) Place a Completed order that drops p2 (qty 50 -> 5, <= ROP 10) -> auto background hook drafts request!
            r_order = self.client.post(
                "/api/sales",
                json={"customer": f"OrderTrigger_{uid}", "product": p2.sku, "quantity": 45, "status": "Completed"},
            )
            self.assertEqual(r_order.status_code, 200, r_order.text)
            order_id = r_order.json()["id"]

            r_list = self.client.get("/api/ai/procurement-agent/requests?status=pending_admin_approval", headers=admin_headers)
            self.assertEqual(r_list.status_code, 200)
            reqs_p2 = [r for r in r_list.json()["requests"] if r["productId"] == prod2_id]
            self.assertEqual(len(reqs_p2), 1)
            req2_id = reqs_p2[0]["id"]

            # 7) Copilot chat mentions procurement agent scan and returns PROCUREMENT_APPROVAL action
            r_chat = self.client.post("/api/ai/chat", json={"prompt": "Run procurement agent scan"})
            self.assertEqual(r_chat.status_code, 200)
            self.assertEqual((r_chat.json().get("action") or {}).get("type"), "PROCUREMENT_APPROVAL")

            # 8) Admin rejects req2 cleanly
            r_rej = self.client.post(
                f"/api/ai/procurement-agent/requests/{req2_id}/reject",
                json={"reason": "Test reject"},
                headers=admin_headers,
            )
            self.assertEqual(r_rej.status_code, 200, r_rej.text)
            self.assertEqual(r_rej.json()["request"]["status"], "rejected")
            self.assertEqual(r_rej.json()["request"]["billStatus"], "cancelled")
            self.assertEqual(r_rej.json()["request"]["poStatus"], "Rejected")
        finally:
            try:
                proc_rows = (
                    db.query(models.AgentReorderRequest)
                    .filter(models.AgentReorderRequest.product_id.in_([prod1_id, prod2_id]))
                    .all()
                )
                for pr in proc_rows:
                    bill_id = pr.bill_id
                    po_id = pr.purchase_id
                    db.delete(pr)
                    if bill_id:
                        db.query(models.Payment).filter(models.Payment.invoice_id == bill_id).delete()
                        db.query(models.InvoiceItem).filter(models.InvoiceItem.invoice_id == bill_id).delete()
                        db.query(models.Invoice).filter(models.Invoice.id == bill_id).delete()
                    if po_id:
                        db.query(models.PurchaseOrderItem).filter(models.PurchaseOrderItem.po_id == po_id).delete()
                        db.query(models.PurchaseOrder).filter(models.PurchaseOrder.id == po_id).delete()
                if order_id:
                    invs = db.query(models.Invoice).filter(models.Invoice.order_id == order_id).all()
                    for inv in invs:
                        db.query(models.Payment).filter(models.Payment.invoice_id == inv.id).delete()
                        db.query(models.InvoiceItem).filter(models.InvoiceItem.invoice_id == inv.id).delete()
                        db.delete(inv)
                    db.query(models.OrderItem).filter(models.OrderItem.order_id == order_id).delete()
                    db.query(models.Order).filter(models.Order.id == order_id).delete()
                db.query(models.Customer).filter(models.Customer.name == f"OrderTrigger_{uid}").delete()
                db.query(models.InventoryTransaction).filter(models.InventoryTransaction.product_id.in_([prod1_id, prod2_id])).delete()
                db.query(models.Product).filter(models.Product.id.in_([prod1_id, prod2_id])).delete()
                db.query(models.Supplier).filter(models.Supplier.id == sup_id).delete()
                db.query(models.Category).filter(models.Category.id == cat_id).delete()
                db.query(models.User).filter(models.User.id.in_([admin_user_id, cust_user_id])).delete()
                db.commit()
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
