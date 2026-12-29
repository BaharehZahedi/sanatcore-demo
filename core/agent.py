import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from core.energy_tools import calculate_boiler_loss, generate_work_order
from core.retriever import (
    KB_PATH,
    load_knowledge_base,
    retrieve_knowledge,
    save_knowledge_base,
)

try:
    import requests
except ImportError:
    requests = None

GROQ_AUDIO_URL = "https://" + "api.groq.com/openai/v1/audio/transcriptions"
GROQ_CHAT_URL = "https://" + "api.groq.com/openai/v1/chat/completions"
GEMINI_BASE_URL = "https://" + "generativelanguage.googleapis.com/v1beta/models/"


def _clean_json_text(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    # Extract JSON object if surrounded by extra prose
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return cleaned


def _persian_to_english_digits(text: str) -> str:
    trans_table = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    return text.translate(trans_table)


def _extract_flue_temp(query: str) -> float | None:
    normalized = _persian_to_english_digits(query)
    numbers = re.findall(r"\b(\d{3}(?:\.\d+)?)\b", normalized)
    for num_str in numbers:
        val = float(num_str)
        if 150.0 <= val <= 450.0:
            return val
    return None


def _detect_energy_impact(
    query: str,
    selected_docs: list[dict[str, Any]],
    flue_temp_override: float | None = None,
    boiler_capacity_ton_hr: float = 5.0,
) -> dict[str, Any] | None:
    boiler_keywords = ("بویلر", "دیگ بخار", "دودکش", "مشعل", "تله بخار")
    doc_ids = [d.get("id", "") for d in selected_docs]
    is_boiler_case = any(k in query for k in boiler_keywords) or any(
        doc_id.startswith("SOP-BLR") for doc_id in doc_ids
    )
    if not is_boiler_case:
        return None

    detected_temp = flue_temp_override or _extract_flue_temp(query) or 240.0
    impact = calculate_boiler_loss(
        flue_temp_c=detected_temp,
        boiler_capacity_ton_hr=boiler_capacity_ton_hr,
    )
    impact["flue_temp_c"] = detected_temp
    impact["boiler_capacity_ton_hr"] = boiler_capacity_ton_hr
    return impact


def _post_json(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout: float = 20.0,
) -> dict[str, Any]:
    if requests is not None:
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        resp.raise_for_status()
        return resp.json()

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def probe_ollama(ollama_url: str, preferred_model: str = "") -> dict[str, Any]:
    """بررسی سریع و کم‌دردسر در دسترس بودن سرور محلی Ollama (زیر ۱.۲ ثانیه)."""
    base = (ollama_url or "http://localhost:11434").rstrip("/")
    try:
        if requests is not None:
            r = requests.get(f"{base}/api/tags", timeout=1.2)
            if r.status_code != 200:
                return {"available": False, "models": [], "selected_model": ""}
            data = r.json()
        else:
            with urllib.request.urlopen(f"{base}/api/tags", timeout=1.2) as resp:
                data = json.loads(resp.read().decode("utf-8"))

        models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        if not models:
            return {"available": False, "models": [], "selected_model": ""}

        chosen = preferred_model if preferred_model in models else models[0]
        return {"available": True, "models": models, "selected_model": chosen}
    except Exception:
        return {"available": False, "models": [], "selected_model": ""}


def get_ai_engine_status(runtime_settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """گزارش وضعیت زنده اولویت‌بندی ۴گانه موتور هوش مصنوعی."""
    cfg = runtime_settings or {}
    ollama_url = (cfg.get("ollama_url") or os.getenv("OLLAMA_URL") or "http://localhost:11434").strip()
    ollama_model = (cfg.get("ollama_model") or os.getenv("OLLAMA_MODEL") or "qwen2.5:7b").strip()
    groq_key = (cfg.get("groq_api_key") or os.getenv("GROQ_API_KEY") or "").strip()
    gemini_key = (cfg.get("gemini_api_key") or os.getenv("GEMINI_API_KEY") or "").strip()

    ollama_info = probe_ollama(ollama_url, ollama_model)

    if ollama_info["available"]:
        active_tier = "ollama"
        active_label = f"Ollama محلی On-Premise ({ollama_info['selected_model']})"
    elif groq_key:
        active_tier = "groq"
        active_label = "Groq Cloud (llama-3.3-70b + Whisper فارسی)"
    elif gemini_key:
        active_tier = "gemini"
        active_label = "Google Gemini (gemini-2.5-flash)"
    else:
        active_tier = "offline"
        active_label = "موتور مقید آفلاین (Offline Grounded · بدون نیاز به اینترنت)"

    return {
        "active_tier": active_tier,
        "active_label": active_label,
        "chain": [
            {
                "priority": 1,
                "id": "ollama",
                "name": "Ollama محلی (On-Premise)",
                "ready": ollama_info["available"],
                "detail": f"مدل فعال: {ollama_info['selected_model']}" if ollama_info["available"] else "خاموش یا بدون مدل نصب‌شده",
                "models": ollama_info["models"],
            },
            {
                "priority": 2,
                "id": "groq",
                "name": "Groq ابری رایگان",
                "ready": bool(groq_key),
                "detail": "کلید تنظیم شده (LLM + ویس فارسی)" if groq_key else "کلید وارد نشده",
            },
            {
                "priority": 3,
                "id": "gemini",
                "name": "Google Gemini",
                "ready": bool(gemini_key),
                "detail": "کلید تنظیم شده" if gemini_key else "کلید وارد نشده",
            },
            {
                "priority": 4,
                "id": "offline",
                "name": "موتور استنتاج مقید آفلاین",
                "ready": True,
                "detail": "همیشه آماده · تضمین صفر توهم",
            },
        ],
    }


def _call_llm_priority_chain(
    system_prompt: str,
    user_prompt: str,
    runtime_settings: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """
    اولویت خودکار کم‌دردسر:
    1) Ollama محلی (On-Premise)
    2) Groq Cloud (llama-3.3-70b-versatile)
    3) Google Gemini (gemini-2.5-flash)
    4) None -> Fallback خودکار به موتور مقید آفلاین
    """
    cfg = runtime_settings or {}
    ollama_url = (cfg.get("ollama_url") or os.getenv("OLLAMA_URL") or "http://localhost:11434").strip().rstrip("/")
    ollama_model = (cfg.get("ollama_model") or os.getenv("OLLAMA_MODEL") or "qwen2.5:7b").strip()
    groq_key = (cfg.get("groq_api_key") or os.getenv("GROQ_API_KEY") or "").strip()
    gemini_key = (cfg.get("gemini_api_key") or os.getenv("GEMINI_API_KEY") or "").strip()

    # 1. Local Ollama (On-Premise Privacy First)
    ollama_probe = probe_ollama(ollama_url, ollama_model)
    if ollama_probe["available"]:
        chosen_model = ollama_probe["selected_model"]
        try:
            payload = {
                "model": chosen_model,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.1},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            body = _post_json(
                f"{ollama_url}/api/chat",
                {"Content-Type": "application/json"},
                payload,
                timeout=35.0,
            )
            content = body.get("message", {}).get("content", "")
            parsed = json.loads(_clean_json_text(content))
            parsed["engine_mode"] = f"Ollama محلی On-Premise ({chosen_model})"
            return parsed
        except Exception:
            pass

    # 2. Groq Cloud
    if groq_key:
        try:
            payload = {
                "model": "llama-3.3-70b-versatile",
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {groq_key}",
            }
            body = _post_json(GROQ_CHAT_URL, headers, payload, timeout=18.0)
            content = body["choices"][0]["message"]["content"]
            parsed = json.loads(_clean_json_text(content))
            parsed["engine_mode"] = "Groq Cloud (llama-3.3-70b)"
            return parsed
        except Exception:
            pass

    # 3. Google Gemini
    if gemini_key:
        try:
            url = f"{GEMINI_BASE_URL}gemini-2.5-flash:generateContent?key={gemini_key}"
            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json",
                },
            }
            body = _post_json(url, {"Content-Type": "application/json"}, payload, timeout=18.0)
            content = body["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(_clean_json_text(content))
            parsed["engine_mode"] = "Google Gemini (gemini-2.5-flash)"
            return parsed
        except Exception:
            pass

    return None


def transcribe_persian_audio(
    audio_bytes: bytes,
    filename: str = "voice.webm",
    runtime_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """تبدیل صوت فارسی اپراتور به متن با Groq Whisper Large V3 Turbo."""
    cfg = runtime_settings or {}
    groq_key = (cfg.get("groq_api_key") or os.getenv("GROQ_API_KEY") or "").strip()
    if not groq_key:
        return {
            "success": False,
            "text": "",
            "message": "کلید GROQ_API_KEY در پنل سرپرست تنظیم نشده است (از تبدیل گفتار داخلی مرورگر استفاده کنید یا کلید رایگان Groq را وارد نمایید).",
        }
    if requests is None:
        return {
            "success": False,
            "text": "",
            "message": "کتابخانه requests نصب نیست.",
        }

    headers = {"Authorization": f"Bearer {groq_key}"}
    files = {"file": (filename, audio_bytes)}
    data = {
        "model": "whisper-large-v3-turbo",
        "language": "fa",
        "temperature": 0,
        "prompt": "گزارش فنی کف کارخانه، بویلر، دیگ بخار، دمای دودکش، چیلر، هواساز، خط تکسچرایزینگ DTY، پارگی نخ، فشار بخار",
    }

    try:
        resp = requests.post(
            GROQ_AUDIO_URL, headers=headers, files=files, data=data, timeout=25
        )
        if resp.status_code != 200:
            return {
                "success": False,
                "text": "",
                "message": f"خطا از سرویس Groq ({resp.status_code}): کلید API یا اتصال شبکه را بررسی کنید.",
            }
        text = resp.json().get("text", "").strip()
        if not text:
            return {"success": False, "text": "", "message": "متنی از صدا تشخیص داده نشد."}
        return {"success": True, "text": text, "message": "صدا با موفقیت به متن فارسی تبدیل شد."}
    except Exception as exc:
        return {"success": False, "text": "", "message": f"خطا در اتصال به سرویس صوتی: {exc}"}


def _build_grounded_plan_offline(
    query: str,
    user_role: str,
    authorized_docs: list[dict[str, Any]],
    restricted_docs: list[dict[str, Any]],
    baseline_manual_min: int,
) -> dict[str, Any]:
    escalation_alert = ""
    if restricted_docs:
        locked_ids = "، ".join(doc["id"] for doc in restricted_docs)
        escalation_alert = (
            f"هشدار سطح دسترسی (RBAC): {len(restricted_docs)} سند فنی مرتبط ({locked_ids}) "
            f"خارج از مجوز نقش «{user_role}» یافت شد. در صورت عدم رفع عیب با مراحل زیر، "
            "مورد را به تکنسین نت یا سرپرست شیفت ارجاع دهید."
        )

    if not authorized_docs:
        cause_msg = (
            "در محدوده دسترسی نقش فعلی شما، سند مستقیمی برای این علامت یافت نشد."
            if restricted_docs
            else "سند یا تجربه تاییدشده‌ای برای این خطا در حافظه سازمان ثبت نشده است (قفل ایمنی عدم توهم هوش مصنوعی)."
        )
        return {
            "query": query,
            "user_role": user_role,
            "found_solution": False,
            "equipment": "نامشخص",
            "probable_cause": cause_msg,
            "citations": [],
            "authorized_steps": [],
            "needs_supervisor_approval": False,
            "approval_completed": False,
            "escalation_alert": escalation_alert,
            "estimated_resolution_min": None,
            "estimated_time_saved_min": None,
            "energy_impact": None,
            "engine_mode": "موتور استنتاج مقید آفلاین (Offline Grounded)",
        }

    selected_docs = authorized_docs[:2]
    citations = [
        {
            "id": doc["id"],
            "title": doc["title"],
            "type": "SOP رسمی" if doc["type"] == "official_sop" else "تجربه تکنسین",
            "verified_by": doc.get("verified_by", "نامشخص"),
        }
        for doc in selected_docs
    ]

    if len(selected_docs) == 1:
        top = selected_docs[0]
        probable_cause = (
            f"بر اساس تطابق علائم با سند {top['id']}، منشأ محتمل خطا مربوط به "
            f"«{top['title']}» در «{top['equipment']}» است."
        )
    else:
        first, second = selected_docs[0], selected_docs[1]
        probable_cause = (
            f"بر اساس سوابق حافظه سازمان، محتمل‌ترین علت مربوط به «{first['title']}» "
            f"(مستند به {first['id']}) و در اولویت بعدی بررسی «{second['title']}» "
            f"(مستند به {second['id']}) است."
        )

    fast_checks = []
    sensitive_actions = []
    for doc in selected_docs:
        for step in doc.get("steps", []):
            item = {
                "action": step["action"],
                "source_id": doc["id"],
                "requires_approval": bool(step.get("requires_approval", False)),
            }
            if item["requires_approval"]:
                sensitive_actions.append(item)
            else:
                fast_checks.append(item)

    combined = fast_checks + sensitive_actions
    authorized_steps = []
    for idx, item in enumerate(combined, start=1):
        req_app = item["requires_approval"]
        authorized_steps.append(
            {
                "step_number": idx,
                "action": item["action"],
                "source_id": item["source_id"],
                "requires_approval": req_app,
                "status": "locked_pending_approval" if req_app else "ready",
                "approved_by": None,
            }
        )

    needs_approval = any(s["requires_approval"] for s in authorized_steps)
    est_min = min(doc.get("avg_resolution_min", 20) for doc in selected_docs)
    saved_min = max(0, baseline_manual_min - est_min)

    return {
        "query": query,
        "user_role": user_role,
        "found_solution": True,
        "equipment": selected_docs[0].get("equipment", "تجهیز صنعتی"),
        "probable_cause": probable_cause,
        "citations": citations,
        "authorized_steps": authorized_steps,
        "needs_supervisor_approval": needs_approval,
        "approval_completed": not needs_approval,
        "escalation_alert": escalation_alert,
        "estimated_resolution_min": est_min,
        "estimated_time_saved_min": saved_min,
        "energy_impact": _detect_energy_impact(query, selected_docs),
        "engine_mode": "موتور استنتاج مقید آفلاین (Offline Grounded)",
    }


def generate_action_plan(
    query: str,
    user_role: str = "operator",
    baseline_manual_min: int = 45,
    kb_path: Path = KB_PATH,
    runtime_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """تولید برنامه عملیاتی مستند + تحلیل انرژی با اولویت Ollama -> Groq -> Gemini -> Offline."""
    retrieval = retrieve_knowledge(query, user_role=user_role, top_k=3, kb_path=kb_path)
    authorized_docs = retrieval["authorized_docs"]
    restricted_docs = retrieval["restricted_docs"]

    plan = _build_grounded_plan_offline(
        query=query,
        user_role=user_role,
        authorized_docs=authorized_docs,
        restricted_docs=restricted_docs,
        baseline_manual_min=baseline_manual_min,
    )

    if authorized_docs:
        sys_prompt = (
            "تو دستیار فنی و مهندسی انرژی کارخانه هستی. فقط و فقط بر اساس اسناد داده‌شده پاسخ بده و هیچ اطلاعاتی از خودت اضافه نکن. "
            "خروجی باید دقیقاً یک JSON با کلید 'probable_cause' (توضیح ۲ جمله‌ای فارسی، حرفه‌ای و دقیق با ذکر کد سند) باشد."
        )
        docs_context = json.dumps(authorized_docs[:2], ensure_ascii=False)
        energy_context = (
            f"\nنتیجه ابزار محاسبه انرژی: {json.dumps(plan['energy_impact'], ensure_ascii=False)}"
            if plan.get("energy_impact")
            else ""
        )
        usr_prompt = f"گزارش خرابی: {query}\nاسناد مجاز:\n{docs_context}{energy_context}"
        llm_res = _call_llm_priority_chain(sys_prompt, usr_prompt, runtime_settings=runtime_settings)
        if llm_res and isinstance(llm_res.get("probable_cause"), str) and llm_res["probable_cause"].strip():
            plan["probable_cause"] = llm_res["probable_cause"].strip()
            plan["engine_mode"] = llm_res["engine_mode"]

    return plan


def build_work_order_from_plan(
    plan: dict[str, Any],
    energy_impact_override: dict[str, Any] | None = None,
) -> str:
    steps_text = [
        (
            f"[نیازمند تایید سرپرست] {s['action']}"
            if s["status"] == "locked_pending_approval"
            else s["action"]
        )
        for s in plan.get("authorized_steps", [])
    ]
    cited_ids = [f"{c['id']} ({c['title']})" for c in plan.get("citations", [])]
    return generate_work_order(
        equipment=plan.get("equipment", "تجهیز کارخانه"),
        issue_summary=plan.get("query", ""),
        operator_role=plan.get("user_role", "operator"),
        approved_by_supervisor=bool(plan.get("approval_completed", False)),
        checklist_steps=steps_text,
        cited_docs=cited_ids,
        energy_impact=energy_impact_override or plan.get("energy_impact"),
    )


def record_new_experience(
    equipment: str,
    title: str,
    symptoms: list[str],
    steps: list[dict[str, Any]],
    verified_by: str,
    avg_resolution_min: int,
    allowed_roles: list[str] | None = None,
    kb_path: Path = KB_PATH,
) -> dict[str, Any]:
    if allowed_roles is None:
        allowed_roles = ["operator", "technician", "supervisor"]

    kb = load_knowledge_base(kb_path)
    existing_index = None
    for idx, item in enumerate(kb):
        if item.get("title", "").strip() == title.strip():
            existing_index = idx
            break

    if existing_index is not None:
        record_id = kb[existing_index]["id"]
        is_new = False
    else:
        exp_numbers = []
        for item in kb:
            item_id = item.get("id", "")
            if item_id.startswith("EXP-TECH-"):
                num_part = item_id.replace("EXP-TECH-", "")
                if num_part.isdigit():
                    exp_numbers.append(int(num_part))
        next_num = (max(exp_numbers) + 1) if exp_numbers else 1
        record_id = f"EXP-TECH-{next_num:03d}"
        is_new = True

    formatted_steps = [
        {
            "step": i,
            "action": s["action"],
            "requires_approval": bool(s.get("requires_approval", False)),
        }
        for i, s in enumerate(steps, start=1)
    ]

    new_record = {
        "id": record_id,
        "type": "technician_experience",
        "equipment": equipment,
        "title": title,
        "symptoms": symptoms,
        "allowed_roles": allowed_roles,
        "verified_by": verified_by,
        "avg_resolution_min": avg_resolution_min,
        "steps": formatted_steps,
    }

    if existing_index is not None:
        kb[existing_index] = new_record
    else:
        kb.append(new_record)

    save_knowledge_base(kb, kb_path)
    return {"id": record_id, "is_new": is_new, "record": new_record}


def parse_experience_from_text(
    raw_text: str,
    runtime_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    تبدیل گزارش صوتی یا متنی آزاد تکنسین به فیلدهای ساختاریافته فرم ثبت تجربه
    با اولویت خودکار: Ollama -> Groq -> Gemini -> استخراج هوشمند آفلاین فارسی.
    """
    cleaned = " ".join((raw_text or "").strip().split())
    if not cleaned:
        return {
            "equipment": "تجهیز صنعتی",
            "title": "",
            "symptoms": "",
            "step1": "",
            "step2": "",
            "step2_requires_approval": True,
            "engine_mode": "آفلاین",
        }

    # Try AI priority chain first for smart structuring
    sys_prompt = (
        "تو مهندس ثبت دانش صنعتی هستی. گزارش شفاهی تکنسین فارسی را به یک JSON دقیق با کلیدهای زیر تبدیل کن: "
        "'equipment' (نام تجهیز یا خط), "
        "'title' (عنوان کوتاه و فنی حداکثر ۱۵ کلمه), "
        "'symptoms' (علائم خطا جداشده با ویرگول فارسی ،), "
        "'step1' (گام اول بازرسی یا اقدام ایمن), "
        "'step2' (گام دوم تنظیم یا اقدام تکمیلی، در صورت نبود خالی بگذار), "
        "'step2_requires_approval' (boolean: آیا گام ۲ تغییر پارامتر حساس است). "
        "هیچ توضیح اضافی خارج از JSON ننویس."
    )
    usr_prompt = f"متن گزارش شفاهی تکنسین:\n{cleaned}"
    ai_res = _call_llm_priority_chain(sys_prompt, usr_prompt, runtime_settings=runtime_settings)
    if ai_res and isinstance(ai_res.get("title"), str) and ai_res["title"].strip():
        return {
            "equipment": str(ai_res.get("equipment") or "تجهیز صنعتی").strip(),
            "title": str(ai_res.get("title") or "").strip(),
            "symptoms": str(ai_res.get("symptoms") or "").strip(),
            "step1": str(ai_res.get("step1") or cleaned).strip(),
            "step2": str(ai_res.get("step2") or "").strip(),
            "step2_requires_approval": bool(ai_res.get("step2_requires_approval", True)),
            "engine_mode": str(ai_res.get("engine_mode") or "AI"),
        }

    # Smart Offline Persian Rule-Based Structurer (Zero failure guarantee)
    equip = "تجهیز صنعتی کارخانه"
    if any(k in cleaned for k in ("بویلر", "دیگ بخار", "دودکش", "مشعل", "تله بخار", "بخار")):
        equip = "دیگ بخار شماره ۲ (واحد تأسیسات)"
    elif any(k in cleaned for k in ("چیلر", "کلین", "هواساز", "رطوبت", "کندانسور")):
        equip = "هواساز و چیلر کلین‌روم (واحد یوتیلیتی)"
    elif any(k in cleaned for k in ("نخ", "تکسچ", "دوک", "بوبین", "هیتر", "dty", "DTY")):
        equip = "ماشین تکسچرایزینگ DTY خط ۳"
    elif any(k in cleaned for k in ("کمپرسور", "پمپ", "موتور", "اینورتر")):
        equip = "واحد کمپرسور و تجهیزات دوار"

    # Split sentences by Persian/English punctuation or conjunctions
    clauses = [
        c.strip()
        for c in re.split(r"[.!؟،,؛\n]+", cleaned)
        if len(c.strip()) >= 4
    ]
    if not clauses:
        clauses = [cleaned]

    short_title = f"تجربه میدانی: {clauses[0][:70]}"
    symptoms_guess = "، ".join(clauses[:2]) if len(clauses) >= 2 else clauses[0][:65]
    step1 = clauses[1] if len(clauses) >= 2 else cleaned
    step2 = "؛ ".join(clauses[2:4]) if len(clauses) >= 3 else ""

    return {
        "equipment": equip,
        "title": short_title,
        "symptoms": symptoms_guess,
        "step1": step1,
        "step2": step2,
        "step2_requires_approval": bool(step2),
        "engine_mode": "استخراج ساختاریافته آفلاین (Offline Grounded)",
    }
