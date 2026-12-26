import hashlib
import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import (
    AOPPolicy,
    HistoricalInvoice,
    ProcessingRun,
    PurchaseOrder,
    SessionLocal,
    Vendor,
    init_and_seed_db,
)
from app.pipeline import run_invoice_pipeline_stream

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent
SAMPLES_DIR = PROJECT_ROOT / "sample_invoices"
UPLOADS_DIR = PROJECT_ROOT / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
load_dotenv(BASE_DIR / ".env")

init_and_seed_db(reset=False)

app = FastAPI(title="Zamp-Style AP Digital Employee API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def serialize_run(run: ProcessingRun) -> dict:
    return {
        "run_id": run.run_id,
        "filename": run.filename,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "status": run.status,
        "decision_reason": run.decision_reason,
        "vendor_name": run.vendor_name,
        "invoice_number": run.invoice_number,
        "po_number": run.po_number,
        "total_amount": run.total_amount,
        "extracted": json.loads(run.extracted_json) if run.extracted_json else None,
        "stages": json.loads(run.stages_json) if run.stages_json else [],
        "audit_log": json.loads(run.audit_log_json) if run.audit_log_json else [],
        "vendor_email_draft": run.vendor_email_draft,
        "human_action": run.human_action,
        "human_note": run.human_note,
    }


@app.get("/api/health")
def health():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "").strip()
    return {
        "ok": True,
        "gemini_key_configured": bool(key and key != "PASTE_YOUR_KEY_HERE"),
        "gemini_model": model or "NOT SET",
        "sample_count": len(list(SAMPLES_DIR.glob("*.pdf"))),
    }


@app.get("/api/samples")
def list_samples():
    files = sorted(SAMPLES_DIR.glob("*.pdf"))
    labels = {
        "00_happy_path_apex_cloud.pdf": ("Happy Path — Exact PO Match", "Auto-Approve"),
        "01_scanned_implied_po_variance.pdf": ("Scanned PDF + Implied PO + +1.36% Variance", "Auto-Approve w/ Note"),
        "02_split_po_overbilling.pdf": ("Split-PO Cumulative Overbilling (+$800)", "Needs Review"),
        "03_near_duplicate_resubmission.pdf": ("Near-Duplicate Resubmission (INV-4092-R)", "Reject"),
        "04_bank_mismatch_fraud_hold.pdf": ("Remittance Bank Mismatch (Fraud Control)", "Security Hold"),
    }
    return [
        {
            "filename": f.name,
            "label": labels.get(f.name, (f.name, "Custom"))[0],
            "expected": labels.get(f.name, (f.name, "Custom"))[1],
            "size_kb": round(f.stat().st_size / 1024, 1),
        }
        for f in files
    ]


@app.post("/api/runs/upload")
async def create_run_from_upload(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
    safe_name = Path(file.filename).name
    dest = UPLOADS_DIR / f"{run_id}_{safe_name}"
    with open(dest, "wb") as out:
        shutil.copyfileobj(file.file, out)

    run = ProcessingRun(
        run_id=run_id,
        filename=safe_name,
        file_path=str(dest),
        file_hash=sha256_file(dest),
        status="QUEUED",
    )
    db.add(run)
    db.commit()
    return {"run_id": run_id, "filename": safe_name}


@app.post("/api/runs/sample/{filename}")
def create_run_from_sample(filename: str, db: Session = Depends(get_db)):
    if Path(filename).name != filename or not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Invalid sample filename.")
    src = SAMPLES_DIR / filename
    if not src.exists():
        raise HTTPException(status_code=404, detail="Sample PDF not found.")
    run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
    dest = UPLOADS_DIR / f"{run_id}_{filename}"
    shutil.copyfile(src, dest)

    run = ProcessingRun(
        run_id=run_id,
        filename=filename,
        file_path=str(dest),
        file_hash=sha256_file(dest),
        status="QUEUED",
    )
    db.add(run)
    db.commit()
    return {"run_id": run_id, "filename": filename}


@app.get("/api/runs/{run_id}/stream")
def stream_run(run_id: str):
    def event_gen():
        db = SessionLocal()
        try:
            yield from run_invoice_pipeline_stream(run_id, db)
        finally:
            db.close()

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/runs")
def list_runs(db: Session = Depends(get_db)):
    runs = db.query(ProcessingRun).order_by(ProcessingRun.created_at.desc()).all()
    total = len(runs)
    auto_approved = sum(1 for r in runs if r.status == "AUTO-APPROVED")
    needs_review = sum(1 for r in runs if r.status == "NEEDS REVIEW")
    rejected = sum(1 for r in runs if r.status in {"REJECTED", "REJECTED (MANUAL)"})
    dollars_protected = sum(
        (r.total_amount or 0.0)
        for r in runs
        if r.status in {"REJECTED", "REJECTED (MANUAL)", "NEEDS REVIEW", "AWAITING VENDOR"}
    )
    total_value = sum((r.total_amount or 0.0) for r in runs)
    touchless_rate = round((auto_approved / total) * 100, 1) if total > 0 else 0.0

    return {
        "metrics": {
            "total_runs": total,
            "auto_approved": auto_approved,
            "needs_review": needs_review,
            "rejected": rejected,
            "touchless_rate": touchless_rate,
            "dollars_protected": round(dollars_protected, 2),
            "total_processed_value": round(total_value, 2),
        },
        "runs": [serialize_run(r) for r in runs],
    }


@app.get("/api/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.query(ProcessingRun).filter(ProcessingRun.run_id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")
    return serialize_run(run)


@app.get("/api/runs/{run_id}/pdf")
def get_run_pdf(run_id: str, db: Session = Depends(get_db)):
    run = db.query(ProcessingRun).filter(ProcessingRun.run_id == run_id).first()
    if not run or not Path(run.file_path).exists():
        raise HTTPException(status_code=404, detail="PDF file not found.")
    return FileResponse(run.file_path, media_type="application/pdf", filename=run.filename)


class HumanActionPayload(BaseModel):
    action: str  # APPROVE, REJECT, REQUEST_INFO
    note: Optional[str] = ""


@app.post("/api/runs/{run_id}/action")
def record_human_action(run_id: str, payload: HumanActionPayload, db: Session = Depends(get_db)):
    run = db.query(ProcessingRun).filter(ProcessingRun.run_id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")

    action = payload.action.upper().strip()
    if action not in {"APPROVE", "REJECT", "REQUEST_INFO"}:
        raise HTTPException(status_code=400, detail="Action must be APPROVE, REJECT, or REQUEST_INFO.")

    prev_status = run.status
    prev_action = run.human_action
    run.human_action = action
    run.human_note = payload.note or ""

    if action == "APPROVE":
        run.status = "APPROVED (MANUAL)"
        # Update PO balance & historical ledger only once
        if prev_status != "AUTO-APPROVED" and prev_action != "APPROVE" and run.po_number and run.total_amount:
            po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == run.po_number).first()
            if po:
                po.billed_to_date = round((po.billed_to_date or 0.0) + run.total_amount, 2)
                if po.billed_to_date >= po.total_amount:
                    po.status = "CLOSED"
                db.add(
                    HistoricalInvoice(
                        invoice_number=run.invoice_number or run.run_id,
                        vendor_id=po.vendor_id,
                        po_number=po.po_number,
                        invoice_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                        total_amount=run.total_amount,
                        file_hash=run.file_hash,
                        status="APPROVED",
                    )
                )
    elif action == "REJECT":
        run.status = "REJECTED (MANUAL)"
    else:
        run.status = "AWAITING VENDOR"

    audit_log = json.loads(run.audit_log_json) if run.audit_log_json else []
    audit_log.append({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "actor": "HUMAN_REVIEWER",
        "event": f"Reviewer chose {action}. Note: {run.human_note or 'None'}",
    })
    run.audit_log_json = json.dumps(audit_log)
    db.commit()
    return serialize_run(run)


@app.get("/api/vendors")
def list_vendors(db: Session = Depends(get_db)):
    vendors = db.query(Vendor).all()
    return [
        {
            "id": v.id,
            "name": v.name,
            "status": v.status,
            "bank_name": v.bank_name,
            "routing_masked": f"•••••{v.routing_number[-4:]}",
            "account_masked": f"•••••••{v.account_number[-4:]}",
            "contact_email": v.contact_email,
        }
        for v in vendors
    ]


@app.get("/api/pos")
def list_pos(db: Session = Depends(get_db)):
    pos = db.query(PurchaseOrder).all()
    vendor_map = {v.id: v.name for v in db.query(Vendor).all()}
    return [
        {
            "po_number": p.po_number,
            "vendor_id": p.vendor_id,
            "vendor_name": vendor_map.get(p.vendor_id, p.vendor_id),
            "description": p.description,
            "total_amount": p.total_amount,
            "billed_to_date": p.billed_to_date,
            "remaining_amount": round(p.total_amount - p.billed_to_date, 2),
            "status": p.status,
            "line_items": json.loads(p.line_items_json),
        }
        for p in pos
    ]


@app.get("/api/history")
def list_history(db: Session = Depends(get_db)):
    rows = db.query(HistoricalInvoice).order_by(HistoricalInvoice.id.desc()).all()
    return [
        {
            "id": r.id,
            "invoice_number": r.invoice_number,
            "vendor_id": r.vendor_id,
            "po_number": r.po_number,
            "invoice_date": r.invoice_date,
            "total_amount": r.total_amount,
            "status": r.status,
        }
        for r in rows
    ]


class PolicyUpdatePayload(BaseModel):
    price_tolerance_pct: float
    price_tolerance_abs: float
    auto_approve_max_amount: float
    duplicate_window_days: int
    require_bank_match: bool


@app.get("/api/policy")
def get_policy(db: Session = Depends(get_db)):
    p = db.query(AOPPolicy).filter(AOPPolicy.id == 1).first()
    return {
        "price_tolerance_pct": p.price_tolerance_pct,
        "price_tolerance_abs": p.price_tolerance_abs,
        "auto_approve_max_amount": p.auto_approve_max_amount,
        "duplicate_window_days": p.duplicate_window_days,
        "require_bank_match": p.require_bank_match,
    }


@app.put("/api/policy")
def update_policy(payload: PolicyUpdatePayload, db: Session = Depends(get_db)):
    p = db.query(AOPPolicy).filter(AOPPolicy.id == 1).first()
    p.price_tolerance_pct = payload.price_tolerance_pct
    p.price_tolerance_abs = payload.price_tolerance_abs
    p.auto_approve_max_amount = payload.auto_approve_max_amount
    p.duplicate_window_days = payload.duplicate_window_days
    p.require_bank_match = payload.require_bank_match
    db.commit()
    return payload.model_dump()


@app.post("/api/admin/reset")
def reset_demo_data():
    init_and_seed_db(reset=True)
    for f in UPLOADS_DIR.glob("*.pdf"):
        try:
            f.unlink()
        except OSError:
            pass
    return {"ok": True, "message": "Demo database and uploads reset cleanly."}

# Serve the built React frontend from the same URL in production
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_react_app(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found.")
        file_candidate = FRONTEND_DIST / full_path
        if full_path and file_candidate.is_file():
            return FileResponse(str(file_candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))