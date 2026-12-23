import io
import os
import re
from datetime import datetime

import gspread
import numpy as np
import pandas as pd
import pdfplumber
import streamlit as st
from google.oauth2.service_account import Credentials
from PIL import Image

# ========================
# CONFIGURACIÓN DE PÁGINA
# ========================
SPREADSHEET_ID = "1InO2u4wnfS5-fboo6hbnm9s4dKHPfe66r2sQJYLbM-U"
ICONO_PATH = "sergem.ico" if os.path.exists("sergem.ico") else "🏥"
LOGO_PATH = "sergemLogo.png"

st.set_page_config(
    page_title="Gestión de Ausentismo — SERGEM",
    page_icon=ICONO_PATH,
    layout="wide",
    initial_sidebar_state="expanded",
)

# Estilos institucionales SERGEM (Azul #1B3B6F y Rojo #C8102E)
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
</style>
""", unsafe_allow_html=True)


# ========================
# CONEXIÓN A GOOGLE SHEETS
# ========================
@st.cache_resource
def obtener_cliente_sheets():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds_dict = dict(st.secrets["gcp_service_account"])
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    return gspread.authorize(creds)


def cargar_usuarios():
    client = obtener_cliente_sheets()
    sh = client.open_by_key(SPREADSHEET_ID).worksheet("Usuarios")
    valores = sh.get_all_values()
    if len(valores) < 3:
        return pd.DataFrame()
    headers = valores[1]
    filas = valores[2:]
    df = pd.DataFrame(filas, columns=headers)
    df = df[df["CÉDULA / USUARIO"].str.strip() != ""]
    return df


def cargar_incapacidades():
    client = obtener_cliente_sheets()
    sh = client.open_by_key(SPREADSHEET_ID).worksheet("Base_Incapacidades")
    valores = sh.get_all_values()
    if len(valores) < 3:
        return pd.DataFrame()
    headers = valores[1]
    filas = valores[2:]
    df = pd.DataFrame(filas, columns=headers)
    df = df[df["ID"].str.strip() != ""]
    return df


def guardar_incapacidad(registro):
    client = obtener_cliente_sheets()
    sh = client.open_by_key(SPREADSHEET_ID).worksheet("Base_Incapacidades")
    valores_id = sh.col_values(1)
    # Buscar la primera fila vacía desde la fila 3
    fila_destino = max(3, len(valores_id) + 1)
    nuevo_id = f"INC-{fila_destino - 2:03d}"

    # Escribir solo columnas de entrada para respetar las fórmulas automáticas de Sheets
    sh.update_cell(fila_destino, 1, nuevo_id)                         # ID
    sh.update_cell(fila_destino, 2, datetime.now().strftime("%Y-%m-%d"))  # FECHA REGISTRO
    sh.update_cell(fila_destino, 3, registro["mes"])                 # MES
    sh.update_cell(fila_destino, 4, 2027)                            # AÑO
    sh.update_cell(fila_destino, 5, registro["cedula"])              # CÉDULA
    sh.update_cell(fila_destino, 6, registro["paciente"])            # NOMBRE
    sh.update_cell(fila_destino, 7, registro["cargo"])               # CARGO
    sh.update_cell(fila_destino, 8, registro["area"])                # ÁREA
    sh.update_cell(fila_destino, 9, registro["ciudad"])              # CIUDAD
    sh.update_cell(fila_destino, 10, "SERGEM")                       # CLIENTE
    sh.update_cell(fila_destino, 11, registro["eps"])                # EPS / ARL
    sh.update_cell(fila_destino, 12, registro["criterio"])           # TIPO EVENTO
    sh.update_cell(fila_destino, 14, registro["clasificacion"])      # CLASIFICACIÓN
    sh.update_cell(fila_destino, 15, registro["fecha_inicial"])      # FECHA INICIAL
    sh.update_cell(fila_destino, 16, registro["fecha_final"])        # FECHA FINAL
    sh.update_cell(fila_destino, 18, registro["dias_prorroga"])      # DÍAS PRÓRROGA
    sh.update_cell(fila_destino, 20, 0)                              # DÍAS CARGADOS
    sh.update_cell(fila_destino, 22, registro["cie10"])              # CÓDIGO CIE-10
    sh.update_cell(fila_destino, 24, registro["salario_base"])       # SALARIO BASE
    sh.update_cell(fila_destino, 29, "Pendiente")                    # ESTADO
    sh.update_cell(fila_destino, 30, registro["observaciones"])      # SOPORTE / OBS
    return nuevo_id


# ========================
# LECTOR ÓPTICO (PDF / OCR)
# ========================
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

    if len(texto.strip()) < 40 and nombre.endswith((".png", ".jpg", ".jpeg")):
        try:
            import easyocr
            reader = easyocr.Reader(["es"], gpu=False)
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

    c_up = (causa + " " + origen).upper()
    criterio = "A.C.-E.G."
    if "TRANSITO" in c_up and ("LABORAL" in c_up or "TRABAJO" in c_up):
        criterio = "A.T.T."
    elif "TRANSITO" in c_up and ("COMÚN" in c_up or "COMUN" in c_up):
        criterio = "A.C.-E.G.-T"
    elif "TRANSITO" in c_up:
        criterio = "A.T."
    elif "LABORAL" in c_up and "ENFERMEDAD" in c_up:
        criterio = "E.L."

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
        "legible": bool(cedula or cie10 or f_ini),
    }


# ========================
# PANTALLA DE LOGIN
# ========================
def mostrar_login():
    col_izq, col_centro, col_der = st.columns([1, 1.4, 1])
    with col_centro:
        if os.path.exists(LOGO_PATH):
            st.image(LOGO_PATH, width=220)
        st.markdown("### Portal de Gestión de Ausentismo")
        st.caption("Ingresa con tu usuario o número de cédula asignado por Gestión Humana.")

        if "gcp_service_account" not in st.secrets:
            st.error(
                "Falta configurar `gcp_service_account` en los **Secrets** de Streamlit Cloud "
                "y compartir la hoja de Google Sheets con el correo de la cuenta de servicio."
            )
            return

        with st.form("form_login"):
            usuario_in = st.text_input("Usuario o Cédula")
            clave_in = st.text_input("Contraseña", type="password")
            btn = st.form_submit_button("Ingresar", use_container_width=True, type="primary")

        if btn:
            try:
                df_u = cargar_usuarios()
                match = df_u[
                    (df_u["CÉDULA / USUARIO"].str.strip().str.lower() == usuario_in.strip().lower())
                    & (df_u["CONTRASEÑA"].str.strip() == clave_in.strip())
                    & (df_u["ACTIVO"].str.strip().str.upper() == "SI")
                ]
                if not match.empty:
                    fila = match.iloc[0].to_dict()
                    st.session_state["usuario"] = fila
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

# Sidebar con logo y perfil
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

# Pestañas según rol
if rol in ("ADMIN", "GESTION_HUMANA"):
    tabs = st.tabs(["📤 Registrar / Escanear Incapacidad", "📋 Base de Incapacidades", "👥 Directorio de Usuarios"])
elif rol == "GERENCIA":
    tabs = st.tabs(["📊 Consulta de Incapacidades", "📤 Registrar Incapacidad"])
else:
    tabs = st.tabs(["📤 Subir Mi Incapacidad", "📄 Mis Registros"])

# Lógica de carga / escáner OCR
tab_carga = tabs[0] if rol != "GERENCIA" else tabs[1]
with tab_carga:
    st.subheader("Carga con Lector Óptico (PDF o Fotografía)")
    archivo = st.file_uploader("Sube el soporte de la incapacidad (PDF, JPG o PNG)", type=["pdf", "jpg", "jpeg", "png"])

    datos = {
        "paciente": nombre_u if rol == "COLABORADOR" else "",
        "cedula": cedula_u if rol == "COLABORADOR" else "",
        "eps": "",
        "cie10": "",
        "criterio": "A.C.-E.G.",
        "clasificacion": "INICIAL",
        "fecha_inicial": "",
        "fecha_final": "",
        "dias": "",
    }

    if archivo:
        with st.spinner("Analizando documento..."):
            texto = extraer_texto_archivo(archivo)
            leidos = parsear_incapacidad(texto) if texto else {"legible": False}
        if not leidos.get("legible"):
            st.warning(
                "No se pudo detectar claramente la información del documento (imagen borrosa, "
                "recortada o escaneada con poca luz). Por favor toma una foto más clara o completa los campos manualmente."
            )
        else:
            st.success("Documento leído correctamente. Revisa y confirma antes de guardar.")
            datos.update(leidos)

    criterios_opts = ["A.T.", "A.T.T.", "E.L.", "A.C.-E.G.", "A.C.-E.G.-T"]
    meses_opts = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
                  "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]
    areas_opts = ["Operaciones / Mensajería", "Administrativo", "Talento Humano", "SST",
                  "Logística / Bodega", "Comercial", "Tecnología / Datos", "Otras Áreas"]

    with st.form("form_guardar_incapacidad"):
        c1, c2, c3 = st.columns(3)
        f_nombre = c1.text_input("Nombre Trabajador", value=datos["paciente"])
        f_cedula = c2.text_input("Cédula", value=datos["cedula"])
        f_eps = c3.text_input("EPS / ARL", value=datos["eps"])

        c4, c5, c6 = st.columns(3)
        f_criterio = c4.selectbox(
            "Tipo de Evento", criterios_opts,
            index=criterios_opts.index(datos["criterio"]) if datos["criterio"] in criterios_opts else 3
        )
        f_cie = c5.text_input("Código CIE-10", value=datos["cie10"])
        f_clasif = c6.selectbox("Clasificación", ["INICIAL", "PRÓRROGA"], index=1 if datos["clasificacion"] == "PRÓRROGA" else 0)

        c7, c8, c9 = st.columns(3)
        f_ini = c7.text_input("Fecha Inicial (YYYY-MM-DD)", value=datos["fecha_inicial"])
        f_fin = c8.text_input("Fecha Final (YYYY-MM-DD)", value=datos["fecha_final"])
        f_mes = c9.selectbox("Mes del Evento", meses_opts)

        c10, c11, c12 = st.columns(3)
        f_cargo = c10.text_input("Cargo", value=user.get("CARGO", "Mensajero"))
        f_area = c11.selectbox("Área", areas_opts)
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
                    "cedula": f_cedula,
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
                })
                st.success(f"Registro guardado correctamente con ID **{nuevo_id}**.")
            except Exception as e:
                st.error(f"Error al guardar en Google Sheets: {e}")

# Pestaña de consulta general (ADMIN / GESTION_HUMANA / GERENCIA)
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

# Pestaña de directorio de usuarios (solo ADMIN y GESTION_HUMANA)
if rol in ("ADMIN", "GESTION_HUMANA"):
    with tabs[2]:
        st.subheader("Usuarios Registrados en Google Sheets")
        try:
            df_u = cargar_usuarios()
            cols_ver = [c for c in df_u.columns if c != "CONTRASEÑA"]
            st.dataframe(df_u[cols_ver], use_container_width=True, hide_index=True)
            st.caption("Para agregar o actualizar mensajeros y contraseñas, hazlo directamente en la pestaña `Usuarios` de Google Sheets.")
        except Exception as e:
            st.error(f"No se pudo cargar la pestaña Usuarios: {e}")

# Pestaña de historial propio (COLABORADOR)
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
