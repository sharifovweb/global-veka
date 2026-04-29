import os
import io
import re
from datetime import datetime
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import teal, brown, purple
from dotenv import load_dotenv

load_dotenv()

TEMPLATE_PATH = os.getenv("TEMPLATE_PATH", "template/certificate_template.pdf")
WIN_FONTS = "C:/Windows/Fonts/"

def register_fonts():
    try:
        # Register Times New Roman Bold Italic if available on Windows
        pdfmetrics.registerFont(TTFont('Times-BoldItalic', WIN_FONTS + 'timesbi.ttf'))
        return 'Times-BoldItalic'
    except:
        return 'Times-BoldItalic' # ReportLab has built-in Times-BoldItalic

FONT_STYLE = register_fonts()

def create_overlay(article_data, author_name, page_size):
    packet = io.BytesIO()
    can = canvas.Canvas(packet, pagesize=page_size)
    
    # 1) Author Name
    # Size reduced to 18, Position moved down to 310
    can.setFont(FONT_STYLE, 18)
    can.setFillColor(teal)
    author_text = author_name.upper()
    can.drawCentredString(415, 310, author_text)

    # 2) Article Title
    # Size remains 14
    can.setFont(FONT_STYLE, 14)
    can.setFillColor(brown)
    
    title_text = article_data.get('title', '').upper()
    if not title_text.startswith('«'): title_text = f"«{title_text}"
    if not title_text.endswith('»'): title_text = f"{title_text}»"
    
    max_w = 430
    words = title_text.split()
    lines, line = [], []
    for word in words:
        line.append(word)
        if can.stringWidth(" ".join(line), FONT_STYLE, 14) > max_w:
            lines.append(" ".join(line[:-1]))
            line = [word]
    lines.append(" ".join(line))
    
    curr_y = 245
    line_spacing = 16
    for l in lines:
        can.drawCentredString(415, curr_y, l)
        curr_y -= line_spacing

    # Always use today's date for the certificate
    dt = datetime.now()
    date_str = dt.strftime("%d.%m.%Y y.")
        
    can.setFont(FONT_STYLE, 16)
    can.setFillColor(purple)
    can.drawCentredString(619, 124, date_str)

    # 3) QR Code (Bottom Left)
    qr_link = article_data.get('url', '')
    if qr_link:
        try:
            import qrcode
            from reportlab.lib.utils import ImageReader
            
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=10,
                border=2,
            )
            qr.add_data(qr_link)
            qr.make(fit=True)
            
            img_qr = qr.make_image(fill_color="black", back_color="white")
            
            # Convert PIL image to BytesIO
            qr_buffer = io.BytesIO()
            img_qr.save(qr_buffer, format='PNG')
            qr_buffer.seek(0)
            
            # Draw on canvas
            qr_img_reader = ImageReader(qr_buffer)
            # Position: x=720 (further right), y=70, size=80x80
            can.drawImage(qr_img_reader, 720, 70, width=80, height=80)
        except Exception as e:
            print(f"QR Error: {e}")

    can.save()
    packet.seek(0)
    return packet

def generate_page_v1(article_data, author_name, template_page):
    """Generates the certificate page and returns the merged page object"""
    page_size = (float(template_page.mediabox.width), float(template_page.mediabox.height))
    overlay_pdf = create_overlay(article_data, author_name, page_size)
    overlay_reader = PdfReader(overlay_pdf)
    template_page.merge_page(overlay_reader.pages[0])
    return template_page
