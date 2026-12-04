import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi.testclient import TestClient
from backend.auth_utils import create_access_token
from backend.database import SessionLocal
from backend.main import app
import backend.models.core as models


class TestOrderToPaymentAnalyticsPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._ctx = TestClient(app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls._ctx.__exit__(None, None, None)

    def test_end_to_end_order_invoice_payment_dashboard_sync(self):
        unique_tag = uuid.uuid4().hex[:6]
        cust_name = f"Pipeline Buyer {unique_tag}"
        cust_email = f"buyer_{unique_tag}@example.com"

        db = SessionLocal()
        prod_before = db.query(models.Product).filter(models.Product.sku == "PWR-2201").first()
        self.assertIsNotNone(prod_before)
        orig_qty = prod_before.quantity
        unit_price = float(prod_before.price)
        order_qty = 2
        expected_total = round(unit_price * order_qty, 2)
        db.close()

        created_order_id = None
        created_user_id = None
        try:
            # 1. Signup a Customer user and obtain Customer JWT
            r_signup = self.client.post(
                "/api/auth/signup",
                json={
                    "name": cust_name,
                    "email": cust_email,
                    "password": "password123",
                    "role": "Customer",
                },
            )
            self.assertIn(r_signup.status_code, (200, 201), r_signup.text)
            cust_token = r_signup.json()["access_token"]
            created_user_id = r_signup.json()["user"]["id"]
            cust_headers = {"Authorization": f"Bearer {cust_token}"}

            # Baseline dashboard, reports, and ledger totals BEFORE payment
            dash_before = self.client.get("/api/dashboard/stats?refresh=1").json()
            reports_before = self.client.get("/api/reports/analytics").json()
            ledger_before = self.client.get("/api/billing/ledger-summary").json()

            # 2. Customer places a Pending order
            r_order = self.client.post(
                "/api/sales",
                json={"customer": cust_name, "product": "PWR-2201", "quantity": order_qty, "status": "Pending"},
                headers=cust_headers,
            )
            self.assertEqual(r_order.status_code, 200, r_order.text)
            ord_data = r_order.json()
            created_order_id = ord_data["id"]
            self.assertEqual(ord_data["status"], "Pending")

            # 3. Manager accepts/confirms order -> Invoice must auto-generate
            r_accept = self.client.put(f"/api/sales/{created_order_id}/accept")
            self.assertEqual(r_accept.status_code, 200, r_accept.text)
            accept_data = r_accept.json()
            self.assertEqual(accept_data["orderStatus"], "Accepted")
            inv_id = accept_data["invoiceId"]
            inv_num = accept_data["invoiceNumber"]
            self.assertIsNotNone(inv_id)
            self.assertIsNotNone(inv_num)

            # 4. Customer calls GET /api/billing/my-invoices (and is blocked from supplier bill)
            r_my = self.client.get("/api/billing/my-invoices", headers=cust_headers)
            self.assertEqual(r_my.status_code, 200, r_my.text)
            my_invs = r_my.json()
            matched = [i for i in my_invs if i["id"] == inv_id]
            self.assertEqual(len(matched), 1)
            self.assertEqual(matched[0]["totalAmount"], expected_total)
            self.assertEqual(matched[0]["balanceDue"], expected_total)
            self.assertEqual(matched[0]["status"], "sent")
            self.assertGreaterEqual(len(matched[0]["items"]), 1)

            r_sup_forbidden = self.client.get("/api/billing/invoices/PBILL-2001/receipt", headers=cust_headers)
            self.assertEqual(r_sup_forbidden.status_code, 403)

            # 5. Customer pays invoice via POST /api/billing/invoices/{id}/payments
            r_pay = self.client.post(
                f"/api/billing/invoices/{inv_id}/payments",
                json={"amount": expected_total, "payment_method": "upi"},
                headers=cust_headers,
            )
            self.assertEqual(r_pay.status_code, 201, r_pay.text)
            pay_res = r_pay.json()
            self.assertEqual(pay_res["payment"]["transactionDirection"], "inflow")
            self.assertEqual(pay_res["invoice"]["status"], "paid")
            self.assertEqual(pay_res["invoice"]["balanceDue"], 0.0)

            # Verify linked Order transitioned to payment_status=paid & status=Completed
            db = SessionLocal()
            try:
                db_ord = db.query(models.Order).filter(models.Order.id == created_order_id).first()
                db_inv = db.query(models.Invoice).filter(models.Invoice.id == inv_id).first()
                db_pmt = db.query(models.Payment).filter(models.Payment.invoice_id == inv_id).first()
                self.assertEqual(db_ord.payment_status, "paid")
                self.assertEqual(db_ord.status, "Completed")
                self.assertEqual(db_inv.balance_due, 0.0)
                self.assertIsNotNone(db_inv.paid_date)
                self.assertEqual(db_pmt.transaction_type, "customer_receivable")
            finally:
                db.close()

            # Verify admin notification was triggered
            r_notif = self.client.get("/api/notifications")
            self.assertEqual(r_notif.status_code, 200)
            notifs = r_notif.json()
            self.assertTrue(
                any(n.get("type") == "payment_received" and n.get("invoiceId") == inv_id for n in notifs)
            )

            # 6. Verify Admin Dashboard, Reports & Ledger Summary reflect payment immediately (incl. today's chart bucket)
            dash_after = self.client.get("/api/dashboard/stats?refresh=1").json()
            reports_after = self.client.get("/api/reports/analytics").json()
            ledger_after = self.client.get("/api/billing/ledger-summary").json()

            self.assertAlmostEqual(
                dash_after["totalMoneyReceived"],
                round(ledger_before["totalReceivedFromCustomers"] + expected_total, 2),
                places=2,
            )
            self.assertAlmostEqual(
                dash_after["totalRevenue"],
                round(dash_before["totalRevenue"] + expected_total, 2),
                places=2,
            )
            self.assertAlmostEqual(
                ledger_after["netCashFlow"],
                round(ledger_before["netCashFlow"] + expected_total, 2),
                places=2,
            )
            self.assertAlmostEqual(
                reports_after["totalMoneyReceived"],
                round(reports_before["totalMoneyReceived"] + expected_total, 2),
                places=2,
            )

            # Today's chart bucket must include the newly completed payment
            today_dash_before = dash_before["salesTrend"][-1]
            today_dash_after = dash_after["salesTrend"][-1]
            self.assertAlmostEqual(
                today_dash_after["cashReceived"],
                round(today_dash_before["cashReceived"] + expected_total, 2),
                places=2,
            )
            self.assertAlmostEqual(
                today_dash_after["sales"],
                round(today_dash_before["sales"] + expected_total, 2),
                places=2,
            )
            self.assertAlmostEqual(
                reports_after["salesTrend"][-1]["cashReceived"],
                round(reports_before["salesTrend"][-1]["cashReceived"] + expected_total, 2),
                places=2,
            )
        finally:
            db = SessionLocal()
            try:
                if created_order_id:
                    invs = db.query(models.Invoice).filter(models.Invoice.order_id == created_order_id).all()
                    for inv in invs:
                        db.query(models.Payment).filter(models.Payment.invoice_id == inv.id).delete()
                        db.query(models.InvoiceItem).filter(models.InvoiceItem.invoice_id == inv.id).delete()
                        db.delete(inv)
                    db.query(models.OrderItem).filter(models.OrderItem.order_id == created_order_id).delete()
                    db.query(models.Order).filter(models.Order.id == created_order_id).delete()
                db.query(models.Customer).filter(models.Customer.name == cust_name).delete()
                if created_user_id:
                    db.query(models.User).filter(models.User.id == created_user_id).delete()
                db.query(models.InventoryTransaction).filter(models.InventoryTransaction.notes.ilike(f"%{cust_name}%")).delete()
                prod = db.query(models.Product).filter(models.Product.sku == "PWR-2201").first()
                if prod:
                    prod.quantity = orig_qty
                db.commit()
            finally:
                db.close()

    def test_pay_on_delivery_confirm_received_and_payment_flow(self):
        unique_tag = uuid.uuid4().hex[:6]
        cust_name = f"COD Buyer {unique_tag}"
        cust_email = f"cod_buyer_{unique_tag}@example.com"

        db = SessionLocal()
        prod_before = db.query(models.Product).filter(models.Product.sku == "PWR-2201").first()
        self.assertIsNotNone(prod_before)
        orig_qty = prod_before.quantity
        unit_price = float(prod_before.price)
        order_qty = 1
        expected_total = round(unit_price * order_qty, 2)
        db.close()

        created_order_id = None
        created_user_id = None
        try:
            r_signup = self.client.post(
                "/api/auth/signup",
                json={
                    "name": cust_name,
                    "email": cust_email,
                    "password": "password123",
                    "role": "Customer",
                },
            )
            self.assertIn(r_signup.status_code, (200, 201), r_signup.text)
            cust_token = r_signup.json()["access_token"]
            created_user_id = r_signup.json()["user"]["id"]
            cust_headers = {"Authorization": f"Bearer {cust_token}"}

            dash_before = self.client.get("/api/dashboard/stats?refresh=1").json()

            # 1. Place order with Pay After Receiving Product (pay_on_delivery)
            r_order = self.client.post(
                "/api/sales",
                json={
                    "customer": cust_name,
                    "product": "PWR-2201",
                    "quantity": order_qty,
                    "status": "Pending",
                    "payment_option": "pay_on_delivery",
                },
                headers=cust_headers,
            )
            self.assertEqual(r_order.status_code, 200, r_order.text)
            ord_data = r_order.json()
            created_order_id = ord_data["id"]
            self.assertEqual(ord_data["paymentOption"], "pay_on_delivery")
            self.assertEqual(ord_data["deliveryStatus"], "pending")
            self.assertEqual(ord_data["paymentStatus"], "pending_delivery")

            # 2. Manager accepts order -> creates awaiting_delivery invoice with note
            r_accept = self.client.put(f"/api/sales/{created_order_id}/accept")
            self.assertEqual(r_accept.status_code, 200, r_accept.text)
            acc = r_accept.json()
            inv_id = acc["invoiceId"]
            self.assertEqual(acc["paymentStatus"], "awaiting_delivery")

            r_my_before = self.client.get("/api/billing/my-invoices", headers=cust_headers).json()
            inv_rec = next(i for i in r_my_before if i["id"] == inv_id)
            self.assertEqual(inv_rec["status"], "awaiting_delivery")
            self.assertEqual(inv_rec["paymentOption"], "pay_on_delivery")
            self.assertIn("Payable upon receiving product", inv_rec.get("notes") or "")

            # Money Received on Dashboard must NOT increase yet before payment
            dash_mid = self.client.get("/api/dashboard/stats?refresh=1").json()
            self.assertAlmostEqual(dash_mid["totalMoneyReceived"], dash_before["totalMoneyReceived"], places=2)

            # 3. Customer confirms product received -> delivery_status=delivered, invoice=unpaid, notification sent
            r_recv = self.client.post(f"/api/orders/{created_order_id}/confirm-received", headers=cust_headers)
            self.assertEqual(r_recv.status_code, 200, r_recv.text)
            recv = r_recv.json()
            self.assertEqual(recv["deliveryStatus"], "delivered")
            self.assertEqual(recv["orderStatus"], "delivered")
            self.assertEqual(recv["invoiceStatus"], "unpaid")

            r_cust_notifs = self.client.get("/api/notifications", headers=cust_headers).json()
            self.assertTrue(any(n.get("invoiceId") == inv_id for n in r_cust_notifs))

            # 4. Customer completes payment with pay_on_delivery -> invoice=paid, order=Completed, dashboard updates
            r_pay = self.client.post(
                f"/api/billing/invoices/{inv_id}/payments",
                json={"amount": expected_total, "payment_method": "pay_on_delivery"},
                headers=cust_headers,
            )
            self.assertEqual(r_pay.status_code, 201, r_pay.text)
            pay_res = r_pay.json()
            self.assertEqual(pay_res["invoice"]["status"], "paid")
            self.assertEqual(pay_res["invoice"]["balanceDue"], 0.0)

            db = SessionLocal()
            try:
                db_ord = db.query(models.Order).filter(models.Order.id == created_order_id).first()
                self.assertEqual(db_ord.payment_status, "paid")
                self.assertEqual(db_ord.status, "Completed")
                self.assertEqual(db_ord.delivery_status, "delivered")
            finally:
                db.close()

            dash_after = self.client.get("/api/dashboard/stats?refresh=1").json()
            self.assertAlmostEqual(
                dash_after["totalMoneyReceived"],
                round(dash_before["totalMoneyReceived"] + expected_total, 2),
                places=2,
            )
            self.assertAlmostEqual(
                dash_after["salesTrend"][-1]["cashReceived"],
                round(dash_before["salesTrend"][-1]["cashReceived"] + expected_total, 2),
                places=2,
            )
        finally:
            db = SessionLocal()
            try:
                if created_order_id:
                    invs = db.query(models.Invoice).filter(models.Invoice.order_id == created_order_id).all()
                    for inv in invs:
                        db.query(models.Payment).filter(models.Payment.invoice_id == inv.id).delete()
                        db.query(models.InvoiceItem).filter(models.InvoiceItem.invoice_id == inv.id).delete()
                        db.delete(inv)
                    db.query(models.OrderItem).filter(models.OrderItem.order_id == created_order_id).delete()
                    db.query(models.Order).filter(models.Order.id == created_order_id).delete()
                db.query(models.Customer).filter(models.Customer.name == cust_name).delete()
                if created_user_id:
                    db.query(models.User).filter(models.User.id == created_user_id).delete()
                db.query(models.InventoryTransaction).filter(models.InventoryTransaction.notes.ilike(f"%{cust_name}%")).delete()
                prod = db.query(models.Product).filter(models.Product.sku == "PWR-2201").first()
                if prod:
                    prod.quantity = orig_qty
                db.commit()
            finally:
                db.close()

    def test_batch_order_backfill_and_direct_order_pay(self):
        uid_hex = uuid.uuid4().hex[:6]
        cust_name = f"Batch Cust {uid_hex}"
        cust_email = f"batch_{uid_hex}@example.com"
        created_order_ids = []
        created_user_id = None

        db = SessionLocal()
        try:
            prod = db.query(models.Product).filter(models.Product.sku == "PWR-2201").first()
            if not prod:
                self.skipTest("Seed product PWR-2201 missing")

            cust_user = models.User(
                id=f"u_batch_{uid_hex}",
                name=cust_name,
                email=cust_email,
                hashed_password="x",
                role="Customer",
            )
            cust_rec = models.Customer(
                id=f"cu_batch_{uid_hex}",
                name=cust_name,
                email=cust_email,
                total_orders=3,
                total_spent=0.0,
            )
            db.add(cust_user)
            db.add(cust_rec)
            created_user_id = cust_user.id

            for idx in range(3):
                oid = f"sl_batch_{uid_hex}_{idx}"
                o_num = f"INV-B{uid_hex.upper()}{idx}"
                ord_row = models.Order(
                    id=oid,
                    invoice=o_num,
                    customer=cust_name,
                    total=round(float(prod.price) * (idx + 1), 2),
                    status="Completed",
                    payment_option="pay_now",
                    delivery_status="delivered",
                    payment_status="unpaid",
                )
                oi = models.OrderItem(
                    id=f"oi_b_{uid_hex}_{idx}",
                    order_id=oid,
                    product_id=prod.id,
                    quantity=idx + 1,
                    price=float(prod.price),
                )
                db.add(ord_row)
                db.add(oi)
                created_order_ids.append(oid)
            db.commit()

            cust_token = create_access_token(
                data={"sub": cust_user.id, "email": cust_email, "role": "Customer"}
            )
            cust_headers = {"Authorization": f"Bearer {cust_token}"}

            # 1) GET /api/sales auto-backfills all 3 without UNIQUE collision
            r_sales = self.client.get(f"/api/sales?customer={cust_name}")
            self.assertEqual(r_sales.status_code, 200, r_sales.text)
            sales_rows = r_sales.json()
            self.assertEqual(len(sales_rows), 3)
            inv_nums = {row["invoiceNumber"] for row in sales_rows}
            self.assertEqual(len(inv_nums), 3)
            for row in sales_rows:
                self.assertIsNotNone(row["invoiceId"])
                self.assertEqual(row["invoiceStatus"], "unpaid")
                self.assertGreater(row["balanceDue"], 0.0)

            # 2) GET /api/billing/my-invoices returns all 3 cleanly
            r_my = self.client.get(f"/api/billing/my-invoices?customer={cust_name}", headers=cust_headers)
            self.assertEqual(r_my.status_code, 200, r_my.text)
            self.assertEqual(len(r_my.json()), 3)

            # 3) Pay order 0 via POST /api/orders/{order_id}/pay (omitting amount)
            r_pay1 = self.client.post(
                f"/api/orders/{created_order_ids[0]}/pay",
                json={"payment_method": "upi"},
                headers=cust_headers,
            )
            self.assertIn(r_pay1.status_code, (200, 201), r_pay1.text)
            self.assertEqual(r_pay1.json()["invoice"]["status"], "paid")

            # 4) Pay invoice of order 1 via POST /api/billing/invoices/{invoice_id}/pay
            inv_id_1 = next(row["invoiceId"] for row in sales_rows if row["id"] == created_order_ids[1])
            r_pay2 = self.client.post(
                f"/api/billing/invoices/{inv_id_1}/pay",
                json={"payment_method": "card"},
                headers=cust_headers,
            )
            self.assertEqual(r_pay2.status_code, 201, r_pay2.text)
            self.assertEqual(r_pay2.json()["invoice"]["status"], "paid")

            # Verify Payment.paid_by_customer_id and notifications
            pmts = (
                db.query(models.Payment)
                .join(models.Invoice, models.Payment.invoice_id == models.Invoice.id)
                .filter(models.Invoice.order_id.in_(created_order_ids))
                .all()
            )
            self.assertEqual(len(pmts), 2)
            for pmt in pmts:
                self.assertEqual(pmt.paid_by_customer_id, created_user_id)

            r_notifs = self.client.get("/api/notifications")
            self.assertEqual(r_notifs.status_code, 200)
            notif_msgs = " ".join(n.get("message", "") + " " + n.get("title", "") for n in r_notifs.json())
            self.assertIn(cust_name, notif_msgs)
            self.assertIn("for Order #INV-B", notif_msgs)
        finally:
            try:
                if created_order_ids:
                    invs = db.query(models.Invoice).filter(models.Invoice.order_id.in_(created_order_ids)).all()
                    for inv in invs:
                        db.query(models.Payment).filter(models.Payment.invoice_id == inv.id).delete()
                        db.query(models.InvoiceItem).filter(models.InvoiceItem.invoice_id == inv.id).delete()
                        db.delete(inv)
                    db.query(models.OrderItem).filter(models.OrderItem.order_id.in_(created_order_ids)).delete()
                    db.query(models.Order).filter(models.Order.id.in_(created_order_ids)).delete()
                db.query(models.Customer).filter(models.Customer.name == cust_name).delete()
                if created_user_id:
                    db.query(models.User).filter(models.User.id == created_user_id).delete()
                db.commit()
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
