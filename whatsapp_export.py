import os
import re
import time
import subprocess
import shutil
from pathlib import Path
from xml.etree import ElementTree as ET

# ---------------- CONFIG ----------------
ADB_PATH = r"D:\E-Driver\Tool\LDPlayer-1\LDPlayer\adb.exe"     # Path to adb
ADB_HOST = "127.0.0.1"
ADB_PORT = 5555

CHAT_NAME = "Jamie"  # <- Set the chat title/contact/group name EXACTLY as shown in WhatsApp
LOCAL_SAVE_DIR = r"C:\whatsapp_exports"  # Where to save pulled .txt on PC
TEXTS = {
    "more": "More",
    "export_chat": "Export chat",
    "without_media": "Without media",
    "files": "Files",
    "downloads": "Downloads",
    # Fallback share targets:
    "drive": "Drive",
    "gmail": "Gmail",
}

# Timeouts
LAUNCH_WAIT = 6
UI_WAIT = 2
LONG_WAIT = 4

# ----------------------------------------


def run(cmd, check=True):
    """Run a command and return (rc, out, err)."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=True)
    out, err = p.communicate()
    rc = p.returncode
    if check and rc != 0:
        raise RuntimeError(f"Command failed ({rc}): {cmd}\n{err.decode('utf-8', 'ignore')}")
    return rc, out.decode("utf-8", "ignore"), err.decode("utf-8", "ignore")


def adb(cmd, check=True):
    return run(f"\"{ADB_PATH}\" {cmd}", check=check)


def adb_shell(cmd, check=True):
    return adb(f"shell {cmd}", check=check)


def adb_tap(x, y):
    adb_shell(f"input tap {x} {y}")


def adb_text(text):
    # Escape spaces properly
    safe = text.replace(" ", "%s")
    adb_shell(f"input text \"{safe}\"")


def adb_key(keycode):
    adb_shell(f"input keyevent {keycode}")


def connect_device():
    print("[*] Connecting ADB...")
    adb(f"connect {ADB_HOST}:{ADB_PORT}", check=False)
    time.sleep(1)
    rc, out, _ = adb("devices", check=False)
    if f"{ADB_HOST}:{ADB_PORT}" not in out:
        raise RuntimeError("ADB device not found. Ensure LDPlayer ADB is enabled and reachable.")
    print("[✓] ADB connected.")


def uiautomator_dump():
    # Dumps the current UI XML and returns as string
    adb_shell("uiautomator dump /sdcard/window_dump.xml", check=False)
    rc, out, err = adb("pull /sdcard/window_dump.xml .", check=False)
    with open("window_dump.xml", "rb") as f:
        data = f.read()
    return data.decode("utf-8", "ignore")


def find_bounds_by_text(xml_text, text, contains=False):
    # Parse UI XML and find node bounds of exact or contains text match
    try:
        tree = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    for node in tree.iter():
        node_text = node.attrib.get("text", "") or node.attrib.get("content-desc", "")
        if contains:
            match = (text.lower() in node_text.lower())
        else:
            match = (node_text.strip() == text)
        if match:
            b = node.attrib.get("bounds")
            if b:
                # bounds like: [x1,y1][x2,y2]
                m = re.findall(r"\[(\d+),(\d+)\]", b)
                if len(m) == 2:
                    (x1, y1), (x2, y2) = m
                    x1, y1, x2, y2 = map(int, (x1, y1, x2, y2))
                    cx = (x1 + x2) // 2
                    cy = (y1 + y2) // 2
                    return (cx, cy)
    return None


def tap_by_text(label, contains=False, retries=5, sleep=UI_WAIT):
    for _ in range(retries):
        xml = uiautomator_dump()
        pt = find_bounds_by_text(xml, label, contains=contains)
        if pt:
            x, y = pt
            adb_tap(x, y)
            time.sleep(sleep)
            return True
        time.sleep(0.6)
    return False


def screenshot(path="screen.png"):
    adb(f"shell screencap -p /sdcard/screen.png", check=False)
    adb(f"pull /sdcard/screen.png \"{path}\"", check=False)


def launch_whatsapp():
    print("[*] Launching WhatsApp…")
    adb_shell("monkey -p com.whatsapp -c android.intent.category.LAUNCHER 1", check=False)
    time.sleep(LAUNCH_WAIT)
    print("[✓] WhatsApp launched.")


def open_chat_by_name(name):
    """
    From WhatsApp main chat list: find a chat card by visible text (title) and tap it.
    If not visible, try search (magnifier) then type the name.
    """
    print(f"[*] Opening chat: {name}")
    # Try to tap chat directly
    if tap_by_text(name, contains=False, retries=3):
        print("[✓] Chat opened directly.")
        return True

    # Try Search flow (tap search icon, type name, tap result)
    # Search icon often has content-desc "Search" (not always visible as text)
    # We fallback to KEYCODE_SEARCH or menu then search
    # Attempt: KEYCODE_SEARCH (84)
    adb_key(84)
    time.sleep(UI_WAIT)
    adb_text(name)
    time.sleep(UI_WAIT + 1)

    if tap_by_text(name, contains=False, retries=5):
        print("[✓] Chat opened via search.")
        return True

    # Last fallback: contains match
    if tap_by_text(name, contains=True, retries=3):
        print("[✓] Chat opened via partial match.")
        return True

    screenshot("failed_open_chat.png")
    raise RuntimeError("Could not open the requested chat. Adjust CHAT_NAME or scroll/search manually once to cache it.")


def export_chat_without_media():
    """
    In an open chat: Menu (⋮) -> More -> Export chat -> WITHOUT MEDIA.
    """
    print("[*] Exporting chat (without media)…")

    # Open menu key (KEYCODE_MENU = 82) to reveal the overflow if needed
    adb_key(82)
    time.sleep(UI_WAIT)

    # "More"
    if not tap_by_text(TEXTS["more"], contains=False, retries=4):
        # Some UIs show "More" inside the overflow menu (⋮); try overflow by tapping top-right area as fallback.
        # (We keep it simple—if not found, we still try next steps directly.)
        pass

    # "Export chat"
    if not tap_by_text(TEXTS["export_chat"], contains=False, retries=6):
        # Sometimes "Export chat" is directly in the overflow; try again after pressing menu
        adb_key(82)
        time.sleep(UI_WAIT)
        if not tap_by_text(TEXTS["export_chat"], contains=True, retries=6):
            screenshot("failed_export_menu.png")
            raise RuntimeError("Could not find 'Export chat' menu. UI labels may differ—adjust TEXTS.")

    # "WITHOUT MEDIA"
    if not tap_by_text(TEXTS["without_media"], contains=False, retries=6):
        screenshot("failed_without_media.png")
        raise RuntimeError("Could not find 'WITHOUT MEDIA' choice. UI labels may differ—adjust TEXTS.")

    time.sleep(LONG_WAIT)
    print("[✓] Export initiated; choosing save target…")


def choose_save_target_and_confirm():
    """
    Choose an on-device target so the file lands in /sdcard/Download/…
    Priority: Files/Downloads → Drive → Gmail (fallback).
    """
    # Prefer Files
    # if tap_by_text(TEXTS["files"], contains=False, retries=5):
    #     # Inside Files picker, choose Downloads
    #     time.sleep(UI_WAIT)
    #     tap_by_text(TEXTS["downloads"], contains=True, retries=5)
    #     # Tap SAVE button if present; otherwise the picker auto-saves
    #     # Common labels: "Save", "Save here"
    #     for label in ("Save", "SAVE", "Save here", "SAVE HERE"):
    #         if tap_by_text(label, contains=False, retries=2):
    #             break
    #     time.sleep(LONG_WAIT)
    #     print("[✓] Saved via Files → Downloads.")
    #     return "files"

    # Fallback: Drive (will save to Google Drive; pulling later via adb is NOT direct)
    if tap_by_text(TEXTS["drive"], contains=True, retries=4):
        time.sleep(LONG_WAIT)  # Wait for Google Drive UI to load
        print("[!] Now in Drive to save chat export.")

        # Explicitly tap the Save button
        if not tap_by_text("Save", contains=False, retries=5):
            screenshot("failed_save_button_drive.png")
            raise RuntimeError("Could not find the 'Save' button in Google Drive.")
        
        print("[✓] Save action initiated in Drive.")
        return "drive"

    # Fallback: Gmail (creates an email draft with attachment—still a valid export you can fetch manually)
    # if tap_by_text(TEXTS["gmail"], contains=True, retries=4):
    #     time.sleep(LONG_WAIT)
    #     print("[!] Opened Gmail share (draft). Not ideal for adb pull.")
    #     send_email_using_gmail()

    #     return "gmail"

    screenshot("failed_share_target.png")
    raise RuntimeError("Could not select a share target (Files/Downloads/Drive/Gmail). Adjust TEXTS or install Files.")


def send_email_using_gmail():
    """Automate the email sending process in Gmail."""
    time.sleep(UI_WAIT)  # Wait for Gmail to fully load

    # Assuming you need to tap 'To' field
    if not tap_by_text("To", contains=False):  # Adjust this label if needed
        raise RuntimeError("Could not find the 'To' field in Gmail.")
    
    # Input recipient email
    recipient_email = "kevinevans.service@gmail.com"  # Change this to the actual recipient's email
    adb_text(recipient_email)  # Type the recipient email address

    # Tap the 'Subject' field
    # if not tap_by_text("Subject", contains=False):
    #     raise RuntimeError("Could not find the 'Subject' field in Gmail.")

    # # Input subject
    # subject = "WhatsApp Chat Export"
    # adb_text(subject)  # Type the subject
    adb_tap(600, 200)  # Use the appropriate coordinates for the send button

    # Tap the 'Send' button
    if not tap_by_text("Send", contains=False):  # Adjust this label if needed
        raise RuntimeError("Could not find 'Send' button.")
    
    adb_key(66)  # Hit the Enter key to send

    time.sleep(LONG_WAIT)  # Wait a moment for the email to send
    print("[✓] Email sent successfully.")
def find_latest_export_path():
    """
    Heuristic: exported chat lands under /sdcard/Download and starts with 'WhatsApp Chat with'.
    We’ll list recent .txt files and pick the newest that matches.
    """
    # List newest first
    rc, out, err = adb_shell("ls -t /sdcard/Download/*.txt", check=False)
    if rc != 0 or not out.strip():
        return None

    candidates = [x.strip() for x in out.splitlines() if x.strip().endswith(".txt")]
    for remote in candidates:
        # Keep the most plausible first
        if "WhatsApp Chat" in remote or "WhatsApp" in remote or "Chat" in remote:
            return remote

    # If none matched naming, just return newest .txt
    return candidates[0] if candidates else None


def pull_export(local_dir):
    Path(local_dir).mkdir(parents=True, exist_ok=True)
    remote = find_latest_export_path()
    if not remote:
        screenshot("failed_no_export_found.png")
        raise RuntimeError("No exported .txt found in /sdcard/Download. The share step may have failed.")

    # Generate local file name
    base = os.path.basename(remote)
    # Sanitize Windows-incompatible chars
    safe_base = re.sub(r'[<>:"/\\|?*]+', "_", base)
    local_path = str(Path(local_dir) / safe_base)

    print(f"[*] Pulling export: {remote} -> {local_path}")
    rc, out, err = adb(f"pull \"{remote}\" \"{local_path}\"", check=False)
    if "1 file pulled" not in (out + err):
        screenshot("failed_pull.png")
        raise RuntimeError(f"ADB pull failed.\nOut: {out}\nErr: {err}")

    print(f"[✓] Export saved to: {local_path}")
    return local_path


def main():
    connect_device()
    launch_whatsapp()
    open_chat_by_name(CHAT_NAME)
    export_chat_without_media()
    target = choose_save_target_and_confirm()
    if target != "files":
        print("[!] Export target was not local Files/Downloads; adb pull may not find the file.")
    time.sleep(2)
    pull_export(LOCAL_SAVE_DIR)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("\n[ERROR]", e)
        print("A debug screenshot (if taken) will be in the current folder.")