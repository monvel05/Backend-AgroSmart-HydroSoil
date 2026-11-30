# Guía de Despliegue e Integración de Modelos desde Google Colab

Dado que el backend de **AgroSmart Hydro-Soil** está construido en **Python con FastAPI**, los modelos entrenados en Google Colab se exportan como archivos `.joblib` y se colocan directamente en esta carpeta (`ai_models/`).

El servicio `app/services/ai_service.py` detecta y carga automáticamente los 4 artefactos configurados en `app/config.py` al iniciar el servidor:
- **Con archivos `.joblib` en `ai_models/`**: Ejecuta inferencia real con los modelos entrenados en Colab.
- **Sin archivos `.joblib` (o ante error de carga)**: Activa automáticamente el motor léxico/heurístico integrado para que la plataforma funcione sin interrupciones.

## Compatibilidad de Versiones (Crítico)

Los 4 artefactos actuales en `ai_models/` fueron serializados con **`scikit-learn==1.9.1`** y **`numpy>=2.0.0`** (`numpy._core`). Al reentrenar o exportar nuevos modelos desde Google Colab, instala exactamente estas versiones para evitar `InconsistentVersionWarning` o errores de deserialización:

```python
!pip install "scikit-learn==1.9.1" "joblib>=1.6.0" "numpy>=2.0.0"
```

---

## 1. Modelo 1: Detección y Categorización de Plagas en Bitácoras (NLP)

El flujo de análisis de bitácoras (`AIService.analizar_bitacora_plagas`) utiliza **3 archivos `.joblib`** en conjunto (los clasificadores son modelos `LogisticRegression` independientes, por lo que `vectorizador_plagas.joblib` es **obligatorio**):

| Archivo en `ai_models/` | Variable `.env` (`app/config.py`) | Tipo real | Detalles |
|---|---|---|---|
| `modelo_plagas_nlp.joblib` | `PLAGUE_MODEL_FILE` | `LogisticRegression` (`C=0.035, max_iter=2000, solver='lbfgs', random_state=42`) | 18 clases de plagas/anomalías (`n_features_in_=160`) |
| `vectorizador_plagas.joblib` | `PLAGUE_VECTORIZER_FILE` | `TfidfVectorizer` (`max_features=160, min_df=5, sublinear_tf=True, ngram_range=(1, 1)`) | Vocabulario de 160 términos agrícolas en español |
| `modelo_categoria_plagas.joblib` | `PLAGUE_CATEGORY_MODEL_FILE` | `LogisticRegression` (`C=0.035, max_iter=2000, solver='lbfgs', random_state=42`) | 4 categorías (`n_features_in_=160`) |

### Exportación desde Google Colab

```python
import joblib
from google.colab import files

joblib.dump(modelo_plagas, "modelo_plagas_nlp.joblib")
joblib.dump(vectorizador_tfidf, "vectorizador_plagas.joblib")
joblib.dump(modelo_categoria, "modelo_categoria_plagas.joblib")

files.download("modelo_plagas_nlp.joblib")
files.download("vectorizador_plagas.joblib")
files.download("modelo_categoria_plagas.joblib")
```

### Preprocesamiento, Clases y Salida Esperada
1. **Entrada en FastAPI**: `texto_raw` (string redactado por el agricultor). Antes de vectorizar, `ai_service.py` remueve negaciones explícitas (`sin ...`, `no hay ...`, `libre de ...`) y aplica `_limpiar_texto_agricola()` (minúsculas, sin dígitos ni signos, filtrado de `SPANISH_STOPWORDS` y palabras `len <= 2`).
2. **Clases de `modelo_plagas_nlp.joblib` (18)**:
   `acaros_araña_roja`, `botrytis_moho_gris`, `chinche_pintada`, `deficiencia_ph_desbalance`, `ec_alta_bloqueo_radicular`, `estres_hidrico_deshidratacion`, `falla_presion_bomba`, `fusarium_vilt`, `gusano_barrenador`, `hongo_mildiu`, `hongo_oidio`, `mosca_blanca`, `ninguna_cultivo_sano`, `obstruccion_goteros_sales`, `pudricion_pythium`, `pulgon_verde`, `tizon_tardio_phytophthora`, `trips`.
3. **Clases de `modelo_categoria_plagas.joblib` (4)**:
   `Deficiencia_Hidrica`, `Enfermedad_Hongos`, `Estado_Optimo`, `Plaga` (mapeadas en `CATEGORY_DISPLAY_NAMES` de `app/services/ai_service.py`).
4. **Salida generada para `bitacoras_sensores` (`procesamiento_ia`)**:
   ```json
   {
     "categoria": "Alerta Fitosanitaria - Plaga",
     "clasificado": true,
     "nivel_urgencia": "Media",
     "palabras_clave": ["mosca blanca", "envés", "hojas", "jitomate"],
     "plaga_detectada": "Mosca Blanca (Bemisia tabaci)"
   }
   ```

---

## 2. Modelo 2: Previsión de Humedad Futura, Evaporación y Optimización de Riego

El artefacto actual (`modelo_prevision_riego.joblib`, variable `IRRIGATION_MODEL_FILE`) es un **diccionario Python (`dict`)** empaquetado desde `MODELO_RIEGO_UNIVERSAL_AGROSMART.ipynb` que incluye el modelo neuronal y sus escaladores `StandardScaler` para 7 variables de entrada y 2 salidas:

| Clave del `dict` | Tipo | Detalles |
|---|---|---|
| `"model"` | `MLPRegressor` | `hidden_layer_sizes=(64, 32)`, `activation='relu'`, `solver='adam'`, `max_iter=500`, `random_state=42` (`n_features_in_=7`, `n_outputs_=2`) |
| `"scaler_X"` | `StandardScaler` | Escalador ajustado sobre las 7 características de entrada |
| `"scaler_y"` | `StandardScaler` | Escalador ajustado sobre los 2 objetivos de salida |
| `"features"` | `list[str]` | `['temp', 'hum_aire', 'hum_suelo', 'luz', 'ph', 'ec', 'kc_planta']` |
| `"targets"` | `list[str]` | `['humedad_futura', 'evaporacion']` |
| `"source_notebook"` | `str` | `'MODELO_RIEGO_UNIVERSAL_AGROSMART.ipynb'` |

*(Compatibilidad retroactiva: `ai_service.py` conserva un respaldo si se coloca un estimador simple sin diccionario con 4 entradas `[humedad_suelo, ph, electroconductividad, es_hidro]`, pero el modelo activo del proyecto usa el diccionario de 7 entradas.)*

### Exportación desde Google Colab

```python
import joblib
from google.colab import files

paquete_riego = {
    "model": modelo_mlp,
    "scaler_X": scaler_X,
    "scaler_y": scaler_y,
    "features": ["temp", "hum_aire", "hum_suelo", "luz", "ph", "ec", "kc_planta"],
    "targets": ["humedad_futura", "evaporacion"],
    "source_notebook": "MODELO_RIEGO_UNIVERSAL_AGROSMART.ipynb",
}

joblib.dump(paquete_riego, "modelo_prevision_riego.joblib")
files.download("modelo_prevision_riego.joblib")
```

### Flujo de Inferencia y Salida Esperada
1. **Vector de entrada `X` (7 características)**:
   `[temperatura, humedad_aire, humedad_suelo, luz, ph, electroconductividad, kc_planta]`
   *(Si `kc_planta` no se envía, `ai_service.py` usa `0.95` para cultivo hidropónico y `1.05` para rodado.)*
2. **Transformación en `ai_service.py`**:
   `scaler_X.transform(X_raw)` -> `model.predict(X_scaled)` -> `scaler_y.inverse_transform(pred_scaled)`.
3. **Salida generada por `optimizar_riego()`**:
   - `evaporacion_predicha` (`float`, mm/día, mínimo `0.05`)
   - `humedad_futura_predicha` (`float`, %, acotada a `[5.0, 100.0]`)
   - `algoritmo_utilizado`: `"Red Neuronal Universal FAO-Kc (Colab/.joblib Activo)"`
   - `parametros_optimizados`: `{ "duracion_minutos": int, "volumen_agua_litros": float, "mezcla_fertirriego": { "nutriente_a": int, "nutriente_b": int } }`

