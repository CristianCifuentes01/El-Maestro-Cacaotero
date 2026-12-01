"""Lector, validador y clasificador documentado de archivos CSV del portal DHIME del IDEAM."""
import csv
import io
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo


COLUMNAS_REQUERIDAS = ("estacion", "fecha_hora", "temperatura_c", "humedad_relativa_pct", "precipitacion_mm")
TZ_COLOMBIA = ZoneInfo("America/Bogota")

# Regla documentada del proyecto para clasificar observaciones IDEAM (Tumaco / costa pacífica):
# - Nublado / Lluvioso si precipitación acumulada >= 5,00 mm o humedad relativa media >= 88,00 %.
# - Soleado si ambas variables (precipitación y humedad relativa) están presentes y por debajo de dichos umbrales.
UMBRAL_PRECIPITACION_LLUVIOSO_MM = Decimal("5.00")
UMBRAL_HR_LLUVIOSO_PCT = Decimal("88.00")

ETIQUETAS_VARIABLES = {
    "temperatura_c": "Temperatura (°C)",
    "humedad_relativa_pct": "Humedad relativa (%)",
    "precipitacion_mm": "Precipitación (mm)",
}


@dataclass
class ResultadoClasificacion:
    clasificable: bool
    escenario: Optional[str]  # "favorable", "lluvioso" o None
    regla_aplicada: str
    variables_faltantes: List[str] = field(default_factory=list)
    motivo_no_clasificable: str = ""


@dataclass
class ResultadoImportacionCSV:
    valido: bool
    estacion: str
    observaciones: List[Dict[str, Any]] = field(default_factory=list)
    temperatura_media_c: Optional[Decimal] = None
    humedad_relativa_pct: Optional[Decimal] = None
    precipitacion_total_mm: Optional[Decimal] = None
    fecha_medicion_inicio: Optional[datetime] = None
    fecha_medicion_mas_reciente: Optional[datetime] = None
    periodo_observado: str = ""
    dias_distintos_observados: int = 1
    clasificable: bool = False
    escenario_sugerido: Optional[str] = None
    regla_clasificacion: str = ""
    registro_incompleto: bool = False
    variables_faltantes: List[str] = field(default_factory=list)
    errores: List[str] = field(default_factory=list)


def clasificar_por_regla_proyecto(
    *,
    precipitacion_mm: Optional[Decimal],
    humedad_relativa_pct: Optional[Decimal],
) -> ResultadoClasificacion:
    """
    Aplica la regla documentada del proyecto para traducir una observación meteorológica
    al escenario del motor ('favorable' = Soleado, 'lluvioso' = Nublado / Lluvioso).
    - Si precipitación >= 5,00 mm o HR >= 88,00 % -> 'lluvioso'.
    - Si ambas variables están presentes y por debajo de los umbrales -> 'favorable'.
    - Si falta alguna variable necesaria para descartar lluvia, devuelve clasificable=False
      explicando exactamente qué dato falta.
    """
    if precipitacion_mm is not None and precipitacion_mm >= UMBRAL_PRECIPITACION_LLUVIOSO_MM:
        return ResultadoClasificacion(
            clasificable=True,
            escenario="lluvioso",
            regla_aplicada=(
                f"Regla del proyecto (DHIME): precipitación observada ({precipitacion_mm} mm) "
                f"≥ {UMBRAL_PRECIPITACION_LLUVIOSO_MM} mm → Nublado / Lluvioso."
            ),
        )

    if humedad_relativa_pct is not None and humedad_relativa_pct >= UMBRAL_HR_LLUVIOSO_PCT:
        return ResultadoClasificacion(
            clasificable=True,
            escenario="lluvioso",
            regla_aplicada=(
                f"Regla del proyecto (DHIME): humedad relativa observada ({humedad_relativa_pct} %) "
                f"≥ {UMBRAL_HR_LLUVIOSO_PCT} % → Nublado / Lluvioso."
            ),
        )

    faltantes: List[str] = []
    if precipitacion_mm is None:
        faltantes.append("precipitacion_mm")
    if humedad_relativa_pct is None:
        faltantes.append("humedad_relativa_pct")

    if faltantes:
        nombres = ", ".join(ETIQUETAS_VARIABLES.get(v, v) for v in faltantes)
        return ResultadoClasificacion(
            clasificable=False,
            escenario=None,
            regla_aplicada="",
            variables_faltantes=faltantes,
            motivo_no_clasificable=(
                f"No es posible clasificar la observación automáticamente porque falta(n): {nombres}. "
                f"La regla del proyecto requiere precipitación (< {UMBRAL_PRECIPITACION_LLUVIOSO_MM} mm) "
                f"y humedad relativa (< {UMBRAL_HR_LLUVIOSO_PCT} %) para clasificar como Soleado."
            ),
        )

    return ResultadoClasificacion(
        clasificable=True,
        escenario="favorable",
        regla_aplicada=(
            f"Regla del proyecto (DHIME): precipitación ({precipitacion_mm} mm < {UMBRAL_PRECIPITACION_LLUVIOSO_MM} mm) "
            f"y humedad relativa ({humedad_relativa_pct} % < {UMBRAL_HR_LLUVIOSO_PCT} %) → Soleado."
        ),
    )


def parsear_fecha_hora_colombia(valor: str) -> Optional[datetime]:
    """Parsea una fecha/hora de CSV DHIME y la devuelve con zona horaria (America/Bogota si viene ingenua)."""
    texto = (valor or "").strip()
    if not texto:
        return None

    # Intento ISO 8601 (soporta Z y offsets)
    try:
        iso_txt = texto.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_txt)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=TZ_COLOMBIA)
        return dt.astimezone(TZ_COLOMBIA)
    except ValueError:
        pass

    formatos = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
    )
    for fmt in formatos:
        try:
            dt = datetime.strptime(texto, fmt)
            return dt.replace(tzinfo=TZ_COLOMBIA)
        except ValueError:
            continue
    return None


def _formatear_periodo(inicio: Optional[datetime], fin: Optional[datetime]) -> str:
    if not inicio and not fin:
        return ""
    if inicio and fin:
        ini_col = inicio.astimezone(TZ_COLOMBIA)
        fin_col = fin.astimezone(TZ_COLOMBIA)
        if ini_col == fin_col:
            return f"{fin_col:%d/%m/%Y %H:%M} COT"
        if ini_col.date() == fin_col.date():
            return f"{fin_col:%d/%m/%Y} ({ini_col:%H:%M} – {fin_col:%H:%M} COT)"
        return f"{ini_col:%d/%m/%Y %H:%M} – {fin_col:%d/%m/%Y %H:%M} COT"
    unico = (fin or inicio).astimezone(TZ_COLOMBIA)
    return f"{unico:%d/%m/%Y %H:%M} COT"


def _parse_decimal_opcional(valor_str: str) -> Optional[Decimal]:
    limpio = (valor_str or "").strip().replace(",", ".")
    if limpio == "":
        return None
    try:
        return Decimal(limpio)
    except InvalidOperation as exc:
        raise ValueError(f"Valor numérico inválido: '{valor_str}'") from exc


def validar_y_procesar_csv_ideam(contenido_csv: str) -> ResultadoImportacionCSV:
    """
    Valida un CSV del portal DHIME del IDEAM con columnas:
      estacion, fecha_hora, temperatura_c, humedad_relativa_pct, precipitacion_mm
    Reglas:
      - Rechazar duplicados conflictivos (misma estación y fecha_hora con valores distintos).
      - Parsear fecha_hora para identificar la fecha de medición más reciente y periodo observado.
      - Identificar variables faltantes y marcar vacíos.
      - Normalizar unidades a Decimal y aplicar la regla documentada del proyecto.
    """
    lector = csv.DictReader(io.StringIO(contenido_csv.strip()))
    if not lector.fieldnames:
        return ResultadoImportacionCSV(
            valido=False,
            estacion="",
            errores=["El archivo CSV está vacío o no contiene encabezados."],
        )

    headers_norm = [h.strip().lower() for h in lector.fieldnames]
    faltan_cols = [col for col in COLUMNAS_REQUERIDAS if col not in headers_norm]
    if faltan_cols:
        return ResultadoImportacionCSV(
            valido=False,
            estacion="",
            variables_faltantes=faltan_cols,
            errores=[f"Faltan columnas obligatorias en el CSV: {', '.join(faltan_cols)}."],
        )

    vistas_por_timestamp: Dict[str, Dict[str, Optional[Decimal]]] = {}
    observaciones: List[Dict[str, Any]] = []
    variables_faltantes: List[str] = []
    errores: List[str] = []
    estacion_detectada = ""

    temps: List[Decimal] = []
    humedades: List[Decimal] = []
    precipitaciones: List[Decimal] = []
    fechas_validas: List[datetime] = []

    for idx, fila in enumerate(lector, start=2):
        fila_norm = {k.strip().lower(): (v or "").strip() for k, v in fila.items() if k}
        estacion = fila_norm.get("estacion", "")
        fecha_hora = fila_norm.get("fecha_hora", "")

        if not estacion or not fecha_hora:
            errores.append(f"Fila {idx}: 'estacion' y 'fecha_hora' son obligatorios.")
            continue

        dt_fila = parsear_fecha_hora_colombia(fecha_hora)
        if dt_fila is None:
            errores.append(f"Fila {idx}: formato de 'fecha_hora' inválido ('{fecha_hora}'). Use YYYY-MM-DDTHH:MM.")
            continue

        if not estacion_detectada:
            estacion_detectada = estacion

        try:
            temp = _parse_decimal_opcional(fila_norm.get("temperatura_c", ""))
            hr = _parse_decimal_opcional(fila_norm.get("humedad_relativa_pct", ""))
            prec = _parse_decimal_opcional(fila_norm.get("precipitacion_mm", ""))
        except ValueError as err:
            errores.append(f"Fila {idx}: {err}")
            continue

        if hr is not None and not (Decimal("0") <= hr <= Decimal("100")):
            errores.append(f"Fila {idx}: humedad relativa ({hr}%) fuera de [0, 100].")
            continue
        if prec is not None and prec < Decimal("0"):
            errores.append(f"Fila {idx}: precipitación ({prec} mm) no puede ser negativa.")
            continue

        clave = f"{estacion}::{fecha_hora}"
        valores_actuales = {
            "temperatura_c": temp,
            "humedad_relativa_pct": hr,
            "precipitacion_mm": prec,
        }

        if clave in vistas_por_timestamp:
            previos = vistas_por_timestamp[clave]
            if previos != valores_actuales:
                errores.append(
                    f"Fila {idx}: duplicado conflictivo detectado para estación '{estacion}' en '{fecha_hora}'."
                )
                continue
            continue

        vistas_por_timestamp[clave] = valores_actuales
        fechas_validas.append(dt_fila)

        if temp is None and "temperatura_c" not in variables_faltantes:
            variables_faltantes.append("temperatura_c")
        if hr is None and "humedad_relativa_pct" not in variables_faltantes:
            variables_faltantes.append("humedad_relativa_pct")
        if prec is None and "precipitacion_mm" not in variables_faltantes:
            variables_faltantes.append("precipitacion_mm")

        if temp is not None:
            temps.append(temp)
        if hr is not None:
            humedades.append(hr)
        if prec is not None:
            precipitaciones.append(prec)

        observaciones.append(
            {
                "estacion": estacion,
                "fecha_hora": fecha_hora,
                "temperatura_c": str(temp) if temp is not None else None,
                "humedad_relativa_pct": str(hr) if hr is not None else None,
                "precipitacion_mm": str(prec) if prec is not None else None,
            }
        )

    if errores:
        return ResultadoImportacionCSV(
            valido=False,
            estacion=estacion_detectada,
            variables_faltantes=variables_faltantes,
            errores=errores,
        )

    if not observaciones:
        return ResultadoImportacionCSV(
            valido=False,
            estacion="",
            errores=["El archivo CSV no contiene filas de datos válidas."],
        )

    temp_media = (sum(temps) / Decimal(len(temps))).quantize(Decimal("0.01")) if temps else None
    hr_media = (sum(humedades) / Decimal(len(humedades))).quantize(Decimal("0.01")) if humedades else None
    prec_total = sum(precipitaciones).quantize(Decimal("0.01")) if precipitaciones else None

    fecha_inicio = min(fechas_validas) if fechas_validas else None
    fecha_fin = max(fechas_validas) if fechas_validas else None
    dias_distintos = len({dt.astimezone(TZ_COLOMBIA).date() for dt in fechas_validas}) if fechas_validas else 1
    periodo = _formatear_periodo(fecha_inicio, fecha_fin)

    clasificacion = clasificar_por_regla_proyecto(
        precipitacion_mm=prec_total,
        humedad_relativa_pct=hr_media,
    )

    return ResultadoImportacionCSV(
        valido=True,
        estacion=estacion_detectada,
        observaciones=observaciones,
        temperatura_media_c=temp_media,
        humedad_relativa_pct=hr_media,
        precipitacion_total_mm=prec_total,
        fecha_medicion_inicio=fecha_inicio,
        fecha_medicion_mas_reciente=fecha_fin,
        periodo_observado=periodo,
        dias_distintos_observados=dias_distintos,
        clasificable=clasificacion.clasificable,
        escenario_sugerido=clasificacion.escenario,
        regla_clasificacion=clasificacion.regla_aplicada,
        registro_incompleto=bool(variables_faltantes),
        variables_faltantes=variables_faltantes,
    )
