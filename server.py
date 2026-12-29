import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core.agent import (
    build_work_order_from_plan,
    generate_action_plan,
    get_ai_engine_status,
    parse_experience_from_text,
    record_new_experience,
    transcribe_persian_audio,
)
from core.analytics import (
    build_powerbi_feed,
    compute_operational_intelligence,
    generate_powerbi_m_script,
    generate_powerbi_star_excel,
)
from core.db import (
    create_approval_request,
    create_experience_draft,
    decide_approval_request,
    decide_experience_draft,
    get_approval_request,
    get_experience_draft,
    get_settings,
    init_db,
    list_approval_requests,
    list_audit_logs,
    list_experience_drafts,
    list_work_orders,
    log_audit,
    record_diagnosis_event,
    save_settings,
    save_work_order,
)
from core.energy_tools import calculate_boiler_loss
from core.reports import (
    build_report_data,
    generate_excel_report,
    generate_pdf_report,
    generate_printable_html_report,
)
from core.retriever import load_knowledge_base

ROOT_DIR = Path(__file__).resolve().parent
STATIC_DIR = ROOT_DIR / "static"


class LiveEventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[str]] = set()

    def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=64)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        self._subscribers.discard(q)

    async def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        msg = f"event: {event_type}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        dead: list[asyncio.Queue[str]] = []
        for q in list(self._subscribers):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self._subscribers.discard(q)


event_bus = LiveEventBus()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="حافظه هوشمند صنعت — On-Premise Agentic Core + Operational Intelligence",
    version="3.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ==============================================================================
# Pydantic Models
# ==============================================================================
class DiagnoseRequest(BaseModel):
    query: str = Field(..., min_length=2)
    user_role: str = Field(default="operator")
    user_name: str = Field(default="اپراتور")


class EnergyCalcRequest(BaseModel):
    flue_temp_c: float = Field(..., ge=100.0, le=500.0)
    boiler_capacity_ton_hr: float = Field(default=5.0, ge=0.5, le=100.0)


class ApprovalCreateRequest(BaseModel):
    operator_name: str = Field(..., min_length=1)
    operator_role: str = Field(default="operator")
    operator_unit: str = Field(default="واحد تأسیسات و تولید")
    plan: dict[str, Any]
    energy_impact: dict[str, Any] | None = None


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    supervisor_name: str = Field(..., min_length=1)
    supervisor_note: str = Field(default="")


class DraftDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(verified|rejected)$")
    supervisor_name: str = Field(..., min_length=1)
    review_note: str = Field(default="")


class WorkOrderCreateRequest(BaseModel):
    operator_name: str = Field(default="کاربر")
    plan: dict[str, Any]
    energy_impact: dict[str, Any] | None = None


class ExperienceStep(BaseModel):
    action: str = Field(..., min_length=2)
    requires_approval: bool = False


class ExperienceCreateRequest(BaseModel):
    equipment: str = Field(..., min_length=2)
    title: str = Field(..., min_length=3)
    symptoms: list[str] = Field(..., min_length=1)
    steps: list[ExperienceStep] = Field(..., min_length=1)
    verified_by: str = Field(..., min_length=2)
    avg_resolution_min: int = Field(default=12, ge=1, le=240)
    allowed_roles: list[str] = Field(default_factory=lambda: ["operator", "technician", "supervisor"])
    actor_name: str = Field(default="تکنسین")
    actor_role: str = Field(default="technician")
    publish_directly: bool = Field(default=False)


class ExperienceParseRequest(BaseModel):
    raw_text: str = Field(..., min_length=3)


class SettingsUpdateRequest(BaseModel):
    ollama_url: str | None = None
    ollama_model: str | None = None
    groq_api_key: str | None = None
    gemini_api_key: str | None = None
    baseline_manual_min: int | None = None


# ==============================================================================
# HTML / PWA Routes
# ==============================================================================
@app.get("/")
async def serve_portal():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/operator")
async def serve_operator_pwa():
    return FileResponse(STATIC_DIR / "operator.html")


@app.get("/supervisor")
async def serve_supervisor_panel():
    return FileResponse(STATIC_DIR / "supervisor.html")


@app.get("/manifest.webmanifest")
async def serve_manifest():
    return FileResponse(
        STATIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
async def serve_sw():
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
    )


# ==============================================================================
# Real-Time SSE Stream
# ==============================================================================
@app.get("/api/events")
async def stream_events():
    queue = event_bus.subscribe()

    async def generator():
        try:
            yield f"event: connected\ndata: {json.dumps({'ok': True})}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield msg
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            event_bus.unsubscribe(queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ==============================================================================
# Core Agentic, Voice & Energy APIs
# ==============================================================================
@app.get("/api/health")
async def api_health():
    settings = get_settings()
    engine = get_ai_engine_status(settings)
    kb = load_knowledge_base()
    pending_approvals = list_approval_requests(status="pending")
    pending_drafts = list_experience_drafts(status="draft")
    return {
        "status": "ok",
        "engine": engine,
        "has_groq_key": bool(settings.get("groq_api_key")),
        "kb_total": len(kb),
        "sop_count": sum(1 for r in kb if r.get("type") == "official_sop"),
        "exp_count": sum(1 for r in kb if r.get("type") == "technician_experience"),
        "pending_approvals": len(pending_approvals),
        "pending_drafts": len(pending_drafts),
        "pending_governance_total": len(pending_approvals) + len(pending_drafts),
        "baseline_manual_min": settings["baseline_manual_min"],
    }


@app.post("/api/diagnose")
async def api_diagnose(req: DiagnoseRequest):
    settings = get_settings()
    plan = generate_action_plan(
        query=req.query.strip(),
        user_role=req.user_role,
        baseline_manual_min=settings["baseline_manual_min"],
        runtime_settings=settings,
    )
    record_diagnosis_event(
        operator_name=req.user_name,
        operator_role=req.user_role,
        plan=plan,
        baseline_min=settings["baseline_manual_min"],
    )
    log_audit(
        req.user_name,
        req.user_role,
        "diagnosis_run",
        f"تحلیل خرابی برای «{plan.get('equipment', 'نامشخص')}» ({plan.get('engine_mode')})",
    )
    await event_bus.publish(
        "diagnosis_recorded",
        {"equipment": plan.get("equipment", "نامشخص"), "operator": req.user_name},
    )
    return {"plan": plan}


@app.post("/api/energy/boiler")
async def api_energy_boiler(req: EnergyCalcRequest):
    impact = calculate_boiler_loss(
        flue_temp_c=req.flue_temp_c,
        boiler_capacity_ton_hr=req.boiler_capacity_ton_hr,
    )
    impact["flue_temp_c"] = req.flue_temp_c
    impact["boiler_capacity_ton_hr"] = req.boiler_capacity_ton_hr
    curve = []
    for t in range(180, 341, 20):
        c = calculate_boiler_loss(
            flue_temp_c=float(t),
            boiler_capacity_ton_hr=req.boiler_capacity_ton_hr,
        )
        curve.append(
            {
                "temp_c": t,
                "monthly_loss_million": round(c["monthly_loss_toman"] / 1_000_000, 2),
                "efficiency_pct": c["current_efficiency_pct"],
            }
        )
    return {"impact": impact, "curve": curve}


@app.post("/api/transcribe")
async def api_transcribe(file: UploadFile = File(...)):
    settings = get_settings()
    raw_bytes = await file.read()
    if not raw_bytes:
        return {"success": False, "text": "", "message": "فایل صوتی خالی است."}
    return transcribe_persian_audio(
        raw_bytes,
        filename=file.filename or "voice.webm",
        runtime_settings=settings,
    )


@app.post("/api/kb/parse-experience")
async def api_parse_experience(req: ExperienceParseRequest):
    settings = get_settings()
    parsed = parse_experience_from_text(req.raw_text, runtime_settings=settings)
    return {"parsed": parsed}


# ==============================================================================
# Live Human-in-the-Loop Approval Queue APIs
# ==============================================================================
@app.post("/api/approvals")
async def api_create_approval(req: ApprovalCreateRequest):
    record = create_approval_request(
        operator_name=req.operator_name.strip(),
        operator_role=req.operator_role,
        operator_unit=req.operator_unit,
        plan=req.plan,
        energy_impact=req.energy_impact,
    )
    await event_bus.publish("approval_created", record)
    return {"request": record}


@app.get("/api/approvals")
async def api_list_approvals(status: str | None = Query(default=None)):
    items = list_approval_requests(status=status)
    return {"requests": items}


@app.get("/api/approvals/{req_id}")
async def api_get_approval(req_id: str):
    item = get_approval_request(req_id)
    if not item:
        raise HTTPException(status_code=404, detail="درخواست تایید یافت نشد.")
    return {"request": item}


@app.post("/api/approvals/{req_id}/decide")
async def api_decide_approval(req_id: str, req: ApprovalDecisionRequest):
    updated = decide_approval_request(
        req_id=req_id,
        decision=req.decision,
        supervisor_name=req.supervisor_name.strip(),
        supervisor_note=req.supervisor_note,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="درخواست تایید یافت نشد.")
    await event_bus.publish("approval_decided", updated)
    return {"request": updated}


# ==============================================================================
# Draft -> Verified Experience Governance Queue (Memory Poisoning Defense)
# ==============================================================================
@app.get("/api/drafts")
async def api_list_drafts(status: str | None = Query(default=None)):
    items = list_experience_drafts(status=status)
    return {"drafts": items}


@app.post("/api/drafts/{draft_id}/decide")
async def api_decide_draft(draft_id: str, req: DraftDecisionRequest):
    draft = get_experience_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="پیش‌نویس تجربه یافت نشد.")
    if draft["status"] != "draft":
        raise HTTPException(status_code=400, detail="این پیش‌نویس قبلاً بررسی شده است.")

    published_id: str | None = None
    if req.decision == "verified":
        saved = record_new_experience(
            equipment=draft["equipment"],
            title=draft["title"],
            symptoms=draft["symptoms"],
            steps=draft["steps"],
            verified_by=f"{draft['submitted_by']} (تاییدشده توسط {req.supervisor_name.strip()})",
            avg_resolution_min=int(draft.get("avg_resolution_min") or 12),
            allowed_roles=draft.get("allowed_roles") or ["operator", "technician", "supervisor"],
        )
        published_id = saved["id"]

    updated = decide_experience_draft(
        draft_id=draft_id,
        decision=req.decision,
        supervisor_name=req.supervisor_name.strip(),
        review_note=req.review_note,
        published_kb_id=published_id,
    )
    await event_bus.publish("draft_decided", updated)
    if published_id:
        await event_bus.publish("kb_updated", {"id": published_id, "title": draft["title"]})
    return {"draft": updated, "published_kb_id": published_id}


# ==============================================================================
# Work Orders, Knowledge Base & Experience Submission (Auto Draft vs Verified)
# ==============================================================================
@app.post("/api/work-orders")
async def api_create_work_order(req: WorkOrderCreateRequest):
    text = build_work_order_from_plan(req.plan, energy_impact_override=req.energy_impact)
    energy = req.energy_impact or req.plan.get("energy_impact") or {}
    saved = save_work_order(
        equipment=req.plan.get("equipment", "تجهیز صنعتی"),
        operator_name=req.operator_name,
        operator_role=req.plan.get("user_role", "operator"),
        approved_by="تاییدشده" if req.plan.get("approval_completed") else "در انتظار تایید",
        priority=energy.get("priority", "عادی"),
        monthly_loss_toman=int(energy.get("monthly_loss_toman", 0)),
        content=text,
    )
    await event_bus.publish("work_order_created", {"id": saved["id"], "equipment": saved["equipment"]})
    return {"work_order": saved}


@app.get("/api/work-orders")
async def api_list_work_orders():
    return {"work_orders": list_work_orders()}


@app.get("/api/kb")
async def api_list_kb(
    role: str = Query(default="supervisor"),
    doc_type: str = Query(default="all"),
    q: str = Query(default=""),
    only_allowed: bool = Query(default=False),
):
    docs = load_knowledge_base()
    result = []
    q_clean = q.strip()
    for doc in docs:
        if doc_type != "all" and doc.get("type") != doc_type:
            continue
        is_allowed = role in doc.get("allowed_roles", [])
        if only_allowed and not is_allowed:
            continue
        if q_clean:
            blob = " ".join(
                [
                    doc.get("id", ""),
                    doc.get("title", ""),
                    doc.get("equipment", ""),
                    " ".join(doc.get("symptoms", [])),
                ]
            )
            if q_clean not in blob:
                continue
        item = {**doc, "is_allowed": is_allowed}
        if not is_allowed:
            item["steps"] = []
        result.append(item)
    return {"docs": result, "total": len(docs)}


@app.post("/api/kb/experience")
async def api_add_experience(req: ExperienceCreateRequest):
    """
    قانون محافظت در برابر مسمومیت حافظه (Memory Poisoning Defense):
    - ثبت توسط اپراتور یا تکنسین همیشه ابتدا به‌صورت پیش‌نویس (Draft) وارد صف تایید سرپرست می‌شود.
    - سرپرست فنی می‌تواند انتخاب کند که مستقیم منتشر شود یا به‌عنوان پیش‌نویس ثبت گردد.
    """
    symptoms_clean = [s.strip() for s in req.symptoms if s.strip()]
    steps_clean = [s.model_dump() for s in req.steps]

    if req.actor_role == "supervisor" and req.publish_directly:
        saved = record_new_experience(
            equipment=req.equipment.strip(),
            title=req.title.strip(),
            symptoms=symptoms_clean,
            steps=steps_clean,
            verified_by=req.verified_by.strip(),
            avg_resolution_min=req.avg_resolution_min,
            allowed_roles=req.allowed_roles or ["technician", "supervisor"],
        )
        log_audit(
            req.actor_name,
            req.actor_role,
            "experience_captured",
            f"انتشار مستقیم تجربه تاییدشده [{saved['id']}]: {req.title.strip()}",
        )
        await event_bus.publish("kb_updated", {"id": saved["id"], "title": req.title.strip()})
        return {"status": "verified", "id": saved["id"], "is_new": saved["is_new"], "record": saved["record"]}

    draft = create_experience_draft(
        submitted_by=req.actor_name.strip(),
        submitted_role=req.actor_role,
        equipment=req.equipment.strip(),
        title=req.title.strip(),
        symptoms=symptoms_clean,
        steps=steps_clean,
        avg_resolution_min=req.avg_resolution_min,
        allowed_roles=req.allowed_roles or ["operator", "technician", "supervisor"],
    )
    await event_bus.publish("draft_created", draft)
    return {"status": "draft", "id": draft["id"], "draft": draft}


# ==============================================================================
# Operational Intelligence Analytics & Power BI Star-Schema Endpoints
# ==============================================================================
@app.get("/api/analytics/overview")
async def api_analytics_overview():
    return compute_operational_intelligence()


@app.get("/api/analytics/powerbi-feed")
async def api_powerbi_feed():
    return build_powerbi_feed()


@app.get("/api/analytics/powerbi-xlsx")
async def api_powerbi_xlsx():
    stamp = datetime.now().strftime("%Y%m%d")
    content = generate_powerbi_star_excel()
    filename = f"factory_powerbi_star_schema_{stamp}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/analytics/powerbi-m", response_class=PlainTextResponse)
async def api_powerbi_m(request: Request):
    base_url = str(request.base_url).rstrip("/")
    script = generate_powerbi_m_script(base_url=base_url)
    return PlainTextResponse(
        content=script,
        headers={"Content-Disposition": 'attachment; filename="powerbi_live_connector.pq"'},
    )


# ==============================================================================
# Executive Weekly & Monthly Reports (PDF, Excel .xlsx, Printable A4 HTML)
# ==============================================================================
@app.get("/api/reports/summary")
async def api_report_summary(period: str = Query(default="weekly", pattern="^(weekly|monthly|all)$")):
    return build_report_data(period=period)


@app.get("/api/reports/export")
async def api_report_export(
    period: str = Query(default="weekly", pattern="^(weekly|monthly|all)$"),
    fmt: str = Query(default="pdf", pattern="^(pdf|xlsx)$"),
):
    stamp = datetime.now().strftime("%Y%m%d")
    if fmt == "xlsx":
        content = generate_excel_report(period=period)
        filename = f"factory_report_{period}_{stamp}.xlsx"
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    content = generate_pdf_report(period=period)
    filename = f"factory_report_{period}_{stamp}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/reports/print", response_class=HTMLResponse)
async def api_report_print(period: str = Query(default="weekly", pattern="^(weekly|monthly|all)$")):
    return HTMLResponse(content=generate_printable_html_report(period=period))


# ==============================================================================
# Settings & Audit Trail APIs
# ==============================================================================
@app.get("/api/settings")
async def api_get_settings():
    s = get_settings()
    engine = get_ai_engine_status(s)
    return {
        "settings": {
            "ollama_url": s["ollama_url"],
            "ollama_model": s["ollama_model"],
            "has_groq_key": bool(s["groq_api_key"]),
            "has_gemini_key": bool(s["gemini_api_key"]),
            "baseline_manual_min": s["baseline_manual_min"],
        },
        "engine": engine,
    }


@app.post("/api/settings")
async def api_save_settings(req: SettingsUpdateRequest):
    updates = {}
    if req.ollama_url is not None:
        updates["ollama_url"] = req.ollama_url
    if req.ollama_model is not None:
        updates["ollama_model"] = req.ollama_model
    if req.groq_api_key is not None:
        updates["groq_api_key"] = req.groq_api_key
    if req.gemini_api_key is not None:
        updates["gemini_api_key"] = req.gemini_api_key
    if req.baseline_manual_min is not None:
        updates["baseline_manual_min"] = req.baseline_manual_min

    updated = save_settings(updates)
    engine = get_ai_engine_status(updated)
    log_audit("سرپرست", "supervisor", "settings_updated", f"به‌روزرسانی تنظیمات موتور AI ({engine['active_label']})")
    await event_bus.publish("settings_updated", {"active_label": engine["active_label"]})
    return {
        "settings": {
            "ollama_url": updated["ollama_url"],
            "ollama_model": updated["ollama_model"],
            "has_groq_key": bool(updated["groq_api_key"]),
            "has_gemini_key": bool(updated["gemini_api_key"]),
            "baseline_manual_min": updated["baseline_manual_min"],
        },
        "engine": engine,
    }


@app.get("/api/audit")
async def api_audit():
    return {"logs": list_audit_logs(limit=60)}
