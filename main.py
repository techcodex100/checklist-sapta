import io
import re
import textwrap
import pdfplumber
from fastapi import FastAPI, UploadFile, File
from fastapi.responses import StreamingResponse
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader

app = FastAPI(title="Checklist → SAPTA PDF Generator")

PORT_FROM = r"NHAVA SHEVA|MUNDRA|KANDLA|TUTICORIN|PIPAVAV|HAZIRA|COCHIN|ICD"
PORT_TO   = r"SINGAPORE|DUBAI|JEBEL ALI|COLOMBO|CHITTAGONG|HONG KONG|BUSAN|JAKARTA|SHANGHAI"


def _load_template():
    try:
        return ImageReader("SAPTA-0001.jpg")
    except:
        raise FileNotFoundError("⚠ Please place SAPTA-0001.jpg in the same folder")


# ---------------- EXTRACT DATA ---------------- #
def extract_from_checklist(pdf_bytes: bytes) -> dict:
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)

    data = {}

    # Exporter
    m = re.search(r"(PLOT.*?INDIA)", text, flags=re.I|re.S)
    if not m:
        m = re.search(r"(PLOT.*?GUJARAT)", text, flags=re.I|re.S)
    data["exporter"] = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""

    # Consignee
    m = re.search(r"(ALPHA TRADING.*?(?:UNITED ARAB EMIRATES|SINGAPORE))", text, flags=re.I|re.S)
    data["consignee"] = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""

    # Route
    m = re.search(fr"({PORT_FROM}).*?({PORT_TO})", text, flags=re.I|re.S)
    data["port_from"] = m.group(1).upper() if m else ""
    data["port_to"]   = m.group(2).title() if m else ""

    # HS Code
    m = re.search(r"\b([0-9]{6,8})\b", text)
    data["hs_code"] = m.group(1) if m else ""

    # Description
    desc = re.search(r"(PACKED.*?WEIGHT)", text, flags=re.I|re.S)
    desc = desc.group(1) if desc else ""
    data["description"] = re.sub(r"\s+"," ",desc).upper()

    # Net & Gross
    data["net_weight"] = re.search(r"TOTAL NET WEIGHT[:\s]+([\d\.]+)", text).group(1)
    data["gross_weight"] = re.search(r"TOTAL GROSS WEIGHT[:\s]+([\d\.]+)", text).group(1)

    # Invoice No + Date
    data["invoice_no"] = re.search(r"B/L NO\.?\s*:\s*([A-Z0-9\-\/]+)", text).group(1)
    data["invoice_date"] = re.search(r"(\d{2}-\d{2}-\d{4})", text).group(1)

    return data


# ---------------- PDF GENERATION (SAPTA) ---------------- #
def generate_sapta_pdf(data: dict) -> io.BytesIO:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    tpl = _load_template()
    c.drawImage(tpl, 0, 0, 595, 842)
    c.setFont("Helvetica", 7)

    def ml(txt, x, y, width):
        for ln in textwrap.wrap(txt, width):
            c.drawString(x, y, ln)
            y -= 12

    # ✅ Exporter (Moved 15px down)
    ml(data["exporter"], 45, 720, 70)

    # ✅ Consignee (unchanged)
    ml(data["consignee"], 50, 650, 55)

    # ✅ Route (Lowered 10px)
    c.drawString(50, 575, f"{data['port_from']} → {data['port_to']}")

    # ✅ Description box
    desc_y = 450
    ml(data["description"], 190, desc_y, 20)

    # ✅ Net Weight (unchanged)
    c.drawString(190, desc_y - 35, f"NET: {data['net_weight']} MTS")

    # ✅ Gross Weight (kept right)
    c.drawString(395, 430, f"{data['gross_weight']} MTS")

    # ✅ Invoice block unchanged
    c.setFont("Helvetica", 7)
    c.drawString(465, 430, data["invoice_no"])
    c.setFont("Helvetica",7)
    c.drawString(465, 415, data["invoice_date"])

    c.showPage()

    # ✅ PAGE 2 DRAFT COPY
    c.setFont("Helvetica", 11)
    y = 780
    fields = [
        ("Exporter", data["exporter"]),
        ("Consignee", data["consignee"]),
        ("Port of Loading", data["port_from"]),
        ("Port of Discharge", data["port_to"]),
        ("HS Code", data["hs_code"]),
        ("Description", data["description"]),
        ("Net Weight", f"{data['net_weight']} MTS"),
        ("Gross Weight", f"{data['gross_weight']} MTS"),
        ("Invoice No & Date", f"{data['invoice_no']} / {data['invoice_date']}")
    ]
    for label, val in fields:
        for ln in textwrap.wrap(f"{label}: {val}", 95):
            c.drawString(40, y, ln)
            y -= 18
        y -= 8

    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ---------------- API ---------------- #
@app.post("/sapta-from-checklist/")
async def sapta_from_checklist(file: UploadFile = File(...)):
    pdf = await file.read()
    data = extract_from_checklist(pdf)
    out = generate_sapta_pdf(data)
    return StreamingResponse(out,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=SAPTA_CERTIFICATE.pdf"})
