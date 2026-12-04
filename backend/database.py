import os
import time
import logging
from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

logger = logging.getLogger("stockpilot.db")

# Load Database URL from .env (Supabase PostgreSQL or local SQLite fallback)
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

import urllib.parse
import re

if DATABASE_URL and not DATABASE_URL.startswith("sqlite") and "[YOUR-" not in DATABASE_URL:
    # Safely handle special characters (like '@') in password
    # Match: postgresql://username:password@host...
    match = re.match(r"^(postgres(?:ql)?(?:\+\w+)?:\/\/)([^:]+):(.*)@([^@\/]+(?::\d+)?(?:\/.*)?)$", DATABASE_URL)
    if match:
        proto, user, raw_pw, rest = match.groups()
        encoded_pw = urllib.parse.quote_plus(urllib.parse.unquote_plus(raw_pw))
        if proto.startswith("postgres://"):
            proto = "postgresql+psycopg://"
        elif proto.startswith("postgresql://") and not proto.startswith("postgresql+"):
            proto = "postgresql+psycopg://"
        DATABASE_URL = f"{proto}{user}:{encoded_pw}@{rest}"
    elif DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
    elif DATABASE_URL.startswith("postgresql://") and not DATABASE_URL.startswith("postgresql+"):
        DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
    
    # Auto-rewrite direct Supabase IPv6 endpoints to the fast IPv4 Session Pooler
    if "db.hdsnxznkuhdsnmpofwnn.supabase.co" in DATABASE_URL:
        DATABASE_URL = DATABASE_URL.replace(
            "db.hdsnxznkuhdsnmpofwnn.supabase.co:5432",
            "aws-0-ap-southeast-2.pooler.supabase.com:5432"
        ).replace("://postgres:", "://postgres.hdsnxznkuhdsnmpofwnn:")

    connect_args = {
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 5,
        "connect_timeout": 4,
    }
    # In port 6543 (transaction mode), disable prepared statements. In port 5432, allow default.
    if ":6543" in DATABASE_URL:
        connect_args["prepare_threshold"] = None

    pg_engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_size=10,           # Keep warm pool of reusable connections
        max_overflow=20,        # Allow burst concurrency
        pool_recycle=300,       # Recycle every 5 mins to avoid stale sessions
        pool_timeout=10,        # 10s wait for available connection under load
        echo=False,
        connect_args=connect_args,
    )
    try:
        from sqlalchemy import text
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine = pg_engine
        ACTIVE_DB_BACKEND = "postgres"
    except Exception as pg_err:
        logger.warning(
            "PostgreSQL unreachable (%s). Falling back to local SQLite (inventory.db).",
            pg_err,
        )
        pg_engine.dispose()
        SQLALCHEMY_DATABASE_URL = "sqlite:///./inventory.db"
        engine = create_engine(
            SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
        )
        ACTIVE_DB_BACKEND = "sqlite"
else:
    SQLALCHEMY_DATABASE_URL = "sqlite:///./inventory.db"
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
    )
    ACTIVE_DB_BACKEND = "sqlite"

# Optional: log slow queries in dev (> 200ms)
if os.getenv("SLOW_QUERY_LOG", "").lower() in ("1", "true"):
    @event.listens_for(engine, "before_cursor_execute")
    def _before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault("query_start_time", []).append(time.perf_counter())

    @event.listens_for(engine, "after_cursor_execute")
    def _after_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        total = time.perf_counter() - conn.info["query_start_time"].pop(-1)
        if total > 0.2:
            logger.warning("SLOW QUERY (%.1fms): %s", total * 1000, statement[:200])

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def ensure_billing_schema_columns(target_engine=None):
    """Idempotently add customer/supplier billing columns when upgrading an existing database."""
    from sqlalchemy import inspect, text

    eng = target_engine or engine
    try:
        inspector = inspect(eng)
        table_names = set(inspector.get_table_names())
        with eng.begin() as conn:
            if "orders" in table_names:
                ord_cols = {col["name"] for col in inspector.get_columns("orders")}
                if "payment_status" not in ord_cols:
                    conn.execute(text("ALTER TABLE orders ADD COLUMN payment_status VARCHAR DEFAULT 'unpaid'"))
                if "payment_option" not in ord_cols:
                    conn.execute(text("ALTER TABLE orders ADD COLUMN payment_option VARCHAR DEFAULT 'pay_now'"))
                if "delivery_status" not in ord_cols:
                    conn.execute(text("ALTER TABLE orders ADD COLUMN delivery_status VARCHAR DEFAULT 'pending'"))
                conn.execute(text("UPDATE orders SET payment_status = 'unpaid' WHERE payment_status IS NULL"))
                conn.execute(text("UPDATE orders SET payment_option = 'pay_now' WHERE payment_option IS NULL"))
                conn.execute(text("UPDATE orders SET delivery_status = CASE WHEN status IN ('Completed', 'delivered') THEN 'delivered' ELSE 'pending' END WHERE delivery_status IS NULL"))

            if "invoices" in table_names:
                inv_cols = {col["name"] for col in inspector.get_columns("invoices")}
                if "bill_type" not in inv_cols:
                    conn.execute(text("ALTER TABLE invoices ADD COLUMN bill_type VARCHAR DEFAULT 'customer_receivable'"))
                if "receipt_number" not in inv_cols:
                    conn.execute(text("ALTER TABLE invoices ADD COLUMN receipt_number VARCHAR"))
                if "purchase_id" not in inv_cols:
                    conn.execute(text("ALTER TABLE invoices ADD COLUMN purchase_id VARCHAR"))
                if "supplier_id" not in inv_cols:
                    conn.execute(text("ALTER TABLE invoices ADD COLUMN supplier_id VARCHAR"))
                if "balance_due" not in inv_cols:
                    conn.execute(text("ALTER TABLE invoices ADD COLUMN balance_due FLOAT DEFAULT 0.0"))
                if "paid_date" not in inv_cols:
                    conn.execute(text("ALTER TABLE invoices ADD COLUMN paid_date TIMESTAMP"))
                if "payment_option" not in inv_cols:
                    conn.execute(text("ALTER TABLE invoices ADD COLUMN payment_option VARCHAR DEFAULT 'pay_now'"))
                conn.execute(text("UPDATE invoices SET bill_type = 'customer_receivable' WHERE bill_type IS NULL"))
                conn.execute(text("UPDATE invoices SET payment_option = 'pay_now' WHERE payment_option IS NULL"))
                conn.execute(text(
                    "UPDATE invoices SET balance_due = CASE "
                    "WHEN COALESCE(total_amount, 0.0) > COALESCE(amount_paid, 0.0) "
                    "THEN ROUND(COALESCE(total_amount, 0.0) - COALESCE(amount_paid, 0.0), 2) ELSE 0.0 END"
                ))
                conn.execute(text(
                    "UPDATE invoices SET paid_date = issue_date WHERE status = 'paid' AND paid_date IS NULL"
                ))
                conn.execute(text(
                    "UPDATE invoices SET receipt_number = 'RCP-2026-' || UPPER(REPLACE(invoice_number, '-', '')) "
                    "WHERE receipt_number IS NULL AND status IN ('paid', 'partial')"
                ))

            if "invoice_items" in table_names:
                item_cols = {col["name"] for col in inspector.get_columns("invoice_items")}
                if "product_name" not in item_cols:
                    conn.execute(text("ALTER TABLE invoice_items ADD COLUMN product_name VARCHAR"))
                if "sku" not in item_cols:
                    conn.execute(text("ALTER TABLE invoice_items ADD COLUMN sku VARCHAR"))
                if "tax_rate" not in item_cols:
                    conn.execute(text("ALTER TABLE invoice_items ADD COLUMN tax_rate FLOAT DEFAULT 0.0"))

            if "payments" in table_names:
                pay_cols = {col["name"] for col in inspector.get_columns("payments")}
                if "transaction_direction" not in pay_cols:
                    conn.execute(text("ALTER TABLE payments ADD COLUMN transaction_direction VARCHAR DEFAULT 'inflow'"))
                if "transaction_type" not in pay_cols:
                    conn.execute(text("ALTER TABLE payments ADD COLUMN transaction_type VARCHAR DEFAULT 'customer_receivable'"))
                if "paid_by_customer_id" not in pay_cols:
                    conn.execute(text("ALTER TABLE payments ADD COLUMN paid_by_customer_id VARCHAR"))
                conn.execute(text("UPDATE payments SET transaction_direction = 'inflow' WHERE transaction_direction IS NULL"))
                conn.execute(text(
                    "UPDATE payments SET transaction_type = CASE "
                    "WHEN transaction_direction = 'outflow' THEN 'supplier_payable' "
                    "ELSE 'customer_receivable' END WHERE transaction_type IS NULL"
                ))

            if "orders" in table_names and "invoices" in table_names:
                conn.execute(text(
                    "UPDATE orders SET payment_status = 'paid' WHERE id IN ("
                    "SELECT order_id FROM invoices WHERE order_id IS NOT NULL AND status = 'paid'"
                    ")"
                ))
        if "agent_reorder_requests" not in table_names:
            Base.metadata.create_all(bind=eng)
    except Exception as exc:
        logger.warning("Billing schema migration check warning: %s", exc)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
