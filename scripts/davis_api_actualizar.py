#!/usr/bin/env python3
"""
Genera el archivo JSON que sirve de "API" de la Davis (campo), para correr
periódicamente con cron en un servidor propio — no depende de GitHub Actions.
Pensado para publicarse como archivo estático vía nginx/apache: no hay
ningún proceso corriendo todo el tiempo, solo un archivo que este script
reescribe cada vez que corre.

Nota: la EMA Campo no tiene anemómetro instalado, así que viento_vel y
viento_dir van a venir siempre en 0.0 / null en sus registros. Eso es
normal para esta estación, no una falla (la que sí mide viento es la EMA
Torre, que no es la que publica este archivo — y que tiene algún problema
pendiente de confirmar con su anemómetro, ver DAVIS_API_DEPLOY.md).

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


def main():
    salida = sys.argv[1] if len(sys.argv) > 1 else SALIDA_DEFECTO

    try:
        texto = parser.descargar()
    except Exception as e:
        print(f"Error descargando el archivo de la Davis: {e}", file=sys.stderr)
        sys.exit(1)

    registros = parser.parsear(texto)
    if not registros:
        print("El archivo se descargó pero no se pudo parsear ningún registro.", file=sys.stderr)
        sys.exit(1)

    ultimo = registros[-1]
    hace_24h = datetime.now(parser.ARGENTINA_TZ).timestamp() - VENTANA_HISTORIAL_HORAS * 3600
    historial = [
        r for r in registros
        if datetime.fromisoformat(r["timestamp"]).timestamp() >= hace_24h
    ]

    salida_json = {
        "actualizado_utc": datetime.now(timezone.utc).isoformat(),
        "estacion": "Campo",
        "fuente": parser.DAVIS_URL,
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
