import io
import os
import re
from datetime import datetime

import numpy as np
import pandas as pd
import pdfplumber
import requests
import streamlit as st
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

# ========================
# CONFIGURACIÓN DE PÁGINA
# ========================
ICONO_PATH = "sergem.ico" if os.path.exists("sergem.ico") else "🏥"
LOGO_PATH = "sergemLogo.png"
APPS_SCRIPT_URL = st.secrets.get("APPS_SCRIPT_URL", "")

st.set_page_config(
    page_title="Gestión de Ausentismo — SERGEM",
    page_icon=ICONO_PATH,
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .sergem-banner {
        background: linear-gradient(90deg, #1B3B6F 0%, #2C5282 100%);
        padding: 16px 22px;
        border-radius: 10px;
        border-left: 6px solid #C8102E;
        color: white;
        margin-bottom: 18px;
    }
    .sergem-banner h2 {
        margin: 0;
        font-size: 1.45rem;
        color: white;
    }
    .sergem-banner p {
        margin: 4px 0 0 0;
        font-size: 0.9rem;
        color: #E2E8F0;
    }
    .tip-box {
        background-color: #EBF3FA;
        border-left: 4px solid #1B3B6F;
        padding: 10px 14px;
        border-radius: 6px;
        font-size: 0.88rem;
        color: #1E293B;
        margin-bottom: 12px;
    }
</style>
""", unsafe_allow_html=True)

MESES_NUM = {
    "ene": 1, "enero": 1,
    "feb": 2, "febrero": 2,
    "mar": 3, "marzo": 3,
    "abr": 4, "abril": 4,
    "may": 5, "mayo": 5,
    "jun": 6, "junio": 6,
    "jul": 7, "julio": 7,
    "ago": 8, "agosto": 8,
    "sep": 9, "sept": 9, "septiembre": 9,
    "oct": 10, "octubre": 10,
    "nov": 11, "noviembre": 11,
    "dic": 12, "diciembre": 12,
}

MESES_LISTA = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
]

AREAS_OPTS = [
    "Operaciones / Mensajería", "Administrativo", "Talento Humano", "SST",
    "Logística / Bodega", "Comercial", "Tecnología / Datos", "Otras Áreas"
]

CRITERIOS_OPTS = ["A.T.", "A.T.T.", "E.L.", "A.C.-E.G.", "A.C.-E.G.-T"]


# ========================
# CONEXIÓN VÍA APPS SCRIPT
# ========================
@st.cache_data(ttl=120, show_spinner=False)
def cargar_usuarios():
    r = requests.get(APPS_SCRIPT_URL, params={"accion": "usuarios"}, timeout=30)
    r.raise_for_status()
    valores = r.json().get("data", [])
    if len(valores) < 3:
        return pd.DataFrame()
    df = pd.DataFrame(valores[2:], columns=valores[1])
    return df[df["CÉDULA / USUARIO"].str.strip() != ""].copy()


def cargar_incapacidades():
    r = requests.get(APPS_SCRIPT_URL, params={"accion": "incapacidades"}, timeout=30)
    r.raise_for_status()
    valores = r.json().get("data", [])
    if len(valores) < 3:
        return pd.DataFrame()
    df = pd.DataFrame(valores[2:], columns=valores[1])
    return df[df["ID"].str.strip() != ""].copy()


def guardar_incapacidad(registro):
    r = requests.post(
        APPS_SCRIPT_URL,
        json={"accion": "guardar_incapacidad", "registro": registro},
        timeout=30,
    )
    r.raise_for_status()
    res = r.json()
    if not res.get("ok"):
        raise RuntimeError(res.get("error", "Error desconocido al guardar"))
    return res["id"]


def limpiar_numero_doc(doc_str):
    return re.sub(r"[^\d]", "", str(doc_str or ""))


def buscar_trabajador_por_cedula(cedula, df_usuarios):
    ced_limpia = limpiar_numero_doc(cedula)
    if not ced_limpia or df_usuarios.empty:
        return None
    col_doc = df_usuarios["CÉDULA / USUARIO"].astype(str).apply(limpiar_numero_doc)
    match = df_usuarios[col_doc == ced_limpia]
    return match.iloc[0].to_dict() if not match.empty else None


def detectar_cedula_en_texto_con_bd(texto, df_usuarios):
    if not texto or df_usuarios.empty:
        return ""
    solo_digitos = re.sub(r"[\.\s\-]", "", texto)
    for _, row in df_usuarios.iterrows():
        ced = limpiar_numero_doc(row.get("CÉDULA / USUARIO", ""))
        if len(ced) >= 6 and ced in solo_digitos:
            return ced
    return ""


# ========================
# LECTOR ÓPTICO MEJORADO
# ========================
def normalizar_fecha(texto_fecha):
    if not texto_fecha:
        return ""
    s = re.sub(r"\s+", " ", texto_fecha.strip().lower().replace(".", " "))

    m = re.search(r"(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(20\d{2})", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"

    m = re.search(r"(\d{1,2})\s*[-\s]\s*(ene|feb|mar|abr|may|jun|jul|ago|sept?|oct|nov|dic)[a-z]*\s*[-\s]\s*(20\d{2})", s)
    if m:
        return f"{int(m.group(3)):04d}-{MESES_NUM[m.group(2)[:3]]:02d}-{int(m.group(1)):02d}"

    m = re.search(r"(ene|feb|mar|abr|may|jun|jul|ago|sept?|oct|nov|dic)[a-z]*\s*(\d{1,2})\s*/\s*(20\d{2})", s)
    if m:
        return f"{int(m.group(3)):04d}-{MESES_NUM[m.group(1)[:3]]:02d}-{int(m.group(2)):02d}"

    m = re.search(r"(\d{1,2})\s+de\s+(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\s+de\s+(20\d{2})", s)
    if m:
        return f"{int(m.group(3)):04d}-{MESES_NUM[m.group(2)]:02d}-{int(m.group(1)):02d}"

    return ""


def extraer_todas_las_fechas(texto):
    patrones = [
        r"\b\d{1,2}\s*[/-]\s*\d{1,2}\s*[/-]\s*20\d{2}\b",
        r"\b\d{1,2}\s*[-\s]+(?:ene|feb|mar|abr|may|jun|jul|ago|sept?|oct|nov|dic)[a-z\.]*[-\s]+20\d{2}\b",
        r"\b(?:ene|feb|mar|abr|may|jun|jul|ago|sept?|oct|nov|dic)[a-z\.]*\s*\d{1,2}\s*/\s*20\d{2}\b",
        r"\b\d{1,2}\s+de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\s+de\s+20\d{2}\b",
    ]
    encontradas = []
    for pat in patrones:
        for m in re.finditer(pat, texto, re.IGNORECASE):
            iso = normalizar_fecha(m.group(0))
            if iso and iso not in encontradas:
                encontradas.append(iso)
    return encontradas


def redimensionar_imagen(img, max_lado=1800):
    w, h = img.size
    if max(w, h) > max_lado:
        escala = max_lado / float(max(w, h))
        return img.resize((int(w * escala), int(h * escala)), Image.LANCZOS)
    return img


def preprocesar_pasada_1(img):
    """Escala de grises con autocontraste y nitidez."""
    img = redimensionar_imagen(img)
    gray = ImageOps.grayscale(img)
    gray = ImageOps.autocontrast(gray, cutoff=2)
    gray = ImageEnhance.Contrast(gray).enhance(1.6)
    gray = ImageEnhance.Sharpness(gray).enhance(1.5)
    return gray.convert("RGB")


def preprocesar_pasada_2_sin_sombra(img):
    """Aplanado de fondo para atenuar sombras y marcas de agua claras (ej. EPS SURA)."""
    img = redimensionar_imagen(img)
    gray = ImageOps.grayscale(img)
    fondo = gray.filter(ImageFilter.GaussianBlur(radius=25))
    arr_g = np.asarray(gray, dtype=np.float32)
    arr_f = np.asarray(fondo, dtype=np.float32) + 1.0
    norm = np.clip((arr_g / arr_f) * 235.0, 0, 255).astype(np.uint8)
    norm = np.where(norm > 188, 255, norm).astype(np.uint8)
    return Image.fromarray(norm, mode="L").convert("RGB")


def agrupar_detecciones_por_fila(resultados_ocr):
    """Reconstruye filas horizontales usando coordenadas Y/X para conservar el orden de las tablas."""
    if not resultados_ocr:
        return ""
    items = []
    for bbox, txt, conf in resultados_ocr:
        if conf < 0.18 or not txt or not txt.strip():
            continue
        ys = [pt[1] for pt in bbox]
        xs = [pt[0] for pt in bbox]
        y_centro = sum(ys) / 4.0
        altura = max(ys) - min(ys)
        x_izq = min(xs)
        items.append((y_centro, x_izq, altura, txt.strip()))
    if not items:
        return ""

    items.sort(key=lambda x: x[0])
    alt_mediana = sorted(i[2] for i in items)[len(items) // 2]
    umbral_y = max(10.0, alt_mediana * 0.6)

    filas = []
    fila_actual = [items[0]]
    y_ref = items[0][0]
    for it in items[1:]:
        if abs(it[0] - y_ref) <= umbral_y:
            fila_actual.append(it)
            y_ref = sum(x[0] for x in fila_actual) / len(fila_actual)
        else:
            fila_actual.sort(key=lambda x: x[1])
            filas.append(" | ".join(x[3] for x in fila_actual))
            fila_actual = [it]
            y_ref = it[0]
    fila_actual.sort(key=lambda x: x[1])
    filas.append(" | ".join(x[3] for x in fila_actual))
    return "\n".join(filas)


@st.cache_resource(show_spinner=False)
def obtener_reader_ocr():
    import easyocr
    return easyocr.Reader(["es"], gpu=False)


def ejecutar_ocr_imagen(img, reader):
    res1 = reader.readtext(np.array(preprocesar_pasada_1(img)), detail=1, paragraph=False)
    texto1 = agrupar_detecciones_por_fila(res1)
    if len(texto1) < 120 or not re.search(r"\b\d{6,11}\b", re.sub(r"[\.\s]", "", texto1)):
        res2 = reader.readtext(np.array(preprocesar_pasada_2_sin_sombra(img)), detail=1, paragraph=False)
        texto2 = agrupar_detecciones_por_fila(res2)
        if len(texto2) > len(texto1):
            return texto2, "OCR (2ª pasada anti-sombra)"
    return texto1, "OCR (1ª pasada)"


def extraer_texto_archivo(uploaded_file):
    nombre = uploaded_file.name.lower()
    raw = uploaded_file.read()
    texto = ""
    metodo = "Sin texto"

    if nombre.endswith(".pdf"):
        try:
            with pdfplumber.open(io.BytesIO(raw)) as pdf:
                for page in pdf.pages:
                    texto += (page.extract_text() or "") + "\n"
            if len(texto.strip()) >= 40:
                return texto.strip(), "PDF digital"
        except Exception:
            texto = ""

        # Respaldo OCR para PDF escaneado (como "Image to PDF...pdf" de Metrosalud)
        try:
            reader = obtener_reader_ocr()
            paginas_txt = []
            with pdfplumber.open(io.BytesIO(raw)) as pdf:
                for page in pdf.pages[:2]:
                    pil_img = page.to_image(resolution=200).original.convert("RGB")
                    t_pag, _ = ejecutar_ocr_imagen(pil_img, reader)
                    paginas_txt.append(t_pag)
            texto = "\n".join(paginas_txt).strip()
            metodo = "PDF escaneado + OCR"
        except Exception:
            texto = ""
            metodo = "PDF sin capa de texto"
        return texto, metodo

    if nombre.endswith((".png", ".jpg", ".jpeg")):
        try:
            reader = obtener_reader_ocr()
            img = Image.open(io.BytesIO(raw))
            img = ImageOps.exif_transpose(img).convert("RGB")
            texto, metodo = ejecutar_ocr_imagen(img, reader)
        except Exception:
            texto = ""
            metodo = "Error en OCR"

    return texto.strip(), metodo


def limpiar_nombre_ocr(nombre):
    if not nombre:
        return ""
    cortado = re.split(
        r"(?:Ident[il1]f[il1]cac[il1][oó0]n|Tipo\s*Doc|Edad|Sexo|\bCC\b|\|)",
        nombre,
        flags=re.IGNORECASE,
    )[0]
    cortado = re.sub(r"[^A-ZÁÉÍÓÚÑa-záéíóúñ\s]", " ", cortado)
    return re.sub(r"\s+", " ", cortado).strip().upper()


def parsear_incapacidad(texto, df_usuarios=None):
    if df_usuarios is None:
        df_usuarios = pd.DataFrame()

    def buscar(patrones, fuente=texto):
        for pat in patrones:
            m = re.search(pat, fuente, re.IGNORECASE)
            if m:
                return m.group(1).strip()
        return ""

    t_up = texto.upper()
    formato = "Genérico"
    if "VALLE SALUD" in t_up or "VALLESALUD" in t_up:
        formato = "Valle Salud"
    elif "METROSALUD" in t_up or "ALIANZA MEDELLIN" in t_up:
        formato = "Metrosalud / Savia Salud"
    elif "SURAMERICANA" in t_up or "EPS SURA" in t_up:
        formato = "EPS SURA"
    elif "DELAGENTE" in t_up or "COMFENALCO" in t_up:
        formato = "EPS delagente / Comfenalco Valle"

    # Cortar antes de los datos del médico para evitar confundir cédulas
    texto_paciente = re.split(
        r"Profesional\s+(?:Responsable|que\s+Atiende)|INFORMACI[OÓ]N\s+DEL\s+PROFESIONAL|Firma\s+Med",
        texto,
        flags=re.IGNORECASE,
    )[0]

    cedula_raw = buscar([
        r"Tipo\s*Doc\s*[:\.]?\s*(?:CC|CE|TI|PPT)\s*No\.?\s*([\d\.]{6,13})",
        r"Ident[il1]f[il1]cac[il1][oó0]n\s*[:\n\|\s]*?(?:CC|CE|TI|PPT)?\s*([\d\.]{6,13})",
        r"Documento\s*[:\|\s]+([\d\.]{6,13})",
        r"(?:CC|C\.C\.)\s*[-\s:\.]?\s*([\d\.]{6,13})",
    ], fuente=texto_paciente)
    cedula = limpiar_numero_doc(cedula_raw)

    trabajador = buscar_trabajador_por_cedula(cedula, df_usuarios)
    if not trabajador:
        ced_bd = detectar_cedula_en_texto_con_bd(texto_paciente, df_usuarios)
        if ced_bd:
            cedula = ced_bd
            trabajador = buscar_trabajador_por_cedula(ced_bd, df_usuarios)

    if trabajador:
        paciente = str(trabajador.get("NOMBRE COMPLETO", "")).strip().upper()
        cargo = str(trabajador.get("CARGO", "Mensajero")).strip()
        area = str(trabajador.get("ÁREA", "Operaciones / Mensajería")).strip()
        encontrado_en_bd = True
    else:
        paciente_raw = buscar([
            r"Apellidos\s+y\s+Nombres\s*[:\|\s]+([A-ZÁÉÍÓÚÑ\s]{5,60})",
            r"Paciente\s*[:\|\n\s]+([A-ZÁÉÍÓÚÑa-záéíóúñ\s]{5,60})",
            r"CC\s*[-\s]?\s*[\d\.]{6,12}\s+([A-ZÁÉÍÓÚÑ\s]{5,60})",
        ], fuente=texto_paciente)
        paciente = limpiar_nombre_ocr(paciente_raw)
        cargo = "Mensajero"
        area = "Operaciones / Mensajería"
        encontrado_en_bd = False

    eps = buscar([
        r"Entidad\s+Promotora\s+de\s+Salud.*?:\s*([^\n\|]+)",
        r"Entidad\s*:\s*([^\n\|]+)",
        r"(COMFENALCO\s+VALLE\s+EPS|NUEVA\s+EPS|EPS\s+SANITAS|SANITAS|EPS\s+SURA|ALIANZA\s+MEDELLIN[^\n\|]*)",
    ], fuente=texto_paciente).upper()
    if not eps and formato == "EPS SURA":
        eps = "EPS SURA"

    cie10 = buscar([
        r"Diagn[oó0]st[il1]co\s+pr[il1]nc[il1]pal\s*[:\n\|\s]*([A-Z]\d{2,3}[A-Z0-9]?)",
        r"\b([A-HJ-NP-Z]\d{2}[\dX])\b",
    ]).upper()

    causa = buscar([r"Causa\s+[Qq]ue\s+[Mm]otiva\s+[Ll]a\s+[Aa]tenci[oó0]n\s*[:\n\|\s]*([^\n\|]+)"])
    origen = buscar([
        r"Presunto\s+[Oo]r[il1]gen\s*[:\n\|\s]*([^\n\|]+)",
        r"Origen\s+Incapacidad\s*[:\n\|\s]*([^\n\|]+)",
        r"Origen\s*[:\n\|\s]*([^\n\|]+)",
    ])

    c_up = f"{causa} {origen}".upper()
    criterio = "A.C.-E.G."
    if "TRANSITO" in c_up and ("LABORAL" in c_up or "TRABAJO" in c_up):
        criterio = "A.T.T."
    elif "TRANSITO" in c_up and ("COMÚN" in c_up or "COMUN" in c_up):
        criterio = "A.C.-E.G.-T"
    elif "TRANSITO" in c_up:
        criterio = "A.T."
    elif "LABORAL" in c_up and "ENFERMEDAD" in c_up:
        criterio = "E.L."

    prorroga_txt = buscar([
        r"Clas[il1]f[il1]cac[il1][oó0]n\s*[:\n\|\s]*(INICIAL|PR[OÓ0]RROGA)",
        r"Pr[oó06]rr?[oó0]ga\??\s*[:\n\|\s]*(SI|SÍ|S1|NO)\b",
    ]).upper()
    if not prorroga_txt and re.search(r"Pr[oó06]rr?[oó0]ga\?", texto, re.IGNORECASE):
        if re.search(r"(?:^|\n|\|)\s*(?:SI|SÍ)\s*(?:$|\n|\|)", texto, re.IGNORECASE):
            prorroga_txt = "SI"
    clasificacion = "PRÓRROGA" if prorroga_txt in ("SI", "SÍ", "S1", "PRORROGA", "PRÓRROGA") else "INICIAL"

    f_ini_raw = buscar([
        r"Desde\s+([0-9]{1,2}[-\s\.a-z]+[0-9]{4})",
        r"Fecha\s+de\s+[Ii]nicio\s*[:\n\|\s]*([A-Za-z]{3}\.?\s*\d{1,2}/\d{4}|\d{1,2}/\d{1,2}/\d{4})",
        r"Fecha\s+[Ii]nicio\s*[:\n\|\s]*([A-Za-zÁÉÍÓÚáéíóú]+\s+\d{1,2}\s+DE\s+[A-Za-z]+\s+DE\s+\d{4}|\d{1,2}/\d{1,2}/\d{4})",
    ], fuente=texto_paciente)
    f_fin_raw = buscar([
        r"Hasta\s+([0-9]{1,2}[-\s\.a-z]+[0-9]{4})",
        r"Fecha\s+de\s+Terminaci[oó0]n\s*[:\n\|\s]*([A-Za-z]{3}\.?\s*\d{1,2}/\d{4}|\d{1,2}/\d{1,2}/\d{4})",
        r"Fecha\s+[Ff]in\s*[:\n\|\s]*([A-Za-zÁÉÍÓÚáéíóú]+\s+\d{1,2}\s+DE\s+[A-Za-z]+\s+DE\s+\d{4}|\d{1,2}/\d{1,2}/\d{4})",
    ], fuente=texto_paciente)

    f_ini = normalizar_fecha(f_ini_raw)
    f_fin = normalizar_fecha(f_fin_raw)

    if not f_ini or not f_fin:
        todas = sorted(extraer_todas_las_fechas(texto_paciente))
        if len(todas) >= 2:
            if not f_ini:
                f_ini = todas[-2]
            if not f_fin:
                f_fin = todas[-1]
        elif len(todas) == 1 and not f_ini:
            f_ini = todas[0]

    dias = buscar([
        r"Duraci[oó0]n\s*(?:D[ií]as)?\s*[:\n\|\s]*(?:[A-ZÁÉÍÓÚÑ]+\s*)?\(?\s*(\d{1,3})\s*\)?",
        r"D[ií]as\s*[:\n\|\s]*(\d{1,3})\b",
    ], fuente=texto_paciente)

    return {
        "formato": formato,
        "paciente": paciente,
        "cedula": cedula,
        "cargo": cargo,
        "area": area,
        "encontrado_en_bd": encontrado_en_bd,
        "eps": eps,
        "cie10": cie10,
        "criterio": criterio,
        "clasificacion": clasificacion,
        "dias": dias,
        "fecha_inicial": f_ini,
        "fecha_final": f_fin,
        "legible": bool(cedula or cie10 or f_ini or f_fin),
    }


def detectar_mes_indice(fecha_iso):
    try:
        return datetime.strptime(fecha_iso, "%Y-%m-%d").month - 1
    except Exception:
        return 0


# ========================
# PANTALLA DE LOGIN
# ========================
def mostrar_login():
    _, col_centro, _ = st.columns([1, 1.4, 1])
    with col_centro:
        if os.path.exists(LOGO_PATH):
            st.image(LOGO_PATH, width=220)
        st.markdown("### Portal de Gestión de Ausentismo")
        st.caption("Ingresa con tu usuario o número de cédula asignado por Gestión Humana.")

        if not APPS_SCRIPT_URL:
            st.error("Falta configurar `APPS_SCRIPT_URL` en los **Secrets** de Streamlit Cloud.")
            return

        with st.form("form_login"):
            usuario_in = st.text_input("Usuario o Cédula")
            clave_in = st.text_input("Contraseña", type="password")
            btn = st.form_submit_button("Ingresar", use_container_width=True, type="primary")

        if btn:
            try:
                df_u = cargar_usuarios()
                if df_u.empty:
                    st.warning("La pestaña `Usuarios` aún no tiene registros activos.")
                    return
                match = df_u[
                    (df_u["CÉDULA / USUARIO"].str.strip().str.lower() == usuario_in.strip().lower())
                    & (df_u["CONTRASEÑA"].str.strip() == clave_in.strip())
                    & (df_u["ACTIVO"].str.strip().str.upper() == "SI")
                ]
                if not match.empty:
                    st.session_state["usuario"] = match.iloc[0].to_dict()
                    st.rerun()
                else:
                    st.error("Usuario, contraseña incorrectos o cuenta inactiva.")
            except Exception as e:
                st.error(f"Error consultando la hoja Usuarios: {e}")


# ========================
# APLICACIÓN PRINCIPAL
# ========================
if "usuario" not in st.session_state:
    mostrar_login()
    st.stop()

user = st.session_state["usuario"]
rol = user.get("ROL", "COLABORADOR").strip().upper()
nombre_u = user.get("NOMBRE COMPLETO", "")
cedula_u = user.get("CÉDULA / USUARIO", "")

try:
    df_usuarios_bd = cargar_usuarios()
except Exception:
    df_usuarios_bd = pd.DataFrame()

with st.sidebar:
    if os.path.exists(LOGO_PATH):
        st.image(LOGO_PATH, use_container_width=True)
    st.markdown(f"**{nombre_u}**")
    st.caption(f"Rol: `{rol}`")
    st.caption(f"Área: {user.get('ÁREA', '')}")
    if st.button("Cerrar Sesión", use_container_width=True):
        del st.session_state["usuario"]
        st.rerun()

st.markdown(f"""
<div class="sergem-banner">
    <h2>Gestión de Incapacidades y Ausentismo — SERGEM</h2>
    <p>Operador: {nombre_u} | Perfil: {rol} | Control Integral SG-SST y PESV 2027</p>
</div>
""", unsafe_allow_html=True)

if rol in ("ADMIN", "GESTION_HUMANA"):
    tabs = st.tabs(["📤 Registrar / Escanear Incapacidad", "📋 Base de Incapacidades", "👥 Directorio de Usuarios"])
elif rol == "GERENCIA":
    tabs = st.tabs(["📊 Consulta de Incapacidades", "📤 Registrar Incapacidad"])
else:
    tabs = st.tabs(["📤 Subir Mi Incapacidad", "📄 Mis Registros"])

tab_carga = tabs[0] if rol != "GERENCIA" else tabs[1]
with tab_carga:
    st.subheader("Carga con Lector Óptico (PDF o Fotografía)")
    st.markdown("""
    <div class="tip-box">
        <b>Tip para una lectura automática exacta:</b> Sube preferiblemente el <b>PDF original</b> que llega al correo.
        Si subes una foto, asegúrate de que esté derecha, bien iluminada, sin sombras y con los textos completos.
    </div>
    """, unsafe_allow_html=True)

    archivo = st.file_uploader("Sube el soporte de la incapacidad (PDF, JPG o PNG)", type=["pdf", "jpg", "jpeg", "png"])

    datos = {
        "formato": "",
        "paciente": nombre_u if rol == "COLABORADOR" else "",
        "cedula": cedula_u if rol == "COLABORADOR" else "",
        "cargo": user.get("CARGO", "Mensajero") if rol == "COLABORADOR" else "Mensajero",
        "area": user.get("ÁREA", "Operaciones / Mensajería") if rol == "COLABORADOR" else "Operaciones / Mensajería",
        "encontrado_en_bd": False,
        "eps": "",
        "cie10": "",
        "criterio": "A.C.-E.G.",
        "clasificacion": "INICIAL",
        "fecha_inicial": "",
        "fecha_final": "",
        "dias": "",
    }
    texto_crudo = ""
    metodo_lectura = ""

    if archivo:
        with st.spinner("Analizando documento..."):
            texto_crudo, metodo_lectura = extraer_texto_archivo(archivo)
            leidos = parsear_incapacidad(texto_crudo, df_usuarios_bd) if texto_crudo else {"legible": False}
        if not leidos.get("legible"):
            st.warning(
                f"No se pudo detectar claramente la información ({metodo_lectura}). "
                "La imagen puede estar borrosa, con marca de agua fuerte o poca luz. "
                "Sube el PDF original, toma una foto más clara o completa los campos manualmente."
            )
        else:
            st.success(
                f"Documento leído correctamente (**Formato:** {leidos['formato']} | **Motor:** {metodo_lectura}). "
                "Revisa y confirma antes de guardar."
            )
            if leidos.get("encontrado_en_bd"):
                st.info(f"Trabajador encontrado en **Usuarios**: **{leidos['paciente']}** ({leidos['cargo']} — {leidos['area']}).")
            datos.update(leidos)

        if rol in ("ADMIN", "GESTION_HUMANA") and texto_crudo:
            with st.expander("🔍 Ver texto detectado (diagnóstico OCR)"):
                st.text(texto_crudo)

    area_idx = AREAS_OPTS.index(datos["area"]) if datos["area"] in AREAS_OPTS else 0
    fecha_ref_mes = datos["fecha_inicial"] or datos["fecha_final"]

    with st.form("form_guardar_incapacidad"):
        c1, c2, c3 = st.columns(3)
        f_nombre = c1.text_input("Nombre Trabajador", value=datos["paciente"])
        f_cedula = c2.text_input("Cédula", value=datos["cedula"])
        f_eps = c3.text_input("EPS / ARL", value=datos["eps"])

        c4, c5, c6 = st.columns(3)
        f_criterio = c4.selectbox(
            "Tipo de Evento",
            CRITERIOS_OPTS,
            index=CRITERIOS_OPTS.index(datos["criterio"]) if datos["criterio"] in CRITERIOS_OPTS else 3,
        )
        f_cie = c5.text_input("Código CIE-10", value=datos["cie10"])
        f_clasif = c6.selectbox(
            "Clasificación",
            ["INICIAL", "PRÓRROGA"],
            index=1 if datos["clasificacion"] == "PRÓRROGA" else 0,
        )

        c7, c8, c9 = st.columns(3)
        f_ini = c7.text_input("Fecha Inicial (YYYY-MM-DD)", value=datos["fecha_inicial"])
        f_fin = c8.text_input("Fecha Final (YYYY-MM-DD)", value=datos["fecha_final"])
        f_mes = c9.selectbox("Mes del Evento", MESES_LISTA, index=detectar_mes_indice(fecha_ref_mes))

        c10, c11, c12 = st.columns(3)
        f_cargo = c10.text_input("Cargo", value=datos["cargo"])
        f_area = c11.selectbox("Área", AREAS_OPTS, index=area_idx)
        f_ciudad = c12.text_input("Ciudad", value="Cali")

        c13, c14 = st.columns([1, 2])
        f_salario = c13.number_input("Salario Base (COP)", value=1750905, step=50000)
        f_obs = c14.text_input("Observaciones / Soporte", value=archivo.name if archivo else "")

        enviar = st.form_submit_button("Guardar Incapacidad en Google Sheets", type="primary")

    if enviar:
        if not f_nombre or not f_cedula or not f_ini or not f_fin:
            st.error("Por favor completa Nombre, Cédula, Fecha Inicial y Fecha Final.")
        else:
            try:
                nuevo_id = guardar_incapacidad({
                    "mes": f_mes,
                    "cedula": limpiar_numero_doc(f_cedula),
                    "paciente": f_nombre.upper(),
                    "cargo": f_cargo,
                    "area": f_area,
                    "ciudad": f_ciudad,
                    "eps": f_eps,
                    "criterio": f_criterio,
                    "clasificacion": f_clasif,
                    "fecha_inicial": f_ini,
                    "fecha_final": f_fin,
                    "dias_prorroga": 0,
                    "cie10": f_cie.upper(),
                    "salario_base": f_salario,
                    "observaciones": f_obs,
                    "operador": f"{nombre_u} ({rol})",
                })
                st.success(f"Registro guardado correctamente con ID **{nuevo_id}** y registrado en `Trazabilidad`.")
            except Exception as e:
                st.error(f"Error al guardar en Google Sheets: {e}")

if rol in ("ADMIN", "GESTION_HUMANA", "GERENCIA"):
    tab_base = tabs[1] if rol != "GERENCIA" else tabs[0]
    with tab_base:
        st.subheader("Histórico de Incapacidades Registradas")
        try:
            df_inc = cargar_incapacidades()
            if df_inc.empty:
                st.info("Aún no hay incapacidades registradas.")
            else:
                st.dataframe(df_inc, use_container_width=True, hide_index=True)
        except Exception as e:
            st.error(f"No se pudo cargar la base: {e}")

if rol in ("ADMIN", "GESTION_HUMANA"):
    with tabs[2]:
        col_t, col_b = st.columns([3, 1])
        col_t.subheader("Usuarios Registrados en Google Sheets")
        if col_b.button("🔄 Actualizar lista"):
            cargar_usuarios.clear()
            st.rerun()
        try:
            df_u = cargar_usuarios()
            cols_ver = [c for c in df_u.columns if c != "CONTRASEÑA"]
            st.dataframe(df_u[cols_ver], use_container_width=True, hide_index=True)
            st.caption("Para agregar o actualizar mensajeros y contraseñas, hazlo directamente en la pestaña `Usuarios` de Google Sheets.")
        except Exception as e:
            st.error(f"No se pudo cargar la pestaña Usuarios: {e}")

if rol == "COLABORADOR":
    with tabs[1]:
        st.subheader("Mis Incapacidades Reportadas")
        try:
            df_inc = cargar_incapacidades()
            df_mios = df_inc[df_inc["CÉDULA"].str.strip() == cedula_u.strip()]
            if df_mios.empty:
                st.info("Todavía no tienes incapacidades reportadas.")
            else:
                st.dataframe(df_mios, use_container_width=True, hide_index=True)
        except Exception as e:
            st.error(f"Error consultando tus registros: {e}")
