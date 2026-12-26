from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

OUT_DIR = Path(__file__).resolve().parent.parent.parent / "pocket_backup_invoices"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def generate_pocket_backup():
    filepath = OUT_DIR / "bonus_missing_fields_invoice.pdf"
    c = canvas.Canvas(str(filepath), pagesize=letter)
    w, h = letter

    accent = colors.HexColor("#334155")
    c.setFillColor(accent)
    c.rect(0, h - 85, w, 85, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(45, h - 48, "Apex Cloud Solutions Inc.")
    c.setFont("Helvetica", 10)
    c.drawString(45, h - 66, "200 Tech Park Way, Austin, TX 78701")
    c.setFont("Helvetica-Bold", 22)
    c.drawRightString(w - 45, h - 52, "INVOICE")

    y = h - 125
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(45, y, "BILL TO:")
    c.setFont("Helvetica", 10)
    c.drawString(45, y - 16, "Meridian Operations Corp.")
    c.drawString(45, y - 30, "Accounts Payable Department")
    c.drawString(45, y - 44, "500 Market Street, San Francisco, CA 94105")

    # Intentionally missing Invoice # and Invoice Date!
    meta_x = 365
    c.setFont("Helvetica-Bold", 10)
    c.drawString(meta_x, y, "Invoice #:")
    c.drawString(meta_x, y - 18, "Invoice Date:")
    c.drawString(meta_x, y - 36, "Due Date:")
    c.drawString(meta_x, y - 54, "PO Reference:")

    c.setFont("Helvetica", 10)
    c.drawRightString(w - 45, y, "")           # Missing Invoice Number
    c.drawRightString(w - 45, y - 18, "")      # Missing Invoice Date
    c.drawRightString(w - 45, y - 36, "Net 30")
    c.drawRightString(w - 45, y - 54, "PO-2026-1001")

    # Bundled Line Item (1 combined line instead of 3 itemized PO lines!)
    y -= 95
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.rect(45, y - 6, w - 90, 22, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 10)
    c.drawString(52, y, "Description")
    c.drawRightString(370, y, "Qty")
    c.drawRightString(460, y, "Unit Price")
    c.drawRightString(w - 52, y, "Line Total")

    y -= 26
    c.setFont("Helvetica", 10)
    c.drawString(52, y, "Bundled Monthly Cloud Compute, Managed DB & Support SLA")
    c.drawRightString(370, y, "1")
    c.drawRightString(460, y, "$4,500.00")
    c.drawRightString(w - 52, y, "$4,500.00")
    c.setStrokeColor(colors.HexColor("#E2E8F0"))
    c.line(45, y - 8, w - 45, y - 8)

    y -= 40
    c.drawString(365, y, "Subtotal:")
    c.drawRightString(w - 52, y, "$4,500.00")
    y -= 18
    c.drawString(365, y, "Tax (0% SaaS Exempt):")
    c.drawRightString(w - 52, y, "$0.00")
    y -= 24
    c.setFont("Helvetica-Bold", 12)
    c.setFillColor(accent)
    c.drawString(365, y, "TOTAL DUE (USD):")
    c.drawRightString(w - 52, y, "$4,500.00")

    y -= 75
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(45, y - 55, w - 90, 75, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(58, y + 4, "REMITTANCE / ACH PAYMENT INSTRUCTIONS")
    c.setFont("Helvetica", 9.5)
    c.drawString(58, y - 14, "Bank Name: Silicon Valley Commercial Bank")
    c.drawString(58, y - 29, "ABA Routing Number: 121140399    |    Account Number: 44001928842")
    c.drawString(58, y - 44, "Billing Inquiries: billing@apexcloud.example.com")

    c.setFont("Helvetica-Oblique", 9)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(45, y - 80, "Note: Consolidated bundled billing statement for PO-2026-1001.")
    c.save()
    print("Generated pocket backup PDF at:", filepath)


if __name__ == "__main__":
    generate_pocket_backup()