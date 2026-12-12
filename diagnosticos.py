"""Diagnósticos del equipo (#58): el equipo avisa solo cuando una tarea tiene problemas.

Para cada caso conocido (catálogo de abajo) explica la causa en lenguaje claro y propone un árbol de soluciones con
una opción recomendada (⭐). Los comentarios mencionan al dueño del proyecto y no se repiten mientras la causa no
cambie (huella). Los casos seguros los arregla el coordinador solo (coordinador.py, `Procesador.arreglos_automaticos`
y la subida de la rama):

  conflictos     → si un merge con la base sale limpio, se hace sin llamar al agente y la tarea sigue;
  index-lock     → un `index.lock` viejo, sin ningún proceso git en su worktree, se retira y la tarea se reanuda;
  push           → si la rama ya está en GitHub pese al error del push («fatal error in commit_refs»), se sigue;
  cuota          → la tarea se reanuda sola cuando se renueva la cuota (hora del aviso del CLI o una espera fija).

Desde el móvil (#59): el dueño responde al aviso de la issue con `/opcion N` (o `/agente X`) y el coordinador aplica
esa opción en el ciclo siguiente y contesta (`Procesador.ordenes_movil`). Cada opción lleva su `accion`.

Aviso sencillo (#136): `traducir` pide «Qué ha pasado» a un traductor (`diagnosticos.traductor`: solo un agente
local de Ollama, así los logs no salen del PC; o una función) y, si no responde a tiempo con una o dos frases sin
palabras técnicas, usa la plantilla. `registrar_intento` guarda en
estado/intentos.json la firma de cada fallo de una tarea y `aplicar_intento` pone la cabecera «2.º intento · mismo
fallo» (o «fallo distinto») y, si se repite el mismo fallo, deja de recomendar reintentar con el mismo agente.
`preparar_aviso` hace las dos cosas y `guardar_opciones` la llama: es lo que el coordinador invoca al pausar una
tarea (`Procesador._bloquear`), justo antes de publicar `seccion`, así que el aviso real ya sale traducido y con su
intento, y `/opcion N` elige entre las opciones tal como se publicaron. La petición y la respuesta del traductor
pasan por `filtrar_secretos`, como el resto de logs.

Avisos del equipo (no de una tarea), en estado/avisos.json (los lee el panel):
  codigo-sin-cargar → origin/main tiene código que el coordinador en marcha no ha cargado (falta `git pull` o
                      reiniciar); desaparece al reiniciar con el código al día;
  bloqueo-mutuo     → tarjetas en cola 🟡 tras una tarea en pausa: nadie avanza; primera acción, la tarea raíz;
  equipo-parado     → tareas en To Do y nadie las recoge (coordinador parado o agente desactivado).

Solo biblioteca estándar. No importa coordinador.py (lo importa él).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

AVISOS = "avisos.json"            # estado/avisos.json: avisos del equipo vigentes (los reescribe cada ciclo)
MEMORIA = "diagnosticos.json"     # estado/diagnosticos.json: huellas de los comentarios ya publicados
DEFECTOS = {
    "arreglar_solos": True,       # arreglos automáticos de los casos seguros
    "notificar_windows": True,    # globo de Windows (solo si existe powershell.exe)
    "index_lock_viejo_s": 120,    # antigüedad mínima para retirar un index.lock (además, ningún git en su worktree)
    "espera_cuota_min": 60,       # sin hora de renovación en el aviso del CLI, se reanuda tras esta espera
    "comprobar_codigo_min": 10,   # cada cuánto `vigilar` trae origin/main del laboratorio (0 apaga ese aviso)
    "dueno": "",                  # a quién mencionar (vacío: el primero de autores_autorizados)
    "traductor": "",              # quién redacta «Qué ha pasado» (#136): "" = la plantilla; nombre de un agente
                                  # LOCAL de `agentes` (proveedor "ollama"); uno de la nube se ignora con un aviso
    "traductor_timeout_s": 30,    # tiempo máximo del traductor; si se pasa, se usa la plantilla
}
_lock = threading.Lock()


def _bool(v, defecto: bool) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and v in (0, 1):
        return bool(v)
    if isinstance(v, str) and v.strip().lower() in ("true", "1", "si", "sí", "yes", "on", "false", "0", "no", "off", ""):
        return v.strip().lower() in ("true", "1", "si", "sí", "yes", "on")
    return defecto


def _entero(v, defecto: int) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return defecto


def config(cfg: dict | None) -> dict:
    """Bloque `diagnosticos` del config.json con sus valores por defecto (valores raros → el defecto)."""
    d = (cfg or {}).get("diagnosticos")
    d = d if isinstance(d, dict) else {}
    r = dict(DEFECTOS)
    for k in ("arreglar_solos", "notificar_windows"):
        r[k] = _bool(d.get(k, DEFECTOS[k]), DEFECTOS[k])
    for k in ("index_lock_viejo_s", "espera_cuota_min", "comprobar_codigo_min", "traductor_timeout_s"):
        r[k] = _entero(d.get(k, DEFECTOS[k]), DEFECTOS[k])
    r["dueno"] = str(d.get("dueno") or "").strip().lstrip("@")
    t = d.get("traductor")
    r["traductor"] = t.strip() if isinstance(t, str) else ""
    return r


def dueno(cfg: dict | None) -> str:
    """Login del dueño a mencionar: diagnosticos.dueno o el primero de autores_autorizados."""
    propio = config(cfg)["dueno"]
    if propio:
        return propio
    autores = (cfg or {}).get("autores_autorizados") or [(cfg or {}).get("autor_autorizado") or ""]
    return str(autores[0] if autores else "").strip().lstrip("@")


def mencion(cfg: dict | None) -> str:
    d = dueno(cfg)
    return f"@{d}" if re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", d or "") else ""


# --------------------------------------------------------------------------- catálogo

PALABRAS_PROHIBIDAS = ("CI", "log", "git", "FAILURE", "index.lock", "worktree", "push", "rama", "merge")

PLANTILLAS_AVISO = {
    "ci-rojo": ("Una comprobación del proyecto falló después de enviar los cambios.",
                "Los cambios enviados siguen guardados."),
    "conflictos": ("Esta tarea y otra cambiaron la misma parte del proyecto. Hace falta decidir cómo combinar los cambios.",
                   "Las dos versiones siguen guardadas."),
    "rondas-agotadas": ("El asistente intentó corregir el trabajo varias veces. Todavía quedan problemas por resolver.",
                        "El trabajo hecho hasta ahora sigue guardado."),
    "index-lock": ("La tarea no pudo guardar los cambios porque el lugar donde se guardan estaba ocupado.",
                   "El bloqueo impidió guardar los últimos cambios en el historial. Pueden seguir en los archivos de trabajo."),
    "push": ("El equipo intentó enviar los cambios al proyecto compartido y el envío falló.",
             "Los cambios siguen guardados en el equipo que hizo el trabajo."),
    "cuota": ("El asistente alcanzó su límite de uso y tuvo que parar.",
              "El límite no borra el trabajo guardado. Puede haber quedado trabajo a medias."),
    "red": ("El equipo no pudo comunicarse con un servicio que necesitaba para continuar.",
            "El fallo de conexión no borra el trabajo guardado. Puede haber quedado algún paso a medias."),
    "dependencias": ("Esta tarea necesita que otras tareas estén listas antes de poder continuar.",
                     "La espera no borra trabajo."),
    "pruebas": ("Una comprobación de la tarea falló en el equipo que hizo los cambios.",
                "El fallo de la comprobación no borra los cambios."),
    "desborde": ("El asistente se quedó sin espacio: los archivos que leyó y su respuesta no le cabían en la "
                 "memoria y se cortó antes de terminar.",
                 "Lo ya guardado sigue ahí. Lo que el asistente estaba escribiendo al cortarse se ha descartado."),
    "otro": ("La tarea se paró por un problema que el equipo no ha podido identificar.",
             "Todavía no sabemos si se ha perdido trabajo."),
}


def _op(titulo: str, como: str, recomendada: bool = False, si_no: str = "", accion: dict | None = None,
        *, aviso: tuple[str, str, str] | None = None) -> dict:
    """Una opción del árbol. `accion`: lo que hace el coordinador si Óscar la elige desde la issue con `/opcion N`
    (#59): {"tipo": "reanudar", "desde": paso|None}, {"tipo": "aceptar"} (`--aceptar-revision`), {"tipo": "agente"}
    (pide `/agente X`), {"tipo": "esperar"} (no se toca nada) o {"tipo": "manual"} (la hace Óscar a mano)."""
    opcion = {"titulo": titulo, "como": como, "recomendada": recomendada, "si_no": si_no,
              "accion": dict(accion or {"tipo": "manual"})}
    if aviso is not None:
        opcion["hace"], opcion["cuesta"], opcion["riesgo"] = aviso
    return opcion


def _reanudar(desde: str | None = None) -> dict:
    return {"tipo": "reanudar", "desde": desde}


ACEPTAR, AGENTE, ESPERAR = {"tipo": "aceptar"}, {"tipo": "agente"}, {"tipo": "esperar"}


PATRON_LOCK = re.compile(r"""['"]?([^'"\n]*index\.lock)['"]?:?\s*File exists""", re.I)
PATRONES_ERROR = (
    re.compile(r"Failed asserting|AssertionError|assert(?:Equals|True|False)?\b.*(?:failed|!=|==)", re.I),
    re.compile(r"\b(?:Error|Exception)\b[:!]|\berror:", re.I),
    re.compile(r"\bFAIL(?:ED)?\b|✗|FAILURES!", re.I),
)


def primera_linea_error(texto: str) -> str:
    """La línea más útil del log de la CI: la aserción que falla antes que el «FAILURES!» del resumen."""
    lineas = [l.split("\t")[-1].strip() for l in (texto or "").splitlines()]
    lineas = [l for l in lineas if l and not l.startswith("==")]
    for patron in PATRONES_ERROR:
        for l in lineas:
            if patron.search(l):
                return l[:240]
    return ""


def ruta_index_lock(texto: str) -> str:
    m = PATRON_LOCK.search(texto or "")
    if not m:
        return ""
    ruta = m.group(1).strip()
    ruta = re.sub(r"^.*?Unable to create\s+", "", ruta, flags=re.I).strip("'\" ")
    return ruta


def clasificar(causa: str, texto: str = "") -> str:
    """Caso del catálogo para la causa de un Bloqueo (y el texto de su evidencia).

    Manda la causa: el reparador (`arreglos_automaticos`) solo conoce la causa guardada, así que una mención a
    `index.lock` o `commit_refs` en el log (p. ej. en la salida de una CI en rojo) no puede cambiar el caso de una
    causa conocida. El texto solo decide cuando la causa por sí sola no encaja en ningún caso («otro»).

    Dentro de la causa, el prefijo manda sobre una mención suelta a `index.lock`, salvo en los pasos que el coordinador
    ejecuta con git en el worktree de la tarea (`_PREFIJOS_GIT_LOCAL`): si su causa trae el error literal de git
    («Unable to create '…index.lock': File exists»), es ese cerrojo el que paró el paso y el caso es index-lock, como
    antes de que mandara el prefijo (el reparador lo retira solo si es de la tarea, viejo y nadie lo usa)."""
    caso = _clasificar_causa(causa or "")
    if caso != "otro":
        return caso
    t = texto or ""
    if "index.lock" in t:
        return "index-lock"
    if "commit_refs" in t:
        return "push"
    return "otro"


# Pasos locales del coordinador en el worktree de la tarea: ahí un error de cerrojo de git es la causa real. Los demás
# prefijos se quedan con su caso aunque citen el error: la CI corre en otra máquina (su cerrojo no es el nuestro) y
# cuota, conflictos, rondas, dependencias, red o desborde tienen su propio arreglo o decisión.
_PREFIJOS_GIT_LOCAL = ("Pruebas fallidas", "No pude subir la rama")
_ERROR_LOCK_GIT = re.compile(r"""Unable to create\s+['"]?[^'"\n]*index\.lock['"]?:?\s*File exists""", re.I)


def _clasificar_causa(c: str) -> str:
    if c.startswith(_PREFIJOS_GIT_LOCAL) and _ERROR_LOCK_GIT.search(c):
        return "index-lock"
    if c.startswith("CI en rojo"):
        return "ci-rojo"
    if c.startswith("No pude subir la rama"):
        return "push"
    if c.startswith("Cuota agotada"):
        return "cuota"
    if "PR con conflictos" in c:
        return "conflictos"
    if "rondas agotadas" in c or "sin más rondas" in c:
        return "rondas-agotadas"
    if c.startswith("Error de red"):
        return "red"
    if c.startswith("Dependencias pendientes"):
        return "dependencias"
    if c.startswith("Pruebas fallidas"):
        return "pruebas"
    if c.startswith("Agente desbordado") or (c.startswith("Planificación") and "Agente desbordado" in c):
        return "desborde"
    # Sin prefijo conocido (p. ej. «Error inesperado: git add -A falló: … index.lock …»): lo que cite la causa
    if "index.lock" in c:
        return "index-lock"
    if "commit_refs" in c:
        return "push"
    return "otro"


def _misma_ruta(a: str | Path, b: str | Path) -> bool:
    try:
        pa, pb = Path(a), Path(b)
        if pa.exists() and pb.exists():
            return os.path.samefile(pa, pb)
        return os.path.normcase(str(pa.resolve())) == os.path.normcase(str(pb.resolve()))
    except (OSError, ValueError):
        return False


def _fusionar(base: dict, encima: dict) -> dict:
    r = dict(base)
    for k, v in encima.items():
        r[k] = _fusionar(r[k], v) if isinstance(v, dict) and isinstance(r.get(k), dict) else v
    return r


def _cfg_disco() -> dict:
    """Sin config del llamante: equipo.json + config.json del proyecto en curso (EQUIPO_IA_PROYECTO) completos, como
    los fusiona el coordinador al arrancar (`cargar_config`: equipo.json solo con proyecto, el proyecto por encima);
    hace falta `agentes` para lanzar el traductor por su nombre. Es la única lectura de disco del módulo: el traductor
    y la promesa de arreglo del `index.lock` (`arreglo_index_lock`) ven la misma config que el reparador.
    Quien tenga la config en memoria (el coordinador, `self.cfg`; el panel, la del proyecto) debe pasarla: el disco
    puede haber cambiado desde que se cargó."""
    lab = Path(__file__).resolve().parent
    proyecto = os.environ.get("EQUIPO_IA_PROYECTO") or ""
    r: dict = {}
    for p in ((lab / "equipo.json") if proyecto else None, (lab / "proyectos" / proyecto if proyecto else lab) / "config.json"):
        try:
            v = json.loads(p.read_text(encoding="utf-8")) if p else None
        except (OSError, ValueError):
            continue
        if isinstance(v, dict):
            r = _fusionar(r, v)
    return r


def lock_de_la_tarea(ruta: str | Path, numero: int, proyecto: str | Path | None = None) -> bool:
    """¿Es `ruta` el `index.lock` del worktree de la tarea? Mismo criterio que el reparador
    (`Procesador._index_lock_de`: el cerrojo es `<git-dir del worktree issue-N>/index.lock`, con el git-dir que git
    resuelve desde el `.git` del worktree), pero sin la fila de la tarea: se parte del cerrojo. Su git-dir
    (`<clon>/.git/worktrees/<nombre>`) apunta al `.git` de un worktree `issue-N`, ese `.git` apunta de vuelta al mismo
    git-dir (lo que leería `git rev-parse --absolute-git-dir`) y el clon es el del proyecto. No importa dónde estén
    los worktrees (`<proyecto>/worktrees`, la carpeta hermana del laboratorio de #142 o `carpeta_worktrees`): lo que
    los ata a la tarea y al proyecto es el nombre `issue-N` y el clon, no la estructura de carpetas. Un cerrojo de otro
    repositorio (o de otro proyecto, o de otra tarea) no lo retira el coordinador: no se promete el arreglo.
    `proyecto`: carpeta del proyecto de la tarea (el panel consulta varios); sin ella, la de EQUIPO_IA_PROYECTO."""
    try:
        lock = Path(ruta)
        if lock.name != "index.lock":
            return False
        gitdir = lock.parent
        if gitdir.parent.name != "worktrees" or gitdir.parent.parent.name != ".git":
            return False  # el cerrojo del clon (o de otro sitio), no el de un worktree
        enlace_wt = Path((gitdir / "gitdir").read_text(encoding="utf-8").strip())
        if not enlace_wt.is_absolute():  # worktree.useRelativePaths: relativo al propio git-dir
            enlace_wt = Path(os.path.normpath(gitdir / enlace_wt))
        wt = enlace_wt.parent
        if wt.name != f"issue-{numero}":
            return False
        if proyecto:
            dir_proy = Path(proyecto)
        elif os.environ.get("EQUIPO_IA_PROYECTO"):
            dir_proy = Path(__file__).resolve().parent / "proyectos" / os.environ["EQUIPO_IA_PROYECTO"]
        else:
            dir_proy = None
        if dir_proy is not None and not _clon_del_proyecto(gitdir.parent.parent.parent, dir_proy):
            return False
        enlace = (wt / ".git").read_text(encoding="utf-8").strip()
        if not enlace.startswith("gitdir:"):
            return False
        destino = Path(enlace[len("gitdir:"):].strip())
        if not destino.is_absolute():
            destino = wt / destino
        return _misma_ruta(destino, gitdir)
    except (OSError, ValueError):
        return False


def _clon_del_proyecto(clon: Path, dir_proy: Path) -> bool:
    """¿Es `clon` el clon del proyecto? El de su config (`clon_local`, relativo a la carpeta del proyecto, como lo
    resuelve el coordinador) o, sin config legible, uno que esté dentro de la carpeta del proyecto."""
    try:
        v = json.loads((dir_proy / "config.json").read_text(encoding="utf-8")).get("clon_local")
    except (OSError, ValueError, AttributeError):
        v = None
    if isinstance(v, str) and v.strip():
        return _misma_ruta(clon, dir_proy / v.strip())
    try:
        Path(os.path.abspath(clon)).relative_to(os.path.abspath(dir_proy))
        return True
    except ValueError:
        return False


def arreglo_index_lock(causa: str, numero: int, extra: dict | None = None, cfg: dict | None = None) -> bool:
    """¿Retirará solo el coordinador este `index.lock` si es viejo y nadie lo usa? Solo si las tres cosas se cumplen:
    el reparador lo reconoce con la causa guardada (es lo único que consulta), los arreglos automáticos están
    activos y el cerrojo es el del worktree de la tarea. `extra` puede traer lo que el llamante ya sabe:
    {"arreglar_solos": bool, "index_lock": ruta del cerrojo propio (o "" si la tarea no tiene worktree),
    "proyecto": carpeta del proyecto de la tarea (para comprobar en disco que el cerrojo es suyo)}."""
    extra = extra or {}
    ruta = ruta_index_lock(causa)
    if not ruta or clasificar(causa) != "index-lock":
        return False
    activo = extra.get("arreglar_solos")
    if not isinstance(activo, bool):
        activo = config(cfg if cfg is not None else _cfg_disco())["arreglar_solos"]
    if not activo:
        return False
    if "index_lock" in extra:
        propio = extra.get("index_lock") or ""
        return bool(propio) and _misma_ruta(ruta, propio)
    return lock_de_la_tarea(ruta, numero, extra.get("proyecto"))


def diagnosticar(causa: str, numero: int, texto: str = "", extra: dict | None = None,
                 cfg: dict | None = None) -> dict:
    """Diagnóstico técnico y contenido del aviso para la causa de un Bloqueo. `texto`: la evidencia (log).
    `extra`: datos que el coordinador ya conoce (p. ej. {"reanudar_en": "14:05"}; ver `arreglo_index_lock`).
    `cfg`: config del proyecto (sin ella, la de disco del proyecto en curso) para saber si hay arreglos solos."""
    extra = extra or {}
    caso = clasificar(causa, texto)
    n = numero
    detalle = ""
    primer_error = primera_linea_error(texto)
    si_no_haces_nada = "La tarea seguirá en pausa hasta que alguien la reanude."
    if caso == "ci-rojo":
        detalle = primer_error
        explicacion = ("La CI del proyecto ha fallado en la PR. "
                       + (f"El primer error del log es: `{detalle}`. " if detalle else "")
                       + "Suele ser un fallo pequeño (una línea en una prueba) que el agente corrige con el log.")
        opciones = [
            _op("Reintentar con el agente", f"«Corregir con el agente» en el panel o `reanudar {n} --desde agente`: "
                "recibe el extracto del log de la CI.", True, "si vuelve a fallar en lo mismo, pasa a B",
                _reanudar("agente"),
                aviso=("Pide al asistente que intente resolver el fallo.",
                       "Una nueva intervención del asistente.",
                       "El fallo puede repetirse o la corrección puede necesitar revisión.")),
            _op("Corregir tú la línea", f"Arregla la línea en la rama de la PR (o en el worktree), súbela y "
                f"`reanudar {n} --desde ci`.", accion=_reanudar("ci"),
                aviso=("Tú corriges el fallo y pides que se vuelva a comprobar.",
                       "Tiempo para revisar y corregir el cambio.",
                       "La corrección puede causar otro fallo.")),
            _op("Relanzar la CI", f"Si el fallo es intermitente (red, runner), «Re-run failed jobs» en GitHub y "
                f"`reanudar {n} --desde ci`.", accion=_reanudar("ci"),
                aviso=("Vuelve a ejecutar las comprobaciones.",
                       "Una espera mientras se ejecutan.",
                       "Si el fallo es del cambio, volverá a aparecer.")),
        ]
    elif caso == "conflictos":
        explicacion = ("La PR choca con la rama base: alguien ha integrado antes cambios en los mismos archivos. "
                       "Cada ciclo el coordinador prueba un merge: si sale limpio lo hace solo, sin llamar al agente. "
                       "Esta vez el merge no es limpio (conflicto real).")
        opciones = [
            _op("Reintentar con el agente", f"«Corregir con el agente» o `reanudar {n} --desde agente`: parte de la "
                "base actualizada y recibe los archivos en conflicto y sus cambios anteriores.", True,
                "si el resultado mezcla mal las dos versiones, pasa a B", _reanudar("agente"),
                aviso=("Pide al asistente que intente resolver el fallo.",
                       "Una nueva intervención del asistente.",
                       "El fallo puede repetirse o la corrección puede necesitar revisión.")),
            _op("Resolver tú el conflicto", "En el worktree: `git merge origin/<base>`, resuelve, confirma y sube; "
                f"después `reanudar {n} --desde ci`.", accion=_reanudar("ci"),
                aviso=("Tú combinas los cambios y pides que se compruebe el resultado.",
                       "Tiempo para comparar y combinar las dos versiones.",
                       "Puedes omitir algún cambio al combinarlas.")),
            _op("Rehacer la tarea", "Cierra la PR y vuelve a poner la tarjeta en To Do: empieza desde la base actual.",
                aviso=("Empieza la tarea de nuevo con la versión actual del proyecto.",
                       "Repetir el trabajo de la tarea.",
                       "La nueva versión puede dejar fuera parte del trabajo anterior.")),
        ]
    elif caso == "rondas-agotadas":
        segunda = "sin más rondas" in causa or bool(re.search(r"por \d+\.ª vez", causa))
        explicacion = ("La revisión entre agentes no converge: el revisor sigue encontrando hallazgos bloqueantes "
                       "después de todas las rondas." + (" Ya pasó otra vez: más rondas no van a ayudar." if segunda else ""))
        aceptar = _op("Aceptar el código tal cual", f"`reanudar {n} --aceptar-revision`: pasa a Review con los "
                      "hallazgos pendientes a la vista en la PR y decides tú al revisarla.", segunda,
                      # «Replantear la tarea» es la B la 2.ª vez (sin «Otra vuelta») y la C la 1.ª
                      f"si algún hallazgo es grave, pasa a {'B' if segunda else 'C'}", ACEPTAR,
                      aviso=("Deja el trabajo listo para que tú lo revises con los problemas pendientes a la vista.",
                             "Tiempo de revisión manual.",
                             "Los problemas siguen presentes y podrían pasar inadvertidos en la revisión."))
        agente = _op("Otra vuelta con el agente", f"`reanudar {n} --desde agente`: el agente recibe los hallazgos.",
                     not segunda, "si vuelve a agotar las rondas, pasa a B", _reanudar("agente"),
                     aviso=("Pide al asistente otra corrección con los problemas detectados.",
                            "Otra ronda de corrección y revisión.",
                            "Pueden quedar problemas pendientes."))
        opciones = ([aceptar] if segunda else [agente, aceptar]) + [
            _op("Replantear la tarea", f"Divídela o concreta sus criterios (o ponle `revision:laxa`) y `reanudar {n}`.",
                accion=_reanudar(),
                aviso=("Permite precisar o dividir el encargo y volver a intentarlo.",
                       "Tiempo para ajustar el encargo y repetir parte del trabajo.",
                       "La tarea puede necesitar más de un intento."))]
    elif caso == "index-lock":
        ruta = ruta_index_lock(causa) or ruta_index_lock(texto)
        detalle = ruta
        retirar = _op("Retirarlo tú", f"Comprueba que no hay ningún git en marcha en ese repo, borra el archivo y "
                      f"`reanudar {n}`.", accion=_reanudar(),
                      aviso=("Comprueba que nadie está guardando cambios, retira el archivo de bloqueo y continúa.",
                             "Una comprobación manual.",
                             "Si alguien sigue guardando cambios, retirarlo puede interrumpir su trabajo."))
        if arreglo_index_lock(causa, n, extra, cfg):
            si_no_haces_nada = ("El equipo volverá a comprobar si puede quitar el bloqueo y continuar. "
                                "Si no puede hacerlo con seguridad, la tarea seguirá en pausa.")
            explicacion = ("Git no pudo escribir porque existe un `index.lock`"
                           + (f" (`{ruta}`)" if ruta else "")
                           + ": un git anterior se cortó y dejó el cerrojo. Si es viejo y el coordinador comprueba "
                           "que ningún proceso git trabaja en ese worktree (tampoco uno abierto en tu terminal), lo "
                           "retira solo y reanuda la tarea en el ciclo siguiente. Si no puede comprobarlo, no lo toca.")
            opciones = [
                _op("Esperar al ciclo siguiente", "Si el cerrojo es viejo y ningún git lo usa, se retira solo y la "
                    "tarea sigue.", True, "si el aviso sigue (hay un git abierto o no se puede comprobar), pasa a B",
                    ESPERAR,
                    aviso=("Deja que el equipo compruebe si puede quitar el bloqueo y continuar.",
                           "Esperar a la próxima comprobación.",
                           "La tarea seguirá en pausa si el equipo no puede quitar el bloqueo con seguridad.")),
                retirar,
            ]
        else:
            # Nadie lo va a retirar solo: arreglos automáticos desactivados, cerrojo de otro repositorio (o sin
            # ruta) o el caso solo sale del log y el reparador, que mira la causa guardada, no lo reconoce.
            explicacion = ("Git no pudo escribir porque existe un `index.lock`"
                           + (f" (`{ruta}`)" if ruta else "")
                           + ": un git anterior se cortó y dejó el cerrojo. El coordinador no lo va a retirar solo "
                           "(arreglos automáticos desactivados, o el cerrojo no es el del worktree de la tarea o no "
                           "figura en la causa del bloqueo): la tarea sigue en pausa hasta que lo retires.")
            retirar["recomendada"] = True
            retirar["si_no"] = "si el cerrojo vuelve a aparecer, pasa a B"
            opciones = [
                retirar,
                _op("Revisar el log y reanudar", f"Si el cerrojo ya no existe, `reanudar {n}`.", accion=_reanudar(),
                    aviso=("Comprueba qué impide continuar y vuelve a intentarlo cuando se resuelva.",
                           "Tiempo para revisar el fallo.",
                           "El fallo puede repetirse si la causa sigue presente.")),
            ]
    elif caso == "push":
        explicacion = ("El push de la rama devolvió un error (p. ej. «fatal error in commit_refs»). A menudo GitHub ya "
                       "ha recibido la rama: el coordinador lo comprueba y, si está, sigue solo. Esta vez la rama no "
                       "está en GitHub.")
        opciones = [
            _op("Reanudar", f"`reanudar {n}`: repite el push.", True, "si vuelve a fallar, pasa a B", _reanudar(),
                aviso=("Vuelve a intentar enviar el trabajo.",
                       "Un nuevo intento de envío.",
                       "El envío puede volver a fallar.")),
            _op("Revisar la sesión de GitHub", "`gh auth status` y permisos de escritura del repo; después "
                f"`reanudar {n}`.", accion=_reanudar(),
                aviso=("Comprueba que tu cuenta tiene permiso para enviar el trabajo y vuelve a intentarlo.",
                       "Tiempo para comprobar el acceso.",
                       "La tarea seguirá en pausa si el acceso sigue fallando.")),
        ]
    elif caso == "cuota":
        # Solo se promete la reanudación automática si el coordinador la ha programado (`reanudar_en`). Con
        # diagnosticos.arreglar_solos desactivado no la hay: la tarea sigue en pausa hasta que alguien la reanude.
        cuando = extra.get("reanudar_en") or ""
        if cuando:
            si_no_haces_nada = f"La tarea se reanudará sola a las {cuando}."
            explicacion = ("El agente se ha quedado sin cuota de uso (no se activa uso de pago). "
                           f"La tarea se reanuda sola a las {cuando}.")
            opciones = [
                _op("Esperar", f"No hagas nada: se reanuda sola a las {cuando}.", True, "si corre prisa, pasa a B",
                    ESPERAR,
                    aviso=("Deja que la tarea continúe a la hora prevista.",
                           "Esperar a que se renueve el uso disponible.",
                           "La tarea se retrasa hasta esa hora.")),
                _op("Cambiar de agente", f"Cambia el agente de la tarjeta (panel, `agente {n} <otro>` o `/agente "
                    f"<otro>` en la issue) y `reanudar {n}`.", accion=AGENTE,
                    aviso=("Encarga la continuación a otro asistente.",
                           "Elegir otro asistente y gastar parte de su uso disponible.",
                           "El nuevo asistente puede tardar en retomar el trabajo.")),
                _op("Reanudar ya", f"`reanudar {n}` si sabes que la cuota ya se ha renovado.", accion=_reanudar(),
                    aviso=("Intenta continuar de inmediato.",
                           "Un nuevo intento.",
                           "Volverá a pararse si el uso disponible aún no se ha renovado.")),
            ]
        else:
            explicacion = ("El agente se ha quedado sin cuota de uso (no se activa uso de pago). No hay reanudación "
                           "automática programada (`diagnosticos.arreglar_solos` desactivado): la tarea sigue en "
                           "pausa hasta que la reanudes.")
            opciones = [
                _op("Reanudar cuando se renueve la cuota", "Cuando pase la hora de renovación que indica el CLI, "
                    f"`reanudar {n}` (o «Continuar» en el panel).", True, "si corre prisa, pasa a B", _reanudar(),
                    aviso=("Tú vuelves a iniciar la tarea cuando haya uso disponible.",
                           "Esperar a la renovación y volver para reanudar.",
                           "Si reanudas antes de tiempo, la tarea volverá a pararse.")),
                _op("Cambiar de agente", f"Cambia el agente de la tarjeta (panel, `agente {n} <otro>` o `/agente "
                    f"<otro>` en la issue) y `reanudar {n}`.", accion=AGENTE,
                    aviso=("Encarga la continuación a otro asistente.",
                           "Elegir otro asistente y gastar parte de su uso disponible.",
                           "El nuevo asistente puede tardar en retomar el trabajo.")),
            ]
    elif caso == "red":
        explicacion = "GitHub o el proveedor del agente no responden (red). No es un fallo de la tarea."
        opciones = [_op("Reanudar", f"Comprueba la conexión y `reanudar {n}`.", True, accion=_reanudar(),
                        aviso=("Comprueba la conexión y vuelve a intentar la tarea.",
                               "Una comprobación y un nuevo intento.",
                               "Puede volver a fallar si el servicio sigue sin responder."))]
    elif caso == "dependencias":
        explicacion = "La tarea depende de otras que aún no están en Review ni cerradas."
        opciones = [_op("Esperar a las dependencias", "Cuando estén en Review o cerradas, vuelve a ponerla en To Do "
                        f"o `reanudar {n}`.", True, accion=_reanudar(),
                        aviso=("Espera a que estén listas las tareas anteriores y vuelve a iniciar esta.",
                               "Esperar a que avancen las otras tareas.",
                               "Si se retrasan, esta tarea también se retrasa."))]
    elif caso == "pruebas":
        explicacion = "Las pruebas locales de la tarea han fallado."
        opciones = [
            _op("Reintentar con el agente", f"`reanudar {n} --desde agente`: recibe la salida de las pruebas.", True,
                "si las pruebas no pueden ejecutarse (comando no encontrado), pasa a B", _reanudar("agente"),
                aviso=("Pide al asistente que intente resolver el fallo.",
                       "Una nueva intervención del asistente.",
                       "El fallo puede repetirse o la corrección puede necesitar revisión.")),
            _op("Revisar el comando de pruebas", f"Revisa `pruebas` en el config.json y `reanudar {n}`.",
                accion=_reanudar(),
                aviso=("Comprueba cómo se lanzan las pruebas y vuelve a intentarlo.",
                       "Tiempo para revisar cómo se ejecutan.",
                       "Las pruebas pueden seguir fallando si el problema está en el cambio.")),
        ]
    elif caso == "desborde":
        # #187: contexto lleno (olvida la tarea) o respuesta cortada por el límite de salida. Con escalar_fallos el
        # coordinador ya la pasa solo al siguiente agente; si llega aquí es que no quedaba nadie más en la cadena.
        explicacion = ("El agente se ha desbordado: entre los archivos que leyó y lo que tenía que escribir se le "
                       "llenó el contexto (o la respuesta superó su límite de salida) y se cortó. Repetir con el "
                       "mismo agente no ayuda: hace falta uno con más contexto o una tarea con menos archivos.")
        opciones = [
            _op("Cambiar de agente", f"Pon un agente con más contexto (panel, `agente {n} <otro>` o `/agente <otro>` "
                f"en la issue) y `reanudar {n}`.", True, "si no hay otro agente disponible, pasa a B", AGENTE,
                aviso=("Encarga la tarea a un asistente con más memoria de trabajo.",
                       "Elegir otro asistente y gastar parte de su uso disponible.",
                       "El nuevo asistente empieza de cero en la misma tarea.")),
            _op("Dividir la tarea", "Parte la tarea en piezas con menos archivos (o baja `max_kb_archivos` del agente "
                f"para que no reciba tareas así) y `reanudar {n}`.", accion=_reanudar(),
                aviso=("Encarga piezas más pequeñas que sí le caben al asistente.",
                       "Tiempo para repartir el trabajo.",
                       "Algunas piezas pueden depender de otras.")),
        ]
    else:
        explicacion = "Fallo sin diagnóstico automático: revisa la evidencia local."
        opciones = [
            _op("Revisar el log y reanudar", f"Mira la evidencia y `reanudar {n}`.", True,
                "si el fallo es del código del agente, pasa a B", _reanudar(),
                aviso=("Comprueba qué impide continuar y vuelve a intentarlo cuando se resuelva.",
                       "Tiempo para revisar el fallo.",
                       "El fallo puede repetirse si la causa sigue presente.")),
            _op("Reintentar con el agente", f"`reanudar {n} --desde agente`.", accion=_reanudar("agente"),
                aviso=("Pide al asistente que intente resolver el fallo.",
                       "Una nueva intervención del asistente.",
                       "El fallo puede repetirse o la corrección puede necesitar revisión.")),
        ]
    que_ha_pasado, perdido = PLANTILLAS_AVISO[caso]
    return {"caso": caso, "numero": n, "titulo": TITULOS.get(caso, "Tarea en pausa"), "explicacion": explicacion,
            "detalle": detalle, "opciones": opciones, "causa": causa, "primer_error": primer_error,
            "que_ha_pasado": que_ha_pasado,
            "perdido": perdido, "si_no_haces_nada": si_no_haces_nada,
            # #136: evidencia para el traductor de `preparar_aviso`; no se publica. Entera: `peticion_traductor` la
            # filtra y después la corta (cortar antes podría partir un secreto y dejar una parte sin filtrar)
            "evidencia": texto or ""}


def recomendacion_pausa(caso: str, reintentar: bool) -> tuple[str, str]:
    """El botón preferido entre los que ofrece el panel y el motivo para elegirlo."""
    if reintentar and caso in ("ci-rojo", "pruebas", "conflictos", "otro"):
        motivo = {
            "ci-rojo": "Falló una comprobación de la PR. El agente recibe el fallo para intentar corregirlo.",
            "pruebas": "Fallaron las pruebas locales. El agente recibe el fallo para intentar corregirlo.",
            "conflictos": "La PR tiene conflictos. El agente puede intentar combinar los cambios.",
        }.get(caso, "El agente debe revisar el trabajo pendiente antes de continuar.")
        return "reintentar", motivo
    motivo = {
        "cuota": "Cuando se renueve la cuota, la tarea puede seguir desde el paso pendiente.",
        "red": "Cuando el servicio vuelva a responder, se puede repetir el paso pendiente.",
        "push": "Cuando se resuelva el problema de envío, se puede repetir ese paso.",
        "dependencias": "Cuando las tareas previas estén listas, esta tarea puede continuar.",
        "desborde": "Con un agente de más contexto (o una tarea con menos archivos) la tarea puede seguir.",
    }.get(caso, "Una vez resuelta la causa de la pausa, se puede seguir desde el paso pendiente.")
    return "reanudar", motivo


TITULOS = {
    "ci-rojo": "CI en rojo", "conflictos": "Conflictos con la rama base", "rondas-agotadas": "Rondas de revisión agotadas",
    "index-lock": "index.lock olvidado", "push": "Error al subir la rama", "cuota": "Cuota agotada",
    "red": "Error de red", "dependencias": "Dependencias pendientes", "pruebas": "Pruebas fallidas",
    "desborde": "Agente desbordado (sin espacio en contexto o salida)",
    "otro": "Fallo sin diagnóstico automático", "bloqueo-mutuo": "Bloqueo mutuo en la cola",
    "codigo-sin-cargar": "Coordinador con código sin cargar", "equipo-parado": "Equipo parado con tareas en To Do",
}


def render_aviso(diag: dict) -> str:
    """Monta en Markdown el aviso sencillo de un diagnóstico."""
    opciones = diag["opciones"]
    tabla = ["| Opción | Qué hace | Cuesta | Riesgo |", "| --- | --- | --- | --- |"]
    for letra, opcion in zip(LETRAS, opciones):
        marca = " ⭐ (recomendada)" if opcion["recomendada"] else ""
        celdas = (f"{letra}. {opcion['titulo']}{marca}", opcion["hace"], opcion["cuesta"], opcion["riesgo"])
        tabla.append("| " + " | ".join(" ".join(celda.splitlines()).replace("|", r"\|") for celda in celdas) + " |")
    detalle = [f"Causa: {diag['causa']}", diag["explicacion"]]
    # La explicación de CI ya trae el primer error.
    if diag["primer_error"] and diag["caso"] != "ci-rojo":
        detalle.append(f"Primer error: {diag['primer_error']}")
    if diag["detalle"] and diag["detalle"] != diag["primer_error"]:
        detalle.append(diag["detalle"])
    for letra, opcion in zip(LETRAS, opciones):
        detalle.append(f"{letra}. {opcion['como']}")
        if opcion["si_no"]:
            detalle.append(opcion["si_no"])
    tecnico = "\n".join(f"    {linea}" for bloque in detalle for linea in bloque.splitlines())
    cabecera = [f"**{diag['cabecera']}**", ""] if diag.get("cabecera") else []
    return "\n".join([
        *cabecera,
        "### Qué ha pasado", "", diag["que_ha_pasado"], "",
        "### ¿Se ha perdido algo?", "", diag["perdido"], "",
        *tabla, "", "### Si no haces nada", "", diag["si_no_haces_nada"], "",
        "<details>", "<summary>Detalles técnicos</summary>", "", tecnico, "", "</details>", "",
    ])


def arbol(opciones: list[dict]) -> str:
    """Árbol de soluciones en Markdown: la recomendada primero (⭐) y, en cada una, a dónde ir si no funciona."""
    letras = "ABCDEFG"
    lineas = []
    for i, o in enumerate(opciones):
        marca = "⭐ " if o.get("recomendada") else ""
        rec = " (recomendada)" if o.get("recomendada") else ""
        lineas.append(f"- {marca}**{letras[i]}. {o['titulo']}**{rec}: {o['como']}")
        if o.get("si_no"):
            lineas.append(f"  - ↳ {o['si_no']}")
    return "\n".join(lineas)


def opciones_cortas(opciones: list[dict]) -> list[str]:
    """Para el panel: «⭐ A. Reintentar con el agente: …»."""
    letras = "ABCDEFG"
    return [f"{'⭐ ' if o.get('recomendada') else ''}{letras[i]}. {o['titulo']}: {o['como']}"
            for i, o in enumerate(opciones)]


def seccion(diag: dict, cfg: dict | None) -> str:
    """Bloque «Diagnóstico» de un comentario, con la mención al dueño."""
    quien = mencion(cfg)
    pasado = " ".join(str(diag.get("que_ha_pasado") or "").split())
    return (f"\n**Diagnóstico: {diag['titulo']}**{(' · ' + quien) if quien else ''}\n\n"
            + (f"**{diag['cabecera']}**\n\n" if diag.get("cabecera") else "")
            + (f"**Qué ha pasado:** {pasado}\n\n" if pasado else "")
            + f"{diag['explicacion']}\n\n"
            f"**Qué hacer** (árbol de soluciones):\n{arbol(diag['opciones'])}\n\n{ayuda_movil(diag['opciones'])}\n")


# --------------------------------------------------------------------------- traductor (#136)

_PROHIBIDAS_RE = re.compile(r"\b(?:" + "|".join(map(re.escape, PALABRAS_PROHIBIDAS)) + r")\b", re.I)
MAX_TRADUCCION = 400   # caracteres: «Qué ha pasado» es un par de frases, no un informe
MAX_EVIDENCIA = 3000   # caracteres del final de la evidencia (ya filtrada) que ve el traductor
# Fin de frase: signos de cierre seguidos de espacio, del final, de un signo de apertura o de una mayúscula
# («¿Se detuvo?¡Sí!Terminó.» son tres frases; «3.5» y «p.ej» no cortan).
_FIN_FRASE = re.compile(r"[.!?…]+(?=\s|$|[¿¡«\"'(A-ZÁÉÍÓÚÑÜ])")


def filtrar_secretos(texto) -> str:
    """El filtro de tokens habitual de los logs (los mismos patrones que `coordinador.redactar`; este módulo no
    importa el coordinador). El traductor es local: la petición y la respuesta no salen del PC, pero se filtran
    igual que cualquier otro log."""
    t = str(texto or "")
    t = re.sub(r"(sk-ant-[\w-]{4})[\w-]+", r"\1…", t)
    t = re.sub(r"\b(sk-(?!ant-)[A-Za-z0-9_-]{2})[A-Za-z0-9_-]{6,}", r"\1…", t)
    t = re.sub(r"((?:access|refresh|id)_token|api_key|OPENAI_API_KEY|CODEX_API_KEY)([\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+",
               r"\1\2***", t, flags=re.I)
    t = re.sub(r"\beyJ[A-Za-z0-9_-]{8,}(\.[A-Za-z0-9_-]+){0,2}", "eyJ…", t)
    t = re.sub(r"(gh[pousr]_[A-Za-z0-9]{2})[A-Za-z0-9_]+", r"\1…", t)
    t = re.sub(r"(github_pat_[A-Za-z0-9]{2})[A-Za-z0-9_]+", r"\1…", t)
    t = re.sub(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}", r"\1***", t, flags=re.I)
    # `[:]` equivale a `:`; así el propio filtro de logs no reescribe esta línea al mostrar el diff.
    return re.sub(r"(Token[:]\s*)\S+", r"\1***", t)


def _log(msg: str) -> None:
    """Aviso en el log del coordinador (mismo formato que `coordinador.log`)."""
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def texto_sencillo_valido(texto) -> bool:
    """¿Vale `texto` para «Qué ha pasado»? Una o dos frases en un solo párrafo, sin Markdown, enlaces, menciones ni
    palabras técnicas prohibidas."""
    if not isinstance(texto, str):
        return False
    t = texto.strip()
    if not t or len(t) > MAX_TRADUCCION or "\n" in t or "\r" in t or t.startswith(("#", "|", "-", "*", ">")):
        return False
    if any(c in t for c in "`<>@[]|") or "://" in t or "www." in t.lower() or _PROHIBIDAS_RE.search(t):
        return False
    if not re.search(r"[.!?…]$", t):
        return False
    # La respuesta pasa por el filtro habitual: el texto se publica en la issue y, si trae un token, no vale (se usa
    # la plantilla en vez de publicar el valor, ni siquiera recortado)
    if filtrar_secretos(t) != t:
        return False
    trozos = [f for f in _FIN_FRASE.split(t) if f.strip()]
    return 1 <= len(trozos) <= 2 and len(_FIN_FRASE.findall(t)) <= 2 and all(re.search(r"\w", f) for f in trozos)


def peticion_traductor(diag: dict, evidencia: str = "") -> str:
    """Lo que recibe el traductor: el caso, la causa técnica, un extracto de la evidencia y las reglas del texto.
    Lo que viene del fallo pasa por `filtrar_secretos`, como cualquier log; la evidencia se filtra ENTERA y después
    se corta, para no partir un token y dejar un trozo sin filtrar."""
    extracto = filtrar_secretos(evidencia).strip()[-MAX_EVIDENCIA:]
    return "\n".join([
        "Explica en español, a una persona que no programa, qué le ha pasado a una tarea del equipo.",
        "Responde SOLO con una o dos frases cortas en un único párrafo, sin Markdown, sin comillas ni código.",
        "No uses estas palabras: " + ", ".join(PALABRAS_PROHIBIDAS) + ".",
        "No digas si se ha perdido trabajo ni qué hacer: solo qué ha pasado.",
        f"Ejemplo del tono: {diag.get('que_ha_pasado') or ''}",
        "",
        f"Tipo de fallo: {diag.get('caso') or 'otro'}",
        f"Causa técnica: {filtrar_secretos(diag.get('causa'))}",
        f"Primer error: {filtrar_secretos(diag.get('primer_error'))}",
        "Evidencia (extracto):",
        extracto,
    ])


def _limpiar_respuesta(salida: str) -> str:
    t = (salida or "").strip()
    if len(t) >= 2 and t[0] in "\"'«“" and t[-1] in "\"'»”":
        t = t[1:-1].strip()
    return t


def traductor_de_config(cfg: dict | None):
    """Traductor configurado en `diagnosticos.traductor`, como función `peticion -> texto`, o None si no hay.
    Solo vale un agente LOCAL activo de `agentes` (proveedor "ollama", p. ej. gpt-oss o Gemma): así los logs nunca
    salen del PC. Un agente de la nube (claude, codex…), uno inactivo o uno que no existe se ignora con un aviso en el
    log y se usa la plantilla. Se lanza como el coordinador lanza a OpenCode (`bin run --model <modelo> <petición>`),
    en una carpeta temporal vacía (PWD incluida): no puede tocar ningún proyecto."""
    c = config(cfg)
    nombre = c["traductor"]
    if not nombre:
        return None
    ag = ((cfg or {}).get("agentes") or {}).get(nombre)
    if not isinstance(ag, dict):
        _log(f"diagnosticos.traductor = «{nombre}»: no hay ningún agente con ese nombre; uso la plantilla.")
        return None
    if ag.get("proveedor") != "ollama":
        _log(f"diagnosticos.traductor = «{nombre}»: no es un agente local (proveedor «{ag.get('proveedor')}»); "
             "el traductor solo admite agentes locales (ollama) para que los logs no salgan del PC. Uso la plantilla.")
        return None
    if ag.get("activo") is False:
        _log(f"diagnosticos.traductor = «{nombre}»: el agente local está desactivado; uso la plantilla.")
        return None
    binario, modelo = ag.get("bin"), ag.get("modelo")
    if isinstance(binario, str):
        binario = [binario]
    if not (isinstance(binario, list) and binario and isinstance(modelo, str) and modelo):
        _log(f"diagnosticos.traductor = «{nombre}»: al agente local le falta `bin` o `modelo`; uso la plantilla.")
        return None
    cmd = [str(x) for x in binario] + ["run"] + (["--standalone"] if ag.get("standalone", True) else []) \
        + ["--model", modelo]
    limite = c["traductor_timeout_s"] or DEFECTOS["traductor_timeout_s"]

    def traducir_con_agente_local(peticion: str) -> str:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="traductor-") as d:
            r = subprocess.run(cmd + [peticion], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=limite, cwd=d, env=dict(os.environ, PWD=d))
        if r.returncode != 0:
            raise RuntimeError(f"traductor salió con {r.returncode}")
        return r.stdout
    return traducir_con_agente_local


def traducir(diag: dict, evidencia: str = "", traductor=None, cfg: dict | None = None) -> str:
    """Texto de «Qué ha pasado»: el del traductor si devuelve una o dos frases válidas a tiempo; si no (sin
    traductor, error, tiempo agotado o texto que no vale), la plantilla del caso. Nunca lanza excepciones.
    `traductor`: función `peticion -> texto` (sin ella, la de `diagnosticos.traductor` del config)."""
    plantilla = diag.get("que_ha_pasado") or PLANTILLAS_AVISO.get(diag.get("caso") or "otro", PLANTILLAS_AVISO["otro"])[0]
    try:
        if traductor is None:
            traductor = traductor_de_config(cfg)
        if traductor is None or not callable(traductor):
            return plantilla
        limite = config(cfg)["traductor_timeout_s"] or DEFECTOS["traductor_timeout_s"]
        peticion = peticion_traductor(diag, evidencia)
        resultado: dict = {}

        def correr() -> None:
            try:
                resultado["texto"] = traductor(peticion)
            except BaseException:  # el hilo nunca debe propagar nada
                resultado["error"] = True
        hilo = threading.Thread(target=correr, daemon=True)
        hilo.start()
        hilo.join(limite)
        if hilo.is_alive() or "texto" not in resultado:
            return plantilla
        texto = _limpiar_respuesta(resultado["texto"]) if isinstance(resultado["texto"], str) else None
        return texto if texto_sencillo_valido(texto) else plantilla
    except Exception:
        return plantilla


def con_traduccion(diag: dict, evidencia: str = "", traductor=None, cfg: dict | None = None) -> dict:
    """Pone en `diag["que_ha_pasado"]` el texto de `traducir` y anota en `diag["traducido"]` si vino del traductor."""
    plantilla = diag.get("que_ha_pasado") or ""
    texto = traducir(diag, evidencia, traductor, cfg)
    diag["traducido"] = bool(texto) and texto != plantilla
    diag["que_ha_pasado"] = texto
    return diag


# --------------------------------------------------------------------------- intentos por firma (#136)

INTENTOS = "intentos.json"   # estado/intentos.json: fallos de cada tarea, con su firma, mientras no termine bien
MAX_FALLOS = 20              # fallos que se guardan por tarea (el contador `total` sigue aunque se descarten)


# Solo se quitan los números que cambian de un intento a otro sin cambiar el fallo. Los demás (códigos HTTP o de
# salida, valores esperados…) distinguen fallos y se conservan: «HTTP 401» y «HTTP 503» son fallos distintos.
_VOLATILES = (
    (re.compile(r"\(?\d{4}-\d\d-\d\d(?:[T ][\d:.]+(?:Z|[+-]\d\d:?\d\d)?)?\)?"), " "),             # fechas y horas
    (re.compile(r"\b\d{1,2}:\d\d(?::\d\d(?:[.,]\d+)?)?\b"), "<hora>"),                            # 14:05:33
    (re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,64}\b", re.I), "<sha>"),        # SHA, hashes
    # Un número largo suelto NO se quita: puede ser el valor de una aserción («1000000 is 2000000»). Solo los que
    # una palabra marca como identificador (id 123, build=9, epoch 1700000000…), aquí y en la regla de «línea 12».
    (re.compile(r"#\d+"), "#<n>"),                                                                # PR o issue
    (re.compile(r"\b\d+\.[ªºa]"), "<n>.ª"),                                                        # «por 2.ª vez»
    (re.compile(r"(\.\w{1,6}):\d+(?::\d+)?"), r"\1:<n>"),                                         # archivo.py:12:5
    (re.compile(r"\b(l[ií]neas?|lines?|ln|pid|ronda|rondas|round|intento|attempt|run|job|step|paso|puerto|port"
                r"|id|run_id|job_id|build|build_id|timestamp|epoch)"
                r"(\s*[:=#]?\s*)\d+", re.I), r"\1\2<n>"),                                         # línea 12, pid 99
    (re.compile(r"\b\d+(\s*(?:rondas?|rounds?|hallazgos?(?:\(s\))?|intentos?|attempts?|veces|times))\b", re.I),
     r"<n>\1"),                                                                                   # 3 rondas
    (re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:ms|s|sec|secs|seconds?|segundos?|min|mins|minutos?|h|horas?|hours?)\b",
                re.I), "<t>"),                                                                    # duraciones
    (re.compile(r"/tmp/[^\s'\"]+|\b(?:tmp|temp)[\w.-]*\d[\w.-]*", re.I), "<tmp>"),                # temporales
)


def _normalizar(texto: str) -> str:
    t = str(texto or "")
    for patron, cambio in _VOLATILES:
        t = patron.sub(cambio, t)
    return re.sub(r"\s+", " ", t).strip().lower()


def firma_fallo(diag: dict) -> str:
    """Firma de un fallo: caso + causa normalizada + detalle. Normalizar quita lo que cambia entre intentos del mismo
    fallo (horas, SHA, número de línea, PID, rondas, duraciones, rutas temporales) y conserva el resto."""
    return huella(diag.get("caso") or "otro", _normalizar(diag.get("causa") or ""),
                  _normalizar(diag.get("detalle") or diag.get("primer_error") or ""))


def registrar_intento(estado: Path, numero: int, diag: dict, vez: str | None = None) -> dict:
    """Anota un fallo de la tarea `numero` y devuelve {"intento": N, "mismo": True|False|None, "firma": …}.
    `mismo` compara con el fallo anterior (None en el primero). `vez` identifica este fallo (p. ej. la hora del
    Bloqueo): si coincide con el último anotado, no se cuenta otra vez y se devuelve lo ya registrado."""
    firma = firma_fallo(diag)
    with _lock:
        d = _leer(Path(estado) / INTENTOS)
        tarea = d.get(str(numero))
        tarea = tarea if isinstance(tarea, dict) else {}
        fallos = tarea.get("fallos")
        fallos = [f for f in fallos if isinstance(f, dict)] if isinstance(fallos, list) else []
        # El número de intento sale del contador `total`, no de la lista (que solo guarda los últimos MAX_FALLOS)
        total = tarea.get("total")
        total = max(total, len(fallos)) if isinstance(total, int) and not isinstance(total, bool) else len(fallos)
        if vez is not None and fallos and fallos[-1].get("vez") == vez:
            ultimo = fallos[-1]
            intento = ultimo.get("intento") if isinstance(ultimo.get("intento"), int) else total
            mismo = ultimo.get("mismo") if "mismo" in ultimo else (
                None if len(fallos) < 2 else fallos[-2].get("firma") == ultimo.get("firma"))
            return {"intento": intento, "mismo": mismo, "firma": ultimo.get("firma")}
        previo = fallos[-1].get("firma") if fallos else None
        mismo = None if previo is None else previo == firma
        total += 1
        fallos.append({"firma": firma, "caso": diag.get("caso") or "otro", "vez": vez, "intento": total,
                       "mismo": mismo, "cuando": time.strftime("%Y-%m-%dT%H:%M:%S")})
        d[str(numero)] = {"fallos": fallos[-MAX_FALLOS:], "total": total}
        _escribir(Path(estado) / INTENTOS, d)
    return {"intento": total, "mismo": mismo, "firma": firma}


def olvidar_intentos(estado: Path, numero: int) -> None:
    """La tarea terminó bien (o se rehace desde cero): su cuenta de intentos vuelve a empezar."""
    with _lock:
        d = _leer(Path(estado) / INTENTOS)
        if d.pop(str(numero), None) is not None:
            _escribir(Path(estado) / INTENTOS, d)


def cabecera_intento(info: dict | None) -> str:
    """«2.º intento · mismo fallo» / «3.º intento · fallo distinto»; vacío en el primer intento."""
    if not info or not isinstance(info.get("intento"), int) or info["intento"] < 2 or info.get("mismo") is None:
        return ""
    return f"{info['intento']}.º intento · {'mismo fallo' if info['mismo'] else 'fallo distinto'}"


def _reintenta_mismo_agente(o: dict) -> bool:
    a = o.get("accion") or {}
    return a.get("tipo") == "reanudar" and a.get("desde") == "agente"


def aplicar_intento(diag: dict, info: dict | None) -> dict:
    """Añade la cabecera del intento al diagnóstico y, si el fallo se repite igual, deja de recomendar reintentar
    con el mismo agente: la recomendada pasa a «Cambiar de agente» (se añade al final si no estaba)."""
    diag["intento"] = dict(info or {})
    diag["cabecera"] = cabecera_intento(info)
    if not (info and info.get("mismo") and (info.get("intento") or 0) >= 2):
        return diag
    opciones = diag.get("opciones") or []
    rec = next((o for o in opciones if o.get("recomendada")), None)
    if rec is None or not _reintenta_mismo_agente(rec):
        return diag
    rec["recomendada"] = False
    rec["si_no"] = f"ya falló {info['intento']} veces seguidas en lo mismo: mejor otra opción"
    otro = next((o for o in opciones if (o.get("accion") or {}).get("tipo") == "agente"), None)
    if otro is None:
        n = diag.get("numero")
        otro = _op("Cambiar de agente", "Cambia el agente de la tarjeta (panel, `agente N <otro>` o `/agente <otro>` "
                   "en la issue) y `reanudar N --desde agente`." if n is None else
                   f"Cambia el agente de la tarjeta (panel, `agente {n} <otro>` o `/agente <otro>` en la issue) y "
                   f"`reanudar {n} --desde agente`.", accion=AGENTE,
                   aviso=("Encarga la tarea a otro asistente, porque este ha fallado igual más de una vez.",
                          "Elegir otro asistente y gastar parte de su uso disponible.",
                          "El nuevo asistente puede tardar en retomar el trabajo."))
        if len(opciones) >= len(LETRAS):
            return diag
        opciones.append(otro)
        diag["opciones"] = opciones
    otro["recomendada"] = True
    otro["si_no"] = otro.get("si_no") or "si el otro agente también falla, revisa tú el fallo"
    return diag


PROGRESO = "progreso.json"   # estado/progreso.json: tareas en curso del coordinador (pid, inicio de cada ejecución)


def ejecucion_en_curso(estado: Path, numero: int) -> str | None:
    """Identificador de la ejecución de la tarea que está en marcha en ESTE proceso («pid:inicio»), según el
    progreso que vuelca el coordinador al empezar a trabajar en ella; None si no hay ninguna (p. ej. un bloqueo por
    conflictos tras integrar otra PR, que ocurre sin que la tarea se ejecute)."""
    try:
        d = json.loads((Path(estado) / PROGRESO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("pid") != os.getpid() or not isinstance(d.get("tareas"), dict):
        return None
    e = d["tareas"].get(str(numero))
    if not isinstance(e, dict) or e.get("pid") != os.getpid():
        return None
    inicio = e.get("inicio_tarea_ts") or e.get("inicio_tarea")
    return f"{os.getpid()}:{inicio}" if inicio else None


def vez_del_fallo(estado: Path, numero: int, diag: dict) -> str:
    """Qué identifica este fallo en el registro de intentos: la ejecución en curso de la tarea y su firma. Dos pausas
    con el mismo fallo en la misma ejecución, o sin ninguna ejecución entre medias (la tarea no ha vuelto a
    trabajar), son el mismo fallo y no suman otro intento; tras reanudar, la ejecución nueva lo distingue."""
    firma = firma_fallo(diag)
    run = ejecucion_en_curso(estado, numero)
    if run:
        return f"ejecucion:{run}:{firma}"
    # Sin ejecución en curso: si el último fallo anotado es este mismo, es una repetición de esa pausa (su `vez`)
    with _lock:
        tarea = _leer(Path(estado) / INTENTOS).get(str(numero))
    fallos = tarea.get("fallos") if isinstance(tarea, dict) else None
    ultimo = fallos[-1] if isinstance(fallos, list) and fallos and isinstance(fallos[-1], dict) else {}
    if ultimo.get("firma") == firma and isinstance(ultimo.get("vez"), str):
        return ultimo["vez"]
    return f"sin-ejecucion:{firma}"


def preparar_aviso(estado: Path, numero: int, diag: dict, *, vez: str | None = None, traductor=None,
                   cfg: dict | None = None) -> dict:
    """Deja `diag` listo para publicarse: anota el fallo en el registro de intentos (cabecera y recomendada según
    se repita o no) y pide «Qué ha pasado» al traductor (con la plantilla de respaldo). Una sola vez por `diag`;
    una pausa repetida con la misma `vez` no suma otro intento (`guardar_opciones` la calcula con `vez_del_fallo`).
    `vez`: identifica el fallo si se puede registrar más de una vez. `cfg`: sin ella, la de disco del proyecto en
    curso. Nunca lanza: si algo falla, el aviso sale con la plantilla y sin cabecera."""
    if diag.get("preparado"):
        return diag
    diag["preparado"] = True
    try:
        aplicar_intento(diag, registrar_intento(Path(estado), numero, diag, vez=vez))
    except Exception:  # noqa: BLE001 — sin registro, el aviso sale igual
        diag.setdefault("cabecera", "")
    try:
        con_traduccion(diag, diag.get("evidencia") or "", traductor, cfg if cfg is not None else _cfg_disco())
    except Exception:  # noqa: BLE001
        pass
    return diag


# --------------------------------------------------------------------------- responder desde el móvil (#59)

MOVIL = "movil.json"   # estado/movil.json: opciones del último diagnóstico de cada tarea y comentarios ya atendidos
LETRAS = "ABCDEFG"
PATRON_ORDEN = re.compile(r"^/(opci[oó]n|agente)(?:\s+(.*))?$", re.I)


def ayuda_movil(opciones: list[dict]) -> str:
    """Línea final del aviso: cómo elegir respondiendo en la issue (solo vale lo que escribe el dueño)."""
    ejemplos = ", ".join(f"`/opcion {i + 1}` = {LETRAS[i]}" for i in range(min(len(opciones), len(LETRAS))))
    return (f"📱 **Desde el móvil**: responde con un comentario que empiece por la orden ({ejemplos}); "
            "`/agente <nombre>` cambia de agente y reanuda. Solo cuenta lo que escribe el dueño del proyecto.")


def leer_orden(texto: str) -> dict | None:
    """`/opcion N` o `/agente X` al principio de un comentario → {"orden": "opcion"|"agente", "arg": "…"}.
    Se saltan las líneas citadas («> …», al responder citando el aviso) y las vacías; la orden tiene que ser la primera
    línea que queda (así el propio aviso del equipo, que menciona `/opcion 1` en mitad del texto, nunca cuenta)."""
    for linea in (texto or "").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith(">"):
            continue
        m = PATRON_ORDEN.match(linea)
        if not m:
            return None
        orden = "agente" if m.group(1).lower() == "agente" else "opcion"
        return {"orden": orden, "arg": (m.group(2) or "").strip()}
    return None


def resolver_opcion(arg: str, opciones: list[dict]) -> int | None:
    """«2», «B» o «b» → índice 1 (0-based) si existe esa opción; si no, None."""
    a = (arg or "").strip().split()[0] if (arg or "").strip() else ""
    a = a.rstrip(".):")
    if a.isdigit():
        i = int(a) - 1
    elif len(a) == 1 and a.upper() in LETRAS:
        i = LETRAS.index(a.upper())
    else:
        return None
    return i if 0 <= i < len(opciones) else None


def lista_opciones(opciones: list[dict]) -> str:
    """Las opciones numeradas para una respuesta: «- `/opcion 1` (A) ⭐ Reintentar con el agente: …»."""
    return "\n".join(f"- `/opcion {i + 1}` ({LETRAS[i]}) {'⭐ ' if o.get('recomendada') else ''}{o['titulo']}: {o['como']}"
                     for i, o in enumerate(opciones[:len(LETRAS)]))


def guardar_opciones(estado: Path, numero: int, diag: dict) -> None:
    """Las opciones del último diagnóstico de la tarea: `/opcion N` elige entre estas (las mismas que vio Óscar).
    El coordinador la llama al pausar la tarea, antes de publicar el aviso: aquí se registra el intento y se traduce
    «Qué ha pasado» (`preparar_aviso`), así que las opciones guardadas ya llevan la recomendada del intento.
    Volver a pausar por el mismo fallo sin haber vuelto a trabajar en la tarea no cuenta como otro intento
    (ver `vez_del_fallo`)."""
    try:
        vez = vez_del_fallo(Path(estado), numero, diag)
    except Exception:  # noqa: BLE001 — sin identificador, como antes: cada pausa cuenta
        vez = None
    preparar_aviso(estado, numero, diag, vez=vez)   # fuera de `_lock`: registrar_intento también lo toma
    with _lock:
        d = _leer(estado / MOVIL)
        d.setdefault("opciones", {})[f"issue-{numero}"] = {
            "caso": diag.get("caso"), "titulo": diag.get("titulo"),
            "opciones": [{k: o.get(k) for k in ("titulo", "como", "recomendada", "accion")} for o in diag["opciones"]]}
        _escribir(estado / MOVIL, d)


def leer_opciones(estado: Path, numero: int) -> list[dict] | None:
    with _lock:
        x = (_leer(estado / MOVIL).get("opciones") or {}).get(f"issue-{numero}")
    ops = x.get("opciones") if isinstance(x, dict) else None
    return [o for o in ops if isinstance(o, dict) and o.get("titulo")] if isinstance(ops, list) and ops else None


def marcar_pausa(estado: Path, numero: int, *, desde: str | None = None, corte: int | None = None) -> None:
    """Dónde empieza la pausa actual de la tarea: solo cuentan las órdenes escritas DESPUÉS. `corte` es el id del
    último comentario de la issue al pausarse (el propio aviso, si se publicó): los ids de GitHub crecen, así que no
    depende del texto del aviso (que cualquiera puede imitar) ni de que el aviso siga existiendo. `desde` (hora UTC
    de la pausa) es la reserva si no se pudo leer ese id. Una pausa nueva borra el corte anterior."""
    with _lock:
        d = _leer(estado / MOVIL)
        p = d.setdefault("pausas", {})
        if desde is not None:
            p[f"issue-{numero}"] = {"desde": desde}
        if corte is not None:
            p.setdefault(f"issue-{numero}", {})["corte"] = int(corte)
        _escribir(estado / MOVIL, d)


def leer_pausa(estado: Path, numero: int) -> dict:
    """{"desde": ISO UTC, "corte": id} de la pausa actual; vacío si no consta (pausa anterior a la marca)."""
    with _lock:
        p = (_leer(estado / MOVIL).get("pausas") or {}).get(f"issue-{numero}")
    return p if isinstance(p, dict) else {}


def cursor_movil(estado: Path, repo: str) -> dict:
    """Hasta dónde se han mirado los comentarios del repo: {"desde": fecha ISO de GitHub, "vistos": ids con esa
    fecha, "por_revisar": issues pendientes de leer}. Vacío la primera vez."""
    with _lock:
        c = (_leer(estado / MOVIL).get("cursor") or {}).get(repo)
    return c if isinstance(c, dict) else {}


def guardar_cursor_movil(estado: Path, repo: str, desde: str, vistos, por_revisar) -> None:
    with _lock:
        d = _leer(estado / MOVIL)
        d.setdefault("cursor", {})[repo] = {"desde": desde, "vistos": sorted(str(x) for x in vistos)[-300:],
                                            "por_revisar": sorted(int(x) for x in por_revisar)}
        _escribir(estado / MOVIL, d)


def movil_revisada(estado: Path, repo: str, numero: int) -> None:
    """La issue ya se ha leído: deja de estar pendiente de revisar."""
    with _lock:
        d = _leer(estado / MOVIL)
        c = (d.get("cursor") or {}).get(repo)
        if isinstance(c, dict) and numero in (c.get("por_revisar") or []):
            c["por_revisar"] = [x for x in c["por_revisar"] if x != numero]
            _escribir(estado / MOVIL, d)


def comentarios_atendidos(estado: Path, numero: int) -> set[str]:
    with _lock:
        return {str(x) for x in ((_leer(estado / MOVIL).get("atendidos") or {}).get(f"issue-{numero}") or [])}


def anotar_atendidos(estado: Path, numero: int, ids) -> None:
    """Comentarios ya atendidos (aplicados, rechazados o ignorados): no se vuelven a mirar nunca. Se anotan ANTES de
    actuar, así una caída a mitad no aplica dos veces la misma orden."""
    ids = [str(x) for x in ids]
    if not ids:
        return
    with _lock:
        d = _leer(estado / MOVIL)
        lista = [x for x in ((d.setdefault("atendidos", {})).get(f"issue-{numero}") or []) if x not in ids] + ids
        d["atendidos"][f"issue-{numero}"] = lista[-300:]
        _escribir(estado / MOVIL, d)


def huella(*partes) -> str:
    """Identifica la causa de un aviso: el mismo valor → no se repite el comentario."""
    texto = "|".join(str(p or "") for p in partes)
    texto = re.sub(r"\(\d{4}-\d\d-\d\dT[\d:]+\)", "", texto)  # marcas de tiempo
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()[:16]


def comentario_arreglo(caso: str, hecho: str, cfg: dict | None, numero: int) -> str:
    """Comentario de un arreglo automático: qué pasó, qué se ha hecho y qué hacer si algo no cuadra."""
    quien = mencion(cfg)
    return (f"**Arreglado solo 🔧 — {TITULOS.get(caso, caso)}**{(' · ' + quien) if quien else ''}\n\n{hecho}\n\n"
            "**Si algo no cuadra** (árbol de soluciones):\n" + arbol([
                _op("No hacer nada", "La tarea sigue sola; la verás en Review como siempre.", True,
                    "si el resultado no es el esperado, pasa a B"),
                _op("Repetir con el agente", f"`reanudar {numero} --desde agente`."),
            ]) + "\n")


# --------------------------------------------------------------------------- cuota

PATRON_EPOCH = re.compile(r"\|(\d{10})\b")
PATRON_EN = re.compile(r"(?:try again|retry|resets?|renew\w*)\s+in\s+(\d+)\s*(s|sec\w*|m|min\w*|h|hours?)\b", re.I)


def renovacion_cuota(texto: str, ahora: float) -> float | None:
    """Momento (epoch, con un minuto de margen) en que se renueva la cuota según el aviso del CLI: «…|1700000000»
    de Claude (si es futuro y en menos de una semana) o «try again in 2 hours»/«resets in 30 min»…; None si el
    aviso no trae hora («Try again later.»)."""
    for m in reversed(list(PATRON_EPOCH.finditer(texto or ""))):
        ts = float(m.group(1))
        if ahora < ts < ahora + 7 * 86400:
            return ts + 60  # un minuto de margen
    m = PATRON_EN.search(texto or "")
    if m:
        n, u = int(m.group(1)), m.group(2).lower()
        seg = n * (3600 if u.startswith("h") else 60 if u.startswith("m") else 1)
        return ahora + seg + 60
    return None


def hora_cuota(texto: str, ahora_ts: float, espera_min: int) -> float:
    """Momento (epoch) en que se reanuda una tarea sin cuota: la hora que da el CLI («…|1700000000» de Claude,
    «try again in 2 hours»…) si es futura; si no, ahora + espera_min."""
    ts = renovacion_cuota(texto, ahora_ts)
    return ts if ts is not None else ahora_ts + max(1, espera_min) * 60


def hora_local(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts)) if time.localtime(ts)[:3] == time.localtime()[:3] \
        else time.strftime("%d/%m %H:%M", time.localtime(ts))


# Cuotas por servicio (#158): qué motor se ha quedado sin cuota, de qué servicio, cuándo se renueva y cuántas veces
# se ha reintentado sin saber la hora. Todo recibe `ahora` para poder probarlo con un reloj simulado.
CUOTAS = "cuotas.json"   # estado/cuotas.json: {motor: {servicio, papel, desde, renueva, hora_conocida, intentos,
#                                                         avisado_sin_cuota, avisado_disponible}}
ESPERAS_SIN_HORA = (1800, 3600, 7200, 14400)   # 30 min, 1 h, 2 h, 4 h… y a partir de ahí siempre 4 h
SERVICIOS = {"claude": "Claude (Pro)", "anthropic": "Claude (Pro)", "codex": "Codex (ChatGPT Plus)"}
_CERROJO_CUOTAS = threading.Lock()


def servicio_de(agente: str, cfg: dict | None = None) -> str:
    """Servicio cuya cuota consume el agente: «Claude (Pro)» si su proveedor o su CLI es claude, «Codex (ChatGPT
    Plus)» si es codex y, si es otro (Ollama…), el propio nombre del agente."""
    ag = ((cfg or {}).get("agentes") or {}).get(agente)
    ag = ag if isinstance(ag, dict) else {}
    candidatos = [ag.get("proveedor")]
    binario = ag.get("bin")
    binario = binario[0] if isinstance(binario, list) and binario else binario
    if isinstance(binario, str) and binario.strip():
        candidatos.append(re.sub(r"\.(exe|cmd|bat)$", "", Path(binario.strip()).name.lower()))
    # El alias decide cuando la configuración no dice qué proveedor ni qué CLI usa (vacía o parcial, p. ej. solo
    # `modelo`); si declara otro proveedor o CLI (un «claude» servido por Ollama), manda lo declarado.
    if not any(isinstance(c, str) and c.strip() for c in candidatos):
        candidatos.append(agente)
    for c in candidatos:
        if isinstance(c, str) and c.strip().lower() in SERVICIOS:
            return SERVICIOS[c.strip().lower()]
    return agente


def espera_sin_hora(n_intento: int) -> int:
    """Segundos hasta el reintento n (1, 2, 3…) cuando el aviso del CLI no dice cuándo se renueva la cuota."""
    n = max(1, int(n_intento or 1))
    return ESPERAS_SIN_HORA[min(n, len(ESPERAS_SIN_HORA)) - 1]


def leer_cuotas(estado: Path) -> dict:
    """Contenido de estado/cuotas.json (solo las entradas con forma de registro de cuota)."""
    return {k: v for k, v in _leer(Path(estado) / CUOTAS).items() if isinstance(k, str) and isinstance(v, dict)}


def registrar_sin_cuota(estado: Path, motor: str, servicio: str, papel: str, texto: str, ahora: float) -> dict:
    """Anota en estado/cuotas.json que `motor` se ha quedado sin cuota. Si el aviso trae hora, `renueva` es esa hora;
    si no, el reintento sigue las esperas crecientes (30 min, 1 h, 2 h, 4 h…). Si el motor ya estaba sin cuota
    conserva `desde` y suma un intento. Devuelve la entrada guardada."""
    renueva = renovacion_cuota(texto, ahora)
    with _CERROJO_CUOTAS:
        cuotas = leer_cuotas(estado)
        previa = cuotas.get(motor) or {}
        intentos = previa.get("intentos")
        intentos = (intentos if isinstance(intentos, int) and not isinstance(intentos, bool) and intentos > 0
                    else 0) + 1
        conocida = renueva is not None
        if not conocida:
            renueva = ahora + espera_sin_hora(intentos)
        desde = previa.get("desde") if isinstance(previa.get("desde"), (int, float)) else ahora
        entrada = {"servicio": servicio, "papel": papel, "desde": desde, "renueva": renueva,
                   "hora_conocida": conocida, "intentos": intentos,
                   # el aviso se repite si cambia la hora prevista; el de «ya hay cuota» queda pendiente
                   "avisado_sin_cuota": bool(previa.get("avisado_sin_cuota")) and previa.get("renueva") == renueva,
                   "avisado_disponible": False}
        cuotas[motor] = entrada
        _escribir(Path(estado) / CUOTAS, cuotas)
    return dict(entrada)


def motor_sin_cuota(estado: Path, motor: str, ahora: float) -> bool:
    """True si `motor` sigue sin cuota (registrado y aún no ha llegado su hora de renovación o de reintento)."""
    e = leer_cuotas(estado).get(motor)
    if not e:
        return False
    renueva = e.get("renueva")
    return isinstance(renueva, (int, float)) and not isinstance(renueva, bool) and ahora < renueva


def marcar_avisado(estado: Path, motor: str, campo: str = "avisado_sin_cuota") -> None:
    """Recuerda que ya se avisó (`avisado_sin_cuota` o `avisado_disponible`) para no repetirlo en cada ciclo."""
    if campo not in ("avisado_sin_cuota", "avisado_disponible"):
        raise ValueError(campo)
    with _CERROJO_CUOTAS:
        cuotas = leer_cuotas(estado)
        if motor in cuotas:
            cuotas[motor][campo] = True
            _escribir(Path(estado) / CUOTAS, cuotas)


def marcar_disponible(estado: Path, motor: str) -> dict | None:
    """El motor vuelve a tener cuota: se quita de estado/cuotas.json. Devuelve la entrada que tenía (None si no
    estaba), por si hay que avisar de que vuelve a estar disponible."""
    with _CERROJO_CUOTAS:
        cuotas = leer_cuotas(estado)
        previa = cuotas.pop(motor, None)
        if previa is not None:
            _escribir(Path(estado) / CUOTAS, cuotas)
    return previa


def texto_aviso_cuota(servicio: str, papel: str, renueva: float | None, hora_conocida: bool = True) -> str:
    """«Sin cuota: Claude (Pro) · autor · se renueva a las HH:MM», o, si el CLI no dijo la hora,
    «… · hora de renovación desconocida, reintento a las HH:MM» (`renueva` es entonces la hora del reintento)."""
    partes = ["Sin cuota: " + (servicio or "servicio desconocido")] + ([papel] if papel else [])
    if renueva is None:
        partes.append("hora de renovación desconocida")
    elif hora_conocida:
        partes.append(f"se renueva a las {hora_local(renueva)}")
    else:
        partes.append(f"hora de renovación desconocida, reintento a las {hora_local(renueva)}")
    return " · ".join(partes)


# --------------------------------------------------------------------------- index.lock

def lock_viejo(ruta: str | Path, umbral_s: int, ahora_ts: float | None = None) -> bool | None:
    """True si el index.lock existe y es más viejo que el umbral; False si es reciente; None si ya no existe."""
    p = Path(ruta)
    try:
        edad = (ahora_ts or time.time()) - p.stat().st_mtime
    except OSError:
        return None
    return edad >= umbral_s


def _dentro(ruta: str, raices: list[str]) -> bool:
    ruta = os.path.normcase(ruta.rstrip("/\\"))
    return any(ruta == r or ruta.startswith(r + os.sep) or ruta.startswith(r + "/") for r in raices)


def _git_windows_activo() -> bool | None:
    """¿Hay algún git.exe en marcha en Windows? (no se sabe en qué carpeta: cualquiera cuenta). None si no se sabe."""
    tl = shutil.which("tasklist.exe") or shutil.which("tasklist")
    if not tl:
        return None
    try:
        r = subprocess.run([tl, "/FI", "IMAGENAME eq git.exe", "/NH", "/FO", "CSV"], capture_output=True,
                           text=True, timeout=30, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return "git.exe" in (r.stdout or "").lower()


def git_en_uso(worktree: str | Path, gitdir: str | Path, lock: str | Path) -> bool | None:
    """¿Algún proceso git trabaja ahora en este worktree? La antigüedad del `index.lock` no lo prueba: un `git add -p`
    abierto en otra terminal puede tenerlo minutos. True: hay uno (o algún proceso tiene abierto el cerrojo);
    False: comprobado que no; None: no se puede comprobar en esta máquina (entonces no se borra nada solo).

    Linux/WSL: se recorre /proc (cerrojo abierto, o git con la carpeta actual o la ruta en sus argumentos dentro del
    worktree o su git-dir). Si el worktree está en una unidad de Windows (/mnt/c/… desde WSL) o se corre en Windows,
    también cuenta cualquier git.exe en marcha, porque desde aquí no se ve en qué carpeta trabaja."""
    raices = []
    for p in (worktree, gitdir):
        try:
            raices.append(os.path.normcase(str(Path(p).resolve())).rstrip("/\\"))
        except (OSError, ValueError):
            pass
    if not raices:
        return None
    try:
        lock_r = str(Path(lock).resolve())
    except (OSError, ValueError):
        lock_r = str(lock)
    if os.name == "nt":
        return _git_windows_activo()
    proc = Path("/proc")
    if not proc.is_dir() or not (proc / "self" / "fd").is_dir():
        return None  # sin /proc (macOS…): no hay forma fiable; decide Óscar
    if _proc_oculto(proc):
        return None  # /proc con hidepid: los procesos de otros usuarios ni se ven; decide Óscar
    try:
        dueno_lock: int | None = os.stat(lock_r).st_uid
    except OSError:
        dueno_lock = None
    yo = os.getpid()
    sin_ver = False  # algún proceso que podría tener el cerrojo abierto y al que no se ha podido inspeccionar
    try:
        procesos = list(proc.iterdir())
    except OSError:
        return None
    for d in procesos:
        if not d.name.isdigit() or int(d.name) == yo:
            continue
        opaco = False  # sin permiso para ver sus descriptores (otro usuario, o un proceso nuestro no volcable)
        try:
            for fd in (d / "fd").iterdir():
                try:
                    if os.readlink(fd) == lock_r:
                        return True
                except FileNotFoundError:
                    continue  # descriptor cerrado entretanto
                except OSError:
                    opaco = True  # descriptor visible cuyo destino no se puede comprobar
        except FileNotFoundError:
            pass  # proceso ya terminado
        except OSError:
            opaco = True
        try:
            args = (d / "cmdline").read_bytes().split(b"\0")
            nombre = (d / "comm").read_text(errors="replace").strip()
        except OSError:
            if opaco and _opaco_cuenta(d, dueno_lock):
                sin_ver = True
            continue
        args = [a.decode(errors="replace") for a in args if a]
        prog = os.path.basename(args[0]) if args else ""
        es_git = nombre.startswith("git") or prog in ("git", "git.exe") or prog.startswith("git-")
        if es_git and any(r in os.path.normcase(a) for a in args[1:] for r in raices):  # git -C <wt> …, --git-dir=…
            return True
        if es_git:
            try:
                if _dentro(os.readlink(d / "cwd"), raices):
                    return True
            except PermissionError:
                opaco = True  # no se ve en qué carpeta trabaja
            except OSError:
                pass
        if opaco and _opaco_cuenta(d, dueno_lock):
            sin_ver = True
    if any(re.match(r"^/mnt/[a-z]/", r, re.I) for r in raices):  # unidad de Windows vista desde WSL
        w = _git_windows_activo()
        if w is None or w:
            return True  # sin poder mirar en Windows, se asume que puede haber uno
    if sin_ver:
        return None  # no se ha podido inspeccionar a todos los que podrían tenerlo: no es «libre»
    return False


def _proc_oculto(proc: Path) -> bool:
    """¿Está /proc montado con `hidepid` (y no somos root)? Entonces faltan procesos en el recorrido."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return False
    try:
        lineas = (proc / "mounts").read_text(errors="replace").splitlines()
    except OSError:
        return False
    for l in lineas:
        partes = l.split()
        if len(partes) >= 4 and partes[1] == str(proc) and partes[2] == "proc":
            for o in partes[3].split(","):
                if o.startswith("hidepid=") and o.split("=", 1)[1] not in ("0", "off"):
                    return True
    return False


def _opaco_cuenta(d: Path, dueno_lock: int | None) -> bool:
    """Un proceso que no se deja inspeccionar, ¿impide declarar libre el cerrojo?

    Sí, salvo que sea de otro usuario distinto del dueño del cerrojo (git lo crea con O_EXCL y su uid de ficheros
    queda como dueño): ese no pudo crearlo. Que el proceso no se llame «git» no lo descarta: un hijo (un editor, un
    hook) puede heredar el descriptor abierto del cerrojo, y su nombre no prueba nada. Si no se puede inspeccionar,
    no se declara libre: decide Óscar.

    Tampoco cuenta un proceso opaco que no es git ni desciende de un git: solo git crea el cerrojo, y un descriptor
    solo se hereda de padres a hijos (un editor o un hook lanzados por ese git). Así no cuentan los procesos del
    sistema o del runner de la CI que no se dejan inspeccionar.

    Salvo que pueda ser el huérfano de un git: si git muere, el hijo que heredó el descriptor sigue con el cerrojo
    abierto, pero lo adopta init o un subreaper y su linaje ya no pasa por git. Lo delata su grupo de procesos, que no
    cambia al quedar huérfano: el git lanzado desde una terminal encabeza el grupo de sus hijos, así que un proceso
    cuyo líder de grupo ya no existe (o es git) cuenta (`_huerfano_de_grupo`). Los demonios y los procesos del runner
    encabezan su propio grupo o tienen un líder vivo que no es git: siguen sin contar.
    """
    if not (_git_en_su_linaje(d) or _huerfano_de_grupo(d)):
        return False
    u = _uid_fs(d)
    return u is None or dueno_lock is None or u == dueno_lock


def _uid_fs(d: Path) -> int | None:
    """uid de ficheros (el que pone dueño a lo que crea) de un proceso, de /proc/<pid>/status; None si no se sabe."""
    try:
        for l in (d / "status").read_text(errors="replace").splitlines():
            if l.startswith("Uid:"):
                return int(l.split()[4])
    except (OSError, ValueError, IndexError):
        return None
    return None


def _git_en_su_linaje(d: Path, max_saltos: int = 64) -> bool:
    """¿El proceso o alguno de sus antecesores es git? Se lee /proc/<pid>/stat (nombre y padre), legible sin permisos.
    Si no se puede leer, se responde True (no se descarta)."""
    actual = d
    for _ in range(max_saltos):
        st = _stat_proc(actual)
        if st is None:
            return True
        nombre, padre, _grupo = st
        if _es_git(actual, nombre):
            return True
        if padre <= 1:
            return False
        actual = actual.parent / str(padre)
    return True


def _stat_proc(d: Path) -> tuple[str, int, int] | None:
    """(nombre, pid del padre, pid del líder de su grupo) de /proc/<pid>/stat; None si no se puede leer."""
    try:
        st = (d / "stat").read_text(errors="replace")
        campos = st[st.rindex(")") + 2:].split()  # estado, padre, grupo, sesión…
        return st[st.index("(") + 1:st.rindex(")")], int(campos[1]), int(campos[2])
    except (OSError, ValueError, IndexError):
        return None


def _es_git(d: Path, nombre: str) -> bool:
    try:
        arg0 = os.path.basename((d / "cmdline").read_bytes().split(b"\0")[0].decode(errors="replace"))
    except (OSError, IndexError):
        arg0 = ""
    return nombre.startswith("git") or arg0 in ("git", "git.exe") or arg0.startswith("git-")


def _huerfano_de_grupo(d: Path) -> bool:
    """¿Puede ser el hijo huérfano de un git (ver `_opaco_cuenta`)? Sí si el líder de su grupo de procesos ya no
    existe o es git. Si no se puede leer su grupo, se responde True (no se descarta)."""
    st = _stat_proc(d)
    if st is None:
        return True
    grupo = st[2]
    if grupo <= 0 or str(grupo) == d.name:
        return False  # encabeza su propio grupo: no lo lanzó en su grupo ningún otro proceso
    lider = d.parent / str(grupo)
    st_lider = _stat_proc(lider)
    if st_lider is None:
        return True  # líder muerto: huérfano (o existe pero no se puede leer: no se descarta)
    return _es_git(lider, st_lider[0])


# --------------------------------------------------------------------------- bloqueo mutuo

def bloqueos_mutuos(en_cola: dict, pausadas: dict) -> list[dict]:
    """Tarjetas en cola 🟡 que esperan (directamente o en cadena) a una tarea en pausa.
    en_cola: {"N": {"tras": M, "texto": …}}; pausadas: {numero: {"causa", "recuperacion"}}.
    → [{"raiz": M, "causa", "recuperacion", "esperan": [N…]}], la raíz es la tarea en pausa que hay que resolver."""
    grupos: dict[int, dict] = {}
    for clave, info in en_cola.items():
        try:
            n = int(clave)
        except (TypeError, ValueError):
            continue
        t, vistos = (info or {}).get("tras"), {n}
        while isinstance(t, int) and t not in pausadas and str(t) in en_cola and t not in vistos:
            vistos.add(t)
            t = (en_cola[str(t)] or {}).get("tras")
        if isinstance(t, int) and t in pausadas:
            g = grupos.setdefault(t, {"raiz": t, "causa": (pausadas[t] or {}).get("causa") or "",
                                      "recuperacion": (pausadas[t] or {}).get("recuperacion") or "", "esperan": []})
            g["esperan"].append(n)
    for g in grupos.values():
        g["esperan"].sort()
    return sorted(grupos.values(), key=lambda g: g["raiz"])


def opciones_mutuo(g: dict) -> list[dict]:
    r, esperan = g["raiz"], ", ".join(f"#{x}" for x in g["esperan"])
    return [
        _op(f"Primero, desbloquea #{r} (tarea raíz)", (g.get("recuperacion") or f"`reanudar {r}`")
            + f" Cuando su PR se integre, {esperan} arranca(n) solas.", True, "si #%d no va a salir adelante, pasa a C" % r),
        _op("Arrancar sin esperar", f"Si {esperan} no depende(n) de verdad de #{r}, ponle(s) la etiqueta `orden:libre` "
            "(puede chocar al integrar)."),
        _op(f"Descartar #{r}", f"Cierra su PR (y su tarjeta): {esperan} sale(n) de la cola en la vuelta siguiente."),
    ]


def aviso_mutuo(g: dict, repo: str = "") -> dict:
    esperan = ", ".join(f"#{x}" for x in g["esperan"])
    return {"id": f"bloqueo-mutuo:{g['raiz']}", "caso": "bloqueo-mutuo", "nivel": "alta", "numero": g["raiz"],
            "texto": f"Bloqueo mutuo: {esperan} espera(n) en cola 🟡 tras #{g['raiz']}, que está en pausa "
                     f"({(g.get('causa') or '')[:120]}). Primera acción: desbloquea #{g['raiz']}",
            "opciones": opciones_cortas(opciones_mutuo(g)), "huella": huella("mutuo", g["raiz"], g["causa"], esperan)}


def comentario_mutuo(g: dict, n: int, cfg: dict | None) -> str:
    quien = mencion(cfg)
    return (f"**Esta tarjeta espera a una tarea en pausa (bloqueo mutuo) ⛓**{(' · ' + quien) if quien else ''}\n\n"
            f"#{n} está en cola 🟡 tras #{g['raiz']}, pero #{g['raiz']} está en pausa: "
            f"{g.get('causa') or '(sin causa)'}. Nadie avanza hasta que se resuelva #{g['raiz']}.\n\n"
            f"**Qué hacer** (árbol de soluciones):\n{arbol(opciones_mutuo(g))}\n")


# --------------------------------------------------------------------------- código sin cargar

def _git(git_bin: list[str], lab: Path, *args, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(list(git_bin) + ["-C", str(lab), *args], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(args, 1, "", str(e))


def sha_codigo(lab: Path, git_bin: list[str] | None = None) -> str:
    """Commit del código que este proceso ha cargado (HEAD del laboratorio al arrancar); vacío si no es un repo."""
    r = _git(git_bin or ["git"], lab, "rev-parse", "--verify", "-q", "HEAD^{commit}", timeout=20)
    return r.stdout.strip() if r.returncode == 0 else ""


def estado_codigo(lab: Path, sha_arranque: str, git_bin: list[str] | None = None, traer: bool = False,
                  rama: str = "main") -> dict | None:
    """Aviso si origin/<rama> tiene commits que el código cargado al arrancar no incluye (None si está al día o no se
    puede saber). Con `traer`, primero `git fetch origin <rama>`."""
    git_bin = git_bin or ["git"]
    if not sha_arranque:
        return None
    if traer:
        _git(git_bin, lab, "fetch", "-q", "origin", rama)
    r = _git(git_bin, lab, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{rama}^{{commit}}", timeout=20)
    remoto = r.stdout.strip()
    if r.returncode != 0 or not remoto:
        return None
    if remoto == sha_arranque or _git(git_bin, lab, "merge-base", "--is-ancestor", remoto, sha_arranque).returncode == 0:
        return None
    head = sha_codigo(lab, git_bin)
    con_pull = bool(head) and _git(git_bin, lab, "merge-base", "--is-ancestor", remoto, head).returncode == 0
    if con_pull:
        texto = (f"El coordinador sigue con el código de {sha_arranque[:10]} aunque ya has traído origin/{rama} "
                 f"({remoto[:10]}): reinícialo para cargarlo")
        ops = [_op("Reiniciar el equipo", "Panel: «Parar» y «Arrancar» (o `parar` y otra vez `vigilar`).", True)]
    else:
        texto = (f"origin/{rama} ({remoto[:10]}) es más nuevo que el código con el que arrancó el coordinador "
                 f"({sha_arranque[:10]}): falta `git pull` y reiniciar")
        ops = [_op("Traer el código y reiniciar", "`git pull` en el laboratorio; después «Parar» y «Arrancar» en el "
                   "panel (o `parar` y `vigilar`).", True, "si `git pull` choca con cambios locales, pasa a B"),
               _op("Revisar los cambios locales", "`git status` en el laboratorio: confirma o aparta lo tuyo y repite A.")]
    return {"id": "codigo-sin-cargar", "caso": "codigo-sin-cargar", "nivel": "alta", "texto": texto,
            "opciones": opciones_cortas(ops), "huella": huella("codigo", remoto, con_pull)}


# --------------------------------------------------------------------------- equipo parado

def aviso_parado(en_todo: list[int], motivo: str, opciones: list[dict] | None = None) -> dict | None:
    """Tareas en To Do que nadie recoge. `motivo`: «el coordinador está parado», «su agente está desactivado»…"""
    if not en_todo:
        return None
    lista = ", ".join(f"#{n}" for n in sorted(en_todo)[:8]) + ("…" if len(en_todo) > 8 else "")
    ops = opciones or [_op("Arrancar el equipo", "Botón «Arrancar equipo» del panel (o `vigilar`).", True,
                           "si arranca y se vuelve a parar, mira estado/vigilar.log")]
    return {"id": "equipo-parado", "caso": "equipo-parado", "nivel": "alta",
            "texto": f"Equipo parado: {len(en_todo)} tarea(s) en To Do ({lista}) y nadie las recoge: {motivo}",
            "opciones": opciones_cortas(ops), "huella": huella("parado", motivo, lista)}


def opciones_agente_inactivo() -> list[dict]:
    return [_op("Cambiar el agente de la tarjeta", "Desplegable «Agente» del panel (o `agente N <otro>`).", True),
            _op("Reactivar el agente", "`\"activo\": true` en agentes del config.json (o equipo.json).")]


# --------------------------------------------------------------------------- memoria, avisos y notificación

def _leer(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _escribir(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _intentos_tarea(estado: Path, clave: str) -> int | None:
    """Fallos registrados (#136) de la tarea de `clave` («issue-N»); None si la clave no es de una tarea."""
    m = re.fullmatch(r"issue-(\d+)", clave or "")
    if not m:
        return None
    t = _leer(Path(estado) / INTENTOS).get(m.group(1))
    total = t.get("total") if isinstance(t, dict) else None
    return total if isinstance(total, int) and not isinstance(total, bool) else 0


def ya_avisado(estado: Path, clave: str, h: str) -> bool:
    """¿Ya se publicó este aviso? Misma huella que el último comentario y, en una tarea, sin un fallo nuevo
    registrado desde entonces (#136): un 2.º fallo igual tras reanudar se avisa, con su «2.º intento · mismo fallo»."""
    with _lock:
        d = _leer(estado / MEMORIA)
        if (d.get(clave) or "") != h:
            return False
        ahora = _intentos_tarea(estado, clave)
        antes = d.get(clave + "@intento")
        return ahora is None or not isinstance(antes, int) or ahora <= antes


def recordar(estado: Path, clave: str, h: str | None) -> None:
    """Guarda la huella del último comentario de `clave` (None la olvida) y, en una tarea, cuántos fallos llevaba."""
    with _lock:
        d = _leer(estado / MEMORIA)
        if h is None:
            d.pop(clave, None)
            d.pop(clave + "@intento", None)
        else:
            d[clave] = h
            n = _intentos_tarea(estado, clave)
            if n is not None:
                d[clave + "@intento"] = n
        _escribir(estado / MEMORIA, d)


def leer_avisos(estado: Path) -> list[dict]:
    av = _leer(estado / AVISOS).get("avisos")
    return [a for a in av if isinstance(a, dict)] if isinstance(av, list) else []


def guardar_avisos(estado: Path, avisos: list[dict]) -> list[dict]:
    """Reescribe los avisos vigentes y devuelve los nuevos (o con causa distinta): solo esos se notifican."""
    with _lock:
        previos = {a.get("id"): a.get("huella") for a in leer_avisos(estado)}
        _escribir(estado / AVISOS, {"avisos": avisos, "actualizado": time.strftime("%Y-%m-%dT%H:%M:%S")})
    return [a for a in avisos if previos.get(a.get("id")) != a.get("huella")]


def notificar(titulo: str, texto: str, cfg: dict | None = None) -> bool:
    """Globo de notificación de Windows (también desde WSL). Solo se intenta si existe `powershell.exe`; si no, o si
    falla al lanzarlo, devuelve False sin error. EQUIPO_IA_NOTIFICAR=0 lo apaga (el ensayo)."""
    if os.environ.get("EQUIPO_IA_NOTIFICAR", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    if cfg is not None and not config(cfg)["notificar_windows"]:
        return False
    ps = shutil.which("powershell.exe")
    if not ps:
        return False

    # El título y el texto nunca se interpolan en el código de PowerShell (que también trata ‘ ’ ‚ ‛ como comillas
    # simples): viajan en variables de entorno y el script fijo solo las lee como datos.
    def limpio(s: str) -> str:
        return re.sub(r"[\x00-\x1f\x7f]+", " ", re.sub(r"\s+", " ", str(s or "")))[:240]
    script = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
              "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; "
              "$n.Visible = $true; $n.ShowBalloonTip(10000, $env:EQUIPO_IA_AVISO_TITULO, $env:EQUIPO_IA_AVISO_TEXTO, "
              "'Info'); Start-Sleep -Seconds 11; $n.Dispose()")
    env = dict(os.environ, EQUIPO_IA_AVISO_TITULO=limpio(titulo), EQUIPO_IA_AVISO_TEXTO=limpio(texto))
    if os.name != "nt":  # desde WSL, las variables solo llegan a powershell.exe si se nombran en WSLENV
        previo = [x for x in env.get("WSLENV", "").split(":") if x and not x.startswith("EQUIPO_IA_AVISO_")]
        env["WSLENV"] = ":".join(previo + ["EQUIPO_IA_AVISO_TITULO", "EQUIPO_IA_AVISO_TEXTO"])
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "env": env}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen([ps, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script], **kwargs)
    except (OSError, ValueError):
        return False
    return True
