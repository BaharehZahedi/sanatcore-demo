import html
import io
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from core.agent import get_ai_engine_status
from core.db import (
    DB_PATH,
    get_settings,
    list_approval_requests,
    list_audit_logs,
    list_work_orders,
)
from core.retriever import load_knowledge_base

ROOT_DIR = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT_DIR / "static" / "assets" / "fonts"

PERIOD_META = {
    "weekly": ("گزارش عملیاتی و مهندسی انرژی هفتگی (۷ روز گذشته)", 7),
    "monthly": ("گزارش عملیاتی و مهندسی انرژی ماهانه (۳۰ روز گذشته)", 30),
    "all": ("گزارش جامع عملکرد سامانه (کل سوابق ثبت‌شده)", None),
}

ROLE_FA = {
    "operator": "اپراتور خط",
    "technician": "تکنسین نت",
    "supervisor": "سرپرست فنی",
}

STATUS_FA = {
    "pending": "منتظر تایید",
    "approved": "تاییدشده",
    "rejected": "ردشده",
}


# ==============================================================================
# Pure-Python Persian Contextual Shaping & BiDi Helper (Zero-Dependency Fallback)
# Uses arabic_reshaper + python-bidi automatically if installed.
# ==============================================================================
# Contextual forms: (isolated, final, initial, medial)
_PERSIAN_FORMS: dict[str, tuple[str, str, str | None, str | None]] = {
    "آ": ("ﺁ", "ﺂ", None, None),
    "أ": ("ﺃ", "ﺄ", None, None),
    "ؤ": ("ﺅ", "ﺆ", None, None),
    "إ": ("ﺇ", "ﺈ", None, None),
    "ئ": ("ﺉ", "ﺊ", "ﺋ", "ﺌ"),
    "ا": ("ﺍ", "ﺎ", None, None),
    "ب": ("ﺏ", "ﺐ", "ﺑ", "ﺒ"),
    "پ": ("ﭖ", "ﭗ", "ﭘ", "ﭙ"),
    "ت": ("ﺕ", "ﺖ", "ﺗ", "ﺘ"),
    "ث": ("ﺙ", "ﺚ", "ﺛ", "ﺜ"),
    "ج": ("ﺝ", "ﺞ", "ﺟ", "ﺠ"),
    "چ": ("ﭺ", "ﭻ", "ﭼ", "ﭽ"),
    "ح": ("ﺡ", "ﺢ", "ﺣ", "ﺤ"),
    "خ": ("ﺥ", "ﺦ", "ﺧ", "ﺨ"),
    "د": ("ﺩ", "ﺪ", None, None),
    "ذ": ("ﺫ", "ﺬ", None, None),
    "ر": ("ﺭ", "ﺮ", None, None),
    "ز": ("ﺯ", "ﺰ", None, None),
    "ژ": ("ﮊ", "ﮋ", None, None),
    "س": ("ﺱ", "ﺲ", "ﺳ", "ﺴ"),
    "ش": ("ﺵ", "ﺶ", "ﺷ", "ﺸ"),
    "ص": ("ﺹ", "ﺺ", "ﺻ", "ﺼ"),
    "ض": ("ﺽ", "ﺾ", "ﺿ", "ﻀ"),
    "ط": ("ﻁ", "ﻂ", "ﻃ", "ﻄ"),
    "ظ": ("ﻅ", "ﻆ", "ﻇ", "ﻈ"),
    "ع": ("ﻉ", "ﻊ", "ﻋ", "ﻌ"),
    "غ": ("ﻍ", "ﻎ", "ﻏ", "ﻐ"),
    "ف": ("ﻑ", "ﻒ", "ﻓ", "ﻔ"),
    "ق": ("ﻕ", "ﻖ", "ﻗ", "ﻘ"),
    "ک": ("ﮎ", "ﮏ", "ﮐ", "ﮑ"),
    "ك": ("ﻙ", "ﻚ", "ﻛ", "ﻜ"),
    "گ": ("ﮒ", "ﮓ", "ﮔ", "ﮕ"),
    "ل": ("ﻝ", "ﻞ", "ﻟ", "ﻠ"),
    "م": ("ﻡ", "ﻢ", "ﻣ", "ﻤ"),
    "ن": ("ﻥ", "ﻦ", "ﻧ", "ﻨ"),
    "و": ("ﻭ", "ﻮ", None, None),
    "ه": ("ﻩ", "ﻪ", "ﻫ", "ﻬ"),
    "ة": ("ﺓ", "ﺔ", None, None),
    "ی": ("ﯼ", "ﯽ", "ﯾ", "ﯿ"),
    "ي": ("ﻱ", "ﻲ", "ﻳ", "ﻴ"),
    "ء": ("ﺀ", "ﺀ", None, None),
}

_LAM_ALEF = {
    "آ": ("ﻵ", "ﻶ"),
    "أ": ("ﻷ", "ﻸ"),
    "إ": ("ﻹ", "ﻺ"),
    "ا": ("ﻻ", "ﻼ"),
}


def _fallback_reshape_persian(text: str) -> str:
    """شکل‌دهی اتصالات فارسی و تبدیل ترتیب راست‌به‌چپ برای ReportLab."""
    import re

    def _shape_word(word: str) -> str:
        chars = list(word)
        out: list[str] = []
        i = 0
        n = len(chars)
        while i < n:
            ch = chars[i]
            if ch == "‌":  # ZWNJ breaks connection
                i += 1
                continue

            # Lam-Alef ligature
            if ch == "ل" and i + 1 < n and chars[i + 1] in _LAM_ALEF:
                prev_ch = chars[i - 1] if i > 0 else ""
                prev_connects = (
                    prev_ch in _PERSIAN_FORMS and _PERSIAN_FORMS[prev_ch][2] is not None
                )
                iso_la, fin_la = _LAM_ALEF[chars[i + 1]]
                out.append(fin_la if prev_connects else iso_la)
                i += 2
                continue

            if ch not in _PERSIAN_FORMS:
                out.append(ch)
                i += 1
                continue

            prev_ch = chars[i - 1] if i > 0 else ""
            next_ch = chars[i + 1] if i + 1 < n else ""
            prev_connects = (
                prev_ch in _PERSIAN_FORMS and _PERSIAN_FORMS[prev_ch][2] is not None
            )
            next_connects = next_ch in _PERSIAN_FORMS

            iso_f, fin_f, ini_f, med_f = _PERSIAN_FORMS[ch]
            if prev_connects and next_connects and med_f:
                out.append(med_f)
            elif prev_connects and fin_f:
                out.append(fin_f)
            elif next_connects and ini_f:
                out.append(ini_f)
            else:
                out.append(iso_f)
            i += 1
        return "".join(out)

    # Split into RTL chunks vs LTR runs (Latin/numbers/codes like SOP-BLR-101 or 250°C)
    tokens = re.findall(r"[A-Za-z0-9_.:/%+-]+|[^A-Za-z0-9_.:/%+-]+", text)
    visual_parts: list[str] = []
    for tok in reversed(tokens):
        if re.fullmatch(r"[A-Za-z0-9_.:/%+-]+", tok):
            visual_parts.append(tok)
        else:
            # Mirror parentheses in RTL
            mirrored = tok.translate(str.maketrans("()[]{}«»", ")(][}{»«"))
            shaped = _shape_word(mirrored)
            visual_parts.append(shaped[::-1])
    return "".join(visual_parts)


def shape_rtl(text: Any) -> str:
    s = str(text if text is not None else "")
    if not s.strip():
        return ""
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(s))
    except ImportError:
        return _fallback_reshape_persian(s)


# ==============================================================================
# Data Aggregator for Weekly / Monthly / All-Time Reports
# ==============================================================================
def _parse_ts(ts: str) -> datetime | None:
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


def build_report_data(period: str = "weekly", db_path: Path = DB_PATH) -> dict[str, Any]:
    if period not in PERIOD_META:
        period = "weekly"
    title_fa, days = PERIOD_META[period]
    now = datetime.now()
    cutoff = (now - timedelta(days=days)) if days is not None else None

    def _in_period(ts_str: str) -> bool:
        if cutoff is None:
            return True
        dt = _parse_ts(ts_str)
        return dt is None or dt >= cutoff

    approvals_all = list_approval_requests(limit=500, db_path=db_path)
    work_orders_all = list_work_orders(limit=500, db_path=db_path)
    audit_all = list_audit_logs(limit=500, db_path=db_path)
    kb_all = load_knowledge_base()
    settings = get_settings(db_path=db_path)
    engine = get_ai_engine_status(settings)

    approvals = [a for a in approvals_all if _in_period(a.get("created_at", ""))]
    work_orders = [w for w in work_orders_all if _in_period(w.get("created_at", ""))]
    audits = [l for l in audit_all if _in_period(l.get("created_at", ""))]

    diagnosis_runs = sum(1 for l in audits if l.get("action") == "diagnosis_run")
    exp_added = sum(1 for l in audits if l.get("action") == "experience_captured")
    pending_count = sum(1 for a in approvals if a.get("status") == "pending")
    approved_count = sum(1 for a in approvals if a.get("status") == "approved")
    rejected_count = sum(1 for a in approvals if a.get("status") == "rejected")

    total_tracked_loss = sum(int(w.get("monthly_loss_toman") or 0) for w in work_orders)
    if total_tracked_loss == 0:
        for a in approvals:
            ei = a.get("energy_impact") or {}
            total_tracked_loss += int(ei.get("monthly_loss_toman") or 0)

    # Equipment distribution across approvals + work orders + KB
    equip_counts: dict[str, int] = {}
    for item in approvals + work_orders:
        eq = item.get("equipment") or "نامشخص"
        equip_counts[eq] = equip_counts.get(eq, 0) + 1
    if not equip_counts:
        for doc in kb_all:
            eq = doc.get("equipment") or "نامشخص"
            equip_counts[eq] = equip_counts.get(eq, 0) + 1

    return {
        "period": period,
        "period_title": title_fa,
        "generated_at": now.strftime("%Y-%m-%d %H:%M"),
        "date_range": (
            f"{cutoff.strftime('%Y-%m-%d')} تا {now.strftime('%Y-%m-%d')}"
            if cutoff
            else f"کل سوابق تا {now.strftime('%Y-%m-%d')}"
        ),
        "engine_label": engine["active_label"],
        "summary": {
            "diagnosis_runs": diagnosis_runs,
            "approvals_total": len(approvals),
            "approvals_approved": approved_count,
            "approvals_pending": pending_count,
            "approvals_rejected": rejected_count,
            "work_orders_total": len(work_orders),
            "kb_total": len(kb_all),
            "sop_count": sum(1 for d in kb_all if d.get("type") == "official_sop"),
            "exp_count": sum(1 for d in kb_all if d.get("type") == "technician_experience"),
            "exp_added_in_period": exp_added,
            "total_monthly_energy_loss_toman": total_tracked_loss,
            "baseline_manual_min": settings["baseline_manual_min"],
        },
        "equipment_breakdown": sorted(equip_counts.items(), key=lambda x: x[1], reverse=True),
        "approvals": approvals,
        "work_orders": work_orders,
        "kb_docs": kb_all,
        "audits": audits[:80],
    }


# ==============================================================================
# 1. Corporate Multi-Sheet Styled Excel Report (.xlsx)
# ==============================================================================
def generate_excel_report(period: str = "weekly", db_path: Path = DB_PATH) -> bytes:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    data = build_report_data(period=period, db_path=db_path)
    s = data["summary"]

    wb = Workbook()

    # Corporate palette
    navy_fill = PatternFill("solid", fgColor="0B1F3A")
    teal_fill = PatternFill("solid", fgColor="0F766E")
    sub_fill = PatternFill("solid", fgColor="E6F4F1")
    zebra_fill = PatternFill("solid", fgColor="F8FAFC")
    white_fill = PatternFill("solid", fgColor="FFFFFF")
    thin_side = Side(style="thin", color="CBD5E1")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    f_title = Font(name="Tahoma", size=14, bold=True, color="FFFFFF")
    f_sub = Font(name="Tahoma", size=10, bold=True, color="0B1F3A")
    f_hdr = Font(name="Tahoma", size=10, bold=True, color="FFFFFF")
    f_body = Font(name="Tahoma", size=10, color="0F172A")
    f_bold = Font(name="Tahoma", size=10, bold=True, color="0B1F3A")

    align_r = Alignment(horizontal="right", vertical="center", wrap_text=True)
    align_c = Alignment(horizontal="center", vertical="center", wrap_text=True)

    def _style_sheet(ws, headers: list[str], rows: list[list[Any]], col_widths: list[int], title_banner: str):
        ws.views.sheetView[0].rightToLeft = True
        max_c = len(headers)
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_c)
        c1 = ws.cell(row=1, column=1, value=title_banner)
        c1.font = f_title
        c1.fill = navy_fill
        c1.alignment = align_r
        ws.row_dimensions[1].height = 30

        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_c)
        c2 = ws.cell(
            row=2,
            column=1,
            value=f"بازه گزارش: {data['date_range']}  |  زمان صدور: {data['generated_at']}  |  موتور AI: {data['engine_label']}",
        )
        c2.font = f_sub
        c2.fill = sub_fill
        c2.alignment = align_r
        ws.row_dimensions[2].height = 22

        for col_i, h in enumerate(headers, start=1):
            cell = ws.cell(row=4, column=col_i, value=h)
            cell.font = f_hdr
            cell.fill = teal_fill
            cell.alignment = align_c
            cell.border = border
        ws.row_dimensions[4].height = 24
        ws.freeze_panes = "A5"

        if not rows:
            ws.merge_cells(start_row=5, start_column=1, end_row=5, end_column=max_c)
            empty_c = ws.cell(row=5, column=1, value="در این بازه زمانی رکوردی ثبت نشده است.")
            empty_c.font = f_body
            empty_c.alignment = align_c
            empty_c.border = border
        else:
            for r_idx, r_vals in enumerate(rows, start=5):
                fill = zebra_fill if r_idx % 2 == 1 else white_fill
                for c_idx, val in enumerate(r_vals, start=1):
                    cell = ws.cell(row=r_idx, column=c_idx, value=val)
                    cell.font = f_body
                    cell.fill = fill
                    cell.border = border
                    if isinstance(val, (int, float)):
                        cell.alignment = align_c
                        cell.number_format = "#,##0"
                    else:
                        cell.alignment = align_r
                ws.row_dimensions[r_idx].height = 22

        ws.auto_filter.ref = f"A4:{get_column_letter(max_c)}{max(5, 4 + len(rows))}"
        for idx, width in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(idx)].width = width

    # --- Sheet 1: Executive Summary ---
    ws1 = wb.active
    ws1.title = "خلاصه مدیریتی"
    summary_rows = [
        ["تعداد تحلیل‌های عیب‌یابی اجراشده", s["diagnosis_runs"], "دفعه"],
        ["کل درخواست‌های تایید سرپرست (HITL)", s["approvals_total"], "درخواست"],
        ["درخواست‌های تایید و بازشده", s["approvals_approved"], "درخواست"],
        ["درخواست‌های منتظر تایید", s["approvals_pending"], "درخواست"],
        ["تعداد دستورکارهای رسمی صادرشده (Work Order)", s["work_orders_total"], "فرم"],
        ["کل اسناد فعال در حافظه زنده سازمان", s["kb_total"], "سند"],
        ["دستورالعمل‌های رسمی (SOP)", s["sop_count"], "سند"],
        ["تجربیات میدانی تکنسین‌ها (EXP)", s["exp_count"], "تجربه"],
        ["تجربیات جدید ثبت‌شده در این بازه", s["exp_added_in_period"], "تجربه"],
        ["برآورد خسارت ماهانه انرژی پایش‌شده", s["total_monthly_energy_loss_toman"], "تومان"],
    ]
    _style_sheet(
        ws1,
        headers=["شاخص کلیدی عملکرد (KPI)", "مقدار", "واحد"],
        rows=summary_rows,
        col_widths=[44, 20, 14],
        title_banner=f"🏭 سامانه حافظه هوشمند صنعت — {data['period_title']}",
    )

    # Add Equipment Breakdown Table + Embedded BarChart on Summary Sheet
    eq_start = 17
    ws1.cell(row=eq_start, column=1, value="تجهیز / خط تولید").font = f_hdr
    ws1.cell(row=eq_start, column=1).fill = navy_fill
    ws1.cell(row=eq_start, column=1).alignment = align_c
    ws1.cell(row=eq_start, column=2, value="تعداد پرونده / سند مرتبط").font = f_hdr
    ws1.cell(row=eq_start, column=2).fill = navy_fill
    ws1.cell(row=eq_start, column=2).alignment = align_c
    for idx, (eq_name, cnt) in enumerate(data["equipment_breakdown"][:8], start=eq_start + 1):
        c_eq = ws1.cell(row=idx, column=1, value=eq_name)
        c_cnt = ws1.cell(row=idx, column=2, value=cnt)
        c_eq.font = f_bold
        c_cnt.font = f_body
        c_eq.alignment = align_r
        c_cnt.alignment = align_c
        c_eq.border = border
        c_cnt.border = border

    if data["equipment_breakdown"]:
        chart = BarChart()
        chart.title = "توزیع پرونده‌ها و دانش ثبت‌شده بر حسب تجهیز"
        chart.y_axis.title = "تعداد"
        chart.style = 10
        chart.legend = None
        end_row = eq_start + len(data["equipment_breakdown"][:8])
        vals_ref = Reference(ws1, min_col=2, min_row=eq_start, max_row=end_row)
        cats_ref = Reference(ws1, min_col=1, min_row=eq_start + 1, max_row=end_row)
        chart.add_data(vals_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        chart.width = 16
        chart.height = 9
        ws1.add_chart(chart, "E4")

    # --- Sheet 2: Approvals ---
    ws2 = wb.create_sheet("صف تایید سرپرست")
    apr_rows = [
        [
            a.get("id", ""),
            a.get("created_at", ""),
            STATUS_FA.get(a.get("status", ""), a.get("status", "")),
            a.get("operator_name", ""),
            ROLE_FA.get(a.get("operator_role", ""), a.get("operator_role", "")),
            a.get("equipment", ""),
            a.get("query_text", ""),
            a.get("supervisor_name") or "—",
            a.get("supervisor_note") or "—",
            int((a.get("energy_impact") or {}).get("monthly_loss_toman") or 0),
        ]
        for a in data["approvals"]
    ]
    _style_sheet(
        ws2,
        headers=[
            "کد درخواست", "زمان ثبت", "وضعیت", "درخواست‌کننده", "نقش",
            "تجهیز", "شرح گزارش", "سرپرست تاییدکننده", "یادداشت فنی", "خسارت ماهانه (تومان)",
        ],
        rows=apr_rows,
        col_widths=[18, 19, 14, 18, 14, 28, 38, 18, 28, 20],
        title_banner="🛡️ گزارش صف تایید گام‌های حساس (Human-in-the-Loop)",
    )

    # --- Sheet 3: Work Orders ---
    ws3 = wb.create_sheet("دستورکارها")
    wo_rows = [
        [
            w.get("id", ""),
            w.get("created_at", ""),
            w.get("equipment", ""),
            w.get("operator_name", ""),
            w.get("approved_by") or "—",
            w.get("priority") or "عادی",
            int(w.get("monthly_loss_toman") or 0),
        ]
        for w in data["work_orders"]
    ]
    _style_sheet(
        ws3,
        headers=["شماره دستورکار", "زمان صدور", "تجهیز / خط", "ثبت‌کننده", "وضعیت مجوز", "اولویت انرژی", "خسارت ماهانه (تومان)"],
        rows=wo_rows,
        col_widths=[20, 19, 30, 18, 18, 28, 20],
        title_banner="📋 فهرست دستورکارهای رسمی صادرشده (Work Orders)",
    )

    # --- Sheet 4: Knowledge Base ---
    ws4 = wb.create_sheet("حافظه سازمانی")
    kb_rows = [
        [
            d.get("id", ""),
            "SOP رسمی" if d.get("type") == "official_sop" else "تجربه تکنسین",
            d.get("equipment", ""),
            d.get("title", ""),
            d.get("verified_by", ""),
            "، ".join(ROLE_FA.get(r, r) for r in d.get("allowed_roles", [])),
            int(d.get("avg_resolution_min") or 0),
            len(d.get("steps", [])),
        ]
        for d in data["kb_docs"]
    ]
    _style_sheet(
        ws4,
        headers=["کد سند", "نوع", "تجهیز / خط", "عنوان سند", "تاییدکننده", "سطوح مجاز", "میانگین رفع (دقیقه)", "تعداد گام"],
        rows=kb_rows,
        col_widths=[16, 15, 28, 44, 28, 24, 18, 12],
        title_banner="📚 فهرست کامل پایگاه دانش و حافظه زنده کارخانه",
    )

    # --- Sheet 5: Audit Trail ---
    ws5 = wb.create_sheet("گزارش ممیزی")
    aud_rows = [
        [
            l.get("created_at", ""),
            l.get("actor_name", ""),
            ROLE_FA.get(l.get("actor_role", ""), l.get("actor_role", "")),
            l.get("action", ""),
            l.get("details", ""),
        ]
        for l in data["audits"]
    ]
    _style_sheet(
        ws5,
        headers=["زمان دقیق", "کاربر", "نقش", "کد رویداد", "شرح جزئیات ممیزی"],
        rows=aud_rows,
        col_widths=[20, 18, 14, 22, 56],
        title_banner="📜 گزارش ممیزی عملیات (Audit Trail · GMP Ready)",
    )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ==============================================================================
# 2. Corporate Executive PDF Report (.pdf) via ReportLab + KalamehFaNum Fonts
# ==============================================================================
def generate_pdf_report(period: str = "weekly", db_path: Path = DB_PATH) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    data = build_report_data(period=period, db_path=db_path)
    s = data["summary"]

    # Register KalamehFaNum TTF fonts once
    reg_font = "KalamehReg"
    bold_font = "KalamehBold"
    if reg_font not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(reg_font, str(FONTS_DIR / "KalamehFaNum-Regular.ttf")))
    if bold_font not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(bold_font, str(FONTS_DIR / "KalamehFaNum-Bold.ttf")))

    NAVY = colors.HexColor("#0B1F3A")
    TEAL = colors.HexColor("#0F766E")
    LIGHT_BG = colors.HexColor("#F1F5F9")
    ZEBRA = colors.HexColor("#F8FAFC")
    BORDER = colors.HexColor("#CBD5E1")
    MUTED = colors.HexColor("#475569")

    st_banner_title = ParagraphStyle(
        "BannerTitle", fontName=bold_font, fontSize=14, leading=20, alignment=TA_RIGHT, textColor=colors.white
    )
    st_banner_sub = ParagraphStyle(
        "BannerSub", fontName=reg_font, fontSize=9.5, leading=14, alignment=TA_RIGHT, textColor=colors.HexColor("#CCFBF1")
    )
    st_h2 = ParagraphStyle(
        "H2", fontName=bold_font, fontSize=11.5, leading=16, alignment=TA_RIGHT, textColor=NAVY, spaceBefore=10, spaceAfter=5
    )
    st_cell = ParagraphStyle(
        "Cell", fontName=reg_font, fontSize=8.5, leading=12.5, alignment=TA_RIGHT, textColor=NAVY
    )
    st_cell_c = ParagraphStyle(
        "CellC", fontName=reg_font, fontSize=8.5, leading=12.5, alignment=TA_CENTER, textColor=NAVY
    )
    st_hdr = ParagraphStyle(
        "Hdr", fontName=bold_font, fontSize=9, leading=13, alignment=TA_CENTER, textColor=colors.white
    )
    st_kpi_lbl = ParagraphStyle(
        "KpiLbl", fontName=reg_font, fontSize=8, leading=11, alignment=TA_CENTER, textColor=MUTED
    )
    st_kpi_val = ParagraphStyle(
        "KpiVal", fontName=bold_font, fontSize=12.5, leading=16, alignment=TA_CENTER, textColor=TEAL
    )
    st_foot = ParagraphStyle(
        "Foot", fontName=reg_font, fontSize=8, leading=12, alignment=TA_RIGHT, textColor=MUTED
    )

    def P(text: Any, style=st_cell) -> Paragraph:
        return Paragraph(html.escape(shape_rtl(text)), style)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        rightMargin=14 * mm,
        leftMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=data["period_title"],
    )

    story = []

    # 1. Executive Dark Navy Header Banner
    banner_tbl = Table(
        [
            [P(f"سامانه حافظه هوشمند صنعت — {data['period_title']}", st_banner_title)],
            [P(f"بازه گزارش: {data['date_range']}  |  زمان صدور: {data['generated_at']}  |  موتور AI: {data['engine_label']}", st_banner_sub)],
        ],
        colWidths=[182 * mm],
    )
    banner_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 12),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 11),
                ("LINEBELOW", (0, -1), (-1, -1), 3, TEAL),
            ]
        )
    )
    story.append(banner_tbl)
    story.append(Spacer(1, 7 * mm))

    # 2. KPI Summary Cards (4 columns, RTL visual order right-to-left)
    kpi_tbl = Table(
        [
            [
                P("خسارت ماهانه پایش‌شده", st_kpi_lbl),
                P("دستورکارهای صادرشده", st_kpi_lbl),
                P("تاییدهای سرپرست (HITL)", st_kpi_lbl),
                P("اسناد حافظه زنده", st_kpi_lbl),
            ],
            [
                P(f"{s['total_monthly_energy_loss_toman']:,} تومان", st_kpi_val),
                P(f"{s['work_orders_total']} فرم", st_kpi_val),
                P(f"{s['approvals_approved']} / {s['approvals_total']}", st_kpi_val),
                P(f"{s['kb_total']} سند", st_kpi_val),
            ],
        ],
        colWidths=[45.5 * mm] * 4,
    )
    kpi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
                ("BOX", (0, 0), (-1, -1), 0.7, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(kpi_tbl)
    story.append(Spacer(1, 5 * mm))

    def _build_rtl_table(headers: list[str], rows: list[list[Any]], widths_mm: list[float]):
        # Reverse columns so column 0 in RTL appears on the RIGHT side of A4
        rev_headers = [P(h, st_hdr) for h in reversed(headers)]
        rev_widths = [w * mm for w in reversed(widths_mm)]
        table_data = [rev_headers]
        if not rows:
            empty_row = [P("—", st_cell_c)] * len(headers)
            empty_row[-1] = P("رکوردی در این بازه ثبت نشده است.", st_cell)
            table_data.append(empty_row)
        else:
            for r in rows:
                table_data.append([P(val, st_cell) for val in reversed(r)])

        t = Table(table_data, colWidths=rev_widths, repeatRows=1)
        style_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), TEAL),
            ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]
        for idx in range(1, len(table_data)):
            if idx % 2 == 0:
                style_cmds.append(("BACKGROUND", (0, idx), (-1, idx), ZEBRA))
        t.setStyle(TableStyle(style_cmds))
        return t

    # 3. Section: Live Approvals Summary
    story.append(P("۱. خلاصه درخواست‌های تایید گام‌های حساس (Human-in-the-Loop)", st_h2))
    apr_rows = [
        [
            a.get("id", ""),
            STATUS_FA.get(a.get("status", ""), a.get("status", "")),
            a.get("operator_name", ""),
            a.get("equipment", ""),
            a.get("supervisor_name") or "—",
            a.get("created_at", "")[:16],
        ]
        for a in data["approvals"][:15]
    ]
    story.append(
        _build_rtl_table(
            headers=["کد", "وضعیت", "درخواست‌کننده", "تجهیز", "سرپرست", "زمان"],
            rows=apr_rows,
            widths_mm=[28, 22, 26, 48, 28, 30],
        )
    )
    story.append(Spacer(1, 5 * mm))

    # 4. Section: Work Orders
    story.append(P("۲. دستورکارهای رسمی صادرشده (Work Orders) و اثر انرژی", st_h2))
    wo_rows = [
        [
            w.get("id", ""),
            w.get("equipment", ""),
            w.get("operator_name", ""),
            w.get("priority") or "عادی",
            f"{int(w.get('monthly_loss_toman') or 0):,}",
        ]
        for w in data["work_orders"][:15]
    ]
    story.append(
        _build_rtl_table(
            headers=["شماره دستورکار", "تجهیز / خط", "ثبت‌کننده", "اولویت انرژی", "خسارت ماهانه (تومان)"],
            rows=wo_rows,
            widths_mm=[34, 54, 28, 38, 28],
        )
    )
    story.append(Spacer(1, 5 * mm))

    # 5. Section: Active Knowledge Base Inventory
    story.append(P("۳. وضعیت حافظه سازمانی زنده (SOPها و تجربیات ثبت‌شده)", st_h2))
    kb_rows = [
        [
            d.get("id", ""),
            "SOP رسمی" if d.get("type") == "official_sop" else "تجربه",
            d.get("equipment", ""),
            d.get("title", ""),
            f"{d.get('avg_resolution_min', 0)} دقیقه",
        ]
        for d in data["kb_docs"][:18]
    ]
    story.append(
        _build_rtl_table(
            headers=["کد سند", "نوع", "تجهیز", "عنوان", "زمان رفع"],
            rows=kb_rows,
            widths_mm=[26, 20, 44, 72, 20],
        )
    )
    story.append(Spacer(1, 8 * mm))

    # 6. Formal Sign-off Footer Box (GMP / Management Sign-off)
    sign_tbl = Table(
        [
            [
                P("امضای مدیر تولید / انرژی: ........................", st_foot),
                P("امضای سرپرست فنی تاییدکننده: ........................", st_foot),
            ]
        ],
        colWidths=[91 * mm, 91 * mm],
    )
    sign_tbl.setStyle(
        TableStyle(
            [
                ("LINEABOVE", (0, 0), (-1, 0), 0.8, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(sign_tbl)

    doc.build(story)
    return buf.getvalue()


# ==============================================================================
# 3. Pixel-Perfect Printable Corporate A4 HTML Report (1-Click Print / Save PDF)
# ==============================================================================
def generate_printable_html_report(period: str = "weekly", db_path: Path = DB_PATH) -> str:
    data = build_report_data(period=period, db_path=db_path)
    s = data["summary"]
    esc = html.escape

    def _rows_html(rows: list[list[Any]], empty_msg: str) -> str:
        if not rows:
            return f'<tr><td colspan="10" style="text-align:center;color:#64748B;padding:14px;">{esc(empty_msg)}</td></tr>'
        return "".join(
            "<tr>" + "".join(f"<td>{esc(str(cell))}</td>" for cell in r) + "</tr>"
            for r in rows
        )

    apr_rows = _rows_html(
        [
            [
                a.get("id", ""),
                a.get("created_at", "")[:16],
                STATUS_FA.get(a.get("status", ""), a.get("status", "")),
                a.get("operator_name", ""),
                a.get("equipment", ""),
                a.get("supervisor_name") or "—",
            ]
            for a in data["approvals"]
        ],
        "در این بازه درخواست تاییدی ثبت نشده است.",
    )

    wo_rows = _rows_html(
        [
            [
                w.get("id", ""),
                w.get("created_at", "")[:16],
                w.get("equipment", ""),
                w.get("operator_name", ""),
                w.get("priority") or "عادی",
                f"{int(w.get('monthly_loss_toman') or 0):,} تومان",
            ]
            for w in data["work_orders"]
        ],
        "در این بازه دستورکاری صادر نشده است.",
    )

    kb_rows = _rows_html(
        [
            [
                d.get("id", ""),
                "SOP رسمی" if d.get("type") == "official_sop" else "تجربه تکنسین",
                d.get("equipment", ""),
                d.get("title", ""),
                f"{d.get('avg_resolution_min', 0)} دقیقه",
            ]
            for d in data["kb_docs"]
        ],
        "سندی ثبت نشده است.",
    )

    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <title>{esc(data['period_title'])}</title>
  <link rel="stylesheet" href="/static/css/corporate.css" />
  <style>
    body {{ background: #E2E8F0; padding: 1.5rem; }}
    .a4-sheet {{
      max-width: 900px;
      margin: 0 auto;
      background: #FFFFFF;
      border-radius: 18px;
      padding: 2rem 2.2rem;
      box-shadow: 0 18px 44px rgba(11, 31, 58, 0.14);
    }}
    .rep-banner {{
      background: linear-gradient(135deg, #071324 0%, #0E2944 65%, #0F766E 100%);
      color: #FFFFFF;
      border-radius: 16px;
      padding: 1.4rem 1.6rem;
      margin-bottom: 1.25rem;
    }}
    table {{ width: 100%; border-collapse: collapse; margin: 0.6rem 0 1.4rem; font-size: 0.85rem; }}
    th {{ background: #0F766E; color: #FFFFFF; padding: 0.55rem 0.65rem; text-align: right; font-weight: 700; }}
    td {{ border-bottom: 1px solid #E2E8F0; padding: 0.5rem 0.65rem; color: #0B1F3A; }}
    tr:nth-child(even) td {{ background: #F8FAFC; }}
    .no-print {{ max-width: 900px; margin: 0 auto 1rem; display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; }}
    @media print {{
      body {{ background: #FFFFFF; padding: 0; }}
      .no-print {{ display: none !important; }}
      .a4-sheet {{ box-shadow: none; border-radius: 0; padding: 0; max-width: 100%; }}
    }}
  </style>
</head>
<body>
  <div class="no-print">
    <div style="font-weight:700;color:#0B1F3A;">نسخه رسمی چاپی با فونت فارسی کلمه</div>
    <div style="display:flex;gap:0.5rem;">
      <button class="btn btn-primary btn-sm" onclick="window.print()">🖨️ چاپ یا ذخیره PDF مرورگر</button>
      <a class="btn btn-sm" href="/api/reports/export?period={esc(data['period'])}&fmt=pdf">📄 دانلود مستقیم PDF</a>
      <a class="btn btn-sm" href="/api/reports/export?period={esc(data['period'])}&fmt=xlsx">📊 دانلود Excel (.xlsx)</a>
    </div>
  </div>
  <div class="a4-sheet">
    <div class="rep-banner">
      <div style="font-weight:900;font-size:1.35rem;margin-bottom:0.25rem;">🏭 سامانه حافظه هوشمند صنعت — {esc(data['period_title'])}</div>
      <div style="font-weight:100;font-size:0.86rem;color:#CCFBF1;">
        بازه گزارش: {esc(data['date_range'])} &nbsp;|&nbsp; زمان صدور: {esc(data['generated_at'])} &nbsp;|&nbsp; موتور فعال: {esc(data['engine_label'])}
      </div>
    </div>

    <div class="kpi-grid" style="margin-bottom:1.3rem;">
      <div class="kpi-card"><div class="kpi-label">اسناد حافظه زنده</div><div class="kpi-val">{s['kb_total']} سند</div></div>
      <div class="kpi-card"><div class="kpi-label">تاییدهای سرپرست</div><div class="kpi-val">{s['approvals_approved']} / {s['approvals_total']}</div></div>
      <div class="kpi-card"><div class="kpi-label">دستورکارهای صادرشده</div><div class="kpi-val">{s['work_orders_total']} فرم</div></div>
      <div class="kpi-card"><div class="kpi-label">خسارت ماهانه پایش‌شده</div><div class="kpi-val" style="font-size:1.1rem;">{s['total_monthly_energy_loss_toman']:,} ت</div></div>
    </div>

    <h3 style="font-weight:900;font-size:1rem;">۱. درخواست‌های تایید گام‌های حساس (Human-in-the-Loop)</h3>
    <table>
      <thead><tr><th>کد</th><th>زمان</th><th>وضعیت</th><th>اپراتور</th><th>تجهیز</th><th>سرپرست</th></tr></thead>
      <tbody>{apr_rows}</tbody>
    </table>

    <h3 style="font-weight:900;font-size:1rem;">۲. دستورکارهای رسمی صادرشده (Work Orders)</h3>
    <table>
      <thead><tr><th>شماره</th><th>زمان</th><th>تجهیز</th><th>ثبت‌کننده</th><th>اولویت</th><th>خسارت ماهانه</th></tr></thead>
      <tbody>{wo_rows}</tbody>
    </table>

    <h3 style="font-weight:900;font-size:1rem;">۳. فهرست پایگاه دانش زنده (SOP و تجربیات)</h3>
    <table>
      <thead><tr><th>کد سند</th><th>نوع</th><th>تجهیز</th><th>عنوان</th><th>زمان رفع</th></tr></thead>
      <tbody>{kb_rows}</tbody>
    </table>

    <div style="display:flex;justify-content:space-between;margin-top:2rem;padding-top:1rem;border-top:1px solid #CBD5E1;font-size:0.86rem;color:#475569;">
      <div>تایید سرپرست فنی: ........................................</div>
      <div>تایید مدیریت تولید / انرژی: ........................................</div>
    </div>
  </div>
</body>
</html>"""
