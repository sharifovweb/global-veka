import os
import telebot
import io
import re
import requests
from telebot import types
from datetime import datetime
from pypdf import PdfReader, PdfWriter
from dotenv import load_dotenv
from flask import Flask
from threading import Thread

# Import custom modules
from analiz_cite import get_article_data
from generate_certificate_func import generate_page_v1
from myfunc import process_issue_full, create_excel_report, merge_article_pdfs, archive_files

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHANNEL_ID = os.getenv("CHANNEL_ID")
JOURNAL_NAME = os.getenv("JOURNAL_NAME", "Scientific Exploration")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "@ShohbozAbdurahmonov")
PHONE_NUMBER = os.getenv("PHONE_NUMBER", "+998916654737")
TEMPLATE_PATH = os.getenv("TEMPLATE_PATH", "template/certificate_template.pdf")

bot = telebot.TeleBot(BOT_TOKEN, threaded=False)
user_states = {}
session = requests.Session()

def get_main_keyboard():
    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    markup.add("[Guide]", "[Journal Information]", "[Certificate for Article]", "[Certificates for Issue]", "[Reset]")
    return markup

@bot.message_handler(commands=['start'])
def handle_start(message):
    bot.send_message(message.chat.id, f"Welcome to {JOURNAL_NAME} Bot!", reply_markup=get_main_keyboard())

@bot.message_handler(func=lambda m: m.text == "[Reset]")
def handle_reset(message):
    folders = ["certificate", "excel", "File", "JSON_Files"]
    for folder in folders:
        if os.path.exists(folder):
            for f in os.listdir(folder):
                try: os.remove(os.path.join(folder, f))
                except: pass
    bot.send_message(message.chat.id, "All temporary files and JSON metadata have been cleared.")

@bot.message_handler(func=lambda m: m.text == "[Certificate for Article]")
def handle_cert_req(message):
    user_states[message.chat.id] = "WAIT_ARTICLE_LINK"
    bot.send_message(message.chat.id, "Please paste the Article URL:")

@bot.message_handler(func=lambda m: m.text == "[Journal Information]")
def handle_info_req(message):
    user_states[message.chat.id] = "WAIT_ISSUE_INFO_LINK"
    bot.send_message(message.chat.id, "Please paste the Issue URL (for Excel & Merged PDF):")

@bot.message_handler(func=lambda m: m.text == "[Certificates for Issue]")
def handle_issue_cert_req(message):
    user_states[message.chat.id] = "WAIT_ISSUE_CERT_LINK"
    bot.send_message(message.chat.id, "Please paste the Issue URL (for Bulk Certificates):")

def generate_merged_certificate(article_data, author_name):
    """Generates certificate using single page template"""
    template_reader = PdfReader(TEMPLATE_PATH)
    writer = PdfWriter()
    
    # Page 1 (The only page)
    p1 = generate_page_v1(article_data, author_name, template_reader.pages[0])
    writer.add_page(p1)
    
    os.makedirs("certificate", exist_ok=True)
    safe_author = re.sub(r'[\\\\/*?:\'\"<>|]', '', author_name[:30])
    output_path = os.path.join("certificate", f"{safe_author}.pdf")
    
    with open(output_path, "wb") as f:
        writer.write(f)
    return output_path

@bot.message_handler(func=lambda m: user_states.get(m.chat.id) == "WAIT_ARTICLE_LINK")
def process_article(message):
    url = message.text.strip()
    bot.send_message(message.chat.id, "Extracting metadata and generating certificates...")
    
    data = get_article_data(url)
    if not data:
        bot.send_message(message.chat.id, "Failed to parse article. Check the link.")
        return

    try:
        for author_name in data['authors']:
            # Use optimized generator
            merged_path = generate_merged_certificate(data, author_name)
            
            # Post 2 Caption format (Certificate)
            issue_link = f"<a href='{data['issue_url']}'>{data['issue']}</a>" if data['issue_url'] else data['issue']
            certificate_caption = (
                f"{issue_link}\n\n"
                f"📖 Maqolangizni sayt orqali tekshirib oling 👇👇👇\n"
                f"{data['url']}\n\n"
                f"❗ Siz ham shunday sertifikat egasi bo'lmoqchimisiz?\n\n"
                f"✅ Unda hoziroq biz bilan bog'laning!!!\n\n"
                f"💻 Murojaat uchun:\n{ADMIN_USERNAME}\n\n"
                f"📱 Ishonch telefoni:\n{PHONE_NUMBER}"
            )
            
            # Send to user (Private response)
            with open(merged_path, 'rb') as f:
                bot.send_document(message.chat.id, f, caption=certificate_caption, parse_mode="HTML", timeout=60)
                
            # Send to channel
            if CHANNEL_ID and "@" in str(CHANNEL_ID):
                # POST 1: Article Text Only
                if author_name == data['authors'][0]:
                    # Issue title itself becomes the link
                    issue_link = f"<a href='{data['issue_url']}'>{data['issue']}</a>" if data['issue_url'] else data['issue']
                    article_caption = (
                        f"<a href='{data['pdf_download_url']}'>Тема: {data['title']}</a>\n\n"
                        f"Авторы: {', '.join(data['authors'])}\n\n"
                        f"Ссылка на сайт:\n{data['url']}\n\n"
                        f"Ссылка на PDF:\n{data['pdf_view_url']}\n\n"
                        f"Дата публикации: {data['date']}\n\n"
                        f"Номер выпуска:\n{issue_link}"
                    )
                    try:
                        # Only send text, no PDF reply
                        bot.send_message(CHANNEL_ID, article_caption, parse_mode="HTML")
                    except: pass
                
                # POST 2: Certificate PDF (Restored to Channel)
                try:
                    with open(merged_path, 'rb') as f:
                        bot.send_document(CHANNEL_ID, f, caption=certificate_caption, parse_mode="HTML", timeout=60)
                except: pass
        
        bot.send_message(message.chat.id, "Barcha mualliflar uchun sertifikatlar tayyorlandi!")
    except Exception as e:
        bot.send_message(message.chat.id, f"Error: {e}")
    
    user_states[message.chat.id] = None

@bot.message_handler(func=lambda m: user_states.get(m.chat.id) == "WAIT_ISSUE_INFO_LINK")
def process_issue_info(message):
    url = message.text.strip()
    bot.send_message(message.chat.id, "Processing issue articles...")
    try:
        articles = process_issue_full(url)
        if articles:
            ex_path = create_excel_report(articles)
            with open(ex_path, 'rb') as f: bot.send_document(message.chat.id, f, timeout=60)
            m_path = merge_article_pdfs(articles)
            if m_path:
                with open(m_path, 'rb') as f: bot.send_document(message.chat.id, f, timeout=120)
        else:
            bot.send_message(message.chat.id, "No articles found.")
    except Exception as e:
        bot.send_message(message.chat.id, f"Error: {e}")
    user_states[message.chat.id] = None

@bot.message_handler(func=lambda m: user_states.get(m.chat.id) == "WAIT_ISSUE_CERT_LINK")
def process_issue_certs(message):
    url = message.text.strip()
    bot.send_message(message.chat.id, "Generating bulk certificates...")
    try:
        articles = process_issue_full(url)
        certs = []
        for a in articles:
            for author_name in a['authors']:
                try:
                    m_path = generate_merged_certificate(a, author_name)
                    certs.append(m_path)
                except: pass
        if certs:
            # Split into chunks of 40 certificates to stay under 50MB limit
            chunk_size = 40
            for i in range(0, len(certs), chunk_size):
                chunk = certs[i : i + chunk_size]
                z_path = archive_files(chunk)
                # Rename the zip if multiple chunks
                if len(certs) > chunk_size:
                    new_z_path = z_path.replace(".zip", f"_part{i//chunk_size + 1}.zip")
                    os.rename(z_path, new_z_path)
                    z_path = new_z_path
                    
                with open(z_path, 'rb') as f:
                    bot.send_document(message.chat.id, f, 
                                    caption=f"Sertifikatlar to'plami (Qism {i//chunk_size + 1})", 
                                    timeout=300)
        else:
            bot.send_message(message.chat.id, "No certificates could be generated.")
    except Exception as e:
        bot.send_message(message.chat.id, f"Error: {e}")
    user_states[message.chat.id] = None

# Flask web server for keep-alive
app = Flask('')

@app.route('/')
def home():
    return "Bot is alive!"

def run_flask():
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port)

def keep_alive():
    t = Thread(target=run_flask)
    t.start()

if __name__ == "__main__":
    try:
        # Start keep-alive server for hosting
        keep_alive()
        
        print("Bot is listening...")
        bot.infinity_polling(timeout=60, long_polling_timeout=60)
    except Exception as e:
        import traceback
        print(f"Bot crashed with error: {e}")
        traceback.print_exc()
