"""Excepciones con las que el coordinador para, pausa o reintenta una tarea.

Movidas tal cual desde coordinador.py (#229, en la línea de la épica #198), que las reexporta: `C.Bloqueo`,
`C.Transitorio`… siguen siendo las mismas clases. Solo biblioteca estándar; este módulo no importa coordinador.py.
"""
from __future__ import annotations

import fnmatch
import re


class Bloqueo(Exception):
    """Fallo no recuperable automáticamente: la tarea pasa a `blocked`."""

    def __init__(self, causa: str, recuperacion: str, evidencia: str = "", culpa: bool = False):
        super().__init__(causa)
        self.causa = causa
        self.recuperacion = recuperacion
        self.evidencia = evidencia
        self.culpa = culpa        # fallo del propio agente al implementar (reintento y escalado automáticos)
        self.historial = ""       # intentos anteriores de la tarea (va al comentario y al log del bloqueo)
        self.anotada = False      # la lección pendiente ya se anotó


class CerrojoGit(Bloqueo, RuntimeError):
    """#229: git sigue chocando con el cerrojo de otro proceso tras varios intentos (iateam/cerrojos_git.py): la
    tarea se para con el diagnóstico. También es RuntimeError, para quien ya captura los fallos de git así."""


class SinCuota(Exception):
    """El autor se ha quedado sin cuota (#176). No es un Bloqueo: se pausa solo ese motor (estado/cuotas.json) y la
    tarea espera en To Do hasta la hora de renovación (o la espera creciente), cuando se reintenta sola."""

    def __init__(self, motor: str, texto: str, evidencia: str = ""):
        super().__init__(f"{motor} sin cuota")
        self.motor = motor
        self.texto = texto          # salida del CLI: de ahí sale la hora de renovación
        self.evidencia = evidencia


class Transitorio(Exception):
    """Error transitorio de red: se permite un reintento con espera."""


class DetenerTrasPaso(Exception):
    """Usado en el ensayo para simular una caída justo después de un paso."""


def es_prueba(ruta):
    """Reconoce directorios de pruebas y nombres habituales de archivos de test."""
    partes = ruta.lower().split("/")
    return (any(d in {"test", "tests", "__tests__", "pruebas", "spec", "specs", "e2e"} for d in partes[:-1])
            or bool(re.search(r"^test_|[._](?:test|spec)\.|Test\.", ruta.split("/")[-1])))


def aviso_prueba_ci(extracto, permitidos):
    """Sugiere revisar el alcance sin conceder permisos a partir del log."""
    if permitidos is None:
        return ""
    texto = re.sub(r"\x1b\[[0-9;]*m", "", extracto).replace("\\", "/")
    for ruta in re.findall(r"(?<![\w/.-])(?:\./)?([\w@.-]+(?:/[\w@.-]+)*\.\w+)\b", texto):
        if es_prueba(ruta) and not any(fnmatch.fnmatchcase(ruta, p) for p in permitidos):
            return (f"La CI menciona una prueba fuera de los archivos permitidos (`{ruta}`). "
                    "Si hay que modificarla, conviene ampliar la tarjeta antes de reintentar. ")
    return ""
