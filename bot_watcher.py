import hashlib
import json
import os
import time
from pathlib import Path

from bs4 import BeautifulSoup
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
EVENT_NAME = os.environ.get("EVENT_NAME", "")

URL = "https://thisvid.com/signup/"
CLOSED_PHRASE = "New member sign-up is currently closed"
STATE_FILE = Path("watcher_state.json")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.google.com/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Upgrade-Insecure-Requests": "1",
}


def send_telegram(message: str) -> None:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    r = requests.post(
        url,
        data={"chat_id": CHAT_ID, "text": message},
        timeout=15,
    )
    r.raise_for_status()


def extract_page_state(html: str) -> tuple[bool, bool, str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    clean_text = " ".join(soup.get_text(" ", strip=True).split())
    closed_present = CLOSED_PHRASE.lower() in clean_text.lower()

    has_form = bool(soup.find("form"))
    has_password_input = bool(soup.find("input", {"type": "password"}))
    form_detected = has_form and has_password_input

    content_hash = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()
    return closed_present, form_detected, content_hash


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"last_hash": None, "alerted_open": False}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state), encoding="utf-8")


def main() -> None:
    state = load_state()
    last_hash = state.get("last_hash")
    alerted_open = bool(state.get("alerted_open", False))

    resp = requests.get(URL, headers=HEADERS, timeout=20)
    if resp.status_code != 200:
        msg = f"[{time.strftime('%H:%M:%S')}] HTTP {resp.status_code}"
        print(msg)
        if EVENT_NAME == "workflow_dispatch":
            send_telegram(f"Ручная проверка с GitHub: {msg}")
        return

    closed_present, form_detected, current_hash = extract_page_state(resp.text)
    status_line = f"Закрыто: {closed_present}, форма: {form_detected}"

    if last_hash is None:
        last_hash = current_hash
        print(f"[{time.strftime('%H:%M:%S')}] Базовый снимок снят. {status_line}")
        if EVENT_NAME == "workflow_dispatch":
            send_telegram(f"Ручная проверка с GitHub: снят базовый снимок ({status_line}).")
    elif current_hash != last_hash:
        last_hash = current_hash
        if (not closed_present or form_detected) and not alerted_open:
            alerted_open = True
            send_telegram(
                f"ВНИМАНИЕ: страница регистрации изменилась!\n"
                f"Фраза о закрытии отсутствует: {not closed_present}\n"
                f"Найдена форма с паролем: {form_detected}\n"
                f"Ссылка: {URL}"
            )
            print(f"[{time.strftime('%H:%M:%S')}] ТРЕВОГА! Отправлено в TG.")
        elif closed_present and not form_detected:
            alerted_open = False
            print(f"[{time.strftime('%H:%M:%S')}] Страница обновилась, но регистрация закрыта.")
            if EVENT_NAME == "workflow_dispatch":
                send_telegram(f"Ручная проверка с GitHub: страница обновилась, но закрыта ({status_line}).")
        else:
            print(f"[{time.strftime('%H:%M:%S')}] Небольшое изменение разметки без признаков открытия.")
            if EVENT_NAME == "workflow_dispatch":
                send_telegram(f"Ручная проверка с GitHub: мелкое изменение разметки ({status_line}).")
    else:
        print(f"[{time.strftime('%H:%M:%S')}] Без изменений.")
        if EVENT_NAME == "workflow_dispatch":
            send_telegram(f"Ручная проверка с GitHub: без изменений ({status_line}).")

    save_state({"last_hash": last_hash, "alerted_open": alerted_open})


if __name__ == "__main__":
    main()
