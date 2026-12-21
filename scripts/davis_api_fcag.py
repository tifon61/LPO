#!/usr/bin/env python3
"""
API de la Davis del Observatorio (FCAG-UNLP) en UN SOLO ARCHIVO, sin
dependencias: solo Python 3 (biblioteca estándar).

Lee los dos "downld08.txt" que genera WeatherLink (Campo y Torre), toma el
viento de Torre (anemómetro a 40 m) y el resto de Campo, y escribe un JSON
con los metadatos de la estación, las unidades, el último registro y las
últimas 24 horas. Solo publica variables meteorológicas básicas del exterior.

Pensado para correr en el servidor web de la facultad, donde los archivos
ya están en el disco. Dos formas de usarlo:

1) Solo, con cron cada 5 minutos (lo recomendado):
     */5 * * * * /usr/bin/python3 /ruta/davis_api_fcag.py \
         --campo /ruta/davis/campo/downld08.txt \
         --torre /ruta/davis/torre/downld08.txt \
         --salida /ruta/publica/davis/davis.json

2) Desde otro script de Python, al final de lo que ya hace:
     import davis_api_fcag
     davis_api_fcag.generar("/ruta/campo/downld08.txt",
                            "/ruta/torre/downld08.txt",
                            "/ruta/publica/davis/davis.json")

--campo y --torre aceptan una ruta del disco o una URL https://.
Si Torre falla, se publica igual, con viento null y "viento_fuente": "no_disponible".
Si Campo falla, NO se toca el JSON anterior (sale con error y código 1).
"""
import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

ARGENTINA_TZ = timezone(timedelta(hours=-3))
VENTANA_HISTORIAL_HORAS = 24
CAMPOS_VIENTO = ("viento_vel", "viento_dir", "viento_recorrido_km", "viento_vel_max", "viento_dir_max")

# Metadatos de la estación (de la página de la EMA en el sitio de la FCAG).
ESTACION = {
    "nombre": "Estación Meteorológica Automática La Plata Observatorio",
    "institucion": "Facultad de Ciencias Astronómicas y Geofísicas (FCAG), UNLP",
    "latitud": -34.9067,            # 34° 54' 24" S
    "longitud": -57.9322,           # 57° 55' 56" O
    "altura_m": 15,                 # sobre el nivel del mar
    "altura_anemometro_m": 40,      # EMA Torre (también el sensor de radiación)
    "instrumento": "Davis (software WeatherLink)",
}

# Unidades de cada campo de los registros (confirmadas con las páginas de Campo y
# Torre de la FCAG el 21/12/2026). Las del viento son las de Torre; el resto, de Campo.
# La presión es a nivel de estación: comparada con La Plata Aero (oct-dic 2026, ~1300
# horas) da 1,5-1,7 hPa menos que su presión al nivel del mar y 1,0 hPa más que su
# presión de estación (Aero a 23 m), con desvío de 0,2 hPa: lo esperable para 15 m.
# Solo se publican variables meteorológicas básicas del exterior. Se dejan afuera
# las de la consola (temperatura/humedad interior), las de diagnóstico de la
# transmisión (muestras, canal, % de recepción, intervalo) y las derivadas propias
# de Davis (THW, grados-día, recorrido del viento).
UNIDADES = {
    "temp_out": "°C", "temp_max": "°C (máxima del intervalo)", "temp_min": "°C (mínima del intervalo)",
    "humedad_out": "%", "punto_rocio": "°C",
    "viento_vel": "km/h (promedio del intervalo)", "viento_dir": "rumbo de 16 puntos (N, NNE, ...; de dónde viene)",
    "viento_vel_max": "km/h (ráfaga máxima del intervalo)", "viento_dir_max": "rumbo de la ráfaga máxima",
    "sensacion_termica": "°C (temperatura y viento)", "indice_calor": "°C (temperatura y humedad)",
    "presion": "hPa, a nivel de ESTACIÓN (15 m), NO reducida al nivel del mar: para comparar con presiones al nivel del mar, sumar ~1,8 hPa",
    "lluvia_mm": "mm caídos en el intervalo (el pluviómetro mide de a 0,2 mm)", "lluvia_intensidad": "mm/h (máxima del intervalo)",
}
CAMPOS_PUBLICOS = ("fecha", "hora", "timestamp", *UNIDADES, "viento_fuente")

NOTA_TIEMPO = (
    "Un registro cada 5 minutos, en hora argentina (UTC−3). El timestamp es el FIN del "
    "intervalo: el registro de las 09:15 cubre de 09:10 a 09:15 (máximas, ráfagas y lluvia "
    "son de ese intervalo)."
)

NOTA_VIENTO = (
    "El viento sale de la EMA Torre (Campo no tiene anemómetro). "
    "El anemómetro de Torre está a 40 m de altura, no a los 10 m estándar de la OMM: "
    "el viento ahí es más fuerte que a 10 m y no se compara directo con otras estaciones. "
    "El sitio de Torre tiene árboles cerca que pueden meter turbulencia "
    "en la lectura de ráfaga y dirección: tratarlas con cautela."
)


# Columnas de cada archivo, en el orden en que las escribe WeatherLink
# (sin contar fecha y hora). Torre tiene más columnas que Campo.
CAMPOS_CAMPO = [
    "temp_out", "temp_max", "temp_min", "humedad_out", "punto_rocio",
    "viento_vel", "viento_dir", "viento_recorrido_km", "viento_vel_max", "viento_dir_max",
    "sensacion_termica", "indice_calor", "indice_thw", "presion", "lluvia_mm",
    "lluvia_intensidad", "grados_dia_calefaccion", "grados_dia_refrigeracion",
    "temp_in", "humedad_in", "punto_rocio_in", "indice_calor_in", "muestras_viento",
    "transmision_viento", "recepcion_iss_pct", "intervalo_archivo_min",
]

CAMPOS_TORRE = [
    "temp_out", "temp_max", "temp_min", "humedad_out", "punto_rocio",
    "viento_vel", "viento_dir", "viento_recorrido_km", "viento_vel_max", "viento_dir_max",
    "sensacion_termica", "indice_calor", "indice_thw", "indice_thsw",
    "presion", "lluvia_mm", "lluvia_intensidad",
    "solar_rad", "solar_energia", "solar_rad_max",
    "uv_indice", "uv_dosis", "uv_max",
    "grados_dia_calefaccion", "grados_dia_refrigeracion",
    "temp_in", "humedad_in", "punto_rocio_in", "indice_calor_in", "in_emc", "in_densidad_aire", "et",
    "muestras_viento", "transmision_viento", "recepcion_iss_pct", "intervalo_archivo_min",
]

CAMPOS_TEXTO = {"viento_dir", "viento_dir_max"}
DASHES_RE = re.compile(r"^-{10,}\s*$")
DATE_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}$")


def _valor(nombre, texto):
    if texto == "---":
        return None
    if nombre in CAMPOS_TEXTO:
        return texto
    try:
        if "." in texto:
            return float(texto)
        return int(texto)
    except ValueError:
        return None


def _fecha_hora_iso(fecha_txt, hora_txt):
    dia, mes, anio = (int(x) for x in fecha_txt.split("/"))
    if anio < 100:
        anio += 2000
    hora, minuto = (int(x) for x in hora_txt.split(":"))
    dt = datetime(anio, mes, dia, hora, minuto, tzinfo=ARGENTINA_TZ)
    return dt.isoformat()


def parsear(texto, campos=CAMPOS_CAMPO):
    """Devuelve la lista de registros (dict), de más viejo a más nuevo.

    `campos` tiene que ser la lista de columnas que corresponde al archivo
    que se está parseando (CAMPOS_CAMPO o CAMPOS_TORRE) — las dos
    estaciones no tienen el mismo número de columnas.
    """
    registros = []
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or DASHES_RE.match(linea):
            continue
        partes = linea.split()
        if not partes or not DATE_RE.match(partes[0]):
            continue  # líneas de encabezado u otra basura
        if len(partes) != 2 + len(campos):
            continue  # línea truncada/corrupta, se descarta en vez de adivinar
        fecha_txt, hora_txt, *valores = partes
        registro = {
            "fecha": fecha_txt,
            "hora": hora_txt,
            "timestamp": _fecha_hora_iso(fecha_txt, hora_txt),
        }
        for nombre, valor_txt in zip(campos, valores):
            registro[nombre] = _valor(nombre, valor_txt)
        registros.append(registro)
    return registros



def leer(origen):
    """Texto de un downld08.txt, desde una ruta del disco o una URL."""
    if origen.startswith(("http://", "https://")):
        req = urllib.request.Request(origen, headers={"User-Agent": "davis-api"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode("utf-8", errors="replace")
    with open(origen, encoding="utf-8", errors="replace") as f:
        return f.read()


def armar(texto_campo, texto_torre=None):
    """Arma el diccionario del JSON a partir de los textos de los archivos."""
    registros = parsear(texto_campo, CAMPOS_CAMPO)
    if not registros:
        raise ValueError("el archivo de Campo no tiene ningún registro válido")
    torre = {r["timestamp"]: r for r in parsear(texto_torre, CAMPOS_TORRE)} if texto_torre else {}

    publicos = []
    for r in registros:
        t = torre.get(r["timestamp"])
        if t is not None:
            for campo in CAMPOS_VIENTO:
                r[campo] = t[campo]
            r["viento_fuente"] = "torre"
        else:
            for campo in CAMPOS_VIENTO:
                r[campo] = None  # Campo no tiene anemómetro: su viento no vale
            r["viento_fuente"] = "no_disponible"
        publicos.append({k: r.get(k) for k in CAMPOS_PUBLICOS})

    desde = datetime.now(ARGENTINA_TZ).timestamp() - VENTANA_HISTORIAL_HORAS * 3600
    return {
        "actualizado_utc": datetime.now(timezone.utc).isoformat(),
        "estacion": ESTACION,
        "unidades": UNIDADES,
        "nota_tiempo": NOTA_TIEMPO,
        "nota_viento": NOTA_VIENTO,
        "ultimo": publicos[-1],
        "historial_24h": [r for r in publicos if datetime.fromisoformat(r["timestamp"]).timestamp() >= desde],
    }


def generar(campo, torre, salida):
    """Lee Campo y Torre (rutas o URLs) y escribe el JSON en `salida`.
    Devuelve el diccionario escrito."""
    texto_campo = leer(campo)
    try:
        texto_torre = leer(torre) if torre else None
    except Exception as e:  # sin Torre se publica igual, sin viento
        print(f"Aviso: no se pudo leer Torre ({e}); se publica sin viento.", file=sys.stderr)
        texto_torre = None
    datos = armar(texto_campo, texto_torre)

    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    tmp = salida + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o644)  # que el servidor web lo pueda leer
    os.replace(tmp, salida)  # escritura atómica: nunca se sirve un archivo a medio escribir
    return datos


def main():
    ap = argparse.ArgumentParser(description="Genera el JSON de la Davis del Observatorio.")
    ap.add_argument("--campo", required=True, help="downld08.txt de Campo (ruta o URL)")
    ap.add_argument("--torre", help="downld08.txt de Torre (ruta o URL); sin esto no hay viento")
    ap.add_argument("--salida", required=True, help="dónde escribir el JSON (carpeta publicada por la web)")
    a = ap.parse_args()
    try:
        datos = generar(a.campo, a.torre, a.salida)
    except Exception as e:
        print(f"ERROR: {e} (el JSON anterior quedó sin tocar)", file=sys.stderr)
        sys.exit(1)
    print(f"OK: {len(datos['historial_24h'])} registros en 24 h; último {datos['ultimo']['timestamp']}; {a.salida}")


if __name__ == "__main__":
    main()
