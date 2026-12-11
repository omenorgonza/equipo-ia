"""Comprobaciones de los hallazgos del revisor contra el worktree."""

import re
from pathlib import Path


_RE_COMPILACION = re.compile(
    r"\b(?:SyntaxError|IndentationError|TabError|no\s+compila|"
    r"errores?\s+de\s+(?:sintaxis|indentación|compilación))\b",
    re.IGNORECASE,
)
REBAJA_COMPILACION = "el revisor señala un error de sintaxis o compilación, pero el archivo compila"


def ruta_hallazgo(archivo: str) -> str:
    """Ruta comparable de un hallazgo, sin «./», comillas ni «:línea» al final."""
    ruta = str(archivo or "").strip().strip("`'\"").replace("\\", "/")
    ruta = re.sub(r":\d+(?:[-:]\d+)?$", "", ruta)
    return ruta[2:] if ruta.startswith("./") else ruta


def verificar_compilacion(hallazgos: list[dict], worktree: Path) -> None:
    """Rebaja en el sitio los avisos de compilación que se pueden descartar."""
    for hallazgo in hallazgos:
        if hallazgo["gravedad"] != "bloqueante" or hallazgo.get("origen") == "pruebas":
            continue
        texto = f"{hallazgo.get('detalle') or ''}\n{hallazgo.get('como_reproducir') or ''}"
        if not _RE_COMPILACION.search(texto):
            continue
        archivo = Path(ruta_hallazgo(hallazgo.get("archivo")))
        if archivo.suffix != ".py":
            continue
        try:
            raiz = worktree.resolve(strict=True)
            ruta = (raiz / archivo).resolve(strict=True)
            if not ruta.is_relative_to(raiz) or not ruta.is_file():
                continue
            compile(ruta.read_bytes(), str(ruta), "exec", dont_inherit=True)
        except (OSError, RuntimeError, SyntaxError, ValueError, OverflowError):
            continue
        hallazgo["gravedad"] = "menor"
        hallazgo["rebajado"] = REBAJA_COMPILACION
