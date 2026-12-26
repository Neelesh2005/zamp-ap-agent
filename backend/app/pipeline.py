import difflib
import json
import os
import re
import time
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Generator

import fitz  # PyMuPDF
from dotenv import load_dotenv
from google import genai
from google.genai import types
from sqlalchemy.orm import Session

from app.db import (
    AOPPolicy,
    HistoricalInvoice,
    ProcessingRun,
    PurchaseOrder,
    Vendor,
)
from app.schemas import ExtractedInvoice

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

STOPWORDS = {
    "the", "and", "for", "with", "from", "per", "incl", "tax",
    "sales", "inc", "llc", "corp", "monthly", "annual", "final",
    "batch", "order", "model", "suite", "add", "on", "of", "to",
}

EXTRACTION_PROMPT = """
You are an enterprise Accounts Payable document extraction engine.
Carefully inspect all attached invoice page image(s)—even if rotated, noisy, blurred, or scanned.
Extract all fields accurately into the requested JSON schema.

Rules:
- Normalize all dates to YYYY-MM-DD format.
- Convert money and quantity values to pure numbers (no $ signs or commas).
- For po_number: extract ONLY an explicit PO identifier (like PO-2026-1001). If it says "N/A", "Verbal Order", or is blank, return null.
- Read routing_number and account_number digit-for-digit from the remittance/ACH instructions.
- If line item totals already include sales tax, set tax_appears_inclusive to true.
- Never invent missing values—if an invoice number, date, or total is absent, blank, "TBD", or "Pending", return null.
"""


def d_money(val) -> Decimal:
    """Exact 2-decimal money conversion so floating-point errors never happen."""
    if val is None:
        return Decimal("0.00")
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return Decimal("0.00")


def normalize_text(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def digits_only(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\D+", "", text)


def parse_date(date_str: str | None) -> date | None:
    if not date_str:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(date_str.strip(), fmt).date()
        except ValueError:
            continue
    return None


def tokenize_keywords(text: str) -> set[str]:
    words = normalize_text(text).split()
    return {w for w in words if len(w) >= 3 and w not in STOPWORDS}


def render_pdf_pages_to_png(pdf_path: str, max_pages: int = 5) -> list[bytes]:
    doc = fitz.open(pdf_path)
    images = []
    try:
        for i in range(min(len(doc), max_pages)):
            page = doc[i]
            pix = page.get_pixmap(dpi=160)
            images.append(pix.tobytes("png"))
    finally:
        doc.close()
    return images


def detect_is_scanned(pdf_path: str) -> bool:
    doc = fitz.open(pdf_path)
    try:
        text = "".join(page.get_text("text") for page in doc).strip()
        return len(text) < 40
    finally:
        doc.close()


def get_gemini_client_and_models() -> tuple[genai.Client, list[str]]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "PASTE_YOUR_KEY_HERE":
        raise RuntimeError(
            "GEMINI_API_KEY is missing or still set to placeholder in backend/.env"
        )
    primary = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    fallbacks_raw = os.getenv(
        "GEMINI_FALLBACK_MODELS",
        "gemini-3.8-flash,gemini-3.6-flash,gemini-helium",
    )
    candidates = [primary] + [m.strip() for m in fallbacks_raw.split(",") if m.strip()]
    models = list(dict.fromkeys(candidates))
    return genai.Client(api_key=api_key), models


def call_gemini_with_fallback(contents, config: types.GenerateContentConfig):
    """Retries transient 503 spikes and fails over across configured Gemini models."""
    client, models = get_gemini_client_and_models()
    last_error = None

    for model_name in models:
        for attempt in range(2):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                last_error = exc
                err_str = str(exc).upper()
                transient = any(
                    k in err_str
                    for k in ("503", "UNAVAILABLE", "HIGH DEMAND", "OVERLOADED", "429", "RESOURCE_EXHAUSTED")
                )
                if transient and attempt == 0:
                    time.sleep(1.5)
                    continue
                break

    raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")


def clean_placeholder(val: str | None) -> str | None:
    if not val:
        return None
    cleaned = val.strip()
    if cleaned.upper() in {"N/A", "NA", "NONE", "NULL", "TBD", "PENDING", "MISSING", "-", "--", ""}:
        return None
    if "PENDING" in cleaned.upper() or "NOT PROVIDED" in cleaned.upper():
        return None
    return cleaned


def extract_invoice_with_gemini(pdf_path: str) -> tuple[ExtractedInvoice, bool, int]:
    page_images = render_pdf_pages_to_png(pdf_path)
    is_scanned = detect_is_scanned(pdf_path)

    contents = [
        types.Part.from_bytes(data=img_bytes, mime_type="image/png")
        for img_bytes in page_images
    ]
    contents.append(EXTRACTION_PROMPT)

    response = call_gemini_with_fallback(
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ExtractedInvoice,
            temperature=0.0,
        ),
    )

    raw_text = (response.text or "").strip()
    raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.MULTILINE).strip()
    extracted = ExtractedInvoice.model_validate_json(raw_text)

    extracted.invoice_number = clean_placeholder(extracted.invoice_number)
    extracted.invoice_date = clean_placeholder(extracted.invoice_date)
    extracted.due_date = clean_placeholder(extracted.due_date)

    if extracted.po_number:
        po_clean = extracted.po_number.strip().upper()
        if po_clean in {"N/A", "NONE", "NULL", "NA", "-"} or "VERBAL" in po_clean:
            extracted.po_number = None
        else:
            match = re.search(r"PO[- ]?\d{4}[- ]?\d{3,5}", po_clean)
            if match:
                extracted.po_number = match.group(0).replace(" ", "-")

    return extracted, is_scanned, len(page_images)


def generate_exception_comms(
    decision: str,
    extracted: ExtractedInvoice,
    vendor: Vendor | None,
    flags: list[dict],
    po: PurchaseOrder | None,
) -> tuple[str, str]:
    """Generates a plain-English AP brief and ready-to-send vendor email draft."""
    fallback_brief = "; ".join(f["message"] for f in flags) or "Requires manual review."
    contact = vendor.contact_email if vendor else "ap-vendor@example.com"
    inv_no = extracted.invoice_number or "Unassigned Invoice"
    po_no = po.po_number if po else (extracted.po_number or "Unassigned")

    is_bank_hold = any(f["code"] == "BANK_DETAILS_MISMATCH" for f in flags)

    if is_bank_hold:
        fallback_email = (
            f"To: {contact} (VERIFIED contact from Vendor Master — NOT from invoice PDF)\n"
            f"Subject: URGENT Verification Required: Invoice {inv_no} ({po_no})\n\n"
            f"Hello {vendor.name if vendor else 'Finance Team'},\n\n"
            f"We received Invoice {inv_no} referencing {po_no} with banking/remittance details "
            f"that do not match our records on file. For payment security, we have placed this "
            f"invoice on hold.\n\n"
            f"Please confirm via our established phone contact whether you recently changed bank "
            f"accounts and submit a signed bank verification letter through our secure onboarding portal.\n\n"
            f"Best regards,\nAccounts Payable Team"
        )
    else:
        bullet_lines = "\n".join(f"- {f['message']}" for f in flags)
        fallback_email = (
            f"To: {contact}\n"
            f"Subject: Action Required on Invoice {inv_no} ({po_no})\n\n"
            f"Hello {vendor.name if vendor else 'Accounts Receivable Team'},\n\n"
            f"We reviewed your submission for {po_no} (Total: ${d_money(extracted.total_amount):,.2f}) "
            f"and paused processing due to the following item(s):\n{bullet_lines}\n\n"
            f"Please send a corrected invoice, credit note, or missing details so we can release payment promptly.\n\n"
            f"Best regards,\nAccounts Payable Team"
        )

    try:
        prompt = f"""
You are a senior Enterprise AP Operations Analyst writing an internal exception brief and a vendor email draft.
Keep both crisp, factual, polite, and non-accusatory. Return strict JSON with keys "brief" and "email_draft".

Decision: {decision}
Vendor (on file): {vendor.name if vendor else extracted.vendor_name}
Verified Vendor Email: {contact}
Invoice #: {inv_no}
Invoice Total: ${d_money(extracted.total_amount):,.2f}
PO #: {po_no}
Triggered Policy Flags: {json.dumps(flags, indent=2)}

IMPORTANT SECURITY RULE: If BANK_DETAILS_MISMATCH is present, explicitly instruct the AP team in the email draft header to send ONLY to the verified contact on file ({contact}) and request out-of-band phone verification + signed bank letter. Never reveal internal account numbers in full (mask all but last 4 digits).
"""
        resp = call_gemini_with_fallback(
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
            ),
        )
        data = json.loads((resp.text or "{}").strip())
        brief = data.get("brief") or fallback_brief
        email = data.get("email_draft") or fallback_email
        return brief, email
    except Exception:
        return fallback_brief, fallback_email


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_invoice_pipeline_stream(
    run_id: str,
    db: Session,
) -> Generator[str, None, None]:
    """Executes all 7 auditable stages and yields SSE-formatted JSON events live."""
    run = db.query(ProcessingRun).filter(ProcessingRun.run_id == run_id).first()
    if not run:
        yield f"data: {json.dumps({'type': 'error', 'message': 'Run not found'})}\n\n"
        return

    policy = db.query(AOPPolicy).filter(AOPPolicy.id == 1).first()
    if not policy:
        policy = AOPPolicy(id=1)

    run.status = "RUNNING"
    db.commit()

    stages: list[dict] = []
    audit_log: list[dict] = [
        {"timestamp": now_iso(), "actor": "SYSTEM", "event": f"Run {run_id} started for '{run.filename}'"}
    ]
    flags: list[dict] = []

    def emit(event_obj: dict) -> str:
        return f"data: {json.dumps(event_obj)}\n\n"

    def finish_stage(stage_id: str, name: str, actor: str, status: str, summary: str, details: dict, started: float):
        duration_ms = int((time.perf_counter() - started) * 1000)
        entry = {
            "stage_id": stage_id,
            "name": name,
            "actor": actor,
            "status": status,  # PASS, WARN, FAIL
            "summary": summary,
            "details": details,
            "duration_ms": duration_ms,
        }
        stages.append(entry)
        audit_log.append({
            "timestamp": now_iso(),
            "actor": actor,
            "event": f"[{status}] {name}: {summary}",
        })
        return emit({"type": "stage", **entry})

    # ---------------------------------------------------------
    # STAGE 1: Intake & File Registration
    # ---------------------------------------------------------
    t0 = time.perf_counter()
    yield emit({"type": "stage_start", "stage_id": "intake", "name": "Intake & Hash Registration", "actor": "DETERMINISTIC"})
    file_size_kb = round(os.path.getsize(run.file_path) / 1024, 1)
    is_scanned_hint = detect_is_scanned(run.file_path)
    yield finish_stage(
        "intake",
        "Intake & Hash Registration",
        "DETERMINISTIC",
        "PASS",
        f"Registered {file_size_kb} KB PDF ({'Scanned image' if is_scanned_hint else 'Digital text'} detected). SHA-256 locked.",
        {
            "filename": run.filename,
            "file_size_kb": file_size_kb,
            "sha256_prefix": run.file_hash[:16] + "...",
            "document_type": "Scanned / Raster PDF" if is_scanned_hint else "Native Digital PDF",
        },
        t0,
    )

    # ---------------------------------------------------------
    # STAGE 2: Multimodal Vision Extraction (AI)
    # ---------------------------------------------------------
    t0 = time.perf_counter()
    yield emit({"type": "stage_start", "stage_id": "extract", "name": "Multimodal PDF Extraction", "actor": "AI"})
    try:
        extracted, is_scanned, page_count = extract_invoice_with_gemini(run.file_path)
    except Exception as exc:
        err_msg = str(exc)
        yield finish_stage(
            "extract",
            "Multimodal PDF Extraction",
            "AI",
            "FAIL",
            f"Extraction failed: {err_msg}",
            {"error": err_msg},
            t0,
        )
        run.status = "NEEDS REVIEW"
        run.decision_reason = f"AI Extraction Error: {err_msg}"
        run.stages_json = json.dumps(stages)
        run.audit_log_json = json.dumps(audit_log)
        db.commit()
        yield emit({"type": "complete", "run_id": run_id, "status": run.status, "decision_reason": run.decision_reason})
        return

    run.vendor_name = extracted.vendor_name
    run.invoice_number = extracted.invoice_number
    run.po_number = extracted.po_number
    run.total_amount = float(d_money(extracted.total_amount)) if extracted.total_amount is not None else None
    run.extracted_json = extracted.model_dump_json()
    db.commit()

    extract_status = "WARN" if is_scanned or extracted.extraction_confidence < 0.8 else "PASS"
    yield finish_stage(
        "extract",
        "Multimodal PDF Extraction",
        "AI",
        extract_status,
        f"Extracted {len(extracted.line_items)} line item(s) from {page_count} page(s) — {'Vision OCR used on scan' if is_scanned else 'Clean digital extraction'} (conf {extracted.extraction_confidence:.0%}).",
        {
            "vendor_name": extracted.vendor_name,
            "invoice_number": extracted.invoice_number or "MISSING",
            "po_number": extracted.po_number or "None printed (Implied PO needed)",
            "total_amount": float(d_money(extracted.total_amount)),
            "is_scanned": is_scanned,
            "confidence": extracted.extraction_confidence,
            "quality_note": extracted.document_quality_note,
        },
        t0,
    )

    # ---------------------------------------------------------
    # STAGE 3: Deterministic Math & Mandatory Field Validation
    # ---------------------------------------------------------
    t0 = time.perf_counter()
    yield emit({"type": "stage_start", "stage_id": "validate", "name": "Math & Mandatory Field Check", "actor": "DETERMINISTIC"})

    missing = []
    if not extracted.vendor_name:
        missing.append("vendor_name")
    if not extracted.invoice_number:
        missing.append("invoice_number")
    if not extracted.invoice_date:
        missing.append("invoice_date")
    if extracted.total_amount is None or extracted.total_amount <= 0:
        missing.append("total_amount")

    line_sum = sum((d_money(item.line_total) for item in extracted.line_items), Decimal("0.00"))
    subtotal_d = d_money(extracted.subtotal) if extracted.subtotal is not None else line_sum
    tax_d = d_money(extracted.tax_amount) if extracted.tax_amount is not None else Decimal("0.00")
    total_d = d_money(extracted.total_amount) if extracted.total_amount is not None else Decimal("0.00")

    line_calc_errors = []
    for idx, item in enumerate(extracted.line_items, start=1):
        expected = (Decimal(str(item.quantity)) * Decimal(str(item.unit_price))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        printed = d_money(item.line_total)
        if abs(expected - printed) > Decimal("0.05"):
            line_calc_errors.append(f"Line {idx}: {item.quantity} × ${item.unit_price} = ${expected}, printed ${printed}")

    subtotal_plus_tax_ok = abs((subtotal_d + tax_d) - total_d) <= Decimal("0.05")
    lines_match_subtotal = abs(line_sum - subtotal_d) <= Decimal("0.05")
    lines_match_total = abs(line_sum - total_d) <= Decimal("0.05")
    tax_mode = "INCLUSIVE" if (extracted.tax_appears_inclusive or (lines_match_total and tax_d > 0 and not lines_match_subtotal)) else "EXCLUSIVE"

    inv_date_parsed = parse_date(extracted.invoice_date)
    due_date_parsed = parse_date(extracted.due_date)
    date_logic_ok = True
    date_issue = None
    if inv_date_parsed and due_date_parsed and due_date_parsed < inv_date_parsed:
        date_logic_ok = False
        date_issue = f"Due date ({due_date_parsed}) is before invoice date ({inv_date_parsed})"

    if missing:
        flags.append({
            "code": "MISSING_MANDATORY_FIELDS",
            "severity": "REVIEW",
            "rule": "AOP-DOC-01",
            "message": f"Missing required legal invoice field(s): {', '.join(missing)}.",
        })
        yield finish_stage(
            "validate",
            "Math & Mandatory Field Check",
            "DETERMINISTIC",
            "FAIL",
            f"Missing required field(s): {', '.join(missing)}. Arithmetic verified (${total_d:,.2f}).",
            {
                "missing_fields": missing,
                "line_sum": float(line_sum),
                "total": float(total_d),
                "arithmetic_verified": not line_calc_errors and subtotal_plus_tax_ok,
            },
            t0,
        )
    elif line_calc_errors or not subtotal_plus_tax_ok or (not lines_match_subtotal and not lines_match_total) or not date_logic_ok:
        reasons = list(line_calc_errors)
        if not subtotal_plus_tax_ok:
            reasons.append(f"Subtotal (${subtotal_d}) + Tax (${tax_d}) ≠ Total (${total_d})")
        if not lines_match_subtotal and not lines_match_total:
            reasons.append(f"Sum of lines (${line_sum}) matches neither subtotal (${subtotal_d}) nor total (${total_d})")
        if date_issue:
            reasons.append(date_issue)
        flags.append({
            "code": "MATH_OR_DATE_ERROR",
            "severity": "REVIEW",
            "rule": "AOP-MATH-01",
            "message": "; ".join(reasons),
        })
        yield finish_stage(
            "validate",
            "Math & Mandatory Field Check",
            "DETERMINISTIC",
            "FAIL",
            f"Arithmetic/date discrepancy detected: {reasons[0]}",
            {"errors": reasons, "line_sum": float(line_sum), "total": float(total_d)},
            t0,
        )
    else:
        summary = (
            f"All line items & totals reconcile exactly (${total_d:,.2f}). "
            + (f"Tax-inclusive pricing detected & normalized (Tax: ${tax_d:,.2f})." if tax_mode == "INCLUSIVE" else f"Tax exclusive (Tax: ${tax_d:,.2f}).")
        )
        yield finish_stage(
            "validate",
            "Math & Mandatory Field Check",
            "DETERMINISTIC",
            "WARN" if tax_mode == "INCLUSIVE" else "PASS",
            summary,
            {
                "missing_fields": [],
                "line_sum": float(line_sum),
                "subtotal": float(subtotal_d),
                "tax_amount": float(tax_d),
                "total": float(total_d),
                "tax_mode": tax_mode,
                "arithmetic_verified": True,
            },
            t0,
        )

    # ---------------------------------------------------------
    # STAGE 4: Vendor Master & Bank Remittance Verification
    # ---------------------------------------------------------
    t0 = time.perf_counter()
    yield emit({"type": "stage_start", "stage_id": "vendor", "name": "Vendor & Bank Verification", "actor": "DETERMINISTIC"})

    all_vendors = db.query(Vendor).all()
    matched_vendor: Vendor | None = None
    best_score = 0.0
    ext_v_norm = normalize_text(extracted.vendor_name)
    for v in all_vendors:
        score = difflib.SequenceMatcher(None, ext_v_norm, normalize_text(v.name)).ratio()
        if score > best_score:
            best_score = score
            if score >= 0.78:
                matched_vendor = v

    if not matched_vendor:
        flags.append({
            "code": "UNAPPROVED_VENDOR",
            "severity": "REJECT",
            "rule": "AOP-VEND-01",
            "message": f"Vendor '{extracted.vendor_name}' was not found in the approved Vendor Master.",
        })
        yield finish_stage(
            "vendor",
            "Vendor & Bank Verification",
            "DETERMINISTIC",
            "FAIL",
            f"Vendor '{extracted.vendor_name}' is not in the approved Vendor Master.",
            {"extracted_vendor": extracted.vendor_name, "best_similarity": round(best_score, 2), "bank_mismatch": False},
            t0,
        )
    elif matched_vendor.status != "ACTIVE":
        flags.append({
            "code": "INACTIVE_VENDOR",
            "severity": "REJECT",
            "rule": "AOP-VEND-02",
            "message": f"Vendor {matched_vendor.name} ({matched_vendor.id}) is currently {matched_vendor.status}.",
        })
        yield finish_stage(
            "vendor",
            "Vendor & Bank Verification",
            "DETERMINISTIC",
            "FAIL",
            f"Vendor {matched_vendor.name} is {matched_vendor.status}.",
            {"vendor_id": matched_vendor.id, "status": matched_vendor.status, "bank_mismatch": False},
            t0,
        )
    else:
        ext_routing = digits_only(extracted.routing_number)
        ext_account = digits_only(extracted.account_number)
        master_routing = digits_only(matched_vendor.routing_number)
        master_account = digits_only(matched_vendor.account_number)

        bank_mismatch = False
        mismatch_reasons = []
        if ext_routing and ext_routing != master_routing:
            bank_mismatch = True
            mismatch_reasons.append(f"Routing mismatch (invoice ends ...{ext_routing[-4:]}, master ends ...{master_routing[-4:]})")
        if ext_account and ext_account != master_account:
            bank_mismatch = True
            mismatch_reasons.append(f"Account mismatch (invoice ends ...{ext_account[-4:]}, master ends ...{master_account[-4:]})")

        if bank_mismatch and policy.require_bank_match:
            flags.append({
                "code": "BANK_DETAILS_MISMATCH",
                "severity": "REVIEW_SECURITY",
                "rule": "AOP-SEC-01",
                "message": "Remittance bank details on invoice differ from Vendor Master record — potential payment fraud/BEC risk. " + "; ".join(mismatch_reasons),
            })
            yield finish_stage(
                "vendor",
                "Vendor & Bank Verification",
                "DETERMINISTIC",
                "FAIL",
                f"SECURITY HOLD: Bank account mismatch for {matched_vendor.name} (out-of-band verification required).",
                {
                    "bank_mismatch": True,
                    "vendor_id": matched_vendor.id,
                    "vendor_name": matched_vendor.name,
                    "verified_contact_email": matched_vendor.contact_email,
                    "master_bank_name": matched_vendor.bank_name,
                    "master_routing_masked": f"•••••{master_routing[-4:]}",
                    "master_account_masked": f"•••••••{master_account[-4:]}",
                    "invoice_bank_name": extracted.bank_name or "Not listed",
                    "invoice_routing_masked": f"•••••{ext_routing[-4:]}" if ext_routing else "Not listed",
                    "invoice_account_masked": f"•••••••{ext_account[-4:]}" if ext_account else "Not listed",
                    "mismatch_reasons": mismatch_reasons,
                },
                t0,
            )
        else:
            yield finish_stage(
                "vendor",
                "Vendor & Bank Verification",
                "DETERMINISTIC",
                "PASS",
                f"Verified active vendor {matched_vendor.name} ({matched_vendor.id}). Remittance bank details match master file (••••{master_account[-4:]}).",
                {
                    "bank_mismatch": False,
                    "vendor_id": matched_vendor.id,
                    "vendor_name": matched_vendor.name,
                    "bank_verified": True,
                    "account_last4": master_account[-4:],
                },
                t0,
            )

    # ---------------------------------------------------------
    # STAGE 5: Duplicate & Near-Duplicate Detection
    # ---------------------------------------------------------
    t0 = time.perf_counter()
    yield emit({"type": "stage_start", "stage_id": "duplicate", "name": "Duplicate & Fuzzy Fraud Check", "actor": "DETERMINISTIC"})

    dup_match = None
    dup_reason = None
    dup_score = 0.0
    dup_days_apart = None
    existing_info = None

    hist_rows = db.query(HistoricalInvoice).all()
    ext_inv_norm = re.sub(r"[^A-Z0-9]", "", (extracted.invoice_number or "").upper())

    prior_approved_runs = (
        db.query(ProcessingRun)
        .filter(
            ProcessingRun.run_id != run_id,
            ProcessingRun.file_hash == run.file_hash,
            ProcessingRun.status.in_(["AUTO-APPROVED", "APPROVED (MANUAL)"]),
        )
        .all()
    )
    if prior_approved_runs:
        prev = prior_approved_runs[0]
        dup_match = prev.invoice_number or prev.run_id
        dup_reason = f"Exact PDF file hash already approved in run {prev.run_id}"
        dup_score = 1.0
        dup_days_apart = 0
        existing_info = {
            "invoice_number": prev.invoice_number or prev.run_id,
            "invoice_date": prev.created_at.strftime("%Y-%m-%d") if prev.created_at else "Recent",
            "po_number": prev.po_number or "—",
            "total_amount": prev.total_amount or 0.0,
            "status": prev.status,
            "vendor_name": prev.vendor_name or (matched_vendor.name if matched_vendor else "Unknown"),
        }
    else:
        for h in hist_rows:
            if h.file_hash and h.file_hash == run.file_hash:
                dup_match = h.invoice_number
                dup_reason = f"Exact PDF file hash matches paid invoice {h.invoice_number}"
                dup_score = 1.0
                dup_days_apart = 0
                existing_info = {
                    "invoice_number": h.invoice_number,
                    "invoice_date": h.invoice_date,
                    "po_number": h.po_number or "—",
                    "total_amount": h.total_amount,
                    "status": h.status,
                    "vendor_name": matched_vendor.name if matched_vendor else h.vendor_id,
                }
                break
            if matched_vendor and h.vendor_id != matched_vendor.id:
                continue

            h_inv_norm = re.sub(r"[^A-Z0-9]", "", h.invoice_number.upper())
            if ext_inv_norm and ext_inv_norm == h_inv_norm:
                dup_match = h.invoice_number
                dup_reason = f"Exact duplicate invoice number '{h.invoice_number}' (already {h.status} on {h.invoice_date})"
                dup_score = 1.0
                h_date = parse_date(h.invoice_date)
                dup_days_apart = abs((inv_date_parsed - h_date).days) if (inv_date_parsed and h_date) else 0
                existing_info = {
                    "invoice_number": h.invoice_number,
                    "invoice_date": h.invoice_date,
                    "po_number": h.po_number or "—",
                    "total_amount": h.total_amount,
                    "status": h.status,
                    "vendor_name": matched_vendor.name if matched_vendor else h.vendor_id,
                }
                break

            amount_match = abs(d_money(h.total_amount) - total_d) <= Decimal("0.05")
            h_date = parse_date(h.invoice_date)
            days_apart = abs((inv_date_parsed - h_date).days) if (inv_date_parsed and h_date) else 999
            in_window = days_apart <= policy.duplicate_window_days
            sim = difflib.SequenceMatcher(None, ext_inv_norm, h_inv_norm).ratio() if (ext_inv_norm and h_inv_norm) else 0.0
            prefix_match = bool(ext_inv_norm and h_inv_norm and (ext_inv_norm.startswith(h_inv_norm) or h_inv_norm.startswith(ext_inv_norm)))

            if amount_match and in_window and (sim >= 0.78 or prefix_match or (extracted.po_number and extracted.po_number == h.po_number)):
                dup_match = h.invoice_number
                dup_score = round(max(sim, 0.92 if prefix_match else 0.85), 2)
                dup_days_apart = days_apart
                dup_reason = (
                    f"Near-duplicate of {h.status} invoice {h.invoice_number} "
                    f"(same vendor, same amount ${h.total_amount:,.2f}, dated {days_apart} day(s) apart, "
                    f"ID similarity {dup_score:.0%})"
                )
                existing_info = {
                    "invoice_number": h.invoice_number,
                    "invoice_date": h.invoice_date,
                    "po_number": h.po_number or "—",
                    "total_amount": h.total_amount,
                    "status": h.status,
                    "vendor_name": matched_vendor.name if matched_vendor else h.vendor_id,
                }
                break

    if dup_match:
        flags.append({
            "code": "DUPLICATE_INVOICE_RISK",
            "severity": "REJECT",
            "rule": "AOP-DUP-01",
            "message": dup_reason,
        })
        yield finish_stage(
            "duplicate",
            "Duplicate & Fuzzy Fraud Check",
            "DETERMINISTIC",
            "FAIL",
            f"Duplicate blocked: matches {dup_match} (score {dup_score:.0%}).",
            {
                "is_duplicate": True,
                "matched_invoice": dup_match,
                "similarity_score": dup_score,
                "days_apart": dup_days_apart,
                "reason": dup_reason,
                "incoming": {
                    "invoice_number": extracted.invoice_number or "Missing",
                    "invoice_date": extracted.invoice_date or "Missing",
                    "po_number": extracted.po_number or "—",
                    "total_amount": float(total_d),
                    "vendor_name": matched_vendor.name if matched_vendor else (extracted.vendor_name or "Unknown"),
                },
                "existing": existing_info,
            },
            t0,
        )
    else:
        yield finish_stage(
            "duplicate",
            "Duplicate & Fuzzy Fraud Check",
            "DETERMINISTIC",
            "PASS",
            f"No exact or fuzzy duplicates found within the {policy.duplicate_window_days}-day window ({len(hist_rows)} prior invoices checked).",
            {"is_duplicate": False, "window_days": policy.duplicate_window_days, "records_checked": len(hist_rows)},
            t0,
        )

    # ---------------------------------------------------------
    # STAGE 6: PO Discovery & Cumulative Balance Reconciliation
    # ---------------------------------------------------------
    t0 = time.perf_counter()
    yield emit({"type": "stage_start", "stage_id": "po_match", "name": "PO Discovery & Balance Match", "actor": "HYBRID"})

    matched_po: PurchaseOrder | None = None
    match_type = "NONE"
    match_keywords: list[str] = []

    if extracted.po_number:
        matched_po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == extracted.po_number).first()
        if matched_po:
            match_type = "EXPLICIT_PO"

    if not matched_po and matched_vendor:
        candidates = (
            db.query(PurchaseOrder)
            .filter(PurchaseOrder.vendor_id == matched_vendor.id, PurchaseOrder.status == "OPEN")
            .all()
        )
        inv_text = " ".join([i.description for i in extracted.line_items]) + " " + (extracted.notes or "")
        inv_tokens = tokenize_keywords(inv_text)
        best_po = None
        best_overlap: set[str] = set()
        for c in candidates:
            po_items = json.loads(c.line_items_json)
            po_text = c.description + " " + " ".join(x["description"] for x in po_items)
            po_tokens = tokenize_keywords(po_text)
            overlap = inv_tokens.intersection(po_tokens)
            if len(overlap) > len(best_overlap) or (not best_po and len(candidates) == 1):
                best_po = c
                best_overlap = overlap
        if best_po:
            matched_po = best_po
            match_type = "IMPLIED_PO"
            match_keywords = sorted(list(best_overlap))

    if matched_po:
        run.po_number = matched_po.po_number
        db.commit()

        po_line_items = json.loads(matched_po.line_items_json)
        inv_line_count = len(extracted.line_items)
        po_line_count = len(po_line_items)
        if inv_line_count == po_line_count and inv_line_count > 0:
            line_match_mode = "1-TO-1 ITEMIZED"
        elif 0 < inv_line_count < po_line_count:
            line_match_mode = "BUNDLED"
        elif inv_line_count > po_line_count:
            line_match_mode = "SPLIT / EXPANDED"
        else:
            line_match_mode = "UNITEMIZED"

        po_total_d = d_money(matched_po.total_amount)
        prior_billed_d = d_money(matched_po.billed_to_date)
        remaining_d = po_total_d - prior_billed_d
        cumulative_d = prior_billed_d + total_d
        variance_d = cumulative_d - po_total_d
        variance_pct = float((variance_d / po_total_d) * Decimal("100")) if po_total_d > 0 else 0.0

        within_tolerance = (
            abs(variance_d) <= d_money(policy.price_tolerance_abs)
            and abs(variance_pct) <= policy.price_tolerance_pct
        )

        details = {
            "po_number": matched_po.po_number,
            "po_description": matched_po.description,
            "po_status": matched_po.status,
            "match_type": match_type,
            "matched_keywords": match_keywords,
            "line_match_mode": line_match_mode,
            "po_line_items": po_line_items,
            "po_total": float(po_total_d),
            "prior_billed": float(prior_billed_d),
            "remaining_before": float(remaining_d),
            "invoice_total": float(total_d),
            "cumulative_billed": float(cumulative_d),
            "variance_dollars": float(variance_d),
            "variance_pct": round(variance_pct, 2),
            "within_tolerance": within_tolerance,
            "tolerance_pct": policy.price_tolerance_pct,
            "tolerance_abs": policy.price_tolerance_abs,
        }

        bundle_note = f" [{line_match_mode}: {inv_line_count} invoice line(s) vs {po_line_count} PO line(s)]" if line_match_mode == "BUNDLED" else ""

        if matched_po.status == "CLOSED" or remaining_d <= Decimal("0.00"):
            flags.append({
                "code": "PO_FULLY_BILLED",
                "severity": "REJECT",
                "rule": "AOP-PO-02",
                "message": f"{matched_po.po_number} is already {matched_po.status} (${prior_billed_d:,.2f} of ${po_total_d:,.2f} already billed).",
            })
            yield finish_stage(
                "po_match",
                "PO Discovery & Balance Match",
                "HYBRID",
                "FAIL",
                f"{matched_po.po_number} is already CLOSED / fully billed ($0.00 remaining).{bundle_note}",
                details,
                t0,
            )
        elif variance_d <= Decimal("0.00"):
            yield finish_stage(
                "po_match",
                "PO Discovery & Balance Match",
                "HYBRID",
                "WARN" if line_match_mode == "BUNDLED" else "PASS",
                f"{'Implied' if match_type == 'IMPLIED_PO' else 'Explicit'} match to {matched_po.po_number}. Within open PO balance (${remaining_d - total_d:,.2f} left after approval).{bundle_note}",
                details,
                t0,
            )
        elif within_tolerance:
            yield finish_stage(
                "po_match",
                "PO Discovery & Balance Match",
                "HYBRID",
                "WARN",
                f"{'Implied' if match_type == 'IMPLIED_PO' else 'Explicit'} match to {matched_po.po_number} ({', '.join(match_keywords[:4])}). Variance +${variance_d:,.2f} (+{variance_pct:.2f}%) is WITHIN AOP tolerance (≤{policy.price_tolerance_pct}% and ≤${policy.price_tolerance_abs:,.0f}).{bundle_note}",
                details,
                t0,
            )
        else:
            flags.append({
                "code": "CUMULATIVE_PO_OVERBILL",
                "severity": "REVIEW",
                "rule": "AOP-PO-01",
                "message": (
                    f"Cumulative billing on {matched_po.po_number} reaches ${cumulative_d:,.2f} "
                    f"(prior billed ${prior_billed_d:,.2f} + this invoice ${total_d:,.2f}), "
                    f"exceeding the ${po_total_d:,.2f} PO by ${variance_d:,.2f} (+{variance_pct:.2f}%)."
                ),
            })
            yield finish_stage(
                "po_match",
                "PO Discovery & Balance Match",
                "HYBRID",
                "FAIL",
                f"Overbilling detected on {matched_po.po_number}: cumulative ${cumulative_d:,.2f} exceeds ${po_total_d:,.2f} PO by +${variance_d:,.2f} (+{variance_pct:.2f}%).",
                details,
                t0,
            )
    else:
        flags.append({
            "code": "NO_PO_FOUND",
            "severity": "REVIEW",
            "rule": "AOP-PO-00",
            "message": f"No matching open Purchase Order found for invoice {extracted.invoice_number or 'Unassigned'} (printed PO: {extracted.po_number or 'None'}).",
        })
        yield finish_stage(
            "po_match",
            "PO Discovery & Balance Match",
            "HYBRID",
            "FAIL",
            "No matching open Purchase Order found.",
            {"printed_po": extracted.po_number},
            t0,
        )

    # ---------------------------------------------------------
    # STAGE 7: AOP Policy Decision & Exception Routing
    # ---------------------------------------------------------
    t0 = time.perf_counter()
    yield emit({"type": "stage_start", "stage_id": "policy", "name": "AOP Policy Decision & Routing", "actor": "HYBRID"})

    if not flags and float(total_d) > policy.auto_approve_max_amount:
        flags.append({
            "code": "EXCEEDS_AUTO_APPROVE_CAP",
            "severity": "REVIEW",
            "rule": "AOP-CAP-01",
            "message": f"Invoice total (${total_d:,.2f}) exceeds touchless auto-approve cap (${policy.auto_approve_max_amount:,.2f}).",
        })

    has_reject = any(f["severity"] == "REJECT" for f in flags)
    has_security = any(f["severity"] == "REVIEW_SECURITY" for f in flags)
    has_review = any(f["severity"] == "REVIEW" for f in flags)

    vendor_email_draft = None
    if has_reject:
        final_status = "REJECTED"
        brief, vendor_email_draft = generate_exception_comms(final_status, extracted, matched_vendor, flags, matched_po)
        decision_reason = brief
        policy_stage_status = "FAIL"
    elif has_security or has_review:
        final_status = "NEEDS REVIEW"
        brief, vendor_email_draft = generate_exception_comms(final_status, extracted, matched_vendor, flags, matched_po)
        decision_reason = brief
        policy_stage_status = "WARN"
    else:
        final_status = "AUTO-APPROVED"
        po_var_note = ""
        if matched_po:
            po_stage = next((s for s in stages if s["stage_id"] == "po_match"), None)
            if po_stage and po_stage["details"].get("variance_dollars", 0) > 0:
                vd = po_stage["details"]["variance_dollars"]
                vp = po_stage["details"]["variance_pct"]
                po_var_note = f" Includes logged in-tolerance variance (+${vd:,.2f} / +{vp:.2f}%)."
            matched_po.billed_to_date = float(d_money(matched_po.billed_to_date) + total_d)
            if matched_po.billed_to_date >= matched_po.total_amount:
                matched_po.status = "CLOSED"
            db.add(
                HistoricalInvoice(
                    invoice_number=extracted.invoice_number or run_id,
                    vendor_id=matched_vendor.id,
                    po_number=matched_po.po_number,
                    invoice_date=extracted.invoice_date or date.today().isoformat(),
                    total_amount=float(total_d),
                    file_hash=run.file_hash,
                    status="APPROVED",
                )
            )
        decision_reason = (
            f"All AOP checks passed cleanly ({matched_po.po_number if matched_po else 'Verified'}). "
            f"Auto-approved for payment and deducted from open PO balance.{po_var_note}"
        )
        policy_stage_status = "PASS"

    yield finish_stage(
        "policy",
        "AOP Policy Decision & Routing",
        "HYBRID",
        policy_stage_status,
        f"Final Decision: {final_status} — {decision_reason}",
        {"decision": final_status, "flags": flags, "auto_approve_cap": policy.auto_approve_max_amount},
        t0,
    )

    run.status = final_status
    run.decision_reason = decision_reason
    run.vendor_email_draft = vendor_email_draft
    run.stages_json = json.dumps(stages)
    run.audit_log_json = json.dumps(audit_log)
    db.commit()

    yield emit({
        "type": "complete",
        "run_id": run_id,
        "status": final_status,
        "decision_reason": decision_reason,
        "flags": flags,
        "vendor_email_draft": vendor_email_draft,
    })