"""
Trae las observaciones cargadas por el OTRO programa (programa/ y la
página web), leyendo del mismo backend de Google Apps Script al que
ambos ya suben — así el histórico se va completando solo con lo que se
carga día a día, sin depender de mantener a mano un Excel del año en
curso en paralelo.

Es de solo lectura: nunca escribe nada en la Sheet, solo la consulta
(GET) y guarda lo que trae en la base local (historico.db).
"""
import requests

import db

TIMEOUT_SEGUNDOS = 20

# Mismo backend que usa programa/config.py (VALORES_POR_DEFECTO) — una
# sola Google Sheet para toda la estación, así que el valor por defecto
# es el mismo acá.
VALORES_POR_DEFECTO = {
    "apps_script_url": "https://script.google.com/macros/s/AKfycbyjvZaO3s2ExJrqXR7a4QwF3bObO4MOOxDzrXO0WscDmYhJN-uyAwjgExXZGr13wRre/exec",
    "apps_script_token": "d5c3c4ef737acc2623cc0216747bfb62",
}

# Clave que devuelve el GET (camelCase) -> columna de historico/db.py.
# La Sheet no tiene equivalente para hora_verificacion/acum_diario_* (eso
# es propio del formato de los Excel anuales viejos) ni para
# "observador" (historico no lo usa) — quedan afuera.
CLAVES_REMOTAS = {
    "fecha": "fecha", "hora": "hora",
    "tSeca": "t_seco", "tHumeda": "t_humedo", "tMax": "t_max", "tMin": "t_min",
    "tAdjunto": "t_adjunto", "barometro": "barometro",
    "pEstMmhg": "p_n_estacion", "pnmMmhg": "p_n_mar", "pnmHpa": "pnm_hpa",
    "tensionVapor": "tension_vapor", "puntoRocio": "punto_rocio",
    "humedadRelativa": "humedad_relativa", "lluvia": "lluvia",
}


def _num_o_none(valor):
    """"-" (instrumento roto), vacío o texto raro -> None. Ya numérico o
    texto que parsea como número -> float. Mismo criterio de "sin dato"
    que el resto del sistema, necesario acá porque las columnas de
    historico.db son todas numéricas (NULL, no el string "-")."""
    if isinstance(valor, (int, float)):
        return float(valor)
    if valor in (None, "", "-"):
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _fila_remota_a_local(fila_remota):
    fila = {local: fila_remota.get(remoto) for remoto, local in CLAVES_REMOTAS.items()}
    for clave in list(fila.keys()):
        if clave not in ("fecha", "hora"):
            fila[clave] = _num_o_none(fila[clave])
    fila["hora_verificacion"] = None
    fila["acum_diario_fecha"] = None
    fila["acum_diario_mm"] = None
    fila["archivo_origen"] = "Google Sheet"
    fila["fila_origen"] = 0
    return fila


def actualizar_desde_sheet(url, token):
    """Trae todo el histórico de la Sheet, descarta las observaciones
    marcadas como descartadas (historico no modela ese estado, solo
    analiza datos ya confirmados) y las suma a la base local — una
    observación que ya existía (misma fecha+hora) se actualiza con el
    valor más reciente de la Sheet. Devuelve cuántas se sumaron/actualizaron."""
    resp = requests.get(url, params={"token": token}, timeout=TIMEOUT_SEGUNDOS)
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("error") or "La Sheet respondió con un error.")

    filas = []
    for fila_remota in data.get("filas", []):
        if fila_remota.get("descartada"):
            continue
        if not fila_remota.get("fecha") or not fila_remota.get("hora"):
            continue
        filas.append(_fila_remota_a_local(fila_remota))

    if filas:
        db.upsert_muchas(filas)
    return len(filas)
