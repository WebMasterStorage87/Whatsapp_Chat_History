import os
import re
import time
import subprocess
import unicodedata
import traceback
from pathlib import Path
from xml.etree import ElementTree as ET
import xml.etree.ElementTree as ET
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from datetime import datetime
LOG_FILE = "debug_log.txt"

# ---------------- CONFIG ----------------
ADB_PATH = r"D:\E-Driver\Tool\LDPlayer-1\LDPlayer\adb.exe"  # Path to adb
ADB_HOST = "127.0.0.1"
ADB_PORT = 5555
LOCAL_SAVE_DIR = r"C:\whatsapp_exports"  # Where to save pulled .txt on PC

# Texts that appear on UI (adjust for non-English UIs)
TEXTS = {
    "more": "More",
    "export_chat": "Export chat",
    "without_media": "Without media",
    "files": "Files",
    "downloads": "Downloads",
    "drive": "Drive",
    "gmail": "Gmail",
}

# Timeouts
LAUNCH_WAIT = 3
UI_WAIT = 1
LONG_WAIT = 2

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
    """Dumps the current UI XML and returns as a UTF-8 string."""
    adb_shell("uiautomator dump /sdcard/window_dump.xml", check=False)
    adb("pull /sdcard/window_dump.xml .", check=False)

    # Force UTF-8 decode (uiautomator dumps UTF-8)
    with open("window_dump.xml", "rb") as f:
        raw = f.read()
    try:
        data = raw.decode("utf-8")
    except UnicodeDecodeError:
        data = raw.decode("latin-1")
    return data


def clean_time_string(time_str: str) -> str:
    if not time_str:
        return ""

    try:
        time_str = time_str.encode("latin-1").decode("utf-8")
    except Exception:
        pass

    time_str = unicodedata.normalize("NFKC", time_str)
    time_str = re.sub(r"[\u200f\u202f\u200e\u00a0]", " ", time_str)
    time_str = re.sub(r"\s+", " ", time_str)
    return time_str.strip()
def safe_filename(name: str) -> str:
    """Return a Windows-safe filename from contact name."""
    return re.sub(r'[<>:"/\\|?*]+', "_", name)

def find_bounds_by_text(xml_text, text, contains=False):
    """Parse UI XML and find node bounds of exact or contains text match."""
    try:
        tree = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    for node in tree.iter():
        node_text = node.attrib.get("text", "") or node.attrib.get("content-desc", "")
        match = (text.lower() in node_text.lower()) if contains else (node_text.strip() == text)
        if match:
            b = node.attrib.get("bounds")
            if b:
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
    return False

def screenshot(path="screen.png"):
    adb(f"shell screencap -p /sdcard/screen.png", check=False)
    adb(f"pull /sdcard/screen.png \"{path}\"", check=False)

def launch_whatsapp():
    print("[*] Launching WhatsApp…")
    adb_shell("monkey -p com.whatsapp -c android.intent.category.LAUNCHER 1", check=False)
    time.sleep(LAUNCH_WAIT)
    print("[✓] WhatsApp launched.")

def normalize_input(name):
    """
    Normalize input by removing spaces, parentheses, and plus signs.
    This provides a clean input for searching in WhatsApp.
    """
    # Remove all spaces, parentheses, and the plus sign
    return name.replace("(", "").replace(")", "").replace("+", "").replace("-", "").strip()

def open_chat_by_name(name):
    """Find a chat card by visible text and tap it."""
    print(f"[*] Opening chat: {name}")
    
    # Normalize name by removing specified symbols
    normalized_input = normalize_input(name)
    log(f"[Debug] Searching for contact: '{normalized_input}'")

    # Directly inputting normalized name
    adb_key(84)  # KEYCODE_SEARCH
    time.sleep(UI_WAIT)

    # Input normalized contact name
    adb_text(normalized_input) 
    time.sleep(UI_WAIT + 1)

    # Attempt to tap on the contact by the normalized name
    if tap_by_text(name, contains=False, retries=5):
        print("[✓] Chat opened.")
        return True

    screenshot("failed_open_chat.png")
    raise RuntimeError("Could not open the requested chat.")
def get_all_contacts():
    """Get WhatsApp chat names from today's chats (with AM/PM time)."""
    print("[*] Retrieving chat contacts…")
    xml = uiautomator_dump()
    with open('window_dump.xml', 'w', encoding='utf-8') as xml_file:
        xml_file.write(xml)

    contacts = []
    try:
        tree = ET.fromstring(xml)

        for header in tree.iter():
            if header.attrib.get("resource-id", "").endswith("conversations_row_header"):
                contact_name = None
                chat_time = None

                # Look through children
                for child in header.iter():
                    rid = child.attrib.get("resource-id", "")
                    text = child.attrib.get("text", "").strip()

                    if rid.endswith("conversations_row_contact_name"):
                        contact_name = text
                    elif rid.endswith("conversations_row_date"):
                        chat_time = text

                # Debugging
                print(f"[DEBUG] Found -> Name: {contact_name}, Time: {chat_time}")

                # Match today's AM/PM time
                if chat_time and re.match(r'^\d{1,2}:\d{2}\s*[AP]M$', chat_time.replace("\u202f", " ")):
                    if contact_name:
                        contacts.append(contact_name)

    except ET.ParseError:
        print("Failed to parse the UI dump.")
    
    print(f"\n[✓] Found {len(contacts)} chats from today.")
    print(f"[DEBUG] Contacts collected: {contacts}")
    return contacts



def adb_swipe(x1, y1, x2, y2, duration=300):
    """Perform swipe gesture using adb."""
    cmd = f"{ADB_PATH} shell input swipe {x1} {y1} {x2} {y2} {duration}"
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def get_full_list_contacts():
    """Get WhatsApp chat names from today's chats (with AM/PM time)."""
    print("[*] Retrieving chat contacts…")

    contacts = set()
    seen_count = 0

    while True:
        # Dump UI XML
        xml = uiautomator_dump()

        try:
            tree = ET.fromstring(xml)
            for header in tree.iter():
                # Look for the full chat row
                if header.attrib.get("resource-id", "").endswith("conversations_row_header"):
                    contact_name = None
                    chat_time = None

                    # Scan child nodes
                    for child in header.iter():
                        rid = child.attrib.get("resource-id", "")
                        text = child.attrib.get("text", "").strip()

                        if rid.endswith("conversations_row_contact_name"):
                            contact_name = text
                        elif rid.endswith("conversations_row_date"):
                            chat_time = text

                    # Debug output for each chat row
                    print(f"[DEBUG] Name: {contact_name}, Time: {chat_time}")

                    # Match only today's AM/PM time format
                    if chat_time and re.match(r'^\d{1,2}:\d{2}\s*[AP]M$', chat_time.replace("\u202f", " ")):
                        if contact_name:
                            contacts.add(contact_name)

        except ET.ParseError as e:
            print("Failed to parse the UI dump.")
            with open("error_log.txt", "a", encoding='utf-8') as log_file:
                log_file.write(f"XML Parse Error: {e}\n")
            break  # Stop on parsing error

        # Check if new contacts were added
        if len(contacts) == seen_count:
            break  # Exit loop if no new contacts found

        seen_count = len(contacts)

        # Scroll down to load more chats
        adb_swipe(400, 800, 400, 300, duration=300)  # Adjust coords
        time.sleep(1)  # Allow UI to refresh

    print(f"\n[✓] Found {len(contacts)} chats from today.")
    return list(contacts)


def log(message):
    """Log message to both console and a debug file."""
    print(message)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(message + "\n")
        
def export_chat_without_media(contact):
    """Export all today's chat messages for a contact."""
    log(f"[*] Exporting chat for: {contact}")
    
    try:
        open_chat_by_name(contact)  # your function to open chat
        log(f"[OK] Chat opened for: {contact}")
    except Exception as e:
        log(f"[ERROR] Failed to open chat for {contact}: {e}")
        traceback.print_exc(file=open(LOG_FILE, "a"))
        return

    all_messages = []
    safe_contact_name = re.sub(r'[<>:\"/\\|?*]+', "_", contact)

    # --- Phase 0: Check first screen for Today divider ---
    xml = uiautomator_dump()
    tree = ET.fromstring(xml)
    dividers = tree.findall(".//node[@resource-id='com.whatsapp:id/conversation_row_date_divider']")
    log(f"[Debug] Found {len(dividers)} dividers on first screen.")

    if dividers:
        first_divider_text = dividers[-1].attrib.get("text", "").strip()
        log(f"[Debug] First divider on screen: '{first_divider_text}'")
        if first_divider_text != "Today":
            log(f"[✖] First divider is not 'Today'. No chat today for {contact}. Skipping.")
            return
        else:
            log("[Debug] 'Today' divider found on first screen. Proceeding to collect messages.")
    else:
        log("[Debug] No dividers on first screen. Will scroll up to search for Today divider.")

    # --- Phase 1: Scroll UP to find Today divider (if not found on first screen) ---
    seen_xml = xml
    today_found = False
    if not dividers or first_divider_text != "Today":
        while not today_found:
            adb_swipe(400, 300, 400, 800, duration=300)
            log("[Debug] Scrolled up to search for Today divider...")
            xml = uiautomator_dump()
            if xml == seen_xml:
                log("[Debug] XML identical to previous. Could not find Today divider. Skipping chat.")
                return
            seen_xml = xml

            tree = ET.fromstring(xml)
            dividers = tree.findall(".//node[@resource-id='com.whatsapp:id/conversation_row_date_divider']")
            log(f"[Debug] Found {len(dividers)} dividers in view.")

            for d in dividers:
                text = d.attrib.get("text", "").strip()
                bounds = d.attrib.get("bounds", "")
                log(f"[Debug] Divider found: '{text}', bounds: {bounds}")
                if text == "Today":
                    today_found = True
                    log("[Debug] Today divider found! Collecting this screen's messages.")
                    break
                elif text != "Today":
                    log(f"[✖] Found divider '{text}' before 'Today'. No chat today. Skipping contact.")
                    return

    # --- Phase 2: Collect messages starting from current screen ---
    log("[Phase 2] Collecting messages from Today onwards...")
    at_bottom = False
    seen_xml = None
    prev_count = 0

    while not at_bottom:
        xml = uiautomator_dump()
        if xml == seen_xml:
            log("[Debug] XML identical to previous. Reached bottom of chat.")
            break
        seen_xml = xml

        tree = ET.fromstring(xml)
        rows = tree.findall(".//node[@resource-id='com.whatsapp:id/conversation_text_row']") + \
               tree.findall(".//node[@resource-id='com.whatsapp:id/conversation_row_message']")
        log(f"[Debug] Found {len(rows)} message rows in view.")

        for idx, row in enumerate(rows):
            log(f"[Debug] Processing row {idx+1}/{len(rows)}")
            # Message text
            text_node = row.find(".//node[@resource-id='com.whatsapp:id/message_text']")
            if text_node is None:
                text_node = row.find(".//node[@resource-id='com.whatsapp:id/message_text_view']")

            # Message time
            date_node = row.find(".//node[@resource-id='com.whatsapp:id/date']")
            if date_node is None:
                date_node = row.find(".//node[@resource-id='com.whatsapp:id/message_time']")

            msg_text = text_node.attrib.get("text", "").strip() if text_node is not None else None
            msg_time = date_node.attrib.get("text", "").strip().replace("\u202f", " ").replace("\u200f", "") if date_node is not None else None

            # Determine sent/received based on X coordinate
            bounds = row.attrib.get("bounds", "")
            direction = "received"
            if bounds:
                try:
                    x_left = int(bounds.split('[')[1].split(',')[0])
                    if x_left > 250:  # adjust threshold per device
                        direction = "sent"
                except Exception as e:
                    log(f"[Warning] Failed to parse bounds '{bounds}': {e}")

            log(f"[Debug] Row bounds: {bounds}")
            log(f"[Debug] Message text: {msg_text}")
            log(f"[Debug] Message time: {msg_time}")
            log(f"[Debug] Direction: {direction}")

            if msg_text and msg_time:
                try:
                    datetime.strptime(msg_time, "%I:%M %p")  # validate time
                    formatted = f"[{msg_time}] ({direction}) {msg_text}"
                    if formatted not in all_messages:
                        all_messages.append(formatted)
                        log(f"[Collected] {formatted}")
                except Exception as e:
                    log(f"[Warning] Failed parsing time '{msg_time}': {e}")

        # Scroll down to load more messages
        log("[Debug] Scrolling down to load more messages...")
        if len(all_messages) == prev_count:
            log("[Debug] No new messages after scroll. Reached bottom.")
            at_bottom = True
        prev_count = len(all_messages)
        adb_swipe(400, 800, 400, 300, duration=300)

    # --- Save chat to file ---
    os.makedirs(LOCAL_SAVE_DIR, exist_ok=True)
    chat_file_path = os.path.join(LOCAL_SAVE_DIR, f"{safe_contact_name}_chat_history.txt")
    try:
        with open(chat_file_path, "w", encoding="utf-8") as f:
            for msg in all_messages:
                f.write(f"{msg}\n")
        log(f"[✓] Saved chat history to {chat_file_path}")
    except Exception as e:
        log(f"[ERROR] Failed to save chat: {e}")



def choose_save_target_and_confirm():
    """Choose an on-device target so the file lands in /sdcard/Download/…"""
    print("[*] Choosing save target…")
    

    if tap_by_text(TEXTS["drive"], contains=True, retries=4):
        time.sleep(LONG_WAIT)
        print("[!] Now in Drive to save chat export.")
        if not tap_by_text("Save", contains=False, retries=5):  # Tap the Save button
            screenshot("failed_save_button_drive.png")
            raise RuntimeError("Could not find 'Save' button in Google Drive.")
        print("[✓] Save action initiated in Drive.")
        return "drive"


    screenshot("failed_share_target.png")
    raise RuntimeError("Could not select a share target (Files/Downloads/Drive/Gmail). Adjust TEXTS or install Files.")

def find_latest_export_path():
    """Find the latest exported chat file under /sdcard/Download."""
    rc, out, err = adb_shell("ls -t /sdcard/Download/*.txt", check=False)
    if rc != 0 or not out.strip():
        return None
    
    candidates = [x.strip() for x in out.splitlines() if x.strip().endswith(".txt")]
    for remote in candidates:
        if "WhatsApp Chat" in remote or "WhatsApp" in remote or "Chat" in remote:
            return remote
    return candidates[0] if candidates else None

def pull_export(local_dir):
    Path(local_dir).mkdir(parents=True, exist_ok=True)
    remote = find_latest_export_path()
    if not remote:
        screenshot("failed_no_export_found.png")
        raise RuntimeError("No exported .txt found in /sdcard/Download. The share step may have failed.")
    
    base = os.path.basename(remote)
    safe_base = re.sub(r'[<>:"/\\|?*]+', "_", base)
    local_path = str(Path(local_dir) / safe_base)
    print(f"[*] Pulling export: {remote} -> {local_path}")
    
    rc, out, err = adb(f"pull \"{remote}\" \"{local_path}\"", check=False)
    if "1 file pulled" not in (out + err):
        screenshot("failed_pull.png")
        raise RuntimeError(f"ADB pull failed.\nOut: {out}\nErr: {err}")
    
    print(f"[✓] Export saved to: {local_path}")
    return local_path

def close_whatsapp():
    """Close the WhatsApp application."""
    print("[*] Closing WhatsApp…")
    time.sleep(4)
    adb_shell("am force-stop com.whatsapp", check=False)
    time.sleep(LAUNCH_WAIT)  # Wait for the app to fully close
    print("[✓] WhatsApp closed.")

def launch_ld_player():
    """Launch LDPlayer application."""
    print("[*] Launching LDPlayer...")
    ldplayer_path = r"D:\E-Driver\Tool\LDPlayer-1\LDPlayer\dnplayer.exe"  # Adjust path as necessary
    subprocess.Popen(ldplayer_path)
    time.sleep(40)  # Wait for LDPlayer to start completely
    print("[✓] LDPlayer launched.")
    
def main():
    # launch_ld_player()
    connect_device()
    launch_whatsapp()
    
    contacts = get_full_list_contacts()  # Get all contacts
    for contact in contacts:
        export_chat_without_media(contact)
        close_whatsapp()
        time.sleep(2)  # Optional wait before restarting
        
        # Relaunch WhatsApp for the next contact
        launch_whatsapp()
if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("\n[ERROR]", e)
        print("A debug screenshot (if taken) will be in the current folder.")
        
        
    