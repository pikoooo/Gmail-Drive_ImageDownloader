import os
import re
import base64
import pickle
import datetime
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# ===== CONFIG =====
DAYS_BACK = 4  # Number of days back to check emails
SENDERS = ["design.gbgraphics@gmail.com", "smartsgraphics51@gmail.com", "gbdesigner364@gmail.com"] # Multiple senders
RECIPIENTS = ["gagandeepctp20@gmail.com", "ipsjlpl@gmail.com", "kansal.ctpmohali@gmail.com", "chdplate@gmail.com"]  # Multiple recipients
SAVE_DIR = "downloaded_images"
STATE_FILE = "downloaded_ids.pkl"  # Store processed message IDs
SCOPES = [
    'https://www.googleapis.com/auth/gmail.readonly',
    'https://www.googleapis.com/auth/drive.readonly'
]

# ===== AUTH =====
def authenticate_services():
    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)
        with open("token.json", "w") as token:
            token.write(creds.to_json())
    gmail_service = build("gmail", "v1", credentials=creds)
    drive_service = build("drive", "v3", credentials=creds)
    return gmail_service, drive_service

# ===== FILE NAME HANDLER =====
def unique_filename(directory, filename):
    base, ext = os.path.splitext(filename)
    counter = 1
    new_filename = filename
    while os.path.exists(os.path.join(directory, new_filename)):
        new_filename = f"{base}_{counter}{ext}"
        counter += 1
    return new_filename

# ===== DOWNLOAD ATTACHMENTS =====
def download_gmail_attachments(gmail_service, message_id):
    msg = gmail_service.users().messages().get(userId="me", id=message_id).execute()
    for part in msg.get("payload", {}).get("parts", []):
        if part.get("filename") and part.get("filename").lower().endswith((".jpg", ".jpeg")):
            att_id = part["body"]["attachmentId"]
            att = gmail_service.users().messages().attachments().get(userId="me", messageId=message_id, id=att_id).execute()
            data = base64.urlsafe_b64decode(att["data"])
            if not os.path.exists(SAVE_DIR):
                os.makedirs(SAVE_DIR)
            filename = unique_filename(SAVE_DIR, part["filename"])
            with open(os.path.join(SAVE_DIR, filename), "wb") as f:
                f.write(data)
            print(f"📥 Downloaded Gmail attachment: {filename}")

# ===== DOWNLOAD DRIVE FILE =====
def download_drive_file(drive_service, file_id, file_name):
    request = drive_service.files().get(fileId=file_id, fields="name,mimeType").execute()
    mime_type = request.get("mimeType", "")
    if mime_type in ["image/jpeg"]:
        if not os.path.exists(SAVE_DIR):
            os.makedirs(SAVE_DIR)
        filename = unique_filename(SAVE_DIR, file_name)
        file_data = drive_service.files().get_media(fileId=file_id).execute()
        with open(os.path.join(SAVE_DIR, filename), "wb") as f:
            f.write(file_data)
        print(f"📥 Downloaded Drive image: {filename}")

# ===== EXTRACT DRIVE LINKS =====
def extract_drive_links(gmail_service, drive_service, message_id):
    msg = gmail_service.users().messages().get(userId="me", id=message_id, format="full").execute()
    payload = msg.get("payload", {})
    body_data = ""
    if "data" in payload.get("body", {}):
        body_data = base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", errors="ignore")
    else:
        for part in payload.get("parts", []):
            if part.get("mimeType") == "text/html" and "data" in part.get("body", {}):
                body_data = base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", errors="ignore")
                break

    drive_links = re.findall(r"https://drive\.google\.com/file/d/([a-zA-Z0-9_-]+)", body_data)
    for file_id in drive_links:
        try:
            file_meta = drive_service.files().get(fileId=file_id, fields="name,mimeType").execute()
            if file_meta["mimeType"] == "image/jpeg":
                download_drive_file(drive_service, file_id, file_meta["name"])
        except HttpError as e:
            print(f"⚠️ Could not access Drive file: {e}")

# ===== LOAD/SAVE STATE =====
def load_processed_ids():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "rb") as f:
            return pickle.load(f)
    return set()

def save_processed_ids(processed_ids):
    with open(STATE_FILE, "wb") as f:
        pickle.dump(processed_ids, f)

# ===== MAIN =====
if __name__ == "__main__":
    gmail_service, drive_service = authenticate_services()
    date_after = (datetime.datetime.utcnow() - datetime.timedelta(days=DAYS_BACK)).strftime("%Y/%m/%d")
    query_parts = [f"after:{date_after}"]
    if SENDERS:
        query_parts.append("(" + " OR ".join([f"from:{s}" for s in SENDERS]) + ")")
    if RECIPIENTS:
        query_parts.append("(" + " OR ".join([f"to:{r}" for r in RECIPIENTS]) + ")")
    query = " ".join(query_parts)

    processed_ids = load_processed_ids()

    results = gmail_service.users().messages().list(userId="me", q=query).execute()
    messages = results.get("messages", [])
    print(f"📬 Found {len(messages)} matching emails.")

    for msg in messages:
        if msg["id"] in processed_ids:
            print(f"⏩ Skipping already processed email: {msg['id']}")
            continue
        download_gmail_attachments(gmail_service, msg["id"])
        extract_drive_links(gmail_service, drive_service, msg["id"])
        processed_ids.add(msg["id"])

    save_processed_ids(processed_ids)

