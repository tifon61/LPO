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
    "El anemómetro de Torre está a 40 m de altura, no a los 10 m estándar de la OMM: "
    "el viento ahí es más fuerte que a 10 m y no se compara directo con otras estaciones. "
    "El sitio de Torre tiene árboles cerca que pueden meter turbulencia "
    "en la lectura de ráfaga y dirección: tratarlas con cautela."
)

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
UNIDADES = {
    "temp_out": "°C", "temp_max": "°C", "temp_min": "°C",
    "humedad_out": "%", "punto_rocio": "°C",
    "viento_vel": "km/h (promedio del intervalo)", "viento_vel_max": "km/h (ráfaga máxima del intervalo)",
    "viento_dir": "rumbo de 16 puntos (N, NNE, ...; de dónde viene)", "viento_dir_max": "rumbo de la ráfaga máxima",
    "viento_recorrido_km": "km",
    "sensacion_termica": "°C (temperatura y viento)", "indice_calor": "°C (temperatura y humedad)",
    "indice_thw": "°C (temperatura, humedad y viento)",
    "presion": "hPa, a nivel de ESTACIÓN (15 m), NO reducida al nivel del mar: para comparar con presiones al nivel del mar, sumar ~1,8 hPa",
    "lluvia_mm": "mm caídos en el intervalo (el pluviómetro mide de a 0,2 mm)", "lluvia_intensidad": "mm/h (máxima del intervalo)",
    "grados_dia_calefaccion": "°C·día", "grados_dia_refrigeracion": "°C·día",
    "temp_in": "°C (consola, interior)", "humedad_in": "% (consola, interior)",
    "punto_rocio_in": "°C (consola, interior)", "indice_calor_in": "°C (consola, interior)",
    "muestras_viento": "cantidad de lecturas de viento en el intervalo",
    "transmision_viento": "canal del transmisor de viento (número, sin unidad)",
    "recepcion_iss_pct": "% de paquetes recibidos del sensor exterior",
    "intervalo_archivo_min": "min",
}

NOTA_TIEMPO = (
    "Un registro cada 5 minutos, en hora argentina (UTC−3). El timestamp es el FIN del "
    "intervalo: el registro de las 09:15 cubre de 09:10 a 09:15 (máximas, ráfagas y lluvia "
    "son de ese intervalo). Datos crudos de la estación, sin control de calidad."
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
        "estacion": ESTACION,
        "unidades": UNIDADES,
        "nota_tiempo": NOTA_TIEMPO,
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
