from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import secrets
import socket
from typing import Optional
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from app.database import db_manager
from app.models import (
    BitacoraCreateRequest,
    EditarCircuitoRequest,
    HoneypotConfigRequest,
    HoneypotEventoRequest,
    LoginRequest,
    NuevoCircuitoRequest,
    OptimizarRiegoIARequest,
    RegisterRequest,
    RiegoManualRequest,
    TelemetriaIoTInput,
    ToggleValvulaRequest,
)
from app.security import create_access_token, get_current_user, hash_password, verify_password
from app.services.ai_service import ai_service

app = FastAPI(
    title="AgroSmart Hydro-Soil API",
    description=(
        "Sistema Integral para la Gestión y Optimización de Riegos Agrícolas (Rodado e Hidropónico). "
        "Incluye integración con MongoDB, 2 Modelos de IA (Minería de Texto para Plagas y Previsión/Optimización de Riego) "
        "y Gestión Multi-Circuito IoT para ESP32."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def detect_local_lan_ip() -> str:
    """Detecta automáticamente la IPv4 local activa de la PC en la red Wi-Fi/LAN."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127.") and not ip.startswith("192.168.56."):
            return ip
    except OSError:
        pass
    return "192.168.1.69"


def _user_id(current_user: dict) -> str:
    return current_user.get("agricultor_id", "AGR-UTC-01")


def _get_user_circuit(dispositivo_id: str, agricultor_id: str) -> dict:
    circuito = db_manager.find_one("dispositivos_seguridad", {"dispositivo_id": dispositivo_id})
    if not circuito:
        raise HTTPException(status_code=404, detail="Circuito ESP32 no encontrado.")
    if circuito.get("agricultor_id") != agricultor_id:
        raise HTTPException(status_code=403, detail="No tienes permiso para acceder a este circuito.")
    return circuito


# ==============================================================================
# 0. ESTADO DEL SISTEMA Y SEED DE BASE DE DATOS
# ==============================================================================
@app.get("/api/status")
def get_system_status():
    return {
        "sistema": "AgroSmart Hydro-Soil API",
        "timestamp": now_iso(),
        "database": {
            "using_mongodb": db_manager.using_mongodb,
            "status": db_manager.connection_status,
        },
        "ia_models": ai_service.get_status(),
    }


@app.post("/api/seed")
def seed_database(_: dict = Depends(get_current_user)):
    counts = db_manager.reset_seed_data()
    return {
        "mensaje": "Datos de prueba restaurados correctamente en las colecciones.",
        "colecciones": counts,
        "using_mongodb": db_manager.using_mongodb,
    }


# ==============================================================================
# 1. AUTENTICACIÓN Y USUARIOS (LOGIN)
# ==============================================================================
@app.post("/api/auth/login")
def login(req: LoginRequest):
    usuarios = db_manager.find_all("usuarios")
    user = next(
        (
            u
            for u in usuarios
            if u.get("email", "").lower() == req.email.strip().lower()
            and verify_password(req.password, u.get("password", ""))
        ),
        None,
    )
    if not user:
        raise HTTPException(status_code=401, detail="Credenciales incorrectas. Verifica tu correo y contraseña.")

    # Migración transparente a hash PBKDF2 si el usuario estaba en texto plano
    stored_pw = user.get("password", "")
    if not stored_pw.startswith("pbkdf2_sha256$") and user.get("_id"):
        db_manager.update_one("usuarios", {"_id": user["_id"]}, {"password": hash_password(req.password)})

    token = create_access_token(
        {
            "sub": str(user.get("_id")),
            "email": user.get("email"),
            "rol": user.get("rol"),
            "agricultor_id": user.get("agricultor_id", "AGR-UTC-01"),
        }
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "usuario": {
            "_id": user.get("_id"),
            "agricultor_id": user.get("agricultor_id", "AGR-UTC-01"),
            "nombre": user.get("nombre"),
            "email": user.get("email"),
            "rol": user.get("rol"),
            "unidad_produccion": user.get("unidad_produccion", "Rancho Experimental UTC"),
        },
    }


@app.post("/api/auth/register")
def register(req: RegisterRequest):
    usuarios = db_manager.find_all("usuarios")
    if any(u.get("email", "").lower() == req.email.strip().lower() for u in usuarios):
        raise HTTPException(status_code=400, detail="El correo electrónico ya está registrado.")

    agricultor_id = req.agricultor_id or f"AGR-UTC-{len(usuarios) + 1:02d}"
    nuevo_usuario = db_manager.insert_one(
        "usuarios",
        {
            "agricultor_id": agricultor_id,
            "nombre": req.nombre.strip(),
            "email": req.email.strip().lower(),
            "password": hash_password(req.password),
            "rol": req.rol,
            "unidad_produccion": "Rancho Experimental UTC - Calvillo",
        },
        prefix="usr",
    )
    token = create_access_token(
        {
            "sub": str(nuevo_usuario["_id"]),
            "email": nuevo_usuario["email"],
            "rol": nuevo_usuario["rol"],
            "agricultor_id": nuevo_usuario["agricultor_id"],
        }
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "usuario": {
            "_id": nuevo_usuario["_id"],
            "agricultor_id": nuevo_usuario["agricultor_id"],
            "nombre": nuevo_usuario["nombre"],
            "email": nuevo_usuario["email"],
            "rol": nuevo_usuario["rol"],
            "unidad_produccion": nuevo_usuario["unidad_produccion"],
        },
    }


# ==============================================================================
# 2. DASHBOARD PRINCIPAL CONSOLIDADO
# ==============================================================================
@app.get("/api/dashboard")
def get_dashboard(
    dispositivo_id: Optional[str] = None,
    tipo_cultivo: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    uid = _user_id(current_user)
    with ThreadPoolExecutor(max_workers=6) as pool:
        f_circ = pool.submit(db_manager.find_many, "dispositivos_seguridad", {"agricultor_id": uid})
        f_lec = pool.submit(db_manager.find_many, "lecturas_sensores", {"agricultor_id": uid})
        f_rut = pool.submit(db_manager.find_many, "rutinas_riego", {"agricultor_id": uid})
        f_bit = pool.submit(db_manager.find_many, "bitacoras_sensores", {"agricultor_id": uid})
        f_hp_cfg = pool.submit(db_manager.find_one, "honeypot_configs", {"agricultor_id": uid})
        f_hp_ev = pool.submit(db_manager.find_many, "honeypot_eventos", {"agricultor_id": uid})

        circuitos = f_circ.result()
        lecturas = f_lec.result()
        rutinas = f_rut.result()
        bitacoras = f_bit.result()
        hp_config = f_hp_cfg.result()
        honeypot_eventos = f_hp_ev.result()

    bitacoras.sort(key=lambda x: x.get("fecha_registro", ""), reverse=True)
    honeypot_eventos.sort(key=lambda x: x.get("timestamp", ""), reverse=True)

    if hp_config and hp_config.get("activo", True):
        honeypot_resumen = {
            "configurado": True,
            "nodo": hp_config.get("nombre_nodo", "agrosmart_honeypot (Conpot ICS/SCADA)"),
            "vm_ip": hp_config.get("vm_ip", "192.168.120.52"),
            "dozzle_url": hp_config.get("dozzle_url", f"http://{hp_config.get('vm_ip')}:{hp_config.get('dozzle_port', 8080)}"),
            "technodrome_url": hp_config.get("technodrome_url", f"http://{hp_config.get('vm_ip')}:{hp_config.get('technodrome_port', 8800)}"),
            "protocolos_activos": [
                f"HTTP Technodrome ({hp_config.get('technodrome_port', 8800)})",
                "Modbus TCP (5020)",
                "S7Comm (10201)",
                "FTP (2121)",
                "TFTP (6969)",
                "SNMP (16100)",
                "BACnet (47808)",
                "IPMI (6230)",
                "ENIP (44818)",
            ],
            "eventos": honeypot_eventos,
        }
    else:
        honeypot_resumen = {
            "configurado": False,
            "nodo": "",
            "vm_ip": "",
            "dozzle_url": "",
            "technodrome_url": "",
            "protocolos_activos": [],
            "eventos": [],
        }

    if dispositivo_id and dispositivo_id != "todos":
        lecturas_filtradas = [l for l in lecturas if l.get("dispositivo_id") == dispositivo_id]
        rutinas_filtradas = [
            r for r in rutinas if r.get("dispositivo_id") == dispositivo_id or r.get("sector_id") in [
                c.get("sector_id") for c in circuitos if c.get("dispositivo_id") == dispositivo_id
            ]
        ]
    else:
        lecturas_filtradas = lecturas
        rutinas_filtradas = rutinas

    if tipo_cultivo and tipo_cultivo != "todos":
        lecturas_filtradas = [l for l in lecturas_filtradas if l.get("tipo_cultivo") == tipo_cultivo]

    # Ordenar lecturas más recientes primero
    lecturas_filtradas.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    ultima_lectura = lecturas_filtradas[0] if lecturas_filtradas else (lecturas[0] if lecturas else None)

    total_intentos_intrusion = sum(
        c.get("seguridad", {}).get("intentos_no_autorizados", 0) for c in circuitos
    )
    valvulas_activas = sum(1 for c in circuitos if c.get("valvula_abierta") is True)
    alertas_plagas = [
        b
        for b in bitacoras
        if b.get("procesamiento_ia", {}).get("nivel_urgencia") in ["Alta", "Crítica"]
    ]

    return {
        "resumen": {
            "total_circuitos": len(circuitos),
            "valvulas_abiertas": valvulas_activas,
            "total_lecturas": len(lecturas),
            "rutinas_activas": sum(1 for r in rutinas if r.get("estado") in ["Programado", "En Curso", "Manual Activo"]),
            "alertas_plagas_activas": len(alertas_plagas),
            "intentos_no_autorizados_totales": total_intentos_intrusion,
            "honeypot_eventos_total": len(honeypot_eventos),
        },
        "ultima_lectura": ultima_lectura,
        "lecturas_recientes": lecturas_filtradas[:8],
        "circuitos": circuitos,
        "rutinas_recientes": rutinas_filtradas[:6],
        "bitacoras_recientes": bitacoras[:5],
        "honeypot_recientes": honeypot_eventos[:6],
        "honeypot": honeypot_resumen,
        "estado_ia": ai_service.get_status(),
        "database_status": db_manager.connection_status,
    }


# ==============================================================================
# 3. LECTURAS DE SENSORES (`lecturas_sensores`)
# ==============================================================================
@app.get("/api/lecturas")
def listar_lecturas(
    dispositivo_id: Optional[str] = None,
    tipo_cultivo: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    uid = _user_id(current_user)
    lecturas = db_manager.find_many("lecturas_sensores", {"agricultor_id": uid})
    if dispositivo_id and dispositivo_id != "todos":
        lecturas = [l for l in lecturas if l.get("dispositivo_id") == dispositivo_id]
    if tipo_cultivo and tipo_cultivo != "todos":
        lecturas = [l for l in lecturas if l.get("tipo_cultivo") == tipo_cultivo]
    lecturas.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    return lecturas


@app.post("/api/lecturas/simular")
def simular_nueva_lectura(req: OptimizarRiegoIARequest, current_user: dict = Depends(get_current_user)):
    """Permite simular o registrar una lectura de sensores desde la interfaz web calculando la evaporación predicha por IA."""
    uid = _user_id(current_user)
    _get_user_circuit(req.dispositivo_id, uid)
    humedad = req.humedad_suelo if req.humedad_suelo is not None else 44.0
    ph = req.ph if req.ph is not None else 6.2
    ec = req.electroconductividad if req.electroconductividad is not None else 1.8

    pred_ia = ai_service.optimizar_riego(
        humedad_suelo=humedad,
        ph=ph,
        electroconductividad=ec,
        tipo_cultivo=req.tipo_cultivo,
    )

    nueva_lectura = {
        "agricultor_id": uid,
        "dispositivo_id": req.dispositivo_id,
        "timestamp": now_iso(),
        "tipo_cultivo": req.tipo_cultivo,
        "lecturas": {
            "electroconductividad": round(ec, 2),
            "evaporacion_predicha": pred_ia["evaporacion_predicha"],
            "humedad_suelo": round(humedad, 1),
            "ph": round(ph, 2),
        },
        "ubicacion": {
            "coordenadas": [21.8469, -102.7188],
            "sector": req.sector_id,
        },
    }
    guardada = db_manager.insert_one("lecturas_sensores", nueva_lectura, prefix="lec")
    return guardada


# ==============================================================================
# 4. RUTINAS DE RIEGO: MANUALES Y OPTIMIZADAS CON IA (`rutinas_riego`)
# ==============================================================================
@app.get("/api/rutinas")
def listar_rutinas(dispositivo_id: Optional[str] = None, current_user: dict = Depends(get_current_user)):
    uid = _user_id(current_user)
    rutinas = db_manager.find_many("rutinas_riego", {"agricultor_id": uid})
    if dispositivo_id and dispositivo_id != "todos":
        rutinas = [r for r in rutinas if r.get("dispositivo_id") == dispositivo_id]
    return rutinas


@app.post("/api/rutinas/manual")
def crear_riego_manual(req: RiegoManualRequest, current_user: dict = Depends(get_current_user)):
    """Configura un riego manual para un circuito ESP32 específico y abre la electroválvula si ejecutar_ahora=True."""
    uid = _user_id(current_user)
    _get_user_circuit(req.dispositivo_id, uid)
    estado_rutina = "Manual Activo" if req.ejecutar_ahora else "Programado"
    fecha = req.fecha_programada if req.fecha_programada else now_iso()

    nueva_rutina = {
        "agricultor_id": uid,
        "dispositivo_id": req.dispositivo_id,
        "sector_id": req.sector_id,
        "tipo_cultivo": req.tipo_cultivo,
        "modo": "manual",
        "algoritmo_utilizado": "Configuración Manual de Operador",
        "estado": estado_rutina,
        "fecha_programada": fecha,
        "parametros_optimizados": {
            "duracion_minutos": req.duracion_minutos,
            "volumen_agua_litros": req.volumen_agua_litros,
            "mezcla_fertirriego": {
                "nutriente_a": req.nutriente_a,
                "nutriente_b": req.nutriente_b,
            },
        },
    }
    doc = db_manager.insert_one("rutinas_riego", nueva_rutina, prefix="rut")

    # Si se ordena ejecutar ahora, abrimos la electroválvula del circuito ESP32 correspondiente
    if req.ejecutar_ahora:
        db_manager.update_one(
            "dispositivos_seguridad",
            {"dispositivo_id": req.dispositivo_id},
            {
                "valvula_abierta": True,
                "estado_actual": "En Riego Manual",
                "seguridad.ultimo_acceso_autorizado": now_iso(),
            },
        )

    return doc


@app.post("/api/rutinas/optimizar-ia")
def generar_rutina_optimizada_ia(req: OptimizarRiegoIARequest, current_user: dict = Depends(get_current_user)):
    """
    Ejecuta el Modelo 2 de IA (Previsión de Evaporación + Optimización Genética/Heurística)
    usando las últimas lecturas del circuito ESP32 o los valores enviados, y guarda la rutina en `rutinas_riego`.
    """
    uid = _user_id(current_user)
    circuito = _get_user_circuit(req.dispositivo_id, uid)
    area_m2 = circuito.get("area_cobertura_m2", 250.0) if circuito else 250.0

    # Buscar última lectura del circuito si no se enviaron parámetros manuales
    lecturas = [
        l for l in db_manager.find_all("lecturas_sensores") if l.get("dispositivo_id") == req.dispositivo_id
    ]
    lecturas.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    ultima = lecturas[0]["lecturas"] if lecturas else {}

    humedad = req.humedad_suelo if req.humedad_suelo is not None else ultima.get("humedad_suelo", 42.0)
    ph = req.ph if req.ph is not None else ultima.get("ph", 6.2)
    ec = req.electroconductividad if req.electroconductividad is not None else ultima.get("electroconductividad", 1.8)

    resultado_ia = ai_service.optimizar_riego(
        humedad_suelo=humedad,
        ph=ph,
        electroconductividad=ec,
        tipo_cultivo=req.tipo_cultivo,
        area_cobertura_m2=area_m2,
    )

    nueva_rutina = {
        "agricultor_id": uid,
        "dispositivo_id": req.dispositivo_id,
        "sector_id": req.sector_id,
        "tipo_cultivo": req.tipo_cultivo,
        "modo": "automatico_ia",
        "algoritmo_utilizado": resultado_ia["algoritmo_utilizado"],
        "estado": "Programado",
        "fecha_programada": now_iso(),
        "parametros_optimizados": resultado_ia["parametros_optimizados"],
    }
    guardada = db_manager.insert_one("rutinas_riego", nueva_rutina, prefix="rut")
    return {
        "rutina": guardada,
        "evaporacion_predicha": resultado_ia["evaporacion_predicha"],
        "lecturas_base": {
            "humedad_suelo": humedad,
            "ph": ph,
            "electroconductividad": ec,
        },
    }


@app.patch("/api/rutinas/{rutina_id}/estado")
def actualizar_estado_rutina(rutina_id: str, estado: str, current_user: dict = Depends(get_current_user)):
    uid = _user_id(current_user)
    existente = db_manager.find_one("rutinas_riego", {"_id": rutina_id})
    if not existente:
        raise HTTPException(status_code=404, detail="Rutina no encontrada.")
    if existente.get("agricultor_id") != uid:
        raise HTTPException(status_code=403, detail="No tienes permiso para modificar esta rutina.")
    rutina = db_manager.update_one("rutinas_riego", {"_id": rutina_id}, {"estado": estado})

    # Sincronizar estado de válvula del circuito si pasa a En Curso o Completado
    disp_id = rutina.get("dispositivo_id")
    if disp_id:
        if estado in ["En Curso", "Manual Activo"]:
            db_manager.update_one(
                "dispositivos_seguridad",
                {"dispositivo_id": disp_id},
                {"valvula_abierta": True, "estado_actual": "En Riego"},
            )
        elif estado in ["Completado", "Cancelado"]:
            db_manager.update_one(
                "dispositivos_seguridad",
                {"dispositivo_id": disp_id},
                {"valvula_abierta": False, "estado_actual": "Activo"},
            )
    return rutina


@app.delete("/api/rutinas/{rutina_id}")
def eliminar_rutina(rutina_id: str, current_user: dict = Depends(get_current_user)):
    uid = _user_id(current_user)
    existente = db_manager.find_one("rutinas_riego", {"_id": rutina_id})
    if not existente:
        raise HTTPException(status_code=404, detail="Rutina no encontrada.")
    if existente.get("agricultor_id") != uid:
        raise HTTPException(status_code=403, detail="No tienes permiso para eliminar esta rutina.")
    db_manager.delete_one("rutinas_riego", {"_id": rutina_id})
    return {"eliminado": True, "_id": rutina_id}


# ==============================================================================
# 5. BITÁCORAS DE CAMPO Y DETECCIÓN DE PLAGAS IA (`bitacoras_sensores`)
# ==============================================================================
@app.get("/api/bitacoras")
def listar_bitacoras(current_user: dict = Depends(get_current_user)):
    uid = _user_id(current_user)
    bitacoras = db_manager.find_many("bitacoras_sensores", {"agricultor_id": uid})
    bitacoras.sort(key=lambda x: x.get("fecha_registro", ""), reverse=True)
    return bitacoras


@app.post("/api/ia/analizar-texto")
def previsualizar_analisis_plagas(payload: dict, _: dict = Depends(get_current_user)):
    """Permite probar en vivo el Modelo 1 (Minería de Texto) sin guardar todavía en BD."""
    texto = payload.get("texto_raw", "")
    if not texto.strip():
        raise HTTPException(status_code=400, detail="El texto de la bitácora no puede estar vacío.")
    return ai_service.analizar_bitacora_plagas(texto)


@app.post("/api/bitacoras")
def crear_bitacora_con_ia(req: BitacoraCreateRequest, current_user: dict = Depends(get_current_user)):
    """
    Recibe `texto_raw` del agricultor, ejecuta el Modelo 1 de Minería de Texto para detectar plagas,
    extraer palabras clave y calcular urgencia, y almacena el documento en `bitacoras_sensores`.
    """
    uid = _user_id(current_user)
    procesamiento = ai_service.analizar_bitacora_plagas(req.texto_raw)
    nueva_bitacora = {
        "agricultor_id": uid,
        "dispositivo_id": req.dispositivo_id,
        "sector_id": req.sector_id,
        "fecha_registro": now_iso(),
        "texto_raw": req.texto_raw,
        "procesamiento_ia": procesamiento,
    }
    return db_manager.insert_one("bitacoras_sensores", nueva_bitacora, prefix="bit")


@app.delete("/api/bitacoras/{bitacora_id}")
def eliminar_bitacora(bitacora_id: str, current_user: dict = Depends(get_current_user)):
    uid = _user_id(current_user)
    existente = db_manager.find_one("bitacoras_sensores", {"_id": bitacora_id})
    if not existente:
        raise HTTPException(status_code=404, detail="Bitácora no encontrada.")
    if existente.get("agricultor_id") != uid:
        raise HTTPException(status_code=403, detail="No tienes permiso para eliminar esta bitácora.")
    db_manager.delete_one("bitacoras_sensores", {"_id": bitacora_id})
    return {"eliminado": True, "_id": bitacora_id}


# ==============================================================================
# 6. GESTIÓN MULTI-CIRCUITO ESP32 Y SEGURIDAD (`dispositivos_seguridad`)
# ==============================================================================
@app.get("/api/circuitos")
def listar_circuitos(current_user: dict = Depends(get_current_user)):
    uid = _user_id(current_user)
    return db_manager.find_many("dispositivos_seguridad", {"agricultor_id": uid})


@app.post("/api/circuitos")
def agregar_nuevo_circuito(req: NuevoCircuitoRequest, current_user: dict = Depends(get_current_user)):
    """
    Registra un nuevo circuito de riego con ESP32 para cubrir una nueva área/sector,
    generando automáticamente su token criptográfico en `dispositivos_seguridad`.
    """
    uid = _user_id(current_user)
    disp_id = req.dispositivo_id.strip().upper()
    existente = db_manager.find_one("dispositivos_seguridad", {"dispositivo_id": disp_id})
    if existente:
        raise HTTPException(
            status_code=400,
            detail=f"Ya existe un circuito registrado con el ID '{disp_id}'.",
        )

    token = f"ags_tok_{secrets.token_hex(10)}"
    sensores = req.sensores or ["humedad_suelo", "ph", "ec", "valvula"]
    nuevo_circuito = {
        "agricultor_id": uid,
        "dispositivo_id": disp_id,
        "nombre_circuito": req.nombre_circuito.strip(),
        "sector_id": req.sector_id.strip(),
        "tipo_cultivo": req.tipo_cultivo,
        "estado_actual": "Activo",
        "valvula_abierta": False,
        "area_cobertura_m2": req.area_cobertura_m2,
        "tipo": f"ESP32 ({len(sensores)} componentes)",
        "sensores": sensores,
        "seguridad": {
            "intentos_no_autorizados": 0,
            "ip_asignada": req.ip_asignada,
            "token_autenticacion": token,
            "ultimo_acceso_autorizado": now_iso(),
        },
    }
    creado = db_manager.insert_one("dispositivos_seguridad", nuevo_circuito, prefix="disp")

    # Crear lectura inicial para que el nuevo circuito tenga telemetría inmediata en el Dashboard
    db_manager.insert_one(
        "lecturas_sensores",
        {
            "agricultor_id": uid,
            "dispositivo_id": creado["dispositivo_id"],
            "timestamp": now_iso(),
            "tipo_cultivo": req.tipo_cultivo,
            "lecturas": {
                "electroconductividad": 2.1 if req.tipo_cultivo == "hidroponico" else 1.6,
                "evaporacion_predicha": 2.9 if req.tipo_cultivo == "hidroponico" else 4.1,
                "humedad_suelo": 75.0 if req.tipo_cultivo == "hidroponico" else 46.0,
                "ph": 5.9 if req.tipo_cultivo == "hidroponico" else 6.5,
            },
            "ubicacion": {
                "coordenadas": [21.8469, -102.7188],
                "sector": req.sector_id.strip(),
            },
        },
        prefix="lec",
    )
    return creado


@app.post("/api/circuitos/{dispositivo_id}/valvula")
def controlar_valvula_circuito(dispositivo_id: str, req: ToggleValvulaRequest, current_user: dict = Depends(get_current_user)):
    """Abre o cierra directamente la electroválvula de un circuito ESP32 y registra la acción."""
    uid = _user_id(current_user)
    circuito = _get_user_circuit(dispositivo_id, uid)

    nuevo_estado = "En Riego Manual" if req.abrir_valvula else "Activo"
    actualizado = db_manager.update_one(
        "dispositivos_seguridad",
        {"dispositivo_id": dispositivo_id},
        {
            "valvula_abierta": req.abrir_valvula,
            "estado_actual": nuevo_estado,
            "seguridad.ultimo_acceso_autorizado": now_iso(),
        },
    )

    if req.abrir_valvula:
        db_manager.insert_one(
            "rutinas_riego",
            {
                "agricultor_id": uid,
                "dispositivo_id": dispositivo_id,
                "sector_id": circuito.get("sector_id", "Sector Principal"),
                "tipo_cultivo": circuito.get("tipo_cultivo", "rodado"),
                "modo": "manual",
                "algoritmo_utilizado": "Activación Directa de Válvula (Manual)",
                "estado": "Manual Activo",
                "fecha_programada": now_iso(),
                "parametros_optimizados": {
                    "duracion_minutos": req.duracion_minutos,
                    "volumen_agua_litros": req.volumen_agua_litros,
                    "mezcla_fertirriego": {
                        "nutriente_a": req.nutriente_a,
                        "nutriente_b": req.nutriente_b,
                    },
                },
            },
            prefix="rut",
        )

    return actualizado


@app.post("/api/circuitos/{dispositivo_id}/rotar-token")
def rotar_token_seguridad(dispositivo_id: str, current_user: dict = Depends(get_current_user)):
    """Renueva el token de autenticación del ESP32 y reinicia el contador de intentos no autorizados."""
    _get_user_circuit(dispositivo_id, _user_id(current_user))

    nuevo_token = f"ags_tok_{secrets.token_hex(10)}"
    actualizado = db_manager.update_one(
        "dispositivos_seguridad",
        {"dispositivo_id": dispositivo_id},
        {
            "estado_actual": "Activo",
            "seguridad.token_autenticacion": nuevo_token,
            "seguridad.intentos_no_autorizados": 0,
            "seguridad.ultimo_acceso_autorizado": now_iso(),
        },
    )
    return actualizado


@app.post("/api/circuitos/{dispositivo_id}/simular-intruso")
def simular_intento_no_autorizado(dispositivo_id: str, current_user: dict = Depends(get_current_user)):
    """Simula un intento de manipulación de válvula sin token válido (demostración de Seguridad Informática)."""
    circuito = _get_user_circuit(dispositivo_id, _user_id(current_user))

    intentos = circuito.get("seguridad", {}).get("intentos_no_autorizados", 0) + 1
    estado = "Alerta Seguridad" if intentos >= 3 else circuito.get("estado_actual", "Activo")
    actualizado = db_manager.update_one(
        "dispositivos_seguridad",
        {"dispositivo_id": dispositivo_id},
        {
            "estado_actual": estado,
            "seguridad.intentos_no_autorizados": intentos,
        },
    )
    return actualizado


@app.put("/api/circuitos/{dispositivo_id}")
def editar_circuito(dispositivo_id: str, req: EditarCircuitoRequest, current_user: dict = Depends(get_current_user)):
    """Actualiza datos del circuito y su lista de sensores/componentes para regenerar el firmware .ino."""
    _get_user_circuit(dispositivo_id, _user_id(current_user))
    sensores = req.sensores or ["humedad_suelo", "ph", "ec", "valvula"]
    actualizado = db_manager.update_one(
        "dispositivos_seguridad",
        {"dispositivo_id": dispositivo_id},
        {
            "nombre_circuito": req.nombre_circuito.strip(),
            "sector_id": req.sector_id.strip(),
            "tipo_cultivo": req.tipo_cultivo,
            "area_cobertura_m2": req.area_cobertura_m2,
            "sensores": sensores,
            "tipo": f"ESP32 ({len(sensores)} componentes)",
            "seguridad.ip_asignada": req.ip_asignada.strip(),
        },
    )
    return actualizado


@app.get("/api/circuitos/{dispositivo_id}/codigo-ino")
def obtener_codigo_arduino_esp32(dispositivo_id: str, current_user: dict = Depends(get_current_user)):
    """Genera el código C++ (.ino) personalizado según los sensores/componentes configurados en el circuito."""
    circuito = _get_user_circuit(dispositivo_id, _user_id(current_user))

    token = circuito.get("seguridad", {}).get("token_autenticacion", "ags_tok_default")
    sector = circuito.get("sector_id", "Sector Norte")
    tipo_cultivo = circuito.get("tipo_cultivo", "rodado")
    nombre = circuito.get("nombre_circuito", dispositivo_id)
    sensores = circuito.get("sensores") or ["humedad_suelo", "ph", "ec", "valvula"]

    has_humedad = "humedad_suelo" in sensores
    has_ph = "ph" in sensores
    has_ec = "ec" in sensores
    has_dht11 = "dht11" in sensores
    has_lluvia = "lluvia" in sensores
    has_flujo = "flujo" in sensores
    has_valvula = "valvula" in sensores

    includes = ["#include <WiFi.h>", "#include <HTTPClient.h>"]
    if has_dht11:
        includes.append("#include <DHT.h> // Instalar 'DHT sensor library' de Adafruit en Gestor de Librerías")

    pines = []
    if has_humedad:
        pines.append("const int PIN_SENSOR_HUMEDAD = 34; // Humedad del suelo (ADC)")
    if has_ph:
        pines.append("const int PIN_SENSOR_PH      = 35; // Sensor pH (ADC)")
    if has_ec:
        pines.append("const int PIN_SENSOR_EC      = 32; // Electroconductividad (ADC)")
    if has_dht11:
        pines.append("const int PIN_DHT11          = 4;  // DHT11 Temp/Humedad Ambiental")
        pines.append("DHT dht(PIN_DHT11, DHT11);")
    if has_lluvia:
        pines.append("const int PIN_SENSOR_LLUVIA  = 33; // Sensor de Lluvia (Digital/ADC)")
    if has_flujo:
        pines.append("const int PIN_SENSOR_FLUJO   = 27; // Sensor de Caudal YF-S201")
    if has_valvula:
        pines.append("const int PIN_RELE_VALVULA   = 26; // Relevador Electroválvula")

    setup_lines = ["  Serial.begin(115200);"]
    if has_valvula:
        setup_lines.append("  pinMode(PIN_RELE_VALVULA, OUTPUT);")
        setup_lines.append("  digitalWrite(PIN_RELE_VALVULA, LOW);")
    if has_dht11:
        setup_lines.append("  dht.begin();")
    if has_lluvia:
        setup_lines.append("  pinMode(PIN_SENSOR_LLUVIA, INPUT_PULLUP);")
    if has_flujo:
        setup_lines.append("  pinMode(PIN_SENSOR_FLUJO, INPUT_PULLUP);")

    read_lines = []
    json_parts = []
    if has_humedad:
        read_lines.append("    float humedadSuelo = constrain(map(analogRead(PIN_SENSOR_HUMEDAD), 4095, 1200, 0, 100), 0, 100);")
        json_parts.append('"\\"humedad_suelo\\":" + String(humedadSuelo, 1)')
    if has_ph:
        read_lines.append("    float phVal = constrain(7.0 + ((2.5 - (analogRead(PIN_SENSOR_PH) * (3.3 / 4095.0))) / 0.18), 3.5, 9.5);")
        json_parts.append('"\\"ph\\":" + String(phVal, 2)')
    if has_ec:
        read_lines.append("    float ecVal = constrain((analogRead(PIN_SENSOR_EC) * (3.3 / 4095.0)) * 1.45, 0.2, 4.5);")
        json_parts.append('"\\"electroconductividad\\":" + String(ecVal, 2)')
    if has_dht11:
        read_lines.append("    float tempAmb = dht.readTemperature();")
        read_lines.append("    float humAmb  = dht.readHumidity();")
        json_parts.append('"\\"temperatura_amb\\":" + String(isnan(tempAmb) ? 0.0 : tempAmb, 1)')
        json_parts.append('"\\"humedad_amb\\":" + String(isnan(humAmb) ? 0.0 : humAmb, 1)')
    if has_lluvia:
        read_lines.append("    bool lluvia = digitalRead(PIN_SENSOR_LLUVIA) == LOW;")
        json_parts.append('"\\"lluvia_detectada\\":" + String(lluvia ? "true" : "false")')
    if has_flujo:
        read_lines.append("    int pulsosFlujo = pulseIn(PIN_SENSOR_FLUJO, HIGH, 25000);")
        json_parts.append('"\\"caudal_lpm\\":" + String(pulsosFlujo > 0 ? (pulsosFlujo / 7.5) : 0.0, 2)')
    lecturas_cpp = ' + ", " + '.join(json_parts) if json_parts else '""'
    payload_cpp = (
        '"{\\"dispositivo_id\\":\\"" + String(DISPOSITIVO_ID) + '
        '"\\",\\"tipo_cultivo\\":\\"" + String(TIPO_CULTIVO) + '
        '"\\",\\"lecturas\\":{" + ' + lecturas_cpp + ' + '
        '"},\\"ubicacion\\":{\\"sector\\":\\"" + String(SECTOR_RIEGO) + "\\"}}"'
    )

    valve_block = ""
    if has_valvula:
        valve_block = f"""
    // 2. Consultar estado de electroválvula (Manual o IA)
    http.begin(String(BACKEND_BASE_URL) + "/api/iot/comando/{dispositivo_id}");
    http.addHeader("X-Device-Token", TOKEN_AUTENTICACION);
    if (http.GET() == 200) {{
      String res = http.getString();
      bool abrir = res.indexOf("\\"abrir_valvula\\":true") != -1;
      digitalWrite(PIN_RELE_VALVULA, abrir ? HIGH : LOW);
    }}
    http.end();"""

    backend_ip = detect_local_lan_ip()

    codigo_ino = f"""// ============================================================================
// FIRMWARE GENERADO AUTOMÁTICAMENTE — {nombre}
// ID Dispositivo: {dispositivo_id} | Sector: {sector}
// Componentes: {", ".join(sensores)}
// ============================================================================
{chr(10).join(includes)}

const char* WIFI_SSID          = "TU_RED_WIFI";
const char* WIFI_PASSWORD      = "TU_PASSWORD_WIFI";
const char* BACKEND_BASE_URL   = "http://{backend_ip}:8000";

const char* DISPOSITIVO_ID      = "{dispositivo_id}";
const char* TOKEN_AUTENTICACION = "{token}";
const char* TIPO_CULTIVO        = "{tipo_cultivo}";
const char* SECTOR_RIEGO        = "{sector}";

{chr(10).join(pines)}

void setup() {{
{chr(10).join(setup_lines)}
  WiFi.mode(WIFI_STA);
  WiFi.disconnect(true);
  delay(300);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Conectando a WiFi");
  int intentos = 0;
  while (WiFi.status() != WL_CONNECTED) {{
    delay(500);
    Serial.print(".");
    if (++intentos % 20 == 0) {{
      Serial.printf(" [status=%d]\\n", WiFi.status());
      WiFi.disconnect(true);
      WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    }}
  }}
  Serial.println("\\nConectado! IP: " + WiFi.localIP().toString());
}}

void loop() {{
  if (WiFi.status() == WL_CONNECTED) {{
{chr(10).join(read_lines)}

    String payload = {payload_cpp};
    String url = String(BACKEND_BASE_URL) + "/api/iot/telemetria";

    HTTPClient http;
    http.setTimeout(5000);
    http.begin(url);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Token", TOKEN_AUTENTICACION);
    int httpCode = http.POST(payload);
    if (httpCode > 0) {{
      Serial.printf("[POST] %s -> HTTP %d\\n", url.c_str(), httpCode);
      if (httpCode != 200) {{
        Serial.println("Respuesta: " + http.getString());
      }}
    }} else {{
      Serial.printf("[POST] %s -> Error %d (%s)\\n", url.c_str(), httpCode, http.errorToString(httpCode).c_str());
    }}
    http.end();{valve_block}
  }} else {{
    Serial.printf("[WiFi] Desconectado (status=%d), reintentando...\\n", WiFi.status());
    WiFi.reconnect();
  }}
  delay(10000);
}}
"""
    return {
        "dispositivo_id": dispositivo_id,
        "nombre_archivo": f"{dispositivo_id.lower().replace('-', '_')}.ino",
        "codigo_ino": codigo_ino,
    }


@app.delete("/api/circuitos/{dispositivo_id}")
def eliminar_circuito(dispositivo_id: str, current_user: dict = Depends(get_current_user)):
    _get_user_circuit(dispositivo_id, _user_id(current_user))
    db_manager.delete_one("dispositivos_seguridad", {"dispositivo_id": dispositivo_id})
    return {"eliminado": True, "dispositivo_id": dispositivo_id}


# ==============================================================================
# 7. ENDPOINTS HARDWARE IoT PARA EL ESP32 (`/api/iot/*`)
# ==============================================================================
@app.post("/api/iot/telemetria")
def recibir_telemetria_esp32(
    payload: TelemetriaIoTInput,
    request: Request,
    x_device_token: Optional[str] = Header(default=None),
):
    """
    Endpoint consumido directamente por los nodos físicos ESP32.
    Verifica el `X-Device-Token` contra `dispositivos_seguridad`. Si falla, registra el intento no autorizado.
    """
    circuito = db_manager.find_one("dispositivos_seguridad", {"dispositivo_id": payload.dispositivo_id})
    if not circuito:
        raise HTTPException(status_code=404, detail="Dispositivo ESP32 no registrado.")

    token_esperado = circuito.get("seguridad", {}).get("token_autenticacion")
    if not x_device_token or x_device_token != token_esperado:
        intentos = circuito.get("seguridad", {}).get("intentos_no_autorizados", 0) + 1
        db_manager.update_one(
            "dispositivos_seguridad",
            {"dispositivo_id": payload.dispositivo_id},
            {
                "estado_actual": "Alerta Seguridad" if intentos >= 3 else circuito.get("estado_actual", "Activo"),
                "seguridad.intentos_no_autorizados": intentos,
            },
        )
        raise HTTPException(
            status_code=403,
            detail="Acceso denegado: Token de dispositivo ESP32 inválido. Intento no autorizado registrado.",
        )

    humedad = float(payload.lecturas.get("humedad_suelo", 50.0))
    ph = float(payload.lecturas.get("ph", 6.5))
    ec = float(payload.lecturas.get("electroconductividad", 1.5))

    pred_ia = ai_service.optimizar_riego(
        humedad_suelo=humedad,
        ph=ph,
        electroconductividad=ec,
        tipo_cultivo=payload.tipo_cultivo,
        area_cobertura_m2=circuito.get("area_cobertura_m2", 250.0),
    )

    ip_cliente = payload.ip_asignada or (request.client.host if request.client else "192.168.1.101")
    ahora = now_iso()
    db_manager.update_one(
        "dispositivos_seguridad",
        {"dispositivo_id": payload.dispositivo_id},
        {
            "ultimo_heartbeat_iot": ahora,
            "seguridad.ip_asignada": ip_cliente,
            "seguridad.ultimo_acceso_autorizado": ahora,
        },
    )

    lecturas_guardar = {
        "electroconductividad": round(ec, 2),
        "evaporacion_predicha": pred_ia["evaporacion_predicha"],
        "humedad_suelo": round(humedad, 1),
        "ph": round(ph, 2),
    }
    if "temperatura_amb" in payload.lecturas and payload.lecturas["temperatura_amb"] is not None:
        lecturas_guardar["temperatura_amb"] = round(float(payload.lecturas["temperatura_amb"]), 1)
    if "humedad_amb" in payload.lecturas and payload.lecturas["humedad_amb"] is not None:
        lecturas_guardar["humedad_amb"] = round(float(payload.lecturas["humedad_amb"]), 1)
    if "lluvia_detectada" in payload.lecturas and payload.lecturas["lluvia_detectada"] is not None:
        lecturas_guardar["lluvia_detectada"] = bool(payload.lecturas["lluvia_detectada"])
    if "caudal_lpm" in payload.lecturas and payload.lecturas["caudal_lpm"] is not None:
        lecturas_guardar["caudal_lpm"] = round(float(payload.lecturas["caudal_lpm"]), 2)

    print(
        f"[IoT] Telemetría recibida de {payload.dispositivo_id} (IP {ip_cliente}): "
        f"{lecturas_guardar}"
    )

    nueva_lectura = db_manager.insert_one(
        "lecturas_sensores",
        {
            "agricultor_id": circuito.get("agricultor_id", "AGR-UTC-01"),
            "dispositivo_id": payload.dispositivo_id,
            "timestamp": now_iso(),
            "tipo_cultivo": payload.tipo_cultivo,
            "lecturas": lecturas_guardar,
            "ubicacion": payload.ubicacion.model_dump(),
        },
        prefix="lec",
    )

    return {
        "ok": True,
        "lectura_guardada": nueva_lectura,
        "recomendacion_ia": pred_ia,
    }


@app.get("/api/iot/comando/{dispositivo_id}")
def consultar_comando_esp32(
    dispositivo_id: str,
    x_device_token: Optional[str] = Header(default=None),
):
    """El ESP32 consulta este endpoint para saber si debe abrir o cerrar la electroválvula."""
    circuito = db_manager.find_one("dispositivos_seguridad", {"dispositivo_id": dispositivo_id})
    if not circuito:
        raise HTTPException(status_code=404, detail="Dispositivo ESP32 no registrado.")

    token_esperado = circuito.get("seguridad", {}).get("token_autenticacion")
    if not x_device_token or x_device_token != token_esperado:
        intentos = circuito.get("seguridad", {}).get("intentos_no_autorizados", 0) + 1
        db_manager.update_one(
            "dispositivos_seguridad",
            {"dispositivo_id": dispositivo_id},
            {"seguridad.intentos_no_autorizados": intentos},
        )
        raise HTTPException(status_code=403, detail="Token de dispositivo inválido.")

    db_manager.update_one(
        "dispositivos_seguridad",
        {"dispositivo_id": dispositivo_id},
        {"ultimo_heartbeat_iot": now_iso()},
    )

    rutinas_activas = [
        r
        for r in db_manager.find_all("rutinas_riego")
        if r.get("dispositivo_id") == dispositivo_id and r.get("estado") in ["En Curso", "Manual Activo"]
    ]
    rutina_actual = rutinas_activas[0] if rutinas_activas else None
    params = (
        rutina_actual.get("parametros_optimizados", {})
        if rutina_actual
        else {"duracion_minutos": 0, "volumen_agua_litros": 0, "mezcla_fertirriego": {"nutriente_a": 0, "nutriente_b": 0}}
    )

    return {
        "dispositivo_id": dispositivo_id,
        "abrir_valvula": bool(circuito.get("valvula_abierta", False)),
        "estado_actual": circuito.get("estado_actual", "Activo"),
        "duracion_minutos": params.get("duracion_minutos", 15),
        "volumen_agua_litros": params.get("volumen_agua_litros", 0),
        "mezcla_fertirriego": params.get("mezcla_fertirriego", {"nutriente_a": 0, "nutriente_b": 0}),
    }


# ==============================================================================
# 8. HONEYPOT ICS/SCADA POR USUARIO (Conpot + Dozzle)
# ==============================================================================
@app.get("/api/honeypot/eventos")
def listar_eventos_honeypot(current_user: dict = Depends(get_current_user)):
    uid = _user_id(current_user)
    config = db_manager.find_one("honeypot_configs", {"agricultor_id": uid})
    if not config or not config.get("activo", True):
        return {
            "configurado": False,
            "nodo": "",
            "vm_ip": "",
            "dozzle_url": "",
            "technodrome_url": "",
            "protocolos_activos": [],
            "eventos": [],
        }

    eventos = db_manager.find_many("honeypot_eventos", {"agricultor_id": uid})
    eventos.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    return {
        "configurado": True,
        "nodo": config.get("nombre_nodo", "agrosmart_honeypot (Conpot ICS/SCADA)"),
        "vm_ip": config.get("vm_ip", "192.168.120.52"),
        "dozzle_url": config.get("dozzle_url", f"http://{config.get('vm_ip')}:{config.get('dozzle_port', 8080)}"),
        "technodrome_url": config.get("technodrome_url", f"http://{config.get('vm_ip')}:{config.get('technodrome_port', 8800)}"),
        "protocolos_activos": [
            f"HTTP Technodrome ({config.get('technodrome_port', 8800)})",
            "Modbus TCP (5020)",
            "S7Comm (10201)",
            "FTP (2121)",
            "TFTP (6969)",
            "SNMP (16100)",
            "BACnet (47808)",
            "IPMI (6230)",
            "ENIP (44818)",
        ],
        "eventos": eventos,
    }


@app.post("/api/honeypot/config")
def guardar_config_honeypot(req: HoneypotConfigRequest, current_user: dict = Depends(get_current_user)):
    """Permite a cada usuario registrar o actualizar su propia instancia de Conpot + Dozzle."""
    uid = _user_id(current_user)
    vm_ip = req.vm_ip.strip()
    payload = {
        "agricultor_id": uid,
        "nombre_nodo": req.nombre_nodo.strip(),
        "vm_ip": vm_ip,
        "dozzle_port": req.dozzle_port,
        "technodrome_port": req.technodrome_port,
        "dozzle_url": f"http://{vm_ip}:{req.dozzle_port}",
        "technodrome_url": f"http://{vm_ip}:{req.technodrome_port}",
        "activo": True,
    }
    existente = db_manager.find_one("honeypot_configs", {"agricultor_id": uid})
    if existente:
        return db_manager.update_one("honeypot_configs", {"agricultor_id": uid}, payload)
    return db_manager.insert_one("honeypot_configs", payload, prefix="hpc")


@app.delete("/api/honeypot/config")
def eliminar_config_honeypot(current_user: dict = Depends(get_current_user)):
    uid = _user_id(current_user)
    db_manager.delete_one("honeypot_configs", {"agricultor_id": uid})
    return {"desvinculado": True}


@app.post("/api/honeypot/ingestar")
def ingestar_evento_honeypot(
    req: HoneypotEventoRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Recibe eventos reales desde una VM Ubuntu (Conpot) o simula una captura para el usuario correspondiente."""
    uid = req.agricultor_id
    if not uid and authorization and authorization.lower().startswith("bearer "):
        from app.security import verify_access_token
        uid = verify_access_token(authorization.split(" ", 1)[1].strip()).get("agricultor_id")
    uid = uid or "AGR-UTC-01"
    config = db_manager.find_one("honeypot_configs", {"agricultor_id": uid})
    nodo = config.get("nombre_nodo") if config else "agrosmart_honeypot (192.168.120.52)"

    nuevo = db_manager.insert_one(
        "honeypot_eventos",
        {
            "agricultor_id": uid,
            "timestamp": now_iso(),
            "ip_origen": req.ip_origen,
            "puerto_destino": req.puerto_destino,
            "protocolo": req.protocolo,
            "user_agent": req.user_agent or "Desconocido",
            "detalle": req.detalle,
            "severidad": req.severidad,
            "ioc_detectado": req.ioc_detectado or "Actividad Sospechosa ICS/SCADA",
            "nodo_honeypot": nodo,
        },
        prefix="hp",
    )
    return nuevo
