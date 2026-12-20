#!/usr/bin/env python3
"""
Genera el archivo JSON que sirve de "API" de la estación, para correr
periódicamente con cron en un servidor propio — no depende de GitHub Actions.
Pensado para publicarse como archivo estático vía nginx/apache: no hay
ningún proceso corriendo todo el tiempo, solo un archivo que este script
reescribe cada vez que corre.

Combina las dos EMAs porque cada una mide una parte distinta:
- Campo: todas las variables (temperatura, humedad, presión, lluvia,
  etc.) EXCEPTO viento — no tiene anemómetro instalado.
- Torre: es la que tiene el anemómetro, así que de ahí sale el viento
  (velocidad, dirección, ráfaga). Ojo: el sitio de Torre tiene árboles
  cerca que pueden meter turbulencia en esa lectura — tratar ráfaga y
  dirección con cautela, no es una medición en campo abierto.

El resultado es, por cada registro de Campo, sus variables tal cual más
los campos de viento pisados con los de Torre del mismo horario (cuando
existen). Si en algún momento Torre no responde, se guarda igual con el
viento de Campo (que va a ser null) y "viento_fuente": "no_disponible".

Uso (ejemplo de crontab, cada 5 minutos):
    */5 * * * * /usr/bin/python3 /ruta/al/repo/scripts/davis_api_actualizar.py >> /var/log/davis-api.log 2>&1

Por defecto escribe en ./data/davis-api.json (relativo al repo). Para
publicarlo con nginx, hacé que ese archivo viva en (o esté symlinkeado a)
la carpeta que nginx sirve, por ejemplo /var/www/davis-api/davis.json.
Ver scripts/DAVIS_API_DEPLOY.md para la guía completa paso a paso.
"""
import json
import os
import sys
from datetime import datetime, timezone

import davis_parser as parser

SALIDA_DEFECTO = os.path.join(os.path.dirname(__file__), "..", "data", "davis-api.json")
VENTANA_HISTORIAL_HORAS = 24
CAMPOS_VIENTO = ("viento_vel", "viento_dir", "viento_recorrido_km", "viento_vel_max", "viento_dir_max")

NOTA_VIENTO = (
    "El viento sale de la EMA Torre (Campo no tiene anemómetro). "
    "El sitio de Torre tiene árboles cerca que pueden meter turbulencia "
    "en la lectura de ráfaga y dirección: tratarlas con cautela."
)


def _registros_torre():
    """Devuelve {timestamp: registro} de Torre, o {} si falló la descarga/parseo
    (no es motivo para abortar: seguimos con el resto de la estación Campo)."""
    try:
        texto_torre = parser.descargar(parser.DAVIS_URL_TORRE)
        registros_torre = parser.parsear(texto_torre, parser.CAMPOS_TORRE)
        return {r["timestamp"]: r for r in registros_torre}
    except Exception as e:
        print(f"Aviso: no se pudo leer Torre (se sigue sin viento): {e}", file=sys.stderr)
        return {}


def _fusionar_viento(registros_campo, torre_por_timestamp):
    fusionados = []
    for r in registros_campo:
        r = dict(r)
        torre = torre_por_timestamp.get(r["timestamp"])
        if torre is not None:
            for campo in CAMPOS_VIENTO:
                r[campo] = torre[campo]
            r["viento_fuente"] = "torre"
        else:
            r["viento_fuente"] = "no_disponible"
        fusionados.append(r)
    return fusionados


def main():
    salida = sys.argv[1] if len(sys.argv) > 1 else SALIDA_DEFECTO

    try:
        texto_campo = parser.descargar(parser.DAVIS_URL_CAMPO)
    except Exception as e:
        print(f"Error descargando el archivo de Campo: {e}", file=sys.stderr)
        sys.exit(1)

    registros_campo = parser.parsear(texto_campo, parser.CAMPOS_CAMPO)
    if not registros_campo:
        print("El archivo de Campo se descargó pero no se pudo parsear ningún registro.", file=sys.stderr)
        sys.exit(1)

    torre_por_timestamp = _registros_torre()
    registros = _fusionar_viento(registros_campo, torre_por_timestamp)

    ultimo = registros[-1]
    hace_24h = datetime.now(parser.ARGENTINA_TZ).timestamp() - VENTANA_HISTORIAL_HORAS * 3600
    historial = [
        r for r in registros
        if datetime.fromisoformat(r["timestamp"]).timestamp() >= hace_24h
    ]

    salida_json = {
        "actualizado_utc": datetime.now(timezone.utc).isoformat(),
        "estacion_base": "Campo",
        "nota_viento": NOTA_VIENTO,
        "fuente_campo": parser.DAVIS_URL_CAMPO,
        "fuente_torre": parser.DAVIS_URL_TORRE,
        "ultimo": ultimo,
        "historial_24h": historial,
    }

    os.makedirs(os.path.dirname(salida) or ".", exist_ok=True)
    tmp = salida + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(salida_json, f, ensure_ascii=False, indent=2)
    os.replace(tmp, salida)  # escritura atómica: nginx nunca llega a servir un archivo a medio escribir

    print(
        f"OK: {len(historial)} registros de las últimas {VENTANA_HISTORIAL_HORAS}h. "
        f"Último: {ultimo['timestamp']}. Guardado en {salida}"
    )


if __name__ == "__main__":
    main()
