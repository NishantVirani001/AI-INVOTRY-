import html
import logging
import os
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, Optional, Tuple
from dotenv import load_dotenv
from fastapi import Request

load_dotenv()

logger = logging.getLogger("stockpilot.email")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)


def _get_smtp_config() -> Dict[str, str]:
    return {
        "host": os.getenv("SMTP_HOST", "").strip(),
        "port": os.getenv("SMTP_PORT", "587").strip() or "587",
        "user": os.getenv("SMTP_USER", "").strip(),
        "password": os.getenv("SMTP_PASSWORD", "").strip(),
        "email_from": os.getenv("EMAIL_FROM", "").strip(),
    }


def _is_smtp_configured(cfg: Dict[str, str]) -> bool:
    host = cfg["host"]
    user = cfg["user"]
    pw = cfg["password"]
    if not host or not user or not pw:
        return False
    placeholders = ("your_", "[your-", "example.com", "changeme")
    joined = f"{host} {user} {pw}".lower()
    return not any(p in joined for p in placeholders)


def extract_client_metadata(request: Optional[Request]) -> Tuple[str, str]:
    """Safely extracts client IP address and User-Agent from a FastAPI Request."""
    if request is None:
        return "Unknown", "Unknown device"

    xff = (request.headers.get("x-forwarded-for") or "").strip()
    x_real = (request.headers.get("x-real-ip") or "").strip()
    if xff:
        ip_address = xff.split(",")[0].strip()
    elif x_real:
        ip_address = x_real
    elif request.client and request.client.host:
        ip_address = request.client.host
    else:
        ip_address = "Unknown"

    user_agent = (request.headers.get("user-agent") or "Unknown device").strip()[:240]
    return ip_address, user_agent


def render_welcome_email(name: str, email: str, role: str) -> Tuple[str, str, str]:
    """Renders responsive HTML and plain-text welcome email for new account registrations."""
    safe_name = html.escape(name or "Pilot")
    safe_email = html.escape(email)
    safe_role = html.escape(role or "Staff")

    subject = "Welcome to StockPilot — Your Inventory Intelligence Account is Ready"

    role_tips = (
        "Browse the live catalog, place wholesale orders, and track fulfillment updates in real time."
        if (role or "").lower() == "customer"
        else "Monitor live stock levels, run AI demand forecasts, manage orders & billing, and automate restocking."
    )

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{subject}</title>
</head>
<body style="margin:0;padding:0;background-color:#F3F4F6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111827;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F3F4F6;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:600px;background-color:#FFFFFF;border-radius:12px;overflow:hidden;border:1px solid #E5E7EB;">
          <tr>
            <td style="background-color:#111827;padding:24px 32px;border-bottom:4px solid #F5C518;">
              <span style="display:inline-block;background-color:#F5C518;color:#111827;font-weight:800;font-size:12px;padding:4px 10px;border-radius:4px;letter-spacing:0.08em;text-transform:uppercase;">StockPilot</span>
              <h1 style="margin:14px 0 0 0;font-size:22px;line-height:1.3;color:#F9FAFB;">Welcome aboard, {safe_name}!</h1>
            </td>
          </tr>
          <tr>
            <td style="padding:28px 32px;">
              <p style="margin:0 0 16px 0;font-size:15px;line-height:1.6;color:#374151;">
                Your StockPilot account has been created and is ready to use. {html.escape(role_tips)}
              </p>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F9FAFB;border:1px solid #E5E7EB;border-radius:8px;margin:20px 0;">
                <tr>
                  <td style="padding:16px 20px;">
                    <p style="margin:0 0 8px 0;font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;color:#6B7280;">Account Summary</p>
                    <p style="margin:4px 0;font-size:14px;color:#111827;"><strong>Name:</strong> {safe_name}</p>
                    <p style="margin:4px 0;font-size:14px;color:#111827;"><strong>Email:</strong> {safe_email}</p>
                    <p style="margin:4px 0;font-size:14px;color:#111827;"><strong>Assigned Role:</strong> <span style="display:inline-block;background-color:#FEF3C7;color:#92400E;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:700;">{safe_role}</span></p>
                  </td>
                </tr>
              </table>
              <p style="margin:0 0 10px 0;font-size:14px;font-weight:700;color:#111827;">Getting Started Checklist:</p>
              <ul style="margin:0 0 20px 0;padding-left:20px;font-size:14px;line-height:1.7;color:#4B5563;">
                <li>Review your live dashboard telemetry and stock health alerts.</li>
                <li>Explore AI demand forecasting, reorder points, and billing insights.</li>
                <li>Use the floating AI Copilot assistant to query stock or draft purchase orders.</li>
              </ul>
              <p style="margin:0;font-size:12px;color:#6B7280;">
                If you did not create this account, please contact your StockPilot administrator immediately.
              </p>
            </td>
          </tr>
          <tr>
            <td style="background-color:#F9FAFB;padding:16px 32px;border-top:1px solid #E5E7EB;font-size:12px;color:#6B7280;text-align:center;">
              StockPilot Inventory &amp; Supply Chain Intelligence
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    text_body = (
        f"Welcome to StockPilot, {name or 'Pilot'}!\n\n"
        f"Your account is ready.\n"
        f"Email: {email}\n"
        f"Role: {role or 'Staff'}\n\n"
        f"Getting started: {role_tips}\n"
    )
    return subject, html_body, text_body


def render_login_alert_email(
    name: str,
    email: str,
    role: str,
    login_time: str,
    ip_address: str,
    user_agent: str,
) -> Tuple[str, str, str]:
    """Renders responsive HTML and plain-text security alert email on user sign-in."""
    safe_name = html.escape(name or "User")
    safe_email = html.escape(email)
    safe_role = html.escape(role or "Staff")
    safe_time = html.escape(login_time)
    safe_ip = html.escape(ip_address or "Unknown")
    safe_ua = html.escape(user_agent or "Unknown device")

    subject = "StockPilot Security Alert — New Sign-In Detected"

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{subject}</title>
</head>
<body style="margin:0;padding:0;background-color:#F3F4F6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111827;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F3F4F6;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:600px;background-color:#FFFFFF;border-radius:12px;overflow:hidden;border:1px solid #E5E7EB;">
          <tr>
            <td style="background-color:#111827;padding:24px 32px;border-bottom:4px solid #F5C518;">
              <span style="display:inline-block;background-color:#F5C518;color:#111827;font-weight:800;font-size:12px;padding:4px 10px;border-radius:4px;letter-spacing:0.08em;text-transform:uppercase;">StockPilot Security</span>
              <h1 style="margin:14px 0 0 0;font-size:20px;line-height:1.3;color:#F9FAFB;">New Sign-In to Your Account</h1>
            </td>
          </tr>
          <tr>
            <td style="padding:28px 32px;">
              <p style="margin:0 0 16px 0;font-size:15px;line-height:1.6;color:#374151;">
                Hello {safe_name}, we detected a successful sign-in to your StockPilot account (<strong>{safe_email}</strong>, role: {safe_role}).
              </p>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F9FAFB;border:1px solid #E5E7EB;border-radius:8px;margin:18px 0;">
                <tr>
                  <td style="padding:16px 20px;">
                    <p style="margin:0 0 8px 0;font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;color:#6B7280;">Sign-In Details</p>
                    <p style="margin:4px 0;font-size:14px;color:#111827;"><strong>Timestamp (UTC):</strong> {safe_time}</p>
                    <p style="margin:4px 0;font-size:14px;color:#111827;"><strong>IP Address:</strong> <code style="background:#E5E7EB;padding:2px 6px;border-radius:4px;">{safe_ip}</code></p>
                    <p style="margin:4px 0;font-size:14px;color:#111827;"><strong>Device / User-Agent:</strong> {safe_ua}</p>
                  </td>
                </tr>
              </table>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#FEF2F2;border:1px solid #FECACA;border-radius:8px;margin:18px 0 0 0;">
                <tr>
                  <td style="padding:14px 18px;font-size:13px;line-height:1.5;color:#991B1B;">
                    <strong>Didn't initiate this sign-in?</strong> Please update your password immediately and notify your workspace administrator so active sessions can be reviewed.
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="background-color:#F9FAFB;padding:16px 32px;border-top:1px solid #E5E7EB;font-size:12px;color:#6B7280;text-align:center;">
              Automated security notification from StockPilot
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    text_body = (
        f"StockPilot Security Alert: New Sign-In Detected\n\n"
        f"Account: {name} ({email}) [{role}]\n"
        f"Timestamp (UTC): {login_time}\n"
        f"IP Address: {ip_address}\n"
        f"Device / User-Agent: {user_agent}\n\n"
        f"If you did not initiate this sign-in, change your password immediately and contact your administrator.\n"
    )
    return subject, html_body, text_body


def send_email(to_email: str, subject: str, html_body: str, text_body: str) -> bool:
    """
    Sends an HTML+plain-text email via SMTP when configured; otherwise logs the
    rendered email safely to the console. Never raises exceptions into callers.
    """
    cfg = _get_smtp_config()
    sender = cfg["email_from"] or cfg["user"] or "StockPilot <noreply@stockpilot.io>"

    if not _is_smtp_configured(cfg):
        logger.info(
            "[EMAIL_CONSOLE_FALLBACK] To=%s | From=%s | Subject=%s | Preview=%s",
            to_email,
            sender,
            subject,
            text_body.replace("\n", " ")[:220],
        )
        return True

    try:
        port = int(cfg["port"])
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = to_email
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        if port == 465:
            with smtplib.SMTP_SSL(cfg["host"], port, timeout=10) as server:
                server.login(cfg["user"], cfg["password"])
                server.sendmail(sender, [to_email], msg.as_string())
        else:
            with smtplib.SMTP(cfg["host"], port, timeout=10) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(cfg["user"], cfg["password"])
                server.sendmail(sender, [to_email], msg.as_string())

        logger.info("Sent email to %s | Subject=%s", to_email, subject)
        return True
    except Exception as exc:
        logger.warning("Failed to send email to %s (%s). Error: %s", to_email, subject, exc)
        return False


def send_welcome_email(name: str, email: str, role: str) -> bool:
    subject, html_body, text_body = render_welcome_email(name=name, email=email, role=role)
    return send_email(to_email=email, subject=subject, html_body=html_body, text_body=text_body)


def render_invoice_receipt_email(receipt: Dict[str, Any]) -> Tuple[str, str, str]:
    """Renders an itemized HTML & plain-text invoice/purchase receipt email."""
    inv_num = str(receipt.get("invoiceNumber") or "")
    rcp_num = str(receipt.get("receiptNumber") or inv_num)
    bill_type = receipt.get("billType") or "customer_receivable"
    is_supplier = bill_type == "supplier_payable"
    doc_label = "Purchase Payment Receipt" if is_supplier else "Sales Invoice & Receipt"
    party = receipt.get("party") or {}
    party_name = html.escape(str(party.get("name") or "Partner"))
    party_role = html.escape(str(party.get("roleLabel") or ("Supplier" if is_supplier else "Customer")))
    pay_status = str(receipt.get("paymentStatus") or "UNPAID").upper()

    badge_bg = "#DCFCE7" if pay_status == "PAID" else ("#FEF3C7" if pay_status == "PARTIAL" else "#FEE2E2")
    badge_fg = "#166534" if pay_status == "PAID" else ("#92400E" if pay_status == "PARTIAL" else "#991B1B")

    subject = f"StockPilot {doc_label}: {inv_num} ({pay_status})"

    rows_html = []
    rows_txt = []
    for it in receipt.get("items") or []:
        p_name = html.escape(str(it.get("productName") or it.get("description") or "Item"))
        sku = html.escape(str(it.get("sku") or "—"))
        qty = int(it.get("quantity") or 0)
        up = float(it.get("unitPrice") or 0.0)
        lt = float(it.get("lineTotal") or 0.0)
        rows_html.append(
            f"<tr>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;font-size:13px;color:#111827'>{p_name}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;font-family:monospace;font-size:12px;color:#4B5563'>{sku}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px'>{qty}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px'>₹{up:,.2f}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px;font-weight:600'>₹{lt:,.2f}</td>"
            f"</tr>"
        )
        rows_txt.append(f"- {it.get('productName') or it.get('description')} ({it.get('sku') or '-'}) x{qty} @ ₹{up:,.2f} = ₹{lt:,.2f}")

    subtotal = float(receipt.get("subtotal") or 0.0)
    tax_amt = float(receipt.get("taxAmount") or 0.0)
    tax_rate = float(receipt.get("taxRate") or 0.0)
    discount = float(receipt.get("discountAmount") or 0.0)
    total = float(receipt.get("totalAmount") or 0.0)
    paid = float(receipt.get("amountPaid") or 0.0)
    balance = float(receipt.get("balanceDue") or 0.0)
    issue_dt = html.escape(str(receipt.get("issueDate") or ""))
    pay_dt = html.escape(str(receipt.get("paymentDate") or "—"))

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8" /><title>{html.escape(subject)}</title></head>
<body style="margin:0;padding:0;background-color:#F3F4F6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#111827;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:28px 16px;">
    <tr><td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:640px;background:#FFFFFF;border-radius:10px;border:1px solid #E5E7EB;overflow:hidden;">
        <tr>
          <td style="background:#111827;padding:22px 28px;border-bottom:4px solid #F5C518;">
            <table width="100%" cellspacing="0" cellpadding="0">
              <tr>
                <td>
                  <div style="color:#F5F6F4;font-size:19px;font-weight:700;">StockPilot Inventory &amp; Supply Chain</div>
                  <div style="color:#9CA3AF;font-size:12px;margin-top:4px;">{html.escape(doc_label)}</div>
                </td>
                <td align="right">
                  <span style="display:inline-block;padding:5px 12px;border-radius:999px;font-size:11px;font-weight:700;background:{badge_bg};color:{badge_fg};">{html.escape(pay_status)}</span>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:24px 28px;">
            <table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom:18px;font-size:13px;">
              <tr>
                <td style="vertical-align:top;">
                  <div style="color:#6B7280;font-size:11px;text-transform:uppercase;">{party_role}</div>
                  <div style="font-weight:700;font-size:15px;margin-top:2px;">{party_name}</div>
                </td>
                <td align="right" style="vertical-align:top;font-family:monospace;font-size:12px;color:#374151;">
                  <div><strong>Bill #:</strong> {html.escape(inv_num)}</div>
                  <div><strong>Receipt #:</strong> {html.escape(rcp_num)}</div>
                  <div><strong>Issued:</strong> {issue_dt}</div>
                  <div><strong>Paid Date:</strong> {pay_dt}</div>
                </td>
              </tr>
            </table>
            <table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;margin-top:8px;">
              <thead>
                <tr style="background:#F9FAFB;">
                  <th align="left" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">Item</th>
                  <th align="left" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">SKU</th>
                  <th align="right" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">Qty</th>
                  <th align="right" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">Unit Price</th>
                  <th align="right" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">Total</th>
                </tr>
              </thead>
              <tbody>{"".join(rows_html)}</tbody>
            </table>
            <table width="100%" cellspacing="0" cellpadding="0" style="margin-top:18px;font-size:13px;">
              <tr><td align="right" style="padding:4px 0;color:#6B7280;">Subtotal:</td><td align="right" width="140" style="font-family:monospace;">₹{subtotal:,.2f}</td></tr>
              <tr><td align="right" style="padding:4px 0;color:#6B7280;">Tax ({tax_rate:.1f}%):</td><td align="right" style="font-family:monospace;">₹{tax_amt:,.2f}</td></tr>
              <tr><td align="right" style="padding:4px 0;color:#6B7280;">Discount:</td><td align="right" style="font-family:monospace;">-₹{discount:,.2f}</td></tr>
              <tr><td align="right" style="padding:8px 0;font-weight:700;font-size:15px;border-top:2px solid #111827;">Grand Total:</td><td align="right" style="padding:8px 0;font-family:monospace;font-weight:700;font-size:15px;border-top:2px solid #111827;">₹{total:,.2f}</td></tr>
              <tr><td align="right" style="padding:3px 0;color:#166534;">Amount Paid:</td><td align="right" style="font-family:monospace;color:#166534;font-weight:600;">₹{paid:,.2f}</td></tr>
              <tr><td align="right" style="padding:3px 0;font-weight:700;">Balance Due:</td><td align="right" style="font-family:monospace;font-weight:700;">₹{balance:,.2f}</td></tr>
            </table>
          </td>
        </tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""

    text_body = (
        f"StockPilot {doc_label}\n"
        f"Bill #: {inv_num} | Receipt #: {rcp_num} | Status: {pay_status}\n"
        f"{party.get('roleLabel', 'Party')}: {party.get('name', '')}\n"
        f"Issued: {receipt.get('issueDate', '')} | Paid: {receipt.get('paymentDate') or '-'}\n\n"
        f"Items:\n" + "\n".join(rows_txt) + "\n\n"
        f"Subtotal: ₹{subtotal:,.2f}\n"
        f"Tax ({tax_rate:.1f}%): ₹{tax_amt:,.2f}\n"
        f"Discount: ₹{discount:,.2f}\n"
        f"Grand Total: ₹{total:,.2f}\n"
        f"Amount Paid: ₹{paid:,.2f}\n"
        f"Balance Due: ₹{balance:,.2f}\n"
    )
    return subject, html_body, text_body


def send_invoice_receipt_email(to_email: str, receipt: Dict[str, Any]) -> bool:
    subject, html_body, text_body = render_invoice_receipt_email(receipt)
    return send_email(to_email=to_email, subject=subject, html_body=html_body, text_body=text_body)


def render_procurement_summary_email(drafts: list[Dict[str, Any]]) -> Tuple[str, str, str]:
    """Renders responsive HTML and plain-text summary email for Admin procurement approval requests."""
    count = len(drafts)
    grand_total = sum(float(d.get("totalAmount") or 0.0) for d in drafts)
    subject = f"StockPilot AI Procurement Alert — {count} Reorder{'s' if count != 1 else ''} Awaiting Admin Payment Approval (₹{grand_total:,.2f})"

    rows_html = []
    rows_txt = []
    for d in drafts:
        pname = html.escape(str(d.get("productName") or "Product"))
        sku = html.escape(str(d.get("sku") or "—"))
        sup = html.escape(str(d.get("supplierName") or "Supplier"))
        qty = int(d.get("recommendedQty") or 0)
        tot = float(d.get("totalAmount") or 0.0)
        stock = int(d.get("currentStock") or 0)
        rop = int(d.get("reorderPoint") or 0)
        reason = html.escape(str(d.get("aiReasoning") or ""))
        rows_html.append(
            f"<tr>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;font-size:13px'><strong>{pname}</strong><br><span style='color:#6B7280;font-size:11px'>SKU: {sku} | Stock: {stock} (ROP {rop})</span></td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;font-size:13px'>{sup}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px'>{qty}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px;font-weight:700'>₹{tot:,.2f}</td>"
            f"</tr>"
            f"<tr><td colspan='4' style='padding:6px 8px 12px 8px;border-bottom:1px solid #E5E7EB;font-size:12px;color:#4B5563;background:#F9FAFB'><em>AI Reasoning:</em> {reason}</td></tr>"
        )
        rows_txt.append(f"- {d.get('productName')} ({d.get('sku')}) | Stock: {stock}/{rop} | Qty: {qty} | Supplier: {d.get('supplierName')} | Total: ₹{tot:,.2f}\n  Reason: {d.get('aiReasoning')}")

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8" /><title>{html.escape(subject)}</title></head>
<body style="margin:0;padding:0;background-color:#F3F4F6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#111827;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:28px 16px;">
    <tr><td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:640px;background:#FFFFFF;border-radius:10px;border:1px solid #E5E7EB;overflow:hidden;">
        <tr>
          <td style="background:#111827;padding:22px 28px;border-bottom:4px solid #F5C518;">
            <span style="display:inline-block;background-color:#F5C518;color:#111827;font-weight:800;font-size:11px;padding:4px 10px;border-radius:4px;text-transform:uppercase;">AI Procurement Agent</span>
            <h1 style="margin:12px 0 0 0;font-size:19px;color:#F9FAFB;">{count} Reorder Draft{'s' if count != 1 else ''} Awaiting Payment Approval</h1>
          </td>
        </tr>
        <tr>
          <td style="padding:24px 28px;">
            <p style="margin:0 0 16px 0;font-size:14px;color:#374151;">
              The StockPilot Autonomous Procurement Agent detected low or out-of-stock SKUs and prepared draft Purchase Orders and itemized Supplier Bills totaling <strong>₹{grand_total:,.2f}</strong>. Review and approve in the Admin Dashboard or Billing page.
            </p>
            <table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;">
              <thead>
                <tr style="background:#F3F4F6;">
                  <th align="left" style="padding:9px 8px;font-size:11px;color:#6B7280;text-transform:uppercase;">Product &amp; Stock</th>
                  <th align="left" style="padding:9px 8px;font-size:11px;color:#6B7280;text-transform:uppercase;">Supplier</th>
                  <th align="right" style="padding:9px 8px;font-size:11px;color:#6B7280;text-transform:uppercase;">Qty</th>
                  <th align="right" style="padding:9px 8px;font-size:11px;color:#6B7280;text-transform:uppercase;">Bill Total</th>
                </tr>
              </thead>
              <tbody>{"".join(rows_html)}</tbody>
            </table>
          </td>
        </tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""

    text_body = (
        f"StockPilot AI Procurement Alert: {count} Reorder(s) Awaiting Admin Payment Approval\n"
        f"Total Pending Bill Value: ₹{grand_total:,.2f}\n\n"
        + "\n".join(rows_txt)
    )
    return subject, html_body, text_body


def send_procurement_summary_email(to_email: str, drafts: list[Dict[str, Any]]) -> bool:
    if not to_email or not drafts:
        return False
    subject, html_body, text_body = render_procurement_summary_email(drafts)
    return send_email(to_email=to_email, subject=subject, html_body=html_body, text_body=text_body)


def send_login_alert_email(
    name: str,
    email: str,
    role: str,
    ip_address: str = "Unknown",
    user_agent: str = "Unknown device",
    login_time: Optional[str] = None,
) -> bool:
    ts = login_time or datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    subject, html_body, text_body = render_login_alert_email(
        name=name,
        email=email,
        role=role,
        login_time=ts,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return send_email(to_email=email, subject=subject, html_body=html_body, text_body=text_body)


def render_invoice_receipt_email(receipt: Dict[str, Any]) -> Tuple[str, str, str]:
    """Renders an itemized HTML & plain-text invoice/purchase receipt email."""
    inv_num = str(receipt.get("invoiceNumber") or "")
    rcp_num = str(receipt.get("receiptNumber") or inv_num)
    bill_type = receipt.get("billType") or "customer_receivable"
    is_supplier = bill_type == "supplier_payable"
    doc_label = "Purchase Payment Receipt" if is_supplier else "Sales Invoice & Receipt"
    party = receipt.get("party") or {}
    party_name = html.escape(str(party.get("name") or "Partner"))
    party_role = html.escape(str(party.get("roleLabel") or ("Supplier" if is_supplier else "Customer")))
    pay_status = str(receipt.get("paymentStatus") or "UNPAID").upper()

    badge_bg = "#DCFCE7" if pay_status == "PAID" else ("#FEF3C7" if pay_status == "PARTIAL" else "#FEE2E2")
    badge_fg = "#166534" if pay_status == "PAID" else ("#92400E" if pay_status == "PARTIAL" else "#991B1B")

    subject = f"StockPilot {doc_label}: {inv_num} ({pay_status})"

    rows_html = []
    rows_txt = []
    for it in receipt.get("items") or []:
        p_name = html.escape(str(it.get("productName") or it.get("description") or "Item"))
        sku = html.escape(str(it.get("sku") or "—"))
        qty = int(it.get("quantity") or 0)
        up = float(it.get("unitPrice") or 0.0)
        lt = float(it.get("lineTotal") or 0.0)
        rows_html.append(
            f"<tr>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;font-size:13px;color:#111827'>{p_name}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;font-family:monospace;font-size:12px;color:#4B5563'>{sku}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px'>{qty}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px'>₹{up:,.2f}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px;font-weight:600'>₹{lt:,.2f}</td>"
            f"</tr>"
        )
        rows_txt.append(f"- {it.get('productName') or it.get('description')} ({it.get('sku') or '-'}) x{qty} @ ₹{up:,.2f} = ₹{lt:,.2f}")

    subtotal = float(receipt.get("subtotal") or 0.0)
    tax_amt = float(receipt.get("taxAmount") or 0.0)
    tax_rate = float(receipt.get("taxRate") or 0.0)
    discount = float(receipt.get("discountAmount") or 0.0)
    total = float(receipt.get("totalAmount") or 0.0)
    paid = float(receipt.get("amountPaid") or 0.0)
    balance = float(receipt.get("balanceDue") or 0.0)
    issue_dt = html.escape(str(receipt.get("issueDate") or ""))
    pay_dt = html.escape(str(receipt.get("paymentDate") or "—"))

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8" /><title>{html.escape(subject)}</title></head>
<body style="margin:0;padding:0;background-color:#F3F4F6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#111827;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:28px 16px;">
    <tr><td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:640px;background:#FFFFFF;border-radius:10px;border:1px solid #E5E7EB;overflow:hidden;">
        <tr>
          <td style="background:#111827;padding:22px 28px;border-bottom:4px solid #F5C518;">
            <table width="100%" cellspacing="0" cellpadding="0">
              <tr>
                <td>
                  <div style="color:#F5F6F4;font-size:19px;font-weight:700;">StockPilot Inventory &amp; Supply Chain</div>
                  <div style="color:#9CA3AF;font-size:12px;margin-top:4px;">{html.escape(doc_label)}</div>
                </td>
                <td align="right">
                  <span style="display:inline-block;padding:5px 12px;border-radius:999px;font-size:11px;font-weight:700;background:{badge_bg};color:{badge_fg};">{html.escape(pay_status)}</span>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:24px 28px;">
            <table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom:18px;font-size:13px;">
              <tr>
                <td style="vertical-align:top;">
                  <div style="color:#6B7280;font-size:11px;text-transform:uppercase;">{party_role}</div>
                  <div style="font-weight:700;font-size:15px;margin-top:2px;">{party_name}</div>
                </td>
                <td align="right" style="vertical-align:top;font-family:monospace;font-size:12px;color:#374151;">
                  <div><strong>Bill #:</strong> {html.escape(inv_num)}</div>
                  <div><strong>Receipt #:</strong> {html.escape(rcp_num)}</div>
                  <div><strong>Issued:</strong> {issue_dt}</div>
                  <div><strong>Paid Date:</strong> {pay_dt}</div>
                </td>
              </tr>
            </table>
            <table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;margin-top:8px;">
              <thead>
                <tr style="background:#F9FAFB;">
                  <th align="left" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">Item</th>
                  <th align="left" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">SKU</th>
                  <th align="right" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">Qty</th>
                  <th align="right" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">Unit Price</th>
                  <th align="right" style="padding:10px 8px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;text-transform:uppercase;">Total</th>
                </tr>
              </thead>
              <tbody>{"".join(rows_html)}</tbody>
            </table>
            <table width="100%" cellspacing="0" cellpadding="0" style="margin-top:18px;font-size:13px;">
              <tr><td align="right" style="padding:4px 0;color:#6B7280;">Subtotal:</td><td align="right" width="140" style="font-family:monospace;">₹{subtotal:,.2f}</td></tr>
              <tr><td align="right" style="padding:4px 0;color:#6B7280;">Tax ({tax_rate:.1f}%):</td><td align="right" style="font-family:monospace;">₹{tax_amt:,.2f}</td></tr>
              <tr><td align="right" style="padding:4px 0;color:#6B7280;">Discount:</td><td align="right" style="font-family:monospace;">-₹{discount:,.2f}</td></tr>
              <tr><td align="right" style="padding:8px 0;font-weight:700;font-size:15px;border-top:2px solid #111827;">Grand Total:</td><td align="right" style="padding:8px 0;font-family:monospace;font-weight:700;font-size:15px;border-top:2px solid #111827;">₹{total:,.2f}</td></tr>
              <tr><td align="right" style="padding:3px 0;color:#166534;">Amount Paid:</td><td align="right" style="font-family:monospace;color:#166534;font-weight:600;">₹{paid:,.2f}</td></tr>
              <tr><td align="right" style="padding:3px 0;font-weight:700;">Balance Due:</td><td align="right" style="font-family:monospace;font-weight:700;">₹{balance:,.2f}</td></tr>
            </table>
          </td>
        </tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""

    text_body = (
        f"StockPilot {doc_label}\n"
        f"Bill #: {inv_num} | Receipt #: {rcp_num} | Status: {pay_status}\n"
        f"{party.get('roleLabel', 'Party')}: {party.get('name', '')}\n"
        f"Issued: {receipt.get('issueDate', '')} | Paid: {receipt.get('paymentDate') or '-'}\n\n"
        f"Items:\n" + "\n".join(rows_txt) + "\n\n"
        f"Subtotal: ₹{subtotal:,.2f}\n"
        f"Tax ({tax_rate:.1f}%): ₹{tax_amt:,.2f}\n"
        f"Discount: ₹{discount:,.2f}\n"
        f"Grand Total: ₹{total:,.2f}\n"
        f"Amount Paid: ₹{paid:,.2f}\n"
        f"Balance Due: ₹{balance:,.2f}\n"
    )
    return subject, html_body, text_body


def send_invoice_receipt_email(to_email: str, receipt: Dict[str, Any]) -> bool:
    subject, html_body, text_body = render_invoice_receipt_email(receipt)
    return send_email(to_email=to_email, subject=subject, html_body=html_body, text_body=text_body)


def render_procurement_summary_email(drafts: list[Dict[str, Any]]) -> Tuple[str, str, str]:
    """Renders responsive HTML and plain-text summary email for Admin procurement approval requests."""
    count = len(drafts)
    grand_total = sum(float(d.get("totalAmount") or 0.0) for d in drafts)
    subject = f"StockPilot AI Procurement Alert — {count} Reorder{'s' if count != 1 else ''} Awaiting Admin Payment Approval (₹{grand_total:,.2f})"

    rows_html = []
    rows_txt = []
    for d in drafts:
        pname = html.escape(str(d.get("productName") or "Product"))
        sku = html.escape(str(d.get("sku") or "—"))
        sup = html.escape(str(d.get("supplierName") or "Supplier"))
        qty = int(d.get("recommendedQty") or 0)
        tot = float(d.get("totalAmount") or 0.0)
        stock = int(d.get("currentStock") or 0)
        rop = int(d.get("reorderPoint") or 0)
        reason = html.escape(str(d.get("aiReasoning") or ""))
        rows_html.append(
            f"<tr>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;font-size:13px'><strong>{pname}</strong><br><span style='color:#6B7280;font-size:11px'>SKU: {sku} | Stock: {stock} (ROP {rop})</span></td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;font-size:13px'>{sup}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px'>{qty}</td>"
            f"<td style='padding:10px 8px;border-bottom:1px solid #E5E7EB;text-align:right;font-family:monospace;font-size:13px;font-weight:700'>₹{tot:,.2f}</td>"
            f"</tr>"
            f"<tr><td colspan='4' style='padding:6px 8px 12px 8px;border-bottom:1px solid #E5E7EB;font-size:12px;color:#4B5563;background:#F9FAFB'><em>AI Reasoning:</em> {reason}</td></tr>"
        )
        rows_txt.append(f"- {d.get('productName')} ({d.get('sku')}) | Stock: {stock}/{rop} | Qty: {qty} | Supplier: {d.get('supplierName')} | Total: ₹{tot:,.2f}\n  Reason: {d.get('aiReasoning')}")

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8" /><title>{html.escape(subject)}</title></head>
<body style="margin:0;padding:0;background-color:#F3F4F6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#111827;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:28px 16px;">
    <tr><td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:640px;background:#FFFFFF;border-radius:10px;border:1px solid #E5E7EB;overflow:hidden;">
        <tr>
          <td style="background:#111827;padding:22px 28px;border-bottom:4px solid #F5C518;">
            <span style="display:inline-block;background-color:#F5C518;color:#111827;font-weight:800;font-size:11px;padding:4px 10px;border-radius:4px;text-transform:uppercase;">AI Procurement Agent</span>
            <h1 style="margin:12px 0 0 0;font-size:19px;color:#F9FAFB;">{count} Reorder Draft{'s' if count != 1 else ''} Awaiting Payment Approval</h1>
          </td>
        </tr>
        <tr>
          <td style="padding:24px 28px;">
            <p style="margin:0 0 16px 0;font-size:14px;color:#374151;">
              The StockPilot Autonomous Procurement Agent detected low or out-of-stock SKUs and prepared draft Purchase Orders and itemized Supplier Bills totaling <strong>₹{grand_total:,.2f}</strong>. Review and approve in the Admin Dashboard or Billing page.
            </p>
            <table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;">
              <thead>
                <tr style="background:#F3F4F6;">
                  <th align="left" style="padding:9px 8px;font-size:11px;color:#6B7280;text-transform:uppercase;">Product &amp; Stock</th>
                  <th align="left" style="padding:9px 8px;font-size:11px;color:#6B7280;text-transform:uppercase;">Supplier</th>
                  <th align="right" style="padding:9px 8px;font-size:11px;color:#6B7280;text-transform:uppercase;">Qty</th>
                  <th align="right" style="padding:9px 8px;font-size:11px;color:#6B7280;text-transform:uppercase;">Bill Total</th>
                </tr>
              </thead>
              <tbody>{"".join(rows_html)}</tbody>
            </table>
          </td>
        </tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""

    text_body = (
        f"StockPilot AI Procurement Alert: {count} Reorder(s) Awaiting Admin Payment Approval\n"
        f"Total Pending Bill Value: ₹{grand_total:,.2f}\n\n"
        + "\n".join(rows_txt)
    )
    return subject, html_body, text_body


def send_procurement_summary_email(to_email: str, drafts: list[Dict[str, Any]]) -> bool:
    if not to_email or not drafts:
        return False
    subject, html_body, text_body = render_procurement_summary_email(drafts)
    return send_email(to_email=to_email, subject=subject, html_body=html_body, text_body=text_body)
