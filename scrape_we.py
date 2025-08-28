from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import time
import csv
from datetime import datetime
from selenium.webdriver.common.action_chains import ActionChains

chrome_driver_path = r"chromedriver-win64\chromedriver.exe"

options = webdriver.ChromeOptions()
options.add_argument("--user-data-dir=C:/Users/YourUserName/AppData/Local/Google/Chrome/User Data")
driver = webdriver.Chrome(service=Service(chrome_driver_path), options=options)
driver.maximize_window()

driver.get("https://web.whatsapp.com/")
print("🔹 WhatsApp Web opened. Scan QR code if not already logged in.")
time.sleep(15)

# Logger file
log_file = open("whatsapp_error_log.txt", "a", encoding="utf-8")

# Get today's date
# Get today's date (Windows-compatible)
today_str = datetime.now().strftime("%#m/%#d/%Y")  # e.g., 8/25/2025

# Load all contacts
try:
    scrollable_div_class = "x1y332i5 x1n2onr6 x6ikm8r x10wlt62 xjwt4uw"
    contact_list_div = driver.find_element(By.CLASS_NAME, scrollable_div_class.split()[0])
    for _ in range(5):
        driver.execute_script("arguments[0].scrollTop = arguments[0].scrollHeight", contact_list_div)
        time.sleep(1)
    contact_divs = driver.find_elements(By.XPATH, '//div[contains(@class,"x10l6tqk xh8yej3 x1g42fcv")]')
    print(f"✅ Found {len(contact_divs)} contacts in panel.")
except Exception as e:
    print("❌ Failed to load contacts:", e)
    log_file.write(f"Failed to load contacts: {e}\n")
    driver.quit()
    exit()

contacts_today = []
for contact in contact_divs:
    try:
        name_span = contact.find_element(By.XPATH, './/span[contains(@class,"x1iyjqo2")]')
        name = name_span.get_attribute("title").strip()
        time_div = contact.find_element(By.XPATH, './/div[contains(@class,"_ak8i")]')
        message_time = time_div.text.strip()
        if "AM" in message_time or "PM" in message_time:
            contacts_today.append(name)
    except Exception as e:
        print(f"⚠ Could not process a contact: {e}")
        log_file.write(f"Could not process a contact: {e}\n")
        continue

print(f"Found {len(contacts_today)} contacts with today’s messages.")

csv_file = open("whatsapp_today_messages.csv", "w", newline="", encoding="utf-8")
csv_writer = csv.writer(csv_file)
csv_writer.writerow(["Contact", "Sender", "Message", "Time", "Direction"])

def scroll_to_element(element, container):
    # Get the Y offset of the element and scroll container
    y_position = driver.execute_script("""
        const elem = arguments[0];
        const container = arguments[1];
        return elem.offsetTop - container.offsetTop;
    """, element, container)

    # Scroll container directly
    driver.execute_script("arguments[0].scrollTop = arguments[1];", container, y_position)
    time.sleep(1.5)  # Small delay

def scroll_element_into_view(element, scrollable_div):
    # Get element position relative to scroll container
    y_position = driver.execute_script("""
        const elem = arguments[0];
        const container = arguments[1];
        return elem.offsetTop - container.offsetTop;
    """, element, scrollable_div)

    # Scroll the container
    driver.execute_script("arguments[0].scrollTop = arguments[1];", scrollable_div, y_position)
    time.sleep(1.5)  # Allow time for DOM to update


def jump_to_today(driver, clicks=10):
    
    try:
        print("🔍 Clicking search button on top-right...")
        search_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, '//button[@title="Search…" or @aria-label="Search…"]'))
        )
        search_btn.click()
        time.sleep(1)

        print("📅 Clicking calendar button...")
        calendar_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, '//button[@aria-label="Jump to date"]'))
        )
        calendar_btn.click()
        time.sleep(1)

        # Today's date
        today = datetime.now()
        today_label = f"{today.strftime('%B')} {today.day}, {today.year}"
        print(f"📅 Selecting today: {today_label}")

        today_button = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, f'//button[.//abbr[@aria-label="{today_label}"]]'))
        )
        today_button.click()
        time.sleep(1)

        print("❌ Closing search/calendar modal...")
        close_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, '//div[@role="button" and @aria-label="Close"]'))
        )
        close_btn.click()
        time.sleep(2)

        # --- Manual scroll down ---
        try:
            print("🔍 Locating scroll container...")
            scroll_container = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.XPATH, '//div[contains(@class,"x10l6tqk x13vifvy x1o0tod xupqr0c x9f619 x78zum5 xdt5ytf xh8yej3 x5yr21d x6ikm8r x1rife3k xjbqb8w x1ewm37j")]'))
            )

            actions = ActionChains(driver)
            actions.move_to_element(scroll_container).click().perform()  # Focus
            for _ in range(10):  # scroll 50 times
                actions.send_keys(Keys.PAGE_DOWN).perform()
                time.sleep(0.5)

        except Exception as e:
            print(f"⚠ Failed manual scroll: {e}")
            return False


    except Exception as e:
        print(f"⚠ Failed to jump to today: {e}")
        return False




def extract_messages(contact_name):
    try:
        print(f"🔎 Starting extraction for contact: {contact_name}")
        log_file.write(f"--- Extracting messages for {contact_name} ---\n")

        # --- Step 1: Open chat via search box ---
        for attempt in range(2):
            try:
                print("⌛ Waiting for search box...")
                search_box = WebDriverWait(driver, 5).until(
                    EC.presence_of_element_located((By.XPATH, '//*[@id="side"]/div[1]/div/div[2]/div/div/div[1]/p'))
                )
                print("✅ Search box found")

                # Clear and type contact name
                search_box.click()
                search_box.send_keys(Keys.CONTROL, "a")
                search_box.send_keys(Keys.BACKSPACE)
                print(f"⌨ Typing contact name: {contact_name}")
                search_box.send_keys(contact_name)
                time.sleep(1)
                search_box.send_keys(Keys.ENTER)
                time.sleep(2)
                print(f"✅ Opened chat with {contact_name}")
                time.sleep(2)

                try:
                    print("✖ Clicking 'Cancel search' button...")
                    cancel_button = WebDriverWait(driver, 3).until(
                        EC.element_to_be_clickable((By.XPATH, '//button[@aria-label="Cancel search"]'))
                    )
                    cancel_button.click()
                    print("✅ 'Cancel search' button clicked")
                except Exception as e:
                    print(f"⚠ Could not click 'Cancel search' button: {e}")
                    log_file.write(f"{contact_name} - Cancel search button failed: {e}\n")
                time.sleep(3)
                break
            except Exception as e:
                print(f"⚠ Attempt {attempt+1}: Could not open chat for {contact_name}: {e}")
                log_file.write(f"{contact_name} - Search failed on attempt {attempt+1}: {e}\n")
                if attempt == 1:
                    return

        # --- Step 2: Jump to today's messages via calendar ---
        print("🔄 Jumping to today's messages via calendar...")
        if not jump_to_today(driver):
            print(f"⚠ Could not jump to today's date in chat {contact_name}")
            log_file.write(f"{contact_name} - Could not jump to today\n")
        else:
            print("✅ Jumped to today's messages")

        # --- Step 3: Collect messages ---
        print("🔍 Locating messages...")
        messages = driver.find_elements(By.XPATH, '//div[@data-pre-plain-text]')
        print(f"✅ Found {len(messages)} messages in {contact_name}")

        # --- Step 4: Loop through messages ---
        for idx, msg in enumerate(messages, start=1):
            try:
                print(f"➡ Processing message {idx}/{len(messages)}")
                parent = msg.find_element(By.XPATH, './ancestor::div[contains(@class,"message-in") or contains(@class,"message-out")]')
                direction = "Out" if "message-out" in parent.get_attribute("class") else "In"

                data_pre = msg.get_attribute("data-pre-plain-text")
                if data_pre:
                    time_part = data_pre.split(']')[0].replace('[', '').strip()
                    sender = data_pre.split(']')[1].replace(':', '').strip()
                else:
                    time_part = ""
                    sender = ""

                print(f"   🕒 Time: {time_part}, 👤 Sender: {sender}, 📤 Direction: {direction}")

                if today_str not in time_part:
                    print("   ⏩ Skipping (not today)")
                    continue

                try:
                    message_text = msg.find_element(By.XPATH, './/span[contains(@class,"selectable-text")]').text.strip()
                except:
                    message_text = ""

                print(f"   💬 Message: {message_text}")
                csv_writer.writerow([contact_name, sender, message_text, time_part, direction])
                csv_file.flush()

                print("   ✅ Message saved")

            except Exception as e:
                print(f"⚠ Could not extract a message in {contact_name}: {e}")
                log_file.write(f"{contact_name} - Could not extract a message: {e}\n")

    except Exception as e:
        print(f"❌ Failed to extract messages for {contact_name}: {e}")
        log_file.write(f"{contact_name} - Failed to extract messages: {e}\n")

for contact_name in contacts_today:
    print(f"🔹 Extracting messages for {contact_name}")
    try:
        extract_messages(contact_name)
    except Exception as e:
        print(f"❌ Skipping contact {contact_name} due to error: {e}")
        log_file.write(f"Skipping contact {contact_name}: {e}\n")
        continue

csv_file.close()
log_file.close()
print("✅ All messages saved to whatsapp_today_messages.csv")
