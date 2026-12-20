"""Ajustes de gestión automática por proyecto."""

import json
import time

from iateam import autonomo as A


def estado(proyecto, cfg):
    """Devuelve los límites efectivos y el consumo del día local."""
    cuenta = A._cuenta(proyecto / "estado" / "integraciones.json", time.strftime("%Y-%m-%d"))
    return {**A.normalizar(cfg.get(A.CLAVE)), A.INTEGRACIONES_DIA: A.max_integraciones(proyecto / "config.json"),
            "integraciones_hoy": cuenta["n"]}


def guardar(E, nombre, datos, cache):
    """Aplica solo los ajustes enviados y conserva el resto del proyecto."""
    claves = {"activo", "max_a_la_vez", A.INTEGRACIONES_DIA}
    if len(datos) == 1 and datos.get("parar") is True:
        datos = {"activo": False}
    if not datos or datos.keys() - claves:
        return {"ok": False, "error": "Ajustes de gestión automática no válidos"}, 400
    if "activo" in datos and not isinstance(datos["activo"], bool):
        return {"ok": False, "error": "«activo» debe ser true o false"}, 400
    for clave, rango in (("max_a_la_vez", A.MAX_A_LA_VEZ), (A.INTEGRACIONES_DIA, range(51))):
        if clave in datos and (type(datos[clave]) is not int or datos[clave] not in rango):
            return {"ok": False, "error": f"«{clave}» debe ser un entero de {rango[0]} a {rango[-1]}"}, 400

    proyecto = E.PROYECTOS / nombre
    ruta = proyecto / "config.json"
    try:
        with E._cfg_lock:
            cfg = json.loads(ruta.read_text(encoding="utf-8"))
            anterior = cfg.get(A.CLAVE)
            cfg[A.CLAVE] = {**(anterior if isinstance(anterior, dict) else {}), **datos}
            E.escribir_json_atomico(ruta, cfg)
            ajustes = estado(proyecto, cfg)
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"No pude guardar config.json: {str(e)[:200]}"}, 500
    cache.clear()
    texto = "activa" if ajustes["activo"] else "apagada"
    return {"ok": True, **ajustes, "mensaje": f"Gestión automática de {nombre} {texto}. Ajustes guardados."}, 200
