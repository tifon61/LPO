#!/usr/bin/env python3
"""
Convierte el archivo "download format" de la Davis (downld08.txt) en
registros estructurados (dict por línea) y JSON.

El archivo lo genera el software WeatherLink de la estación Davis y lo
publica meteo.fcaglp.unlp.edu.ar/davis/campo/downld08.txt. Son dos líneas
de encabezado, una línea de guiones, y después una línea por cada
intervalo de registro (cada 5 minutos acá), de la más vieja a la más
nueva. Cada línea tiene 28 campos separados por espacios, sin espacios
dentro de ningún campo individual, así que alcanza con partir por
whitespace.

Columnas del archivo (en el orden en que vienen):
fecha, hora, temp_out, temp_max, temp_min, humedad_out, punto_rocio,
viento_vel, viento_dir, viento_recorrido_km, viento_vel_max, viento_dir_max,
sensacion_termica, indice_calor, indice_thw, presion, lluvia_mm,
lluvia_intensidad, grados_dia_calefaccion, grados_dia_refrigeracion,
temp_in, humedad_in, punto_rocio_in, indice_calor_in, muestras_viento,
transmision_viento, recepcion_iss_pct, intervalo_archivo_min
"""
import json
import os
import re
import ssl
import urllib.request
from datetime import datetime, timedelta, timezone

import certifi

DAVIS_URL = "https://meteo.fcaglp.unlp.edu.ar/davis/campo/downld08.txt"
EXTRA_CA_CERTS = os.path.join(os.path.dirname(__file__), "extra_ca_certs.pem")
ARGENTINA_TZ = timezone(timedelta(hours=-3))

CAMPOS = [
    "temp_out", "temp_max", "temp_min", "humedad_out", "punto_rocio",
    "viento_vel", "viento_dir", "viento_recorrido_km", "viento_vel_max", "viento_dir_max",
    "sensacion_termica", "indice_calor", "indice_thw", "presion", "lluvia_mm",
    "lluvia_intensidad", "grados_dia_calefaccion", "grados_dia_refrigeracion",
    "temp_in", "humedad_in", "punto_rocio_in", "indice_calor_in", "muestras_viento",
    "transmision_viento", "recepcion_iss_pct", "intervalo_archivo_min",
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


def parsear(texto):
    """Devuelve la lista de registros (dict), de más viejo a más nuevo."""
    registros = []
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or DASHES_RE.match(linea):
            continue
        partes = linea.split()
        if not partes or not DATE_RE.match(partes[0]):
            continue  # líneas de encabezado u otra basura
        if len(partes) != 2 + len(CAMPOS):
            continue  # línea truncada/corrupta, se descarta en vez de adivinar
        fecha_txt, hora_txt, *valores = partes
        registro = {
            "fecha": fecha_txt,
            "hora": hora_txt,
            "timestamp": _fecha_hora_iso(fecha_txt, hora_txt),
        }
        for nombre, valor_txt in zip(CAMPOS, valores):
            registro[nombre] = _valor(nombre, valor_txt)
        registros.append(registro)
    return registros


def descargar():
    req = urllib.request.Request(DAVIS_URL, headers={"User-Agent": "pronostico-unlp-api"})
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cafile=EXTRA_CA_CERTS)
    with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
        return resp.read().decode("utf-8", errors="replace")


def ultimo_registro(registros):
    return registros[-1] if registros else None


def main():
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--archivo", help="Leer de un archivo local en vez de descargar")
    ap.add_argument("--todos", action="store_true", help="Imprimir todos los registros, no solo el último")
    ap.add_argument("--salida", help="Guardar el JSON en este archivo en vez de imprimirlo")
    args = ap.parse_args()

    texto = open(args.archivo, encoding="utf-8").read() if args.archivo else descargar()
    registros = parsear(texto)

    salida = registros if args.todos else ultimo_registro(registros)
    texto_json = json.dumps(salida, ensure_ascii=False, indent=2)

    if args.salida:
        with open(args.salida, "w", encoding="utf-8") as f:
            f.write(texto_json)
        print(f"{len(registros)} registros parseados. Guardado en {args.salida}")
    else:
        print(texto_json)


if __name__ == "__main__":
    main()
