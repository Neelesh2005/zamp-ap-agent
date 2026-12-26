from typing import Optional
from pydantic import BaseModel, Field


class ExtractedLineItem(BaseModel):
    description: str = Field(description="Line item description as printed on the invoice.")
    quantity: float = Field(description="Numeric quantity billed.")
    unit_price: float = Field(description="Price per unit in USD.")
    line_total: float = Field(description="Total amount printed for this line item.")


class ExtractedInvoice(BaseModel):
    vendor_name: Optional[str] = Field(default=None, description="Supplier/vendor company name on the invoice header.")
    vendor_address: Optional[str] = Field(default=None, description="Supplier address if shown.")
    invoice_number: Optional[str] = Field(default=None, description="Invoice number/ID (null if missing).")
    invoice_date: Optional[str] = Field(default=None, description="Invoice date normalized to YYYY-MM-DD (null if missing).")
    due_date: Optional[str] = Field(default=None, description="Payment due date normalized to YYYY-MM-DD (null if missing).")
    po_number: Optional[str] = Field(default=None, description="Explicit Purchase Order number like PO-2026-1001. Null if missing, blank, or N/A.")
    currency: str = Field(default="USD", description="3-letter currency code, e.g., USD.")
    line_items: list[ExtractedLineItem] = Field(default_factory=list, description="All itemized lines on the invoice.")
    subtotal: Optional[float] = Field(default=None, description="Subtotal before tax.")
    tax_amount: Optional[float] = Field(default=None, description="Total tax amount (0 if tax exempt or not listed).")
    total_amount: Optional[float] = Field(default=None, description="Final total amount due.")
    tax_appears_inclusive: bool = Field(default=False, description="True if line item prices explicitly state tax is included.")
    bank_name: Optional[str] = Field(default=None, description="Bank name from remittance instructions.")
    routing_number: Optional[str] = Field(default=None, description="ABA routing number from remittance instructions.")
    account_number: Optional[str] = Field(default=None, description="Bank account number from remittance instructions.")
    notes: Optional[str] = Field(default=None, description="Any notes, memos, or payment change instructions printed on the invoice.")
    extraction_confidence: float = Field(default=0.9, description="Overall confidence between 0.0 and 1.0 based on document clarity.")
    document_quality_note: str = Field(default="Clear digital PDF", description="Brief note describing readability, e.g., clean digital PDF vs skewed scan.")