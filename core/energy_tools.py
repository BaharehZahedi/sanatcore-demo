from datetime import datetime
from typing import Dict, Any

def calculate_boiler_loss(
    flue_temp_c: float,
    baseline_flue_temp_c: float = 180.0,
    boiler_capacity_ton_hr: float = 5.0,
    operating_hours_per_day: float = 16.0,
    baseline_efficiency_pct: float = 84.0,
    gas_price_toman_per_m3: float = 1500.0,
) -> Dict[str, Any]:
    """
    محاسبه مهندسی افت راندمان بویلر بخار ناشی از افزایش دمای دودکش
    (مبنا: آنتالپی تولید بخار اشباع ۸ بار ≈ ۲.۴۳۴ GJ/ton، ارزش حرارتی پایین گاز طبیعی ≈ ۰.۰۳۵۸ GJ/m3
    و ضریب تجربی افت راندمان حدود ۱٪ به ازای هر ۲۰ درجه افزایش دمای دودکش)
    """
    delta_t = max(0.0, flue_temp_c - baseline_flue_temp_c)
    efficiency_drop_pct = round(delta_t / 20.0, 2)
    current_efficiency_pct = max(50.0, round(baseline_efficiency_pct - efficiency_drop_pct, 2))

    # انرژی مورد نیاز هر تن بخار (GJ/ton) و ارزش حرارتی گاز طبیعی (GJ/m3)
    steam_energy_gj_per_ton = 2.434
    gas_lhv_gj_per_m3 = 0.0358

    baseline_gas_m3_hr = (boiler_capacity_ton_hr * steam_energy_gj_per_ton) / (
        (baseline_efficiency_pct / 100.0) * gas_lhv_gj_per_m3
    )
    current_gas_m3_hr = (boiler_capacity_ton_hr * steam_energy_gj_per_ton) / (
        (current_efficiency_pct / 100.0) * gas_lhv_gj_per_m3
    )

    wasted_gas_m3_hr = round(max(0.0, current_gas_m3_hr - baseline_gas_m3_hr), 2)
    wasted_gas_m3_day = round(wasted_gas_m3_hr * operating_hours_per_day, 1)
    daily_loss_toman = int(wasted_gas_m3_day * gas_price_toman_per_m3)
    monthly_loss_toman = daily_loss_toman * 30

    if efficiency_drop_pct >= 3.0:
        priority = "بحرانی (اقدام فوری در همین شیفت)"
    elif efficiency_drop_pct >= 1.5:
        priority = "فوری (برنامه‌ریزی زیر ۲۴ ساعت)"
    else:
        priority = "عادی (بررسی در پایش دوره‌ای)"

    return {
        "delta_temp_c": round(delta_t, 1),
        "efficiency_drop_pct": efficiency_drop_pct,
        "current_efficiency_pct": current_efficiency_pct,
        "wasted_gas_m3_hr": wasted_gas_m3_hr,
        "wasted_gas_m3_day": wasted_gas_m3_day,
        "daily_loss_toman": daily_loss_toman,
        "monthly_loss_toman": monthly_loss_toman,
        "priority": priority,
    }


def generate_work_order(
    equipment: str,
    issue_summary: str,
    operator_role: str,
    approved_by_supervisor: bool,
    checklist_steps: list,
    cited_docs: list,
    energy_impact: Dict[str, Any] | None = None,
) -> str:
    """تولید خودکار متن رسمی دستورکار تعمیرات (Work Order) برای واحد نت و تأسیسات"""
    wo_id = f"WO-{datetime.now().strftime('%Y%m%d-%H%M')}"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    approval_status = "تایید شده توسط سرپرست فنی" if approved_by_supervisor else "در انتظار تایید سرپرست برای گام‌های حساس"

    lines = [
        f"========================================",
        f"فرم رسمی دستورکار خودکار (Work Order)",
        f"شماره دستورکار: {wo_id}",
        f"زمان ثبت: {timestamp}",
        f"تجهیز / خط: {equipment}",
        f"ثبت‌کننده (نقش): {operator_role}",
        f"وضعیت مجوز: {approval_status}",
        f"========================================",
        f"",
        f"شرح گزارش:",
        f"{issue_summary}",
        f"",
        f"اسناد و سوابق استنادشده:",
        *[f"  - {doc}" for doc in cited_docs],
        f"",
        f"چک‌لیست اقدام اجرایی:",
        *[f"  [ ] {i+1}. {step}" for i, step in enumerate(checklist_steps)],
    ]

    if energy_impact:
        lines.extend([
            f"",
            f"--- ارزیابی مهندسی انرژی (خودکار) ---",
            f"اولویت اجرایی: {energy_impact['priority']}",
            f"افت راندمان برآوردی: {energy_impact['efficiency_drop_pct']}٪ (راندمان فعلی: {energy_impact['current_efficiency_pct']}٪)",
            f"اتلاف گاز طبیعی: {energy_impact['wasted_gas_m3_hr']} مترمکعب/ساعت ({energy_impact['wasted_gas_m3_day']} مترمکعب/روز)",
            f"برآورد خسارت ماهانه: {energy_impact['monthly_loss_toman']:,} تومان",
        ])

    return "\n".join(lines)


if __name__ == "__main__":
    # تست سریع در ترمینال
    impact = calculate_boiler_loss(flue_temp_c=250, boiler_capacity_ton_hr=5)
    wo = generate_work_order(
        equipment="بویلر بخار شماره ۲ (واحد تأسیسات)",
        issue_summary="افت فشار بخار خط بسته‌بندی و افزایش دمای دودکش به ۲۵۰ درجه سانتی‌گراد",
        operator_role="operator",
        approved_by_supervisor=False,
        checklist_steps=[
            "بررسی فشار خط گاز ورودی مشعل",
            "بازرسی تله‌های بخار کلکتور اصلی",
            "[نیازمند تایید سرپرست] تنظیم نسبت هوا به سوخت مشعل و بررسی رسوب لوله‌ها",
        ],
        cited_docs=["SOP-BLR-101", "EXP-ENG-004"],
        energy_impact=impact,
    )
    print(wo)