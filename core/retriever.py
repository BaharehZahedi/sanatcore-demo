import json
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
KB_PATH = ROOT_DIR / "data" / "knowledge_base.json"

STOPWORDS = {
    "در", "به", "از", "با", "برای", "بعد", "قبل", "روی", "این", "آن",
    "که", "یا", "هم", "می", "شود", "شده", "است", "دارد", "شد", "خط"
}


def normalize_persian(text: str) -> str:
    """یکسان‌سازی حروف فارسی، نیم‌فاصله و حذف علائم نگارشی برای جست‌وجوی دقیق‌تر."""
    if not text:
        return ""
    replacements = {
        "ي": "ی",
        "ك": "ک",
        "‌": " ",
        "ة": "ه",
        "ؤ": "و",
        "إ": "ا",
        "أ": "ا",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)

    for ch in "،؛؟,.!()[]{}«»-_:;/\\":
        text = text.replace(ch, " ")

    return " ".join(text.lower().split())


def extract_keywords(query: str) -> list[str]:
    normalized = normalize_persian(query)
    tokens = []
    for token in normalized.split():
        if len(token) >= 2 and token not in STOPWORDS and token not in tokens:
            tokens.append(token)
    return tokens


def load_knowledge_base(kb_path: Path = KB_PATH) -> list[dict[str, Any]]:
    with open(kb_path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_knowledge_base(data: list[dict[str, Any]], kb_path: Path = KB_PATH) -> None:
    kb_path.parent.mkdir(parents=True, exist_ok=True)
    with open(kb_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def score_record(record: dict[str, Any], keywords: list[str], raw_query: str) -> int:
    score = 0
    if record["id"].lower() in raw_query.lower():
        score += 15

    title_norm = normalize_persian(record.get("title", ""))
    equip_norm = normalize_persian(record.get("equipment", ""))
    symptoms_norm = normalize_persian(" ".join(record.get("symptoms", [])))
    steps_norm = normalize_persian(
        " ".join(step.get("action", "") for step in record.get("steps", []))
    )

    for kw in keywords:
        if kw in symptoms_norm:
            score += 4
        if kw in title_norm:
            score += 3
        if kw in equip_norm:
            score += 2
        if kw in steps_norm:
            score += 1

    return score


def retrieve_knowledge(
    query: str,
    user_role: str = "operator",
    top_k: int = 3,
    kb_path: Path = KB_PATH,
) -> dict[str, Any]:
    """جست‌وجوی اسناد مرتبط با رعایت سطح دسترسی نقش کاربر (RBAC)."""
    kb = load_knowledge_base(kb_path)
    keywords = extract_keywords(query)

    authorized_matches = []
    restricted_matches = []

    for record in kb:
        score = score_record(record, keywords, query)
        if score <= 0:
            continue

        item_with_score = {**record, "relevance_score": score}

        if user_role in record.get("allowed_roles", []):
            authorized_matches.append(item_with_score)
        else:
            restricted_matches.append(
                {
                    "id": record["id"],
                    "title": record["title"],
                    "type": record["type"],
                    "required_roles": record.get("allowed_roles", []),
                    "relevance_score": score,
                }
            )

    authorized_matches.sort(key=lambda x: x["relevance_score"], reverse=True)
    restricted_matches.sort(key=lambda x: x["relevance_score"], reverse=True)

    return {
        "query": query,
        "user_role": user_role,
        "keywords": keywords,
        "authorized_docs": authorized_matches[:top_k],
        "restricted_docs": restricted_matches,
    }
