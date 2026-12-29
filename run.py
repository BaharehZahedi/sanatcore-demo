import os
import socket
import sys
import threading
import time
import webbrowser

from core.db import load_dotenv_file


def _get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    load_dotenv_file()

    missing = []
    for mod, pkg in [
        ("fastapi", "fastapi"),
        ("uvicorn", "uvicorn"),
        ("multipart", "python-multipart"),
        ("openpyxl", "openpyxl"),
        ("reportlab", "reportlab"),
    ]:
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)

    if missing:
        print("=" * 70)
        print("کتابخانه‌های زیر هنوز نصب نشده‌اند:", ", ".join(missing))
        print("لطفاً یک بار این دستور را در ترمینال اجرا کنید:")
        print("  python -m pip install -r requirements.txt")
        print("=" * 70)
        sys.exit(1)

    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    lan_ip = _get_lan_ip()
    local_url = f"http://localhost:{port}"
    has_groq = bool(os.getenv("GROQ_API_KEY", "").strip())

    print("=" * 70)
    print("🏭 سامانه حافظه هوشمند صنعت — نسخه ۲.۲ (On-Premise + PWA + گزارش‌ساز)")
    print("=" * 70)
    print(f"  درگاه ورود اصلی (Portal):       {local_url}/")
    print(f"  درگاه اپراتور (PWA موبایل):     {local_url}/operator")
    print(f"  پنل وب سرپرست (Dashboard):      {local_url}/supervisor")
    print(f"  وضعیت کلید Groq (.env):         {'✅ فعال به‌صورت پیش‌فرض' if has_groq else '⚠️ خالی (در فایل .env یا پنل سرپرست وارد کنید)'}")
    if lan_ip != "127.0.0.1":
        print("-" * 70)
        print(f"  📱 باز کردن PWA روی گوشی (هم‌شبکه Wi-Fi): http://{lan_ip}:{port}/operator")
    print("=" * 70)
    print("برای توقف سرور کلیدهای Ctrl + C را بزنید.\n")

    def _open_browser():
        time.sleep(1.3)
        try:
            webbrowser.open(local_url)
        except Exception:
            pass

    threading.Thread(target=_open_browser, daemon=True).start()
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=False)


if __name__ == "__main__":
    main()
