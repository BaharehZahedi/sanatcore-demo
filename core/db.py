import json
import os
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = ROOT_DIR / "data" / "factory_ops.db"
ENV_PATH = ROOT_DIR / ".env"


def load_dotenv_file(env_path: Path = ENV_PATH) -> None:
    """بارگذاری خودکار کلیدهای فایل .env بدون نیاز به کتابخانه خارجی."""
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and val and not os.getenv(key):
                os.environ[key] = val
    except Exception:
        pass


def sync_settings_to_dotenv(settings: dict[str, Any], env_path: Path = ENV_PATH) -> None:
    """ذخیره هم‌زمان تنظیمات در فایل .env تا همیشه به‌طور پیش‌فرض فعال بماند."""
    try:
        lines = [
            "# تنظیمات خودکار سامانه حافظه هوشمند صنعت (On-Premise)",
            f"GROQ_API_KEY={settings.get('groq_api_key', '')}",
            f"GEMINI_API_KEY={settings.get('gemini_api_key', '')}",
            f"OLLAMA_URL={settings.get('ollama_url', 'http://localhost:11434')}",
            f"OLLAMA_MODEL={settings.get('ollama_model', 'qwen2.5:7b')}",
            "",
        ]
        env_path.write_text("\n".join(lines), encoding="utf-8")
        for k, env_k in [
            ("groq_api_key", "GROQ_API_KEY"),
            ("gemini_api_key", "GEMINI_API_KEY"),
            ("ollama_url", "OLLAMA_URL"),
            ("ollama_model", "OLLAMA_MODEL"),
        ]:
            os.environ[env_k] = str(settings.get(k, "")).strip()
    except Exception:
        pass


def _connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def infer_shift_fa(dt: datetime | None = None) -> str:
    """تشخیص خودکار شیفت کاری بر اساس ساعت (صبح: ۶-۱۴، عصر: ۱۴-۲۲، شب: ۲۲-۶)."""
    h = (dt or datetime.now()).hour
    if 6 <= h < 14:
        return "صبح"
    if 14 <= h < 22:
        return "عصر"
    return "شب"


def init_db(db_path: Path = DB_PATH, seed_baseline: bool = True) -> None:
    load_dotenv_file()
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS approval_requests (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                operator_name TEXT NOT NULL,
                operator_role TEXT NOT NULL,
                operator_unit TEXT NOT NULL,
                equipment TEXT NOT NULL,
                query_text TEXT NOT NULL,
                plan_json TEXT NOT NULL,
                locked_steps_json TEXT NOT NULL,
                energy_impact_json TEXT,
                supervisor_name TEXT,
                supervisor_note TEXT,
                decided_at TEXT
            );

            CREATE TABLE IF NOT EXISTS experience_drafts (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                submitted_by TEXT NOT NULL,
                submitted_role TEXT NOT NULL,
                equipment TEXT NOT NULL,
                title TEXT NOT NULL,
                symptoms_json TEXT NOT NULL,
                steps_json TEXT NOT NULL,
                avg_resolution_min INTEGER DEFAULT 12,
                allowed_roles_json TEXT NOT NULL,
                reviewed_by TEXT,
                review_note TEXT,
                published_kb_id TEXT,
                reviewed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS diagnosis_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                shift TEXT NOT NULL,
                operator_name TEXT NOT NULL,
                operator_role TEXT NOT NULL,
                equipment TEXT NOT NULL,
                query_text TEXT NOT NULL,
                found_solution INTEGER NOT NULL DEFAULT 1,
                cited_ids_json TEXT NOT NULL,
                estimated_resolution_min INTEGER,
                baseline_min INTEGER NOT NULL DEFAULT 45,
                time_saved_min INTEGER NOT NULL DEFAULT 0,
                flue_temp_c REAL,
                efficiency_drop_pct REAL,
                monthly_loss_toman INTEGER NOT NULL DEFAULT 0,
                is_seed INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS work_orders (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                equipment TEXT NOT NULL,
                operator_name TEXT NOT NULL,
                operator_role TEXT NOT NULL,
                approved_by TEXT,
                priority TEXT,
                monthly_loss_toman INTEGER DEFAULT 0,
                content TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                actor_name TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                action TEXT NOT NULL,
                details TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )

    if seed_baseline:
        _seed_demo_telemetry_if_empty(db_path=db_path)


def _seed_demo_telemetry_if_empty(db_path: Path = DB_PATH) -> None:
    """
    مقداردهی اولیه داده‌های پایه ۱۴ روزه فقط در اولین اجرا (در صورت خالی بودن جدول)
    تا داشبورد تحلیل و صف تایید پیش‌نویس بلافاصله قابل مشاهده و ارائه باشد.
    """
    with _connect(db_path) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM diagnosis_events").fetchone()[0]
        if cnt > 0:
            return

        now = datetime.now()
        # 14 realistic historical operational events (boiler drift + DTY shift patterns + chiller peaks)
        seed_rows = [
            # (days_ago, hour, shift, op, role, equip, query, found, cites, est_min, flue_temp, eff_drop, loss)
            (13, 8, "صبح", "علی محمدی", "operator", "دیگ بخار شماره ۲ (واحد تأسیسات)", "افزایش جزئی دمای دودکش بویلر ۲ به ۱۹۵ درجه", 1, ["SOP-BLR-101"], 18, 195.0, 0.75, 4210000),
            (12, 7, "صبح", "رضا کریمی", "operator", "ماشین تکسچرایزینگ DTY خط ۳", "پارگی مکرر نخ بعد از تغییر شیفت صبح", 1, ["EXP-TECH-019", "SOP-DTY-104"], 12, None, None, 0),
            (11, 15, "عصر", "استاد بهرامی", "technician", "هواساز و چیلر کلین‌روم (واحد یوتیلیتی)", "افزایش بار چیلر و دیماند برق در ساعات اوج", 1, ["EXP-ENG-004"], 15, None, None, 0),
            (10, 9, "صبح", "علی محمدی", "operator", "دیگ بخار شماره ۲ (واحد تأسیسات)", "دمای دودکش دیگ بخار ۲ به ۲۰۵ درجه رسیده است", 1, ["SOP-BLR-101"], 18, 205.0, 1.25, 7090000),
            (9, 7, "صبح", "مهدی صادقی", "operator", "ماشین تکسچرایزینگ DTY خط ۳", "الکتریسیته ساکن و پرزدهی شدید نخ اول صبح", 1, ["EXP-TECH-019", "SOP-DTY-104"], 12, None, None, 0),
            (8, 23, "شب", "استاد بهرامی", "technician", "ماشین تکسچرایزینگ DTY خط ۳", "لرزش غیرعادی دوک و نوسان دور موتور خط ۳", 1, ["SOP-MNT-208", "EXP-TECH-032"], 15, None, None, 0),
            (7, 10, "صبح", "علی محمدی", "operator", "دیگ بخار شماره ۲ (واحد تأسیسات)", "افت فشار بخار و دمای دودکش بویلر ۲ روی ۲۱۸ درجه", 1, ["SOP-BLR-101"], 18, 218.0, 1.90, 10960000),
            (6, 7, "صبح", "رضا کریمی", "operator", "ماشین تکسچرایزینگ DTY خط ۳", "پارگی نخ پس از تغییر شیفت شب به صبح و افت رطوبت", 1, ["EXP-TECH-019", "SOP-DTY-104"], 12, None, None, 0),
            (5, 16, "عصر", "استاد بهرامی", "technician", "هواساز و چیلر کلین‌روم (واحد یوتیلیتی)", "نوسان رطوبت کلین‌روم و آمپر بالای کمپرسور چیلر", 1, ["EXP-ENG-004"], 15, None, None, 0),
            (4, 11, "صبح", "علی محمدی", "operator", "دیگ بخار شماره ۲ (واحد تأسیسات)", "افزایش دمای دودکش بویلر ۲ به ۲۳۲ درجه سانتی‌گراد", 1, ["SOP-BLR-101"], 18, 232.0, 2.60, 15280000),
            (3, 8, "صبح", "مهدی صادقی", "operator", "ماشین تکسچرایزینگ DTY خط ۳", "پارگی مکرر نخ و پیچیدن دور غلطک در شیفت صبح", 1, ["EXP-TECH-019", "EXP-TECH-033"], 10, None, None, 0),
            (2, 18, "عصر", "استاد بهرامی", "technician", "ماشین تکسچرایزینگ DTY خط ۳", "نوسان سنسور تنشن بعد از تعویض بچ POY", 1, ["EXP-TECH-032"], 15, None, None, 0),
            (1, 9, "صبح", "علی محمدی", "operator", "دیگ بخار شماره ۲ (واحد تأسیسات)", "افت فشار بخار و افزایش دمای دودکش بویلر ۲ به ۲۴۵ درجه", 1, ["SOP-BLR-101"], 18, 245.0, 3.25, 19410000),
            (0, 8, "صبح", "رضا کریمی", "operator", "ماشین تکسچرایزینگ DTY خط ۳", "پرزدهی و پارگی نخ اول شیفت صبح (افت رطوبت سالن)", 1, ["EXP-TECH-019", "SOP-DTY-104"], 12, None, None, 0),
        ]

        for row in seed_rows:
            d_ago, hr, sh, op, role, eq, q, found, cites, est_m, ftemp, edrop, loss = row
            ts = (now - timedelta(days=d_ago)).replace(hour=hr, minute=15, second=0).strftime("%Y-%m-%d %H:%M:%S")
            saved_m = max(0, 45 - est_m) if est_m else 0
            conn.execute(
                """
                INSERT INTO diagnosis_events (
                    created_at, shift, operator_name, operator_role, equipment,
                    query_text, found_solution, cited_ids_json, estimated_resolution_min,
                    baseline_min, time_saved_min, flue_temp_c, efficiency_drop_pct,
                    monthly_loss_toman, is_seed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 45, ?, ?, ?, ?, 1)
                """,
                (
                    ts, sh, op, role, eq, q, found,
                    json.dumps(cites, ensure_ascii=False),
                    est_m, saved_m, ftemp, edrop, loss,
                ),
            )

        # Seed 1 pending Experience Draft so Supervisor immediately sees Draft -> Verified Queue
        draft_cnt = conn.execute("SELECT COUNT(*) FROM experience_drafts").fetchone()[0]
        if draft_cnt == 0:
            ts_d = (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """
                INSERT INTO experience_drafts (
                    id, created_at, updated_at, status,
                    submitted_by, submitted_role, equipment, title,
                    symptoms_json, steps_json, avg_resolution_min, allowed_roles_json
                ) VALUES (?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "DRF-DEMO-01",
                    ts_d,
                    ts_d,
                    "علی محمدی",
                    "operator",
                    "دیگ بخار شماره ۲ (واحد تأسیسات)",
                    "تجربه رفع ضربه قوچ و نوسان فشار بخار ناشی از گرفتگی صافی تله بخار",
                    json.dumps(["نوسان فشار بخار", "ضربه قوچ در کلکتور", "صدای تقه لوله بخار"], ensure_ascii=False),
                    json.dumps(
                        [
                            {"action": "بازرسی دمای ورودی و خروجی تله‌های بخار با ترمومتر لیزری برای یافتن تله مسدودشده.", "requires_approval": False},
                            {"action": "ایزوله کردن خط فرعی، شست‌وشوی صافی (Strainer) قبل از تله بخار و ورود تدریجی به مدار.", "requires_approval": True},
                        ],
                        ensure_ascii=False,
                    ),
                    14,
                    json.dumps(["operator", "technician", "supervisor"]),
                ),
            )


def record_diagnosis_event(
    operator_name: str,
    operator_role: str,
    plan: dict[str, Any],
    baseline_min: int = 45,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """ثبت ساختاریافته هر رویداد عیب‌یابی برای تغذیه زنده داشبورد تحلیلی و Power BI."""
    now_dt = datetime.now()
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    shift = infer_shift_fa(now_dt)
    cited_ids = [c.get("id", "") for c in plan.get("citations", []) if c.get("id")]
    energy = plan.get("energy_impact") or {}
    est_min = plan.get("estimated_resolution_min")
    saved_min = int(plan.get("estimated_time_saved_min") or 0)

    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO diagnosis_events (
                created_at, shift, operator_name, operator_role, equipment,
                query_text, found_solution, cited_ids_json, estimated_resolution_min,
                baseline_min, time_saved_min, flue_temp_c, efficiency_drop_pct,
                monthly_loss_toman, is_seed
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                now_str,
                shift,
                operator_name,
                operator_role,
                plan.get("equipment", "نامشخص"),
                plan.get("query", ""),
                1 if plan.get("found_solution") else 0,
                json.dumps(cited_ids, ensure_ascii=False),
                int(est_min) if est_min is not None else None,
                int(baseline_min),
                saved_min,
                float(energy["flue_temp_c"]) if energy.get("flue_temp_c") is not None else None,
                float(energy["efficiency_drop_pct"]) if energy.get("efficiency_drop_pct") is not None else None,
                int(energy.get("monthly_loss_toman") or 0),
            ),
        )
        new_id = cur.lastrowid
    return {"id": new_id, "created_at": now_str, "shift": shift}


def list_diagnosis_events(limit: int = 500, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM diagnosis_events ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["cited_ids"] = json.loads(d.pop("cited_ids_json"))
        except Exception:
            d["cited_ids"] = []
        out.append(d)
    return out


# ==============================================================================
# Experience Drafts (Draft -> Verified Queue — Memory Poisoning Defense)
# ==============================================================================
def _deserialize_draft(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    d["symptoms"] = json.loads(d.pop("symptoms_json"))
    d["steps"] = json.loads(d.pop("steps_json"))
    d["allowed_roles"] = json.loads(d.pop("allowed_roles_json"))
    return d


def create_experience_draft(
    submitted_by: str,
    submitted_role: str,
    equipment: str,
    title: str,
    symptoms: list[str],
    steps: list[dict[str, Any]],
    avg_resolution_min: int = 12,
    allowed_roles: list[str] | None = None,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    draft_id = f"DRF-{datetime.now().strftime('%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    roles = allowed_roles or ["operator", "technician", "supervisor"]

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO experience_drafts (
                id, created_at, updated_at, status,
                submitted_by, submitted_role, equipment, title,
                symptoms_json, steps_json, avg_resolution_min, allowed_roles_json
            ) VALUES (?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                draft_id,
                now,
                now,
                submitted_by,
                submitted_role,
                equipment,
                title,
                json.dumps(symptoms, ensure_ascii=False),
                json.dumps(steps, ensure_ascii=False),
                int(avg_resolution_min),
                json.dumps(roles, ensure_ascii=False),
            ),
        )

    log_audit(
        submitted_by,
        submitted_role,
        "experience_draft_submitted",
        f"ارسال پیش‌نویس تجربه [{draft_id}] برای تایید سرپرست: {title}",
        db_path=db_path,
    )
    return get_experience_draft(draft_id, db_path=db_path)


def get_experience_draft(draft_id: str, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM experience_drafts WHERE id = ?", (draft_id,)
        ).fetchone()
    return _deserialize_draft(row)


def list_experience_drafts(
    status: str | None = None,
    limit: int = 100,
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM experience_drafts WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM experience_drafts ORDER BY "
                "CASE status WHEN 'draft' THEN 0 ELSE 1 END, created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [_deserialize_draft(r) for r in rows]


def decide_experience_draft(
    draft_id: str,
    decision: str,
    supervisor_name: str,
    review_note: str = "",
    published_kb_id: str | None = None,
    db_path: Path = DB_PATH,
) -> dict[str, Any] | None:
    if decision not in ("verified", "rejected"):
        raise ValueError("decision must be 'verified' or 'rejected'")
    existing = get_experience_draft(draft_id, db_path=db_path)
    if not existing:
        return None

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _connect(db_path) as conn:
        conn.execute(
            """
            UPDATE experience_drafts
            SET status = ?, updated_at = ?, reviewed_by = ?,
                review_note = ?, published_kb_id = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (decision, now, supervisor_name, review_note.strip(), published_kb_id, now, draft_id),
        )

    action_code = "experience_verified" if decision == "verified" else "experience_rejected"
    detail_msg = (
        f"تایید و انتشار پیش‌نویس [{draft_id}] با کد رسمی [{published_kb_id}] در حافظه زنده."
        if decision == "verified"
        else f"رد پیش‌نویس تجربه [{draft_id}] ({existing['title']}) — جلوگیری از ورود داده غیرمعتبر."
    )
    log_audit(supervisor_name, "supervisor", action_code, detail_msg, db_path=db_path)
    return get_experience_draft(draft_id, db_path=db_path)


# ==============================================================================
# Audit, Settings, Live Approvals & Work Orders
# ==============================================================================
def log_audit(
    actor_name: str,
    actor_role: str,
    action: str,
    details: str,
    db_path: Path = DB_PATH,
) -> None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT INTO audit_logs (created_at, actor_name, actor_role, action, details) VALUES (?, ?, ?, ?, ?)",
            (now, actor_name, actor_role, action, details),
        )


def list_audit_logs(limit: int = 100, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_settings(db_path: Path = DB_PATH) -> dict[str, Any]:
    load_dotenv_file()
    defaults = {
        "ollama_url": os.getenv("OLLAMA_URL", "http://localhost:11434"),
        "ollama_model": os.getenv("OLLAMA_MODEL", "qwen2.5:7b"),
        "groq_api_key": os.getenv("GROQ_API_KEY", ""),
        "gemini_api_key": os.getenv("GEMINI_API_KEY", ""),
        "baseline_manual_min": "45",
    }
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
    for row in rows:
        if row["value"] is not None and str(row["value"]).strip() != "":
            defaults[row["key"]] = row["value"]
    return {
        "ollama_url": defaults["ollama_url"],
        "ollama_model": defaults["ollama_model"],
        "groq_api_key": defaults["groq_api_key"],
        "gemini_api_key": defaults["gemini_api_key"],
        "baseline_manual_min": int(defaults.get("baseline_manual_min") or 45),
    }


def save_settings(updates: dict[str, Any], db_path: Path = DB_PATH) -> dict[str, Any]:
    allowed = {"ollama_url", "ollama_model", "groq_api_key", "gemini_api_key", "baseline_manual_min"}
    with _connect(db_path) as conn:
        for k, v in updates.items():
            if k in allowed and v is not None:
                conn.execute(
                    "INSERT INTO app_settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, str(v).strip()),
                )
    merged = get_settings(db_path)
    sync_settings_to_dotenv(merged)
    return merged


def create_approval_request(
    operator_name: str,
    operator_role: str,
    operator_unit: str,
    plan: dict[str, Any],
    energy_impact: dict[str, Any] | None = None,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    req_id = f"APR-{datetime.now().strftime('%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    locked_steps = [
        s for s in plan.get("authorized_steps", []) if s.get("requires_approval")
    ]
    eff_energy = energy_impact or plan.get("energy_impact")

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO approval_requests (
                id, created_at, updated_at, status,
                operator_name, operator_role, operator_unit,
                equipment, query_text, plan_json, locked_steps_json, energy_impact_json
            ) VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                req_id,
                now,
                now,
                operator_name,
                operator_role,
                operator_unit,
                plan.get("equipment", "تجهیز صنعتی"),
                plan.get("query", ""),
                json.dumps(plan, ensure_ascii=False),
                json.dumps(locked_steps, ensure_ascii=False),
                json.dumps(eff_energy, ensure_ascii=False) if eff_energy else None,
            ),
        )

    log_audit(
        operator_name,
        operator_role,
        "approval_requested",
        f"درخواست باز کردن قفل {len(locked_steps)} گام حساس ({req_id}) برای {plan.get('equipment', '')}",
        db_path=db_path,
    )
    return get_approval_request(req_id, db_path=db_path)


def _deserialize_approval(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    d["plan"] = json.loads(d.pop("plan_json"))
    d["locked_steps"] = json.loads(d.pop("locked_steps_json"))
    e_raw = d.pop("energy_impact_json")
    d["energy_impact"] = json.loads(e_raw) if e_raw else None
    return d


def get_approval_request(req_id: str, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM approval_requests WHERE id = ?", (req_id,)
        ).fetchone()
    return _deserialize_approval(row)


def list_approval_requests(
    status: str | None = None,
    limit: int = 200,
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM approval_requests WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM approval_requests ORDER BY "
                "CASE status WHEN 'pending' THEN 0 ELSE 1 END, created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [_deserialize_approval(r) for r in rows]


def decide_approval_request(
    req_id: str,
    decision: str,
    supervisor_name: str,
    supervisor_note: str = "",
    db_path: Path = DB_PATH,
) -> dict[str, Any] | None:
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be 'approved' or 'rejected'")

    existing = get_approval_request(req_id, db_path=db_path)
    if not existing:
        return None

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    plan = existing["plan"]
    if decision == "approved":
        for step in plan.get("authorized_steps", []):
            if step.get("requires_approval"):
                step["status"] = "approved"
                step["approved_by"] = f"{supervisor_name} ({now[:16]})"
        plan["approval_completed"] = True
    else:
        for step in plan.get("authorized_steps", []):
            if step.get("requires_approval"):
                step["status"] = "rejected"
                step["approved_by"] = f"رد توسط {supervisor_name}"
        plan["approval_completed"] = False

    with _connect(db_path) as conn:
        conn.execute(
            """
            UPDATE approval_requests
            SET status = ?, updated_at = ?, plan_json = ?,
                supervisor_name = ?, supervisor_note = ?, decided_at = ?
            WHERE id = ?
            """,
            (
                decision,
                now,
                json.dumps(plan, ensure_ascii=False),
                supervisor_name,
                supervisor_note.strip(),
                now,
                req_id,
            ),
        )

    action_label = "approval_approved" if decision == "approved" else "approval_rejected"
    verdict_fa = "تایید و باز شد" if decision == "approved" else "رد شد"
    log_audit(
        supervisor_name,
        "supervisor",
        action_label,
        f"درخواست {req_id} برای {existing['equipment']} توسط سرپرست {verdict_fa}.",
        db_path=db_path,
    )
    return get_approval_request(req_id, db_path=db_path)


def save_work_order(
    equipment: str,
    operator_name: str,
    operator_role: str,
    approved_by: str | None,
    priority: str,
    monthly_loss_toman: int,
    content: str,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    wo_id = f"WO-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO work_orders (
                id, created_at, equipment, operator_name, operator_role,
                approved_by, priority, monthly_loss_toman, content
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                wo_id,
                now,
                equipment,
                operator_name,
                operator_role,
                approved_by,
                priority,
                int(monthly_loss_toman or 0),
                content,
            ),
        )
    log_audit(
        operator_name,
        operator_role,
        "work_order_created",
        f"صدور دستورکار رسمی {wo_id} برای {equipment}",
        db_path=db_path,
    )
    return {"id": wo_id, "created_at": now, "equipment": equipment, "content": content}


def list_work_orders(limit: int = 200, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM work_orders ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]
