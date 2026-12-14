"""Reposición segura de archivos del vigía (#145): archivo nuevo aparte y renombrado encima."""
import contextlib
import os
import secrets
from pathlib import Path

from iateam.sistema import IS_WIN


def reponer(p: Path, datos: bytes, modo: str | None, enlace: str | None) -> None:
    """Pone en `p` un archivo (o enlace a `enlace`) nuevo creado aparte y renombrado encima: no escribe sobre el que
    hay, que podría compartir un enlace duro con un archivo de fuera."""
    viejo = modo is None and p.is_file() and not p.is_symlink()  # conserva sus permisos
    permisos = p.stat().st_mode & 0o7777 if viejo else 0o755 if modo == "100755" else 0o644
    tmp = p.with_name(f".{p.name}.vigia-{secrets.token_hex(4)}")
    try:
        if enlace is not None:
            os.symlink(enlace, tmp)
        else:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), permisos)
            with os.fdopen(fd, "wb") as f:
                f.write(datos)
            if not IS_WIN:
                os.chmod(tmp, permisos)  # sin la umask
        os.replace(tmp, p)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
