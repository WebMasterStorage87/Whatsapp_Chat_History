import os
import time
import re
from pywinauto.application import Application
from pywinauto import findwindows

# 🔹 Start WhatsApp Desktop
print("🔹 Starting WhatsApp Desktop...")
os.system('start shell:AppsFolder\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App')
time.sleep(5)  # wait for WhatsApp to open

# 🔹 Find WhatsApp window
print("🔹 Looking for WhatsApp window...")
windows = findwindows.find_elements(title_re=".*WhatsApp.*", visible_only=True)
print(f"Found {len(windows)} window(s) matching WhatsApp.")

if not windows:
    raise Exception("No WhatsApp window found. Please open WhatsApp first.")

# 🔹 Connect to WhatsApp window
print("🔹 Connecting to WhatsApp window...")
app = Application(backend="uia").connect(handle=windows[0].handle)
win = app.window(handle=windows[0].handle)
print("✅ Connected to WhatsApp window.")

# 🔹 Find the main chat list
print("🔹 Trying to find chat list...")
chat_list = win.child_window(control_type="List", found_index=0)
print("✅ Chat list found.")

contacts = []
seen = set()

# 🔹 Iterate over chat items
print("🔹 Iterating over chat list items...")
for i, item in enumerate(chat_list.descendants(control_type="ListItem")):
    print(f"Item {i}: Checking...")
    try:
        # Get all text elements in the ListItem
        texts = [c.window_text().replace('\u200e','').strip() for c in item.descendants(control_type="Text")]
        print(f"  Texts found: {texts}")

        # Clean texts: remove unwanted Unicode characters
        texts = [re.sub(r'[^\w\s:APMapm/-]', '', t) for t in texts]

        # Heuristic: find first text containing AM/PM
        name = None
        timestamp = None
        for idx, t in enumerate(texts):
            if re.search(r'\b\d{1,2}:\d{2}\s?(AM|PM)\b', t):
                timestamp = t
                # Pick previous text as name if available
                if idx > 0:
                    name = texts[idx-1].strip()
                break

        if name and timestamp:
            contact_str = f"{name} | {timestamp}"
            if contact_str not in seen:
                contacts.append(contact_str)
                seen.add(contact_str)
                print(f"  ✅ Saved: {contact_str}")
            else:
                print(f"  ⚠️ Duplicate skipped: {contact_str}")
        else:
            print(f"  ⚠️ Skipped (no valid AM/PM timestamp)")

    except Exception as e:
        print(f"  ⚠️ Could not parse item: {e}")

# 🔹 Save to file
print(f"🔹 Total contacts extracted: {len(contacts)}")
with open("contacts_list.txt", "w", encoding="utf-8") as f:
    for line in contacts:
        f.write(line + "\n")

print("✅ Done! Saved to contacts_list.txt")
