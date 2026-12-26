import json
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "ap_agent.db"

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Vendor(Base):
    __tablename__ = "vendors"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    status = Column(String, default="ACTIVE")  # ACTIVE or INACTIVE
    bank_name = Column(String, nullable=False)
    routing_number = Column(String, nullable=False)
    account_number = Column(String, nullable=False)
    contact_email = Column(String, nullable=False)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    po_number = Column(String, primary_key=True)
    vendor_id = Column(String, ForeignKey("vendors.id"), nullable=False)
    description = Column(String, nullable=False)
    currency = Column(String, default="USD")
    subtotal_amount = Column(Float, nullable=False)
    tax_amount = Column(Float, nullable=False)
    total_amount = Column(Float, nullable=False)
    billed_to_date = Column(Float, default=0.0)
    status = Column(String, default="OPEN")  # OPEN or CLOSED
    line_items_json = Column(Text, nullable=False)


class HistoricalInvoice(Base):
    __tablename__ = "historical_invoices"

    id = Column(Integer, primary_key=True, autoincrement=True)
    invoice_number = Column(String, nullable=False)
    vendor_id = Column(String, ForeignKey("vendors.id"), nullable=False)
    po_number = Column(String, nullable=True)
    invoice_date = Column(String, nullable=False)  # YYYY-MM-DD
    total_amount = Column(Float, nullable=False)
    file_hash = Column(String, nullable=True)
    status = Column(String, default="PAID")


class AOPPolicy(Base):
    __tablename__ = "aop_policy"

    id = Column(Integer, primary_key=True, default=1)
    price_tolerance_pct = Column(Float, default=2.0)       # Max % variance allowed
    price_tolerance_abs = Column(Float, default=50.0)      # Max $ variance allowed
    auto_approve_max_amount = Column(Float, default=15000.0)
    duplicate_window_days = Column(Integer, default=14)
    require_bank_match = Column(Boolean, default=True)


class ProcessingRun(Base):
    __tablename__ = "processing_runs"

    run_id = Column(String, primary_key=True)
    filename = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    file_hash = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    status = Column(String, default="QUEUED")  # RUNNING, AUTO-APPROVED, NEEDS REVIEW, REJECTED
    decision_reason = Column(Text, nullable=True)
    vendor_name = Column(String, nullable=True)
    invoice_number = Column(String, nullable=True)
    po_number = Column(String, nullable=True)
    total_amount = Column(Float, nullable=True)
    extracted_json = Column(Text, nullable=True)
    stages_json = Column(Text, default="[]")
    audit_log_json = Column(Text, default="[]")
    vendor_email_draft = Column(Text, nullable=True)
    human_action = Column(String, nullable=True)
    human_note = Column(Text, nullable=True)


def init_and_seed_db(reset: bool = False):
    if reset:
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        # Only seed if empty
        if db.query(Vendor).count() > 0:
            return

        # 1. Seed AOP Policy
        db.add(
            AOPPolicy(
                id=1,
                price_tolerance_pct=2.0,
                price_tolerance_abs=50.0,
                auto_approve_max_amount=15000.0,
                duplicate_window_days=14,
                require_bank_match=True,
            )
        )

        # 2. Seed Approved Vendors
        vendors = [
            Vendor(
                id="V-101",
                name="Apex Cloud Solutions Inc.",
                status="ACTIVE",
                bank_name="Silicon Valley Commercial Bank",
                routing_number="121140399",
                account_number="44001928842",
                contact_email="billing@apexcloud.example.com",
            ),
            Vendor(
                id="V-102",
                name="Nordic Office Supply Co.",
                status="ACTIVE",
                bank_name="First Republic Business Bank",
                routing_number="321081669",
                account_number="77004119023",
                contact_email="ar@nordicoffice.example.com",
            ),
            Vendor(
                id="V-103",
                name="Velocity Logistics LLC",
                status="ACTIVE",
                bank_name="Chase Commercial Banking",
                routing_number="021000021",
                account_number="99103456118",
                contact_email="invoices@velocitylogistics.example.com",
            ),
            Vendor(
                id="V-104",
                name="Precision Hardware Corp.",
                status="ACTIVE",
                bank_name="Bank of America Corporate",
                routing_number="026009593",
                account_number="55208765432",
                contact_email="finance@precisionhw.example.com",
            ),
        ]
        db.add_all(vendors)

        # 3. Seed Purchase Orders (matching our 5 demo scenarios)
        pos = [
            # Scenario 0: Happy Path
            PurchaseOrder(
                po_number="PO-2026-1001",
                vendor_id="V-101",
                description="Monthly Cloud Infrastructure & Support",
                subtotal_amount=4500.00,
                tax_amount=0.00,
                total_amount=4500.00,
                billed_to_date=0.00,
                line_items_json=json.dumps([
                    {"description": "Cloud Compute Cluster (Monthly)", "qty": 2, "unit_price": 1500.00, "amount": 3000.00},
                    {"description": "Managed Database Hosting", "qty": 1, "unit_price": 1000.00, "amount": 1000.00},
                    {"description": "Enterprise Support SLA", "qty": 1, "unit_price": 500.00, "amount": 500.00},
                ]),
            ),
            # Scenario 1: Scanned + Implied PO + In-Tolerance Variance (+$30 / +1.36%)
            PurchaseOrder(
                po_number="PO-2026-1002",
                vendor_id="V-102",
                description="HQ Ergonomic Furniture Refresh",
                subtotal_amount=2000.00,
                tax_amount=200.00,
                total_amount=2200.00,
                billed_to_date=0.00,
                line_items_json=json.dumps([
                    {"description": "Ergonomic Mesh Chairs (Model E4)", "qty": 5, "unit_price": 300.00, "amount": 1500.00},
                    {"description": "Standing Desk Converters", "qty": 2, "unit_price": 250.00, "amount": 500.00},
                ]),
            ),
            # Scenario 2: Split-PO Overbilling ($6,000 already billed against $10,000 PO)
            PurchaseOrder(
                po_number="PO-2026-1003",
                vendor_id="V-103",
                description="Q4 Regional Freight & Distribution",
                subtotal_amount=10000.00,
                tax_amount=0.00,
                total_amount=10000.00,
                billed_to_date=6000.00,
                line_items_json=json.dumps([
                    {"description": "Regional Freight Shipments (Batch)", "qty": 10, "unit_price": 1000.00, "amount": 10000.00},
                ]),
            ),
            # Scenario 3: Near-Duplicate Resubmission (already billed & paid)
            PurchaseOrder(
                po_number="PO-2026-1004",
                vendor_id="V-101",
                description="Annual Security Audit & Compliance Add-On",
                subtotal_amount=3250.00,
                tax_amount=0.00,
                total_amount=3250.00,
                billed_to_date=3250.00,
                status="CLOSED",
                line_items_json=json.dumps([
                    {"description": "SOC2 Automated Monitoring Suite", "qty": 1, "unit_price": 3250.00, "amount": 3250.00},
                ]),
            ),
            # Scenario 4: Bank Details Mismatch (Fraud Control)
            PurchaseOrder(
                po_number="PO-2026-1005",
                vendor_id="V-104",
                description="Warehouse Barcode Scanner Hardware",
                subtotal_amount=4200.00,
                tax_amount=210.00,
                total_amount=4410.00,
                billed_to_date=0.00,
                line_items_json=json.dumps([
                    {"description": "Industrial Barcode Scanners (Pro-X)", "qty": 10, "unit_price": 420.00, "amount": 4200.00},
                ]),
            ),
        ]
        db.add_all(pos)

        # 4. Seed Historical Paid Invoices
        history = [
            HistoricalInvoice(
                invoice_number="INV-7710",
                vendor_id="V-103",
                po_number="PO-2026-1003",
                invoice_date="2026-11-28",
                total_amount=6000.00,
                status="PAID",
            ),
            HistoricalInvoice(
                invoice_number="INV-4092",
                vendor_id="V-101",
                po_number="PO-2026-1004",
                invoice_date="2026-12-10",
                total_amount=3250.00,
                status="PAID",
            ),
        ]
        db.add_all(history)
        db.commit()
        print("Database initialized and seeded successfully at:", DB_PATH)
    finally:
        db.close()


if __name__ == "__main__":
    init_and_seed_db(reset=True)