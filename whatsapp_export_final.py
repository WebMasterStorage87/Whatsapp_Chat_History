import os
import re
import time
import subprocess
from pathlib import Path
from xml.etree import ElementTree as ET
import xml.etree.ElementTree as ET

# ---------------- CONFIG ----------------
ADB_PATH = r"D:\E-Driver\Tool\LDPlayer-1\LDPlayer\adb.exe"  # Path to adb
ADB_HOST = "127.0.0.1"
ADB_PORT = 5555
LOCAL_SAVE_DIR = r"C:\whatsapp_exports"  # Where to save pulled .txt on PC
CONTACTS_STATUS_FILE = 'contact_export_status.txt'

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


def save_contacts_status(contacts):
    if Path(CONTACTS_STATUS_FILE).exists():
        print("Status file already exists. Skipping save.")
        return
    with open(CONTACTS_STATUS_FILE, 'w') as f:
        for contact in contacts:
            f.write(f'{contact}, exported: False\n')

def update_export_status(contact):
    lines = []
    try:
        with open(CONTACTS_STATUS_FILE, 'r') as f:
            lines = f.readlines()
    except FileNotFoundError:
        pass  # If the file does not exist, just return

    with open(CONTACTS_STATUS_FILE, 'w') as f:
        for line in lines:
            if contact in line:
                f.write(f'{contact}, exported: True\n')  # Update the line for the exported contact
            else:
                f.write(line)  # Keep other lines unchanged
                
def check_exported_status(contact):
    try:
        with open(CONTACTS_STATUS_FILE, 'r') as f:
            for line in f:
                if contact in line:
                    return 'exported: True' in line
    except FileNotFoundError:
        return False
    return False  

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
    adb_shell("uiautomator dump /sdcard/window_dump.xml", check=False)
    adb("pull /sdcard/window_dump.xml .", check=False)
    with open("window_dump.xml", "r") as f:
        data = f.read()
    return data

def find_bounds_by_text(xml_text, text, contains=False):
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
    
    return name.replace("(", "").replace(")", "").replace("+", "").replace("-", "").strip()

def open_chat_by_name(name):
    """Find a chat card by visible text and tap it."""
    print(f"[*] Opening chat: {name}")
    normalized_input = normalize_input(name)
    adb_key(84)  # KEYCODE_SEARCH
    time.sleep(UI_WAIT)
    adb_text(normalized_input) 
    time.sleep(UI_WAIT + 1)
    if tap_by_text(name, contains=False, retries=5):
        print("[✓] Chat opened.")
        return True
    screenshot("failed_open_chat.png")
    raise RuntimeError("Could not open the requested chat.")

def get_all_contacts():
    print("[*] Retrieving chat contacts…")
    xml = uiautomator_dump()

    contacts = []
    try:
        tree = ET.fromstring(xml)
        for node in tree.iter():
            node_text = node.attrib.get("text", "").strip()
            res_id = node.attrib.get("resource-id", "")
            if res_id.endswith("conversations_row_contact_name") and node_text:
                contacts.append(node_text)
    except ET.ParseError:
        print("Failed to parse the UI dump.")
    print(f"[✓] Found {len(contacts)} chats in history.")
    return contacts

def adb_swipe(x1, y1, x2, y2, duration=300):
    cmd = f"{ADB_PATH} shell input swipe {x1} {y1} {x2} {y2} {duration}"
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def get_full_chat_list():
    print("[*] Retrieving chat contacts…")
    contacts = set()
    seen_count = 0
    while True:
        xml = uiautomator_dump()
        try:
            tree = ET.fromstring(xml)
            for node in tree.iter():
                node_text = node.attrib.get("text", "").strip()
                res_id = node.attrib.get("resource-id", "")
                if res_id.endswith("conversations_row_contact_name") and node_text:
                    contacts.add(node_text)
        except ET.ParseError as e:
            print("Failed to parse the UI dump.")
            with open("error_log.txt", "a") as log_file:
                log_file.write(f"XML Parse Error: {e}\n")
            break  # Break out of the loop on parsing error
        if len(contacts) == seen_count:
            break  # Exit if no new contacts are found
        seen_count = len(contacts)
        adb_swipe(400, 800, 400, 300, duration=300)  # Adjust x1, y1, x2, y2 as necessary
        time.sleep(1)  # Wait for the UI to load
    print(f"[✓] Found {len(contacts)} unique chats in history.")
    return list(contacts)

def export_chat_without_media(contact):
    print(f"[*] Exporting chat for: {contact}")
    
    if check_exported_status(contact):
        print(f"[SKIP] Chat for {contact} has already been exported.")
        return
    
    try:
        open_chat_by_name(contact)
    except Exception as e:
        with open("error_log.txt", "a") as log_file:
            log_file.write(f"Error opening chat for {contact}: {e}\n")
        return  # Skip to the next contact
    try:
        print("[*] Exporting chat (without media)…")
        adb_key(82)  # Open menu
        time.sleep(UI_WAIT)
        
        if not tap_by_text(TEXTS["more"], contains=False, retries=4):
            pass  # Proceed if "More" is not found

        if not tap_by_text(TEXTS["export_chat"], contains=False, retries=6):
            adb_key(82)
            time.sleep(UI_WAIT)
            if not tap_by_text(TEXTS["export_chat"], contains=True, retries=6):
                screenshot("failed_export_menu.png")
                raise RuntimeError("Could not find 'Export chat' menu.")

        if not tap_by_text(TEXTS["without_media"], contains=False, retries=6):
            print("[!] 'Without media' option not found, trying to find and select Drive...")
            if tap_by_text(TEXTS["drive"], contains=False, retries=4):
                time.sleep(LONG_WAIT)
                print("[!] Now in Drive to save chat export.")
                if not tap_by_text("Save", contains=False, retries=5):
                    screenshot("failed_save_button_drive.png")
                    raise RuntimeError("Could not find 'Save' button in Google Drive.")
                print("[✓] Save action initiated in Drive.")
                update_export_status(contact)
                return
            else:
                print("[!] Drive option not found. Logging error and continuing...")
                with open("error_log.txt", "a") as log_file:
                    log_file.write(f"Error exporting chat for {contact}: Neither 'Without media' nor 'Drive' found.\n")
                return  # Skip to the next contact

        time.sleep(LONG_WAIT)
        print("[✓] Export initiated; choosing save target…")
        choose_save_target_and_confirm() 
       

        
    except Exception as e:
        with open("error_log.txt", "a") as log_file:
            log_file.write(f"Error exporting chat for {contact}: {e}\n")


    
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
    print("[*] Closing WhatsApp…")
    time.sleep(10)
    adb_shell("am force-stop com.whatsapp", check=False)
    time.sleep(LAUNCH_WAIT)  
    print("[✓] WhatsApp closed.")
    
def launch_ld_player():
    print("[*] Launching LDPlayer...")
    ldplayer_path = r"D:\E-Driver\Tool\LDPlayer-1\LDPlayer\dnplayer.exe" 
    subprocess.Popen(ldplayer_path)
    time.sleep(40)  
    print("[✓] LDPlayer launched.")
    
def main():
    launch_ld_player()
    connect_device()
    launch_whatsapp()
    
    contacts = get_full_chat_list()  
    save_contacts_status(contacts) 
    for contact in contacts:
        export_chat_without_media(contact)  
        close_whatsapp()
        time.sleep(2)  
        launch_whatsapp()
        
if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("\n[ERROR]", e)
        print("A debug screenshot (if taken) will be in the current folder.")