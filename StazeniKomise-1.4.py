import os
import sys
import shutil
import logging
import pandas as pd
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Image, Paragraph, Spacer
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
import requests
import re

# ─── 1) LOGOVÁNÍ ───────────────────────────────────────────────────────────
logger = logging.getLogger()
logger.setLevel(logging.DEBUG)
if logger.hasHandlers():
    logger.handlers.clear()
fmt = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
ch = logging.StreamHandler(sys.stdout)
ch.setLevel(logging.DEBUG)
ch.setFormatter(fmt)
logger.addHandler(ch)

if getattr(sys, 'frozen', False):
    exe_dir = os.path.dirname(sys.executable)
    working_directory = os.path.abspath(exe_dir)
else:
    file_dir = os.path.dirname(os.path.abspath(__file__))
    working_directory = os.path.abspath(file_dir)

log_file = os.path.join(working_directory, 'log.txt')
fh = logging.FileHandler(log_file, mode='w', encoding='utf-8')
fh.setLevel(logging.DEBUG)
fh.setFormatter(fmt)
logger.addHandler(fh)

# ─── 2) ADRESÁŘE ────────────────────────────────────────────────────────────
font_directory  = os.path.join(working_directory, 'fonts')
output_directory = os.path.join(working_directory, 'exports')
tmp_photos_dir   = os.path.join(working_directory, 'fotky')

for d in (output_directory, tmp_photos_dir):
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d, exist_ok=True)

# ─── 3) REGISTRACE FONTŮ ────────────────────────────────────────────────────
for f in ('DejaVuSans.ttf', 'DejaVuSans-Bold.ttf'):
    p = os.path.join(font_directory, f)
    if not os.path.isfile(p):
        logger.error(f"Chybí font: {p}")
try:
    pdfmetrics.registerFont(TTFont('DejaVuSans', os.path.join(font_directory, 'DejaVuSans.ttf')))
    pdfmetrics.registerFont(TTFont('DejaVuSans-Bold', os.path.join(font_directory, 'DejaVuSans-Bold.ttf')))
except Exception as e:
    logger.error(f"Failed to register fonts: {e}")
    sys.exit(1)

# ─── 4) UTILITIES ──────────────────────────────────────────────────────────
def sanitize_filename(name):
    clean = re.sub(r'[\r\n\t]+', ' ', name)
    clean = ''.join(ch for ch in clean if ch.isprintable())
    clean = re.sub(r'[\\/*?:"<>|]', '_', clean)
    return clean.strip()

def download_image(url, output_path):
    try:
        r = requests.get(url)
        r.raise_for_status()
        with open(output_path, 'wb') as f:
            f.write(r.content)
        return True
    except Exception as e:
        logger.warning(f"Stažení obrázku selhalo ({url}): {e}")
        return False

# ─── 5) PATIČKA ─────────────────────────────────────────────────────────────
def footer(canvas, doc, warehouse_name):
    canvas.saveState()
    canvas.setFont('DejaVuSans-Bold', 9)
    canvas.drawString(15, 15, warehouse_name)
    canvas.restoreState()

from reportlab.pdfgen import canvas
class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(total_pages)
            super().showPage()
        super().save()

    def draw_page_number(self, page_count):
        page = self._pageNumber
        text = f"Strana {page} z {page_count}"
        self.setFont("DejaVuSans-Bold", 9)
        width, _ = A4
        self.drawCentredString(width / 2.0, 15, text)

# ─── 6) GENERUJ PDF ─────────────────────────────────────────────────────────
def generate_pdf_for_warehouse(warehouse_name, warehouse_data, output_path, temp_files):
    if "Použité filtry:" in warehouse_name:
        name_clean = warehouse_name.split("Použité filtry:")[0].strip()
    else:
        name_clean = warehouse_name.strip()

    pdf_filename = sanitize_filename(name_clean) + ' - ' + datetime.now().strftime('%d.%m.%Y') + '.pdf'
    pdf_path = os.path.join(os.path.abspath(output_path), pdf_filename)
    logger.info(f"Creating PDF: {pdf_path} (rows: {len(warehouse_data)})")

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('Title', fontName='DejaVuSans-Bold', fontSize=20, alignment=1, spaceAfter=12)
    body_style  = ParagraphStyle('Body',  fontName='DejaVuSans-Bold', fontSize=15, alignment=1)

    elems = [Paragraph(name_clean, title_style), Spacer(1, 10)]

    total_qty = warehouse_data['Množství'].sum()
    total_qty = 0 if pd.isna(total_qty) else int(round(total_qty))

    table_data = [['Kód', 'Obrázek', 'Množství']]

    for idx, row in warehouse_data.iterrows():
        img_path = os.path.join(tmp_photos_dir, f"tmp_{idx}.jpg")
        if pd.notna(row.get('OBRÁZEK')) and download_image(row['OBRÁZEK'], img_path):
            img = Image(img_path, width=1.5*inch, height=1.5*inch)
            temp_files.append(img_path)
        else:
            img = Spacer(1.5*inch, 1.5*inch)

        raw_qty = row.get('Množství', 0)
        qty = 0 if pd.isna(raw_qty) else int(round(raw_qty))

        table_data.append([
            Paragraph(str(row.get('Kód')), body_style),
            img,
            Paragraph(str(qty), body_style)
        ])

    tbl = Table(table_data, colWidths=[2.4*inch]*3, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.black),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTSIZE',  (0, 0), (-1, 0), 17),
        ('FONTNAME',  (0, 0), (-1, 0), 'DejaVuSans-Bold'),
        ('LEADING',   (0, 0), (-1, 0), 25),
        ('ALIGN',     (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN',    (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTNAME',  (0, 1), (-1, -1), 'DejaVuSans'),
        ('FONTSIZE',  (0, 1), (-1, -1), 15),
        ('GRID',      (0, 0), (-1, -1), 0.5, colors.black),
        ('PADDING',   (0, 0), (-1, -1), 6),
    ]))

    elems.extend([tbl, Spacer(1, 24), Paragraph(f"<b>Celkem kusů: {total_qty}</b>", title_style)])

    doc = SimpleDocTemplate(pdf_path, pagesize=A4,
                            leftMargin=15, rightMargin=15,
                            topMargin=10, bottomMargin=30)
    doc.build(
        elems,
        onFirstPage=lambda c, d: footer(c, d, name_clean),
        onLaterPages=lambda c, d: footer(c, d, name_clean),
        canvasmaker=NumberedCanvas
    )
    logger.info(f"PDF created: {pdf_path}")

# ─── 7) ZPRACUJ SOUBORY ─────────────────────────────────────────────────────
def process_files(input_dir, output_dir):
    input_dir  = os.path.abspath(input_dir)
    output_dir = os.path.abspath(output_dir)
    temp_files = []

    files = [f for f in os.listdir(input_dir)
             if f.lower().endswith(('.csv', '.xlsx', '.xls'))]
    logger.info(f"Found {len(files)} file(s) in {input_dir}")

    for fn in files:
        path = os.path.join(input_dir, fn)
        logger.info(f"Processing: {path}")

        if fn.lower().endswith('.csv'):
            with open(path, 'r', encoding='utf-8') as f:
                first = f.readline()
            sep = '\t' if '\t' in first else ';'
            df = pd.read_csv(path, sep=sep, encoding='utf-8', engine='python')
        else:
            try:
                df = pd.read_excel(path, engine='openpyxl')
            except Exception as e:
                logger.error(f"Chyba při načítání Excelu {path}: {e}")
                continue

        df.columns = [c.strip().lstrip('\ufeff') for c in df.columns]

        df = df.reset_index(drop=True)
        contains_total = df.astype(str).apply(lambda col: col.str.contains(r'\bTotal\b', na=False))
        row_mask = contains_total.any(axis=1)
        if row_mask.any():
            stop_pos = row_mask.idxmax()
            logger.debug(f"Řádek s 'Total' nalezen na pozici {stop_pos}, zpracovávám jen řádky 0–{stop_pos-1}")
            df = df.iloc[:stop_pos]

        if 'Název skladu' not in df.columns:
            logger.error(f"Missing 'Název skladu' in {path}, skipping.")
            continue

        for skl, sub in df.groupby('Název skladu'):
            generate_pdf_for_warehouse(skl, sub, output_dir, temp_files)

    for tf in temp_files:
        try:
            os.remove(tf)
        except:
            pass
    try:
        os.rmdir(tmp_photos_dir)
    except:
        pass



# ─── 8) SPUŠTĚNÍ ────────────────────────────────────────────────────────────
if __name__ == '__main__':
    process_files(working_directory, output_directory)
