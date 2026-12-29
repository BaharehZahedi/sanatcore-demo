import io
from datetime import datetime
from pathlib import Path
from typing import Any

from core.db import (
    DB_PATH,
    get_settings,
    list_approval_requests,
    list_diagnosis_events,
    list_experience_drafts,
    list_work_orders,
)
from core.energy_tools import calculate_boiler_loss
from core.retriever import load_knowledge_base

ROLE_FA = {
    "operator": "اپراتور خط",
    "technician": "تکنسین نت",
    "supervisor": "سرپرست فنی",
}


def _parse_dt(ts: str) -> datetime | None:
    if not ts:
        return None
    s = ts.strip()
    try:
        return datetime.fromisoformat(s)
    except Exception:
        pass
    for fmt, slen in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(s[:slen], fmt)
        except Exception:
            continue
    return None


def _ols_linear_regression(xs: list[float], ys: list[float]) -> tuple[float, float]:
    """رگرسیون خطی حداقل مربعات معمولی (OLS): y = a + b*x."""
    n = len(xs)
    if n < 2:
        return (ys[0] if ys else 0.0), 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return my, 0.0
    slope = num / den
    intercept = my - slope * mx
    return intercept, slope


def compute_operational_intelligence(db_path: Path = DB_PATH) -> dict[str, Any]:
    """
    موتور تحلیل و هوش عملیاتی (Operational Intelligence Engine)
    تحلیل ۵ لایه هم‌زمان روی داده‌های زنده پایگاه داده و حافظه سازمان:
      1) نگهداری پیش‌بینانه مبتنی بر روند انرژی بویلر (Energy-Drift PdM با رگرسیون OLS)
      2) تحلیل پارتو ۸۰/۲۰ تجهیزات پرخطا
      3) تحلیل الگوی شیفتی (صبح / عصر / شب) برای کشف ناهنجاری‌های تغییر شیفت
      4) تشخیص هوشمند نیاز به بازنگری SOPها (Living SOP Auto-Revision)
      5) شاخص اعتبار و اثرگذاری استادکاران (Expert Impact Leaderboard)
    """
    events = list_diagnosis_events(limit=500, db_path=db_path)
    approvals = list_approval_requests(limit=500, db_path=db_path)
    drafts = list_experience_drafts(limit=200, db_path=db_path)
    work_orders = list_work_orders(limit=200, db_path=db_path)
    kb_docs = load_knowledge_base()
    settings = get_settings(db_path=db_path)

    total_events = len(events)
    live_events_count = sum(1 for e in events if not e.get("is_seed"))
    seed_events_count = sum(1 for e in events if e.get("is_seed"))
    solved_events = [e for e in events if e.get("found_solution")]
    coverage_pct = round((len(solved_events) / total_events) * 100, 1) if total_events else 0.0

    est_mins = [e["estimated_resolution_min"] for e in solved_events if e.get("estimated_resolution_min") is not None]
    avg_mttr_min = round(sum(est_mins) / len(est_mins), 1) if est_mins else 0.0
    baseline_min = int(settings.get("baseline_manual_min") or 45)
    mttr_reduction_pct = round(max(0.0, (1 - (avg_mttr_min / baseline_min)) * 100), 1) if (baseline_min and avg_mttr_min) else 0.0
    total_time_saved_min = sum(int(e.get("time_saved_min") or 0) for e in solved_events)
    total_time_saved_hr = round(total_time_saved_min / 60.0, 1)

    # --------------------------------------------------------------------------
    # 1. Energy-Drift Predictive Maintenance (Boiler Flue Temp Linear Regression)
    # --------------------------------------------------------------------------
    boiler_pts_raw = [
        e for e in events if e.get("flue_temp_c") is not None
    ]
    boiler_pts_raw.sort(key=lambda x: x.get("created_at", ""))

    energy_trend: list[dict[str, Any]] = []
    if boiler_pts_raw:
        t0 = _parse_dt(boiler_pts_raw[0]["created_at"]) or datetime.now()
        xs: list[float] = []
        ys: list[float] = []
        for idx, pt in enumerate(boiler_pts_raw):
            dt = _parse_dt(pt["created_at"])
            day_x = ((dt - t0).total_seconds() / 86400.0) if dt else float(idx)
            temp_y = float(pt["flue_temp_c"])
            xs.append(day_x)
            ys.append(temp_y)
            energy_trend.append(
                {
                    "date": pt["created_at"][5:10],
                    "full_ts": pt["created_at"],
                    "day_x": round(day_x, 2),
                    "flue_temp_c": round(temp_y, 1),
                    "efficiency_pct": round(84.0 - max(0.0, temp_y - 180.0) / 20.0, 2),
                    "monthly_loss_million": round(int(pt.get("monthly_loss_toman") or 0) / 1_000_000, 2),
                    "is_seed": bool(pt.get("is_seed")),
                }
            )

        intercept, slope_per_day = _ols_linear_regression(xs, ys)
        drift_per_week = round(slope_per_day * 7.0, 1)
        latest_x = xs[-1]
        latest_temp = ys[-1]
        projected_7d_temp = round(min(380.0, max(180.0, latest_temp + slope_per_day * 7.0)), 1)
        latest_calc = calculate_boiler_loss(flue_temp_c=latest_temp, boiler_capacity_ton_hr=5.0)
        proj_calc = calculate_boiler_loss(flue_temp_c=projected_7d_temp, boiler_capacity_ton_hr=5.0)

        # Economic break-even days: assumed tube descaling & burner tuning cost = 18,000,000 Toman
        maintenance_cost_toman = 18_000_000
        daily_loss = max(1, int(latest_calc["daily_loss_toman"]))
        payback_days = round(maintenance_cost_toman / daily_loss, 1) if latest_calc["daily_loss_toman"] > 0 else 999.0

        if latest_temp >= 240.0 or drift_per_week >= 12.0:
            pdm_level = "critical"
            pdm_recommendation = (
                f"شیب افزایش دمای دودکش بویلر ۲ برابر با +{drift_per_week}°C در هفته است "
                f"(پیش‌بینی ۷ روز آینده: {projected_7d_temp}°C). هزینه سرویس و رسوب‌زدایی (۱۸ میلیون تومان) "
                f"تنها در {payback_days} روز از محل کاهش مصرف گاز برمی‌گردد — برنامه‌ریزی توقف پیشگیرانه در همین هفته توصیه می‌شود."
            )
        elif latest_temp >= 210.0 or drift_per_week >= 5.0:
            pdm_level = "urgent"
            pdm_recommendation = (
                f"روند افزایشی دمای دودکش (+{drift_per_week}°C/هفته) نشان‌دهنده شروع رسوب‌گیری یا برهم‌خوردن نسبت هوا/سوخت است. "
                f"تنظیم مشعل با آنالایزر در بازه ۱۴ روز آینده از {round(proj_calc['monthly_loss_toman']/1_000_000, 1)} میلیون تومان اتلاف ماهانه جلوگیری می‌کند."
            )
        else:
            pdm_level = "normal"
            pdm_recommendation = "روند دمای دودکش بویلر در محدوده پایدار است؛ پایش دوره‌ای هفتگی ادامه یابد."

        energy_pdm = {
            "has_data": True,
            "latest_temp_c": round(latest_temp, 1),
            "projected_7d_temp_c": projected_7d_temp,
            "drift_c_per_week": drift_per_week,
            "current_efficiency_pct": latest_calc["current_efficiency_pct"],
            "latest_monthly_loss_toman": latest_calc["monthly_loss_toman"],
            "projected_monthly_loss_toman": proj_calc["monthly_loss_toman"],
            "maintenance_cost_toman": maintenance_cost_toman,
            "payback_days": payback_days,
            "level": pdm_level,
            "recommendation": pdm_recommendation,
            "trend": energy_trend,
        }
    else:
        energy_pdm = {
            "has_data": False,
            "latest_temp_c": 180.0,
            "projected_7d_temp_c": 180.0,
            "drift_c_per_week": 0.0,
            "current_efficiency_pct": 84.0,
            "latest_monthly_loss_toman": 0,
            "projected_monthly_loss_toman": 0,
            "maintenance_cost_toman": 18_000_000,
            "payback_days": 0,
            "level": "normal",
            "recommendation": "هنوز داده دمای دودکش ثبت نشده است.",
            "trend": [],
        }

    # --------------------------------------------------------------------------
    # 2. Equipment Pareto Analysis (80/20 Rule)
    # --------------------------------------------------------------------------
    eq_stats: dict[str, dict[str, Any]] = {}
    for e in events:
        eq = e.get("equipment") or "نامشخص"
        if eq not in eq_stats:
            eq_stats[eq] = {"equipment": eq, "incidents": 0, "time_saved_min": 0, "loss_toman": 0}
        eq_stats[eq]["incidents"] += 1
        eq_stats[eq]["time_saved_min"] += int(e.get("time_saved_min") or 0)
        eq_stats[eq]["loss_toman"] = max(eq_stats[eq]["loss_toman"], int(e.get("monthly_loss_toman") or 0))

    pareto_sorted = sorted(eq_stats.values(), key=lambda x: x["incidents"], reverse=True)
    cum = 0
    pareto_list = []
    for item in pareto_sorted:
        share = round((item["incidents"] / total_events) * 100, 1) if total_events else 0.0
        cum += item["incidents"]
        cum_pct = round((cum / total_events) * 100, 1) if total_events else 0.0
        pareto_list.append({**item, "share_pct": share, "cumulative_pct": cum_pct})

    # --------------------------------------------------------------------------
    # 3. Shift Pattern Analysis (صبح / عصر / شب)
    # --------------------------------------------------------------------------
    shift_map = {
        "صبح": {"shift": "صبح", "hours": "۰۶ تا ۱۴", "count": 0, "mttr_sum": 0, "mttr_n": 0},
        "عصر": {"shift": "عصر", "hours": "۱۴ تا ۲۲", "count": 0, "mttr_sum": 0, "mttr_n": 0},
        "شب": {"shift": "شب", "hours": "۲۲ تا ۰۶", "count": 0, "mttr_sum": 0, "mttr_n": 0},
    }
    for e in events:
        sh = e.get("shift") or "صبح"
        if sh not in shift_map:
            sh = "صبح"
        shift_map[sh]["count"] += 1
        if e.get("estimated_resolution_min") is not None:
            shift_map[sh]["mttr_sum"] += int(e["estimated_resolution_min"])
            shift_map[sh]["mttr_n"] += 1

    shift_breakdown = []
    for sh_key in ("صبح", "عصر", "شب"):
        row = shift_map[sh_key]
        avg_m = round(row["mttr_sum"] / row["mttr_n"], 1) if row["mttr_n"] else 0.0
        pct = round((row["count"] / total_events) * 100, 1) if total_events else 0.0
        shift_breakdown.append(
            {"shift": row["shift"], "hours": row["hours"], "count": row["count"], "share_pct": pct, "avg_mttr_min": avg_m}
        )
    peak_shift = max(shift_breakdown, key=lambda x: x["count"]) if shift_breakdown else None

    # --------------------------------------------------------------------------
    # 4. Living SOP Auto-Revision Detector (EXP vs SOP Citation Frequency)
    # --------------------------------------------------------------------------
    doc_by_id = {d["id"]: d for d in kb_docs}
    cite_counts: dict[str, int] = {}
    for e in events:
        for cid in e.get("cited_ids", []):
            cite_counts[cid] = cite_counts.get(cid, 0) + 1

    living_sop_alerts = []
    for doc in kb_docs:
        if doc.get("type") != "technician_experience":
            continue
        c_cnt = cite_counts.get(doc["id"], 0)
        if c_cnt >= 3:
            # Find paired official SOP on same equipment
            paired_sop = next(
                (
                    s for s in kb_docs
                    if s.get("type") == "official_sop" and s.get("equipment") == doc.get("equipment")
                ),
                None,
            )
            living_sop_alerts.append(
                {
                    "exp_id": doc["id"],
                    "exp_title": doc["title"],
                    "equipment": doc["equipment"],
                    "citations": c_cnt,
                    "paired_sop_id": paired_sop["id"] if paired_sop else "سند رسمی جدید",
                    "paired_sop_title": paired_sop["title"] if paired_sop else "تدوین SOP جدید",
                    "suggestion": (
                        f"تجربه «{doc['id']}» در {c_cnt} رخداد عملیاتی استناد شده است؛ "
                        f"پیشنهاد می‌شود گام‌های تاییدشده آن در بازنگری نسخه بعدی «{paired_sop['id'] if paired_sop else 'SOP جدید'}» ادغام گردد."
                    ),
                }
            )
    living_sop_alerts.sort(key=lambda x: x["citations"], reverse=True)

    # --------------------------------------------------------------------------
    # 5. Expert Impact Score Leaderboard (شناسنامه تخصص استادکاران)
    # Formula: Score = (docs_owned * 20) + (times_cited * 15) + round(saved_min / 10)
    # --------------------------------------------------------------------------
    expert_map: dict[str, dict[str, Any]] = {}
    for doc in kb_docs:
        author = (doc.get("verified_by") or "واحد فنی").split("-")[0].split("(")[0].strip()
        if author not in expert_map:
            expert_map[author] = {
                "name": author,
                "docs_count": 0,
                "citations_count": 0,
                "saved_min": 0,
                "score": 0,
            }
        expert_map[author]["docs_count"] += 1

    for e in solved_events:
        saved_m = int(e.get("time_saved_min") or 0)
        cites = e.get("cited_ids", [])
        per_cite_saved = saved_m / max(1, len(cites))
        for cid in cites:
            doc = doc_by_id.get(cid)
            if not doc:
                continue
            author = (doc.get("verified_by") or "واحد فنی").split("-")[0].split("(")[0].strip()
            if author in expert_map:
                expert_map[author]["citations_count"] += 1
                expert_map[author]["saved_min"] += int(round(per_cite_saved))

    experts_ranked = []
    for ex in expert_map.values():
        ex["score"] = ex["docs_count"] * 20 + ex["citations_count"] * 15 + int(ex["saved_min"] // 10)
        experts_ranked.append(ex)
    experts_ranked.sort(key=lambda x: x["score"], reverse=True)

    # Approval & Draft Governance Stats
    pending_approvals = sum(1 for a in approvals if a.get("status") == "pending")
    pending_drafts = sum(1 for d in drafts if d.get("status") == "draft")
    verified_drafts = sum(1 for d in drafts if d.get("status") == "verified")
    rejected_drafts = sum(1 for d in drafts if d.get("status") == "rejected")

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "data_composition": {
            "total_events": total_events,
            "live_events": live_events_count,
            "seed_baseline_events": seed_events_count,
        },
        "kpis": {
            "total_diagnoses": total_events,
            "coverage_pct": coverage_pct,
            "avg_mttr_min": avg_mttr_min,
            "baseline_min": baseline_min,
            "mttr_reduction_pct": mttr_reduction_pct,
            "total_time_saved_min": total_time_saved_min,
            "total_time_saved_hr": total_time_saved_hr,
            "latest_boiler_monthly_loss_toman": energy_pdm["latest_monthly_loss_toman"],
            "pending_approvals": pending_approvals,
            "pending_drafts": pending_drafts,
            "verified_drafts": verified_drafts,
            "rejected_drafts": rejected_drafts,
            "work_orders_count": len(work_orders),
        },
        "energy_pdm": energy_pdm,
        "pareto": pareto_list,
        "shifts": {
            "breakdown": shift_breakdown,
            "peak_shift": peak_shift,
        },
        "living_sop_alerts": living_sop_alerts,
        "expert_leaderboard": experts_ranked[:6],
        "methodology": [
            {
                "module": "نگهداری پیش‌بینانه انرژی (Energy-Drift PdM)",
                "source": "دمای دودکش استخراج‌شده از گزارش‌های شیفت بویلر + فرمول موازنه حرارتی (افت ۱٪ راندمان به ازای هر ۲۰°C افزایش دودکش)",
                "formula": "رگرسیون خطی حداقل مربعات (OLS) روی سری زمانی دما جهت محاسبه شیب هفتگی (°C/week)، پیش‌بینی ۷ روزه و محاسبه دوره بازگشت سرمایه رسوب‌زدایی (هزینه سرویس ÷ خسارت روزانه گاز).",
            },
            {
                "module": "تحلیل پارتو ۸۰/۲۰ تجهیزات و الگوی شیفت",
                "source": "جدول Fact رویدادهای عیب‌یابی (diagnosis_events) تفکیک‌شده بر حسب تجهیز و ساعت شیفت (صبح ۰۶-۱۴، عصر ۱۴-۲۲، شب ۲۲-۰۶)",
                "formula": "محاسبه سهم تجمعی هر تجهیز (Cumulative %) برای شناسایی گلوگاه‌های مزمن و کشف همبستگی خرابی‌ها با زمان تغییر شیفت.",
            },
            {
                "module": "پیشنهاد بازنگری خودکار SOP (Living SOP)",
                "source": "مقایسه فراوانی استناد تجربیات میدانی (EXP-*) با دستورالعمل رسمی متناظر روی همان تجهیز",
                "formula": "هرگاه یک تجربه تاییدشده حداقل ۳ بار در حل بحران‌های واقعی استناد شود، پرچم پیشنهاد ادغام آن در نسخه جدید SOP رسمی صادر می‌شود.",
            },
            {
                "module": "شاخص اثرگذاری استادکاران (Expert Impact Score)",
                "source": "تعداد اسناد تاییدشده به نام هر متخصص + دفعات بازیابی واقعی در شیفت‌ها + دقایق صرفه‌جویی توقف خط",
                "formula": "Score = (تعداد سند × ۲۰) + (دفعات استناد × ۱۵) + (دقایق نجات‌یافته ÷ ۱۰).",
            },
        ],
    }


# ==============================================================================
# Power BI Ready Star-Schema Data Model Export (.xlsx + Live JSON + M Script)
# ==============================================================================
def build_powerbi_feed(db_path: Path = DB_PATH) -> dict[str, Any]:
    """خروجی ساختاریافته Star-Schema استاندارد جهت اتصال مستقیم Power BI Desktop (Web Connector)."""
    events = list_diagnosis_events(limit=1000, db_path=db_path)
    approvals = list_approval_requests(limit=500, db_path=db_path)
    drafts = list_experience_drafts(limit=500, db_path=db_path)
    kb_docs = load_knowledge_base()
    intel = compute_operational_intelligence(db_path=db_path)

    dim_equipment_set = sorted(
        {
            *(e.get("equipment") or "نامشخص" for e in events),
            *(d.get("equipment") or "نامشخص" for d in kb_docs),
        }
    )
    dim_equipment = [
        {"EquipmentKey": i, "EquipmentName": eq}
        for i, eq in enumerate(dim_equipment_set, start=1)
    ]
    eq_key_map = {r["EquipmentName"]: r["EquipmentKey"] for r in dim_equipment}

    dim_knowledge = [
        {
            "DocID": d.get("id", ""),
            "DocType": d.get("type", ""),
            "EquipmentKey": eq_key_map.get(d.get("equipment", ""), 0),
            "EquipmentName": d.get("equipment", ""),
            "Title": d.get("title", ""),
            "VerifiedBy": d.get("verified_by", ""),
            "AvgResolutionMin": int(d.get("avg_resolution_min") or 0),
            "StepsCount": len(d.get("steps", [])),
        }
        for d in kb_docs
    ]

    fact_diagnosis = [
        {
            "EventID": e["id"],
            "Timestamp": e["created_at"],
            "Date": e["created_at"][:10],
            "Shift": e["shift"],
            "OperatorName": e["operator_name"],
            "OperatorRole": e["operator_role"],
            "EquipmentKey": eq_key_map.get(e.get("equipment", ""), 0),
            "EquipmentName": e["equipment"],
            "FoundSolution": int(e["found_solution"]),
            "CitedDocs": ", ".join(e.get("cited_ids", [])),
            "EstimatedMTTR_Min": e["estimated_resolution_min"] or 0,
            "Baseline_Min": e["baseline_min"],
            "TimeSaved_Min": e["time_saved_min"],
            "FlueTemp_C": e["flue_temp_c"],
            "EfficiencyDrop_Pct": e["efficiency_drop_pct"],
            "MonthlyEnergyLoss_Toman": e["monthly_loss_toman"],
            "DataOrigin": "SeedBaseline" if e.get("is_seed") else "LiveOperation",
        }
        for e in events
    ]

    fact_approvals = [
        {
            "ApprovalID": a["id"],
            "CreatedAt": a["created_at"],
            "Status": a["status"],
            "OperatorName": a["operator_name"],
            "OperatorRole": a["operator_role"],
            "EquipmentName": a["equipment"],
            "SupervisorName": a.get("supervisor_name") or "",
            "DecidedAt": a.get("decided_at") or "",
            "MonthlyEnergyLoss_Toman": int((a.get("energy_impact") or {}).get("monthly_loss_toman") or 0),
        }
        for a in approvals
    ]

    fact_drafts = [
        {
            "DraftID": d["id"],
            "CreatedAt": d["created_at"],
            "Status": d["status"],
            "SubmittedBy": d["submitted_by"],
            "EquipmentName": d["equipment"],
            "Title": d["title"],
            "ReviewedBy": d.get("reviewed_by") or "",
            "PublishedDocID": d.get("published_kb_id") or "",
        }
        for d in drafts
    ]

    return {
        "schema_version": "1.0-star-schema",
        "generated_at": intel["generated_at"],
        "Dim_Equipment": dim_equipment,
        "Dim_Knowledge": dim_knowledge,
        "Fact_Diagnosis": fact_diagnosis,
        "Fact_Approvals": fact_approvals,
        "Fact_ExperienceDrafts": fact_drafts,
        "Fact_BoilerEnergyTrend": intel["energy_pdm"]["trend"],
    }


def generate_powerbi_star_excel(db_path: Path = DB_PATH) -> bytes:
    """
    تولید فایل Excel کاملاً تخت و استاندارد Star-Schema (بدون سلول ادغام‌شده)
    برای ایمپورت مستقیم و بدون خطا در Microsoft Power BI Desktop.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    feed = build_powerbi_feed(db_path=db_path)
    wb = Workbook()
    first = True

    hdr_fill = PatternFill("solid", fgColor="0B1F3A")
    hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")

    tables = [
        ("Fact_Diagnosis", feed["Fact_Diagnosis"]),
        ("Fact_BoilerEnergyTrend", feed["Fact_BoilerEnergyTrend"]),
        ("Fact_Approvals", feed["Fact_Approvals"]),
        ("Fact_ExperienceDrafts", feed["Fact_ExperienceDrafts"]),
        ("Dim_Equipment", feed["Dim_Equipment"]),
        ("Dim_Knowledge", feed["Dim_Knowledge"]),
    ]

    for sheet_name, rows in tables:
        ws = wb.active if first else wb.create_sheet(sheet_name)
        ws.title = sheet_name
        first = False

        if not rows:
            ws.cell(row=1, column=1, value="NoRecordsYet")
            continue

        cols = list(rows[0].keys())
        for c_idx, col_name in enumerate(cols, start=1):
            cell = ws.cell(row=1, column=c_idx, value=col_name)
            cell.fill = hdr_fill
            cell.font = hdr_font
            ws.column_dimensions[get_column_letter(c_idx)].width = max(14, len(col_name) + 4)

        for r_idx, row_dict in enumerate(rows, start=2):
            for c_idx, col_name in enumerate(cols, start=1):
                ws.cell(row=r_idx, column=c_idx, value=row_dict.get(col_name))

        ws.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_powerbi_m_script(base_url: str = "http://localhost:8000") -> str:
    """اسکریپت آماده Power Query (M) برای اتصال زنده Power BI Desktop به API داخلی کارخانه."""
    url = base_url.rstrip("/") + "/api/analytics/powerbi-feed"
    return f"""// =========================================================================
// Power BI Desktop -> Get Data -> Blank Query -> Advanced Editor
// اتصال زنده On-Premise به هسته ایجنتی حافظه هوشمند صنعت
// =========================================================================
let
    Source = Json.Document(Web.Contents("{url}")),
    FactDiagnosisList = Source[Fact_Diagnosis],
    TableRaw = Table.FromList(FactDiagnosisList, Splitter.SplitByNothing(), null, null, ExtraValues.Error),
    Expanded = Table.ExpandRecordColumn(
        TableRaw,
        "Column1",
        {{
            "EventID", "Timestamp", "Date", "Shift", "OperatorName", "OperatorRole",
            "EquipmentKey", "EquipmentName", "FoundSolution", "CitedDocs",
            "EstimatedMTTR_Min", "Baseline_Min", "TimeSaved_Min",
            "FlueTemp_C", "EfficiencyDrop_Pct", "MonthlyEnergyLoss_Toman", "DataOrigin"
        }}
    ),
    Typed = Table.TransformColumnTypes(
        Expanded,
        {{
            {{"EventID", Int64.Type}},
            {{"Date", type date}},
            {{"FoundSolution", Int64.Type}},
            {{"EstimatedMTTR_Min", Int64.Type}},
            {{"TimeSaved_Min", Int64.Type}},
            {{"FlueTemp_C", type number}},
            {{"EfficiencyDrop_Pct", type number}},
            {{"MonthlyEnergyLoss_Toman", Int64.Type}}
        }}
    )
in
    Typed
"""
