import io
import random
from pathlib import Path
import fitz  # PyMuPDF
from PIL import Image, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

OUT_DIR = Path(__file__).resolve().parent.parent.parent / "sample_invoices"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def draw_invoice_pdf(
    filepath: Path,
    vendor_name: str,
    vendor_address: str,
    invoice_number: str,
    invoice_date: str,
    due_date: str,
    po_number: str | None,
    items: list[tuple[str, str, str, str]],
    subtotal: str,
    tax_label: str,
    tax_amount: str,
    total: str,
    bank_info: dict,
    accent_color=colors.HexColor("#1E3A8A"),
    note: str = "",
):
    c = canvas.Canvas(str(filepath), pagesize=letter)
    w, h = letter

    # Header bar
    c.setFillColor(accent_color)
    c.rect(0, h - 85, w, 85, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(45, h - 48, vendor_name)
    c.setFont("Helvetica", 10)
    c.drawString(45, h - 66, vendor_address)

    c.setFont("Helvetica-Bold", 22)
    c.drawRightString(w - 45, h - 52, "INVOICE")

    # Bill To & Metadata
    y = h - 125
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(45, y, "BILL TO:")
    c.setFont("Helvetica", 10)
    c.drawString(45, y - 16, "Meridian Operations Corp.")
    c.drawString(45, y - 30, "Accounts Payable Department")
    c.drawString(45, y - 44, "500 Market Street, San Francisco, CA 94105")

    meta_x = 365
    c.setFont("Helvetica-Bold", 10)
    c.drawString(meta_x, y, "Invoice #:")
    c.drawString(meta_x, y - 18, "Invoice Date:")
    c.drawString(meta_x, y - 36, "Due Date:")
    c.drawString(meta_x, y - 54, "PO Reference:")

    c.setFont("Helvetica", 10)
    c.drawRightString(w - 45, y, invoice_number)
    c.drawRightString(w - 45, y - 18, invoice_date)
    c.drawRightString(w - 45, y - 36, due_date)
    c.drawRightString(w - 45, y - 54, po_number if po_number else "N/A (Per Verbal Order)")

    # Line items table header
    y -= 95
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.rect(45, y - 6, w - 90, 22, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 10)
    c.drawString(52, y, "Description")
    c.drawRightString(370, y, "Qty")
    c.drawRightString(460, y, "Unit Price")
    c.drawRightString(w - 52, y, "Line Total")

    # Line items rows
    y -= 26
    c.setFont("Helvetica", 10)
    for desc, qty, unit_price, line_total in items:
        c.drawString(52, y, desc)
        c.drawRightString(370, y, qty)
        c.drawRightString(460, y, unit_price)
        c.drawRightString(w - 52, y, line_total)
        c.setStrokeColor(colors.HexColor("#E2E8F0"))
        c.line(45, y - 8, w - 45, y - 8)
        y -= 24

    # Totals
    y -= 14
    c.setFont("Helvetica", 10)
    c.drawString(365, y, "Subtotal:")
    c.drawRightString(w - 52, y, subtotal)
    y -= 18
    c.drawString(365, y, tax_label)
    c.drawRightString(w - 52, y, tax_amount)
    y -= 24
    c.setFont("Helvetica-Bold", 12)
    c.setFillColor(accent_color)
    c.drawString(365, y, "TOTAL DUE (USD):")
    c.drawRightString(w - 52, y, total)

    # Remittance Box
    y -= 75
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(45, y - 55, w - 90, 75, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(58, y + 4, "REMITTANCE / ACH PAYMENT INSTRUCTIONS")
    c.setFont("Helvetica", 9.5)
    c.drawString(58, y - 14, f"Bank Name: {bank_info['bank_name']}")
    c.drawString(58, y - 29, f"ABA Routing Number: {bank_info['routing']}    |    Account Number: {bank_info['account']}")
    c.drawString(58, y - 44, f"Billing Inquiries: {bank_info['email']}")

    if note:
        c.setFont("Helvetica-Oblique", 9)
        c.setFillColor(colors.HexColor("#475569"))
        c.drawString(45, y - 80, f"Note: {note}")

    c.save()


def convert_pdf_to_scanned_pdf(input_pdf: Path, output_pdf: Path):
    """Rasterizes a clean PDF into a slightly rotated, noisy scanned-image PDF."""
    doc = fitz.open(str(input_pdf))
    page = doc[0]
    pix = page.get_pixmap(dpi=150)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    doc.close()

    # Rotate slightly like a paper scan and soften slightly
    img = img.rotate(2.1, expand=True, fillcolor=(244, 243, 238))
    img = img.filter(ImageFilter.GaussianBlur(radius=0.45))

    # Add subtle scan speckles
    pixels = img.load()
    random.seed(42)
    for _ in range(3500):
        x = random.randint(0, img.width - 1)
        y = random.randint(0, img.height - 1)
        shade = random.randint(150, 210)
        pixels[x, y] = (shade, shade, shade)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78)

    new_doc = fitz.open()
    new_page = new_doc.new_page(width=612, height=792)
    new_page.insert_image(new_page.rect, stream=buf.getvalue())
    new_doc.save(str(output_pdf))
    new_doc.close()


def generate_all():
    # 0. HAPPY PATH — Clean match to PO-2026-1001
    draw_invoice_pdf(
        filepath=OUT_DIR / "00_happy_path_apex_cloud.pdf",
        vendor_name="Apex Cloud Solutions Inc.",
        vendor_address="200 Tech Park Way, Austin, TX 78701",
        invoice_number="INV-9001",
        invoice_date="2026-12-18",
        due_date="2027-01-17",
        po_number="PO-2026-1001",
        items=[
            ("Cloud Compute Cluster (Monthly)", "2", "$1,500.00", "$3,000.00"),
            ("Managed Database Hosting", "1", "$1,000.00", "$1,000.00"),
            ("Enterprise Support SLA", "1", "$500.00", "$500.00"),
        ],
        subtotal="$4,500.00",
        tax_label="Tax (0% SaaS Exempt):",
        tax_amount="$0.00",
        total="$4,500.00",
        bank_info={
            "bank_name": "Silicon Valley Commercial Bank",
            "routing": "121140399",
            "account": "44001928842",
            "email": "billing@apexcloud.example.com",
        },
    )

    # 1. EDGE CASE 1 — Scanned PDF + No PO printed + Embedded Tax + In-Tolerance Variance (+$30 / +1.36%)
    temp_pdf = OUT_DIR / "_temp_nordic.pdf"
    draw_invoice_pdf(
        filepath=temp_pdf,
        vendor_name="Nordic Office Supply Co.",
        vendor_address="88 Design Blvd, Seattle, WA 98101",
        invoice_number="NOS-2026-318",
        invoice_date="2026-12-19",
        due_date="2027-01-18",
        po_number=None,  # Implied PO!
        items=[
            ("Ergonomic Mesh Chairs (Model E4) - Tax Incl.", "5", "$336.00", "$1,680.00"),
            ("Standing Desk Converters - Tax Incl.", "2", "$275.00", "$550.00"),
        ],
        subtotal="$2,027.27",
        tax_label="Embedded Sales Tax (10%):",
        tax_amount="$202.73",
        total="$2,230.00",
        bank_info={
            "bank_name": "First Republic Business Bank",
            "routing": "321081669",
            "account": "77004119023",
            "email": "ar@nordicoffice.example.com",
        },
        accent_color=colors.HexColor("#0F766E"),
        note="Delivered to HQ Floor 4 per Sarah's furniture refresh order. Prices include 10% sales tax.",
    )
    convert_pdf_to_scanned_pdf(temp_pdf, OUT_DIR / "01_scanned_implied_po_variance.pdf")
    temp_pdf.unlink()

    # 2. EDGE CASE 2 — Split-PO Cumulative Overbilling ($6,000 prior + $4,800 now = $10,800 vs $10,000 PO)
    draw_invoice_pdf(
        filepath=OUT_DIR / "02_split_po_overbilling.pdf",
        vendor_name="Velocity Logistics LLC",
        vendor_address="410 Freight Corridor, Chicago, IL 60607",
        invoice_number="INV-7745",
        invoice_date="2026-12-20",
        due_date="2027-01-19",
        po_number="PO-2026-1003",
        items=[
            ("Regional Freight Shipments (Batch 2 - Final)", "4.8", "$1,000.00", "$4,800.00"),
        ],
        subtotal="$4,800.00",
        tax_label="Freight Tax (0%):",
        tax_amount="$0.00",
        total="$4,800.00",
        bank_info={
            "bank_name": "Chase Commercial Banking",
            "routing": "021000021",
            "account": "99103456118",
            "email": "invoices@velocitylogistics.example.com",
        },
        accent_color=colors.HexColor("#B45309"),
        note="Second and final shipment under Q4 Regional Freight PO.",
    )

    # 3. EDGE CASE 3 — Near-Duplicate Resubmission (INV-4092-R vs already-paid INV-4092)
    draw_invoice_pdf(
        filepath=OUT_DIR / "03_near_duplicate_resubmission.pdf",
        vendor_name="Apex Cloud Solutions Inc.",
        vendor_address="200 Tech Park Way, Austin, TX 78701",
        invoice_number="INV-4092-R",
        invoice_date="2026-12-13",
        due_date="2027-01-12",
        po_number="PO-2026-1004",
        items=[
            ("SOC2 Automated Monitoring Suite (Annual)", "1", "$3,250.00", "$3,250.00"),
        ],
        subtotal="$3,250.00",
        tax_label="Tax (0%):",
        tax_amount="$0.00",
        total="$3,250.00",
        bank_info={
            "bank_name": "Silicon Valley Commercial Bank",
            "routing": "121140399",
            "account": "44001928842",
            "email": "billing@apexcloud.example.com",
        },
        accent_color=colors.HexColor("#4338CA"),
        note="Revised billing copy — please remit per standard net-30 terms.",
    )

    # 4. EDGE CASE 4 — Remittance Bank Details Mismatch (Fraud Control Hold)
    draw_invoice_pdf(
        filepath=OUT_DIR / "04_bank_mismatch_fraud_hold.pdf",
        vendor_name="Precision Hardware Corp.",
        vendor_address="950 Industrial Pkwy, Detroit, MI 48201",
        invoice_number="PHC-88210",
        invoice_date="2026-12-21",
        due_date="2027-01-20",
        po_number="PO-2026-1005",
        items=[
            ("Industrial Barcode Scanners (Pro-X)", "10", "$420.00", "$4,200.00"),
        ],
        subtotal="$4,200.00",
        tax_label="Sales Tax (5%):",
        tax_amount="$210.00",
        total="$4,410.00",
        bank_info={
            "bank_name": "Metro Trust Commercial Bank",
            "routing": "091000019",
            "account": "88910044219",  # MISMATCHED BANK ACCOUNT!
            "email": "finance@precisionhw.example.com",
        },
        accent_color=colors.HexColor("#991B1B"),
        note="IMPORTANT: Please use our updated ACH banking details listed above for all future payments.",
    )

    print(f"Generated 5 realistic test invoices in: {OUT_DIR}")


if __name__ == "__main__":
    generate_all()