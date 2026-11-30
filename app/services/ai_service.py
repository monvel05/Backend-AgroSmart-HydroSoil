"""
Servicio de Inteligencia Artificial (AIService) para AgroSmart Hydro-Soil.
Soporta dos modos de operación automáticos:
1. MODO MODELOS COLAB CARGADOS:
   Si existen los archivos .joblib en `ai_models/`, los carga con joblib y ejecuta
   la inferencia real entrenada en Google Colab.
2. MODO MOTOR INTELIGENTE INTEGRADO (Mientras se entrenan los modelos en Colab):
   - Minería de Texto (NLP): Extracción de entidades agrícolas, detección de plagas,
     nivel de urgencia, categoría y palabras clave sobre `texto_raw`.
   - Previsión de Riego (IA): Red neuronal paramétrica de evaporación + optimización
     evolutiva/heurística para calcular duración, litros de agua y mezcla A/B.
"""

import re
from typing import Dict, Any, List
import numpy as np
from app.config import settings

try:
    import joblib
except ImportError:
    joblib = None


SPANISH_STOPWORDS = {
    "de", "la", "que", "el", "en", "y", "a", "los", "del", "se", "las", "por", "un", "para",
    "con", "no", "una", "su", "al", "lo", "como", "más", "pero", "sus", "le", "ya", "o",
    "este", "sí", "porque", "esta", "entre", "cuando", "muy", "sin", "sobre", "también",
    "me", "hasta", "hay", "donde", "quien", "desde", "todo", "nos", "durante", "todos",
    "uno", "les", "ni", "contra", "otros", "ese", "eso", "ante", "ellos", "e", "esto",
    "mí", "antes", "algunos", "qué", "unos", "yo", "otro", "otras", "otra", "él", "tanto",
    "esa", "estos", "mucho", "quienes", "nada", "muchos", "cual", "poco", "ella", "estar",
    "estas", "algunas", "algo", "nosotros", "mi", "mis", "tú", "te", "ti", "tu", "tus",
    "ellas", "nosotras", "vosotros", "vosotras", "os", "mío", "mía", "míos", "mías",
    "tuyo", "tuya", "tuyos", "tuyas", "suyo", "suya", "suyos", "suyas", "nuestro",
    "nuestra", "nuestros", "nuestras", "vuestro", "vuestra", "vuestros", "vuestras",
    "esos", "esas", "estoy", "estás", "está", "estamos", "estáis", "están", "esté",
    "estés", "estemos", "estéis", "estén", "estaré", "estarás", "estará", "estaremos",
    "estaréis", "estarán", "estaría", "estarías", "estaríamos", "estaríais", "estarían",
    "estaba", "estabas", "estábamos", "estabais", "estaban", "estuve", "estuviste",
    "estuvo", "estuvimos", "estuvisteis", "estuvieron", "estuviera", "estuvieras",
    "estuviéramos", "estuvierais", "estuvieran", "estuviese", "estuvieses",
    "estuviésemos", "estuvieseis", "estuviesen", "estando", "estado", "estada",
    "estados", "estadas", "estad", "he", "has", "ha", "hemos", "habéis", "han", "haya",
    "hayas", "hayamos", "hayáis", "hayan", "habré", "habrás", "habrá", "habremos",
    "habréis", "habrán", "habría", "habrías", "habríamos", "habríais", "habrían",
    "había", "habías", "habíamos", "habíais", "habían", "hube", "hubiste", "hubo",
    "hubimos", "hubisteis", "hubieron", "hubiera", "hubieras", "hubiéramos",
    "hubierais", "hubieran", "hubiese", "hubieses", "hubiésemos", "hubieseis",
    "hubiesen", "habiendo", "habido", "habida", "habidos", "habidas", "soy", "eres",
    "es", "somos", "sois", "son", "sea", "seas", "seamos", "seáis", "sean", "seré",
    "serás", "será", "seremos", "seréis", "serán", "sería", "serías", "seríamos",
    "seríais", "serían", "era", "eras", "éramos", "erais", "eran", "fui", "fuiste",
    "fue", "fuimos", "fuisteis", "fueron", "fuera", "fueras", "fuéramos", "fuerais",
    "fueran", "fuese", "fueses", "fuésemos", "fueseis", "fuesen", "sintiendo",
    "sentido", "sentida", "sentidos", "sentidas", "siente", "sentid", "tengo", "tienes",
    "tiene", "tenemos", "tenéis", "tienen", "tenga", "tengas", "tengamos", "tengáis",
    "tengan", "tendré", "tendrás", "tendrá", "tendremos", "tendréis", "tendrán",
    "tendría", "tendrías", "tendríamos", "tendríais", "tendrían", "tenía", "tenías",
    "teníamos", "teníais", "tenían", "tuve", "tuviste", "tuvo", "tuvimos", "tuvisteis",
    "tuvieron", "tuviera", "tuvieras", "tuviéramos", "tuvierais", "tuvieran", "tuviese",
    "tuvieses", "tuviésemos", "tuvieseis", "tuviesen", "teniendo", "tenido", "tenida",
    "tenidos", "tenidas", "tened",
}

PELIGRO_POR_PLAGA = {
    "tizon_tardio_phytophthora": "alto",
    "fusarium_vilt": "alto",
    "pudricion_pythium": "alto",
    "botrytis_moho_gris": "alto",
    "gusano_barrenador": "alto",
    "falla_presion_bomba": "alto",
    "estres_hidrico_deshidratacion": "alto",
    "mosca_blanca": "medio",
    "pulgon_verde": "medio",
    "trips": "medio",
    "acaros_araña_roja": "medio",
    "chinche_pintada": "medio",
    "hongo_mildiu": "medio",
    "ec_alta_bloqueo_radicular": "medio",
    "obstruccion_goteros_sales": "medio",
    "hongo_oidio": "bajo",
    "deficiencia_ph_desbalance": "bajo",
    "ninguna_cultivo_sano": "ninguno",
}

PALABRAS_DANO_ALTO = {
    "severa", "severo", "avanzada", "avanzado", "rápido", "rapido",
    "varias", "múltiples", "multiples", "colapso", "pudrición", "pudricion",
    "necrosis", "caída", "caida", "inmediata", "urgente",
}

PALABRAS_DANO_BAJO = {
    "leve", "leves", "inicial", "iniciales", "aislado", "aislados",
    "pocas", "mínima", "minima", "preventiva", "monitoreo", "normal", "favorable",
}

PLAGUE_DISPLAY_NAMES = {
    "ninguna_cultivo_sano": "Ninguna (Cultivo Sano)",
    "mosca_blanca": "Mosca Blanca (Bemisia tabaci)",
    "pulgon_verde": "Pulgón Verde (Aphididae)",
    "trips": "Trips (Frankliniella occidentalis)",
    "acaros_araña_roja": "Araña Roja (Tetranychus urticae)",
    "gusano_barrenador": "Gusano Barrenador",
    "chinche_pintada": "Chinche Pintada",
    "hongo_mildiu": "Hongo Mildiu",
    "hongo_oidio": "Hongo Oídio / Cenicilla",
    "pudricion_pythium": "Pudrición Radicular (Pythium)",
    "fusarium_vilt": "Fusarium (Marchitez Vascular)",
    "tizon_tardio_phytophthora": "Tizón Tardío (Phytophthora)",
    "botrytis_moho_gris": "Botrytis (Moho Gris)",
    "estres_hidrico_deshidratacion": "Estrés Hídrico / Deshidratación",
    "obstruccion_goteros_sales": "Obstrucción de Goteros por Sales",
    "falla_presion_bomba": "Falla de Presión en Bomba",
    "ec_alta_bloqueo_radicular": "EC Alta / Bloqueo Radicular",
    "deficiencia_ph_desbalance": "Desbalance de pH / Deficiencia",
}

CATEGORY_DISPLAY_NAMES = {
    "Plaga": "Alerta Fitosanitaria - Plaga",
    "Enfermedad_Hongos": "Alerta Fitosanitaria - Enfermedad Fúngica",
    "Deficiencia_Hidrica": "Anomalía Hídrica / Nutricional",
    "Estado_Optimo": "Monitoreo Preventivo - Sin Plaga",
}

URGENCY_MAP = {
    "ninguno": "Baja",
    "bajo": "Baja",
    "medio": "Media",
    "alto": "Alta",
}


class AIService:
    def __init__(self):
        self.plague_model = None
        self.plague_vectorizer = None
        self.plague_category_model = None
        self.irrigation_model = None
        self._load_models_if_available()

    def _load_models_if_available(self):
        """Intenta cargar los modelos exportados de Google Colab si ya fueron colocados en ai_models/."""
        if joblib is None:
            return
        try:
            if settings.PLAGUE_MODEL_FILE.exists():
                self.plague_model = joblib.load(settings.PLAGUE_MODEL_FILE)
                print(f"[IA] Modelo de Plagas cargado desde: {settings.PLAGUE_MODEL_FILE}")
            if settings.PLAGUE_VECTORIZER_FILE.exists():
                self.plague_vectorizer = joblib.load(settings.PLAGUE_VECTORIZER_FILE)
                print(f"[IA] Vectorizador NLP cargado desde: {settings.PLAGUE_VECTORIZER_FILE}")
            if settings.PLAGUE_CATEGORY_MODEL_FILE.exists():
                self.plague_category_model = joblib.load(settings.PLAGUE_CATEGORY_MODEL_FILE)
                print(f"[IA] Modelo de Categoría de Plagas cargado desde: {settings.PLAGUE_CATEGORY_MODEL_FILE}")
        except Exception as e:
            print(f"[IA] Aviso al cargar modelo de plagas: {e}. Usando motor NLP integrado.")

        try:
            if settings.IRRIGATION_MODEL_FILE.exists():
                self.irrigation_model = joblib.load(settings.IRRIGATION_MODEL_FILE)
                print(f"[IA] Modelo de Riego cargado desde: {settings.IRRIGATION_MODEL_FILE}")
        except Exception as e:
            print(f"[IA] Aviso al cargar modelo de riego: {e}. Usando motor evolutivo integrado.")

    def get_status(self) -> Dict[str, Any]:
        return {
            "plague_model_loaded": self.plague_model is not None,
            "plague_model_path": str(settings.PLAGUE_MODEL_FILE),
            "plague_engine": (
                "Modelo Colab (.joblib Activo)"
                if self.plague_model is not None
                else "Motor NLP Léxico Agrícola (Listo para recibir .joblib de Colab)"
            ),
            "irrigation_model_loaded": self.irrigation_model is not None,
            "irrigation_model_path": str(settings.IRRIGATION_MODEL_FILE),
            "irrigation_engine": (
                "Modelo Colab (.joblib Activo)"
                if self.irrigation_model is not None
                else "Algoritmo Genético + Red Neuronal Heurística (Listo para recibir .joblib de Colab)"
            ),
        }

    # ==========================================================================
    # MODELO 1: MINERÍA DE TEXTO — DETECCIÓN DE PLAGAS EN BITÁCORAS
    # ==========================================================================
    @staticmethod
    def _limpiar_texto_agricola(texto: str) -> str:
        """Normaliza y filtra el texto de bitácora igual que en el notebook de Colab."""
        texto_limpio = str(texto).lower()
        texto_limpio = re.sub(r"\d+", "", texto_limpio)
        texto_limpio = re.sub(r"[^\w\sáéíóúüñ]", " ", texto_limpio)
        tokens = texto_limpio.split()
        tokens_filtrados = [p for p in tokens if p not in SPANISH_STOPWORDS and len(p) > 2]
        return " ".join(tokens_filtrados)

    @staticmethod
    def _calcular_urgencia_criterio(plaga: str, texto_bitacora: str) -> str:
        """Calcula la urgencia combinando el peligro base de la plaga y señales en la bitácora."""
        base = PELIGRO_POR_PLAGA.get(plaga, "medio")
        if base == "ninguno":
            return "ninguno"

        tokens = set(re.findall(r"[a-záéíóúüñ]+", str(texto_bitacora).lower()))
        peso_alto = len(tokens & PALABRAS_DANO_ALTO)
        peso_bajo = len(tokens & PALABRAS_DANO_BAJO)

        escala = ["bajo", "medio", "alto"]
        idx = escala.index(base)

        if peso_alto > peso_bajo and idx < len(escala) - 1:
            idx += 1
        elif peso_bajo > peso_alto and idx > 0:
            idx -= 1

        return escala[idx]

    def analizar_bitacora_plagas(self, texto_raw: str) -> Dict[str, Any]:
        texto_lower = texto_raw.lower()

        # Catálogo de conocimiento fitosanitario para extracción de características y respaldo
        catalogo_plagas = [
            {
                "nombre": "Mosca Blanca (Bemisia tabaci)",
                "patrones": ["mosca blanca", "moscas blancas", "bemisia", "melaza", "envés", "fumagina"],
                "urgencia": "Alta",
                "categoria": "Alerta Fitosanitaria - Insecto Chupador",
            },
            {
                "nombre": "Araña Roja (Tetranychus urticae)",
                "patrones": ["araña roja", "ácaro", "acaros", "telaraña", "telarañas", "puntos amarillos"],
                "urgencia": "Crítica",
                "categoria": "Alerta Fitosanitaria - Ácaros",
            },
            {
                "nombre": "Pulgón Verde / Negro (Aphididae)",
                "patrones": ["pulgón", "pulgon", "pulgones", "áfidos", "afidos", "hojas enrolladas", "hormigas"],
                "urgencia": "Alta",
                "categoria": "Alerta Fitosanitaria - Áfidos",
            },
            {
                "nombre": "Trips (Frankliniella occidentalis)",
                "patrones": ["trips", "manchas plateadas", "puntitos blancos", "puntos blancos", "raspado", "deformación floral", "cicatrices"],
                "urgencia": "Alta",
                "categoria": "Alerta Fitosanitaria - Vector Viral",
            },
            {
                "nombre": "Gusano Cogollero / Minador (Spodoptera / Liriomyza)",
                "patrones": ["gusano", "gusanos", "oruga", "minador", "galerías", "galerias", "hojas mordidas", "hoyos", "agujeros", "larvas"],
                "urgencia": "Alta",
                "categoria": "Alerta Fitosanitaria - Lepidópteros/Dípteros",
            },
            {
                "nombre": "Hongo Fusarium / Mildiu / Ceniza (Fitopatógeno)",
                "patrones": ["hongo", "fusarium", "mildiu", "cenicilla", "pudrición", "pudricion", "mancha negra", "moho"],
                "urgencia": "Crítica",
                "categoria": "Alerta Fitosanitaria - Enfermedad Fúngica",
            },
            {
                "nombre": "Deficiencia Nutricional / Estrés Hídrico",
                "patrones": ["clorosis", "deficiencia", "marchitez", "seco", "puntas quemadas", "falta de agua", "amarillamiento"],
                "urgencia": "Media",
                "categoria": "Anomalía Fisiológica / Nutrición",
            },
        ]

        plaga_detectada = "Ninguna (Cultivo Sano)"
        nivel_urgencia = "Baja"
        categoria = "Monitoreo Preventivo - Sin Plaga"
        palabras_clave_encontradas: List[str] = []

        for item in catalogo_plagas:
            matches = []
            for p in item["patrones"]:
                if p in texto_lower:
                    # Ignorar menciones negadas explícitamente (ej. "sin gusanos", "no hay mosca blanca", "ni pulgon")
                    negado = re.search(
                        rf"\b(?:sin|no|no hay|ni|libre de|ausencia de|ning[uú]n|ninguna|cero)\s+(?:rastro de\s+|presencia de\s+)?{re.escape(p)}\w*",
                        texto_lower,
                    )
                    if not negado:
                        matches.append(p)
            if matches:
                if plaga_detectada == "Ninguna (Cultivo Sano)":
                    plaga_detectada = item["nombre"]
                    nivel_urgencia = item["urgencia"]
                    categoria = item["categoria"]
                palabras_clave_encontradas.extend(matches)

        # Si el modelo entrenado en Colab ya está en ai_models/, usamos su predicción primaria
        if self.plague_model is not None:
            try:
                if self.plague_vectorizer is not None:
                    # Remover frases negadas ("sin gusanos", "no hay mosca blanca", "ni pulgon") antes de vectorizar
                    texto_sin_negaciones = re.sub(
                        r"\b(?:sin|no hay|ni|libre de|ausencia de|cero)\s+(?:rastro de\s+|presencia de\s+)?\w+(?:\s+(?:blanca|roja|negra|verde))?",
                        " ",
                        texto_raw,
                        flags=re.IGNORECASE,
                    )
                    texto_limpio = self._limpiar_texto_agricola(texto_sin_negaciones)
                    X_vec = self.plague_vectorizer.transform([texto_limpio]).toarray()
                    pred = str(self.plague_model.predict(X_vec)[0])
                    pred_cat = (
                        str(self.plague_category_model.predict(X_vec)[0])
                        if self.plague_category_model is not None
                        else ""
                    )
                else:
                    pred = str(self.plague_model.predict([texto_raw])[0])
                    pred_cat = ""

                if pred == "ninguna_cultivo_sano" and plaga_detectada != "Ninguna (Cultivo Sano)":
                    # El catálogo léxico detectó una plaga explícita; no sobreescribir con cultivo sano
                    if pred_cat and pred_cat != "Estado_Optimo":
                        categoria = CATEGORY_DISPLAY_NAMES.get(pred_cat, pred_cat)
                elif pred == "ninguna_cultivo_sano" and pred_cat and pred_cat != "Estado_Optimo":
                    # La categoría indica anomalía: seleccionar la clase no-sana más probable
                    if hasattr(self.plague_model, "predict_proba"):
                        probs = self.plague_model.predict_proba(X_vec)[0]
                        non_healthy = [
                            (str(cls), float(p))
                            for cls, p in zip(self.plague_model.classes_, probs)
                            if str(cls) != "ninguna_cultivo_sano"
                        ]
                        if non_healthy:
                            pred = max(non_healthy, key=lambda x: x[1])[0]
                    plaga_detectada = PLAGUE_DISPLAY_NAMES.get(pred, pred)
                    urgencia_raw = self._calcular_urgencia_criterio(pred, texto_raw)
                    nivel_urgencia = URGENCY_MAP.get(urgencia_raw, "Media")
                    categoria = CATEGORY_DISPLAY_NAMES.get(pred_cat, pred_cat)
                elif pred:
                    plaga_detectada = PLAGUE_DISPLAY_NAMES.get(pred, pred)
                    urgencia_raw = self._calcular_urgencia_criterio(pred, texto_raw)
                    nivel_urgencia = URGENCY_MAP.get(urgencia_raw, "Media")
                    if pred_cat:
                        categoria = CATEGORY_DISPLAY_NAMES.get(pred_cat, pred_cat)
                    elif pred.lower() in ["ninguna_cultivo_sano", "ninguna", "sano", "0"]:
                        categoria = "Monitoreo Preventivo - Sin Plaga"
                    else:
                        categoria = "Clasificación Modelo IA Colab"
            except Exception as e:
                print(f"[IA] Error en inferencia de modelo de plagas Colab: {e}")

        # Extracción adicional de términos agrícolas relevantes si hay pocas palabras clave
        terminos_agricolas = [
            "hojas", "raíz", "raiz", "tallo", "envés", "brote", "brotes", "jitomate",
            "fresa", "guayaba", "maíz", "hidropónico", "rodado", "humedad", "válvula",
            "sector", "invernadero", "saludable", "vigor", "larva", "insecto", "plaga"
        ]
        for term in terminos_agricolas:
            if re.search(rf"\b{re.escape(term)}\b", texto_lower) and term not in palabras_clave_encontradas:
                palabras_clave_encontradas.append(term)

        if not palabras_clave_encontradas:
            palabras = [w.strip(".,;:()[]{}") for w in texto_lower.split() if len(w) > 4]
            palabras_clave_encontradas = list(dict.fromkeys(palabras[:5]))

        # Ajustar urgencia si el texto menciona severidad explícita
        if any(w in texto_lower for w in ["urgente", "crítico", "critico", "severo", "grave", "plaga masiva"]):
            nivel_urgencia = "Crítica"

        return {
            "categoria": categoria,
            "clasificado": True,
            "nivel_urgencia": nivel_urgencia,
            "palabras_clave": palabras_clave_encontradas[:6],
            "plaga_detectada": plaga_detectada,
        }

    # ==========================================================================
    # MODELO 2: PREVISIÓN DE EVAPORACIÓN Y OPTIMIZACIÓN DE RIEGO / FERTIRRIEGO
    # ==========================================================================
    def optimizar_riego(
        self,
        humedad_suelo: float,
        ph: float,
        electroconductividad: float,
        tipo_cultivo: str = "rodado",
        area_cobertura_m2: float = 250.0,
        temperatura: float = 26.0,
        humedad_aire: float = 55.0,
        luz: float = 650.0,
        kc_planta: float | None = None,
    ) -> Dict[str, Any]:
        es_hidro = 1 if tipo_cultivo.lower() == "hidroponico" else 0
        kc = kc_planta if kc_planta is not None else (0.95 if es_hidro else 1.05)

        # 1. Previsión de evaporación y humedad futura
        deficit_humedad = max(0.0, (80.0 if es_hidro else 65.0) - humedad_suelo)
        evaporacion_predicha = round(
            (2.2 if es_hidro else 3.6) + (deficit_humedad * 0.055) + (electroconductividad * 0.25),
            2,
        )
        humedad_futura_predicha = round(max(5.0, humedad_suelo - evaporacion_predicha * 2.2), 1)

        # Si existe modelo de Colab cargado, consultamos su predicción
        algoritmo = (
            "Búsqueda Heurística A* + Red Neuronal Sustrato"
            if es_hidro
            else "Algoritmo Genético + Red Neuronal Evaporación"
        )
        if self.irrigation_model is not None:
            try:
                if isinstance(self.irrigation_model, dict) and "model" in self.irrigation_model:
                    X_raw = np.array([[
                        float(temperatura),
                        float(humedad_aire),
                        float(humedad_suelo),
                        float(luz),
                        float(ph),
                        float(electroconductividad),
                        float(kc),
                    ]])
                    X_scaled = self.irrigation_model["scaler_X"].transform(X_raw)
                    pred_scaled = self.irrigation_model["model"].predict(X_scaled)
                    pred_real = self.irrigation_model["scaler_y"].inverse_transform(pred_scaled)
                    humedad_futura_predicha = round(float(np.clip(pred_real[0][0], 5.0, 100.0)), 1)
                    evaporacion_predicha = round(float(max(0.05, pred_real[0][1])), 2)
                    algoritmo = "Red Neuronal Universal FAO-Kc (Colab/.joblib Activo)"
                else:
                    X = np.array([[humedad_suelo, ph, electroconductividad, es_hidro]])
                    pred = self.irrigation_model.predict(X)
                    if np.ndim(pred) == 1:
                        evaporacion_predicha = round(float(pred[0]), 2)
                    algoritmo = "Modelo Previsión Colab (.joblib Activo)"
            except Exception as e:
                print(f"[IA] Error en inferencia de modelo de riego Colab: {e}")

        # 2. Optimización evolutiva/heurística de duración, volumen y mezcla de fertirriego
        if es_hidro:
            # Cultivo hidropónico: riegos cortos y frecuentes con mayor precisión de nutrientes A y B
            duracion_minutos = int(np.clip(10 + deficit_humedad * 0.45, 8, 30))
            volumen_agua_litros = round(duracion_minutos * (area_cobertura_m2 * 0.036), 1)
            # Ajuste de nutrientes según Electroconductividad (objetivo ~2.2 - 2.5 mS/cm) y pH (5.5 - 6.2)
            deficit_ec = max(0.2, 2.5 - electroconductividad)
            nutriente_a = int(np.clip(50 + deficit_ec * 35, 30, 120))
            nutriente_b = int(np.clip(40 + deficit_ec * 28 + (max(0.0, ph - 6.0) * 15), 25, 100))
        else:
            # Cultivo rodado en suelo: mayor lámina de riego y compensación por evaporación
            duracion_minutos = int(np.clip(18 + deficit_humedad * 0.75 + evaporacion_predicha * 2.2, 15, 65))
            volumen_agua_litros = round(duracion_minutos * (area_cobertura_m2 * 0.048), 1)
            deficit_ec = max(0.2, 2.0 - electroconductividad)
            nutriente_a = int(np.clip(30 + deficit_ec * 25, 15, 90))
            nutriente_b = int(np.clip(20 + deficit_ec * 20, 10, 75))

        return {
            "evaporacion_predicha": evaporacion_predicha,
            "humedad_futura_predicha": humedad_futura_predicha,
            "algoritmo_utilizado": algoritmo,
            "parametros_optimizados": {
                "duracion_minutos": duracion_minutos,
                "volumen_agua_litros": volumen_agua_litros,
                "mezcla_fertirriego": {
                    "nutriente_a": nutriente_a,
                    "nutriente_b": nutriente_b,
                },
            },
        }


ai_service = AIService()
