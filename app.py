import re
import io
import streamlit as st
import pdfplumber
from PIL import Image

st.set_page_config(page_title="Portal Incapacidades SERGEM", layout="wide")
st.title("🏥 Carga Inteligente de Incapacidades — SERGEM")
st.caption("Lector óptico para PDF digital o fotografía, con validación de legibilidad.")

def extraer_texto_archivo(uploaded_file):
    nombre = uploaded_file.name.lower()
    raw = uploaded_file.read()
    texto = ""

    if nombre.endswith(".pdf"):
        try:
            with pdfplumber.open(io.BytesIO(raw)) as pdf:
                for page in pdf.pages:
                    texto += (page.extract_text() or "") + "\n"
        except Exception:
            texto = ""

    # Fallback a OCR si es imagen o PDF escaneado sin texto embebido
    if len(texto.strip()) < 40:
        try:
            import easyocr
            import numpy as np
            reader = easyocr.Reader(["es"], gpu=False)
            if nombre.endswith((".png", ".jpg", ".jpeg")):
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                result = reader.readtext(np.array(img), detail=0)
                texto = "\n".join(result)
        except Exception:
            texto = ""

    return texto.strip()

def parsear_incapacidad(texto):
    def buscar(patron):
        m = re.search(patron, texto, re.IGNORECASE)
        return m.group(1).strip() if m else ""

    paciente = buscar(r"Paciente:\s*([A-ZÁÉÍÓÚÑ\s]+)")
    cedula = buscar(r"(?:CC|C\.C\.|No\.)\s*[:#]?\s*(\d{6,12})")
    eps = buscar(r"(EPS\s+[A-ZÁÉÍÓÚÑ\s]+)")
    cie10 = buscar(r"Diagnostico principal:\s*([A-Z]\d{2,3})")
    causa = buscar(r"Causa Que Motiva La Atención:\s*([^\n]+)")
    origen = buscar(r"Origen Incapacidad:\s*([^\n]+)")
    prorroga = buscar(r"Prorroga:\s*(SI|NO)")
    dias = buscar(r"Duracion:\s*\((\d+)\)")
    f_ini = buscar(r"Desde\s+(\d{2}-[a-z]{3}\.?-\d{4})")
    f_fin = buscar(r"Hasta\s+(\d{2}-[a-z]{3}\.?-\d{4})")

    # Mapeo automático a los 5 nuevos criterios de Valentina
    criterio = ""
    c_up = (causa + " " + origen).upper()
    if "TRANSITO" in c_up and ("LABORAL" in c_up or "TRABAJO" in c_up):
        criterio = "A.T.T."
    elif "TRANSITO" in c_up and ("COMÚN" in c_up or "COMUN" in c_up):
        criterio = "A.C.-E.G.-T"
    elif "TRANSITO" in c_up:
        criterio = "A.T."
    elif "LABORAL" in c_up and "ENFERMEDAD" in c_up:
        criterio = "E.L."
    elif c_up.strip():
        criterio = "A.C.-E.G."

    return {
        "paciente": paciente,
        "cedula": cedula,
        "eps": eps,
        "cie10": cie10,
        "criterio": criterio,
        "clasificacion": "PRÓRROGA" if prorroga.upper() == "SI" else "INICIAL",
        "dias": dias,
        "fecha_inicial": f_ini,
        "fecha_final": f_fin,
        "legible": bool(cedula or cie10 or f_ini)
    }

archivo = st.file_uploader("Sube la incapacidad (PDF, JPG o PNG)", type=["pdf", "jpg", "jpeg", "png"])

if archivo:
    with st.spinner("Analizando documento..."):
        texto = extraer_texto_archivo(archivo)
        datos = parsear_incapacidad(texto) if texto else {"legible": False}

    if not datos.get("legible"):
        st.error("⚠️ No se pudo detectar correctamente la información del documento. La imagen puede estar borrosa, recortada o en mala luz. Por favor toma una foto más clara o ingresa los datos manualmente.")
    else:
        st.success("✅ Documento leído correctamente. Revisa y confirma antes de guardar:")
        col1, col2, col3 = st.columns(3)
        col1.text_input("Nombre Trabajador", value=datos["paciente"])
        col2.text_input("Cédula", value=datos["cedula"])
        col3.text_input("EPS / ARL", value=datos["eps"])

        col4, col5, col6 = st.columns(3)
        col4.selectbox("Tipo de Evento", ["A.T.", "A.T.T.", "E.L.", "A.C.-E.G.", "A.C.-E.G.-T"],
                       index=["A.T.", "A.T.T.", "E.L.", "A.C.-E.G.", "A.C.-E.G.-T"].index(datos["criterio"]) if datos["criterio"] else 0)
        col5.text_input("Código CIE-10", value=datos["cie10"])
        col6.selectbox("Clasificación", ["INICIAL", "PRÓRROGA"],
                       index=1 if datos["clasificacion"] == "PRÓRROGA" else 0)

        col7, col8, col9 = st.columns(3)
        col7.text_input("Fecha Inicial", value=datos["fecha_inicial"])
        col8.text_input("Fecha Final", value=datos["fecha_final"])
        col9.text_input("Días", value=datos["dias"])
