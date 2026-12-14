"""Prepara y ejecuta el banco de evaluación en directorios temporales."""

import argparse
import json
import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path
from time import monotonic

LAB = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(LAB))

import coordinador as C  # noqa: E402
from iateam import evaluacion  # noqa: E402
from iateam.sistema import ejecutar, entorno_limpio, expandir, redactar  # noqa: E402


def lanzar_agente(agente, cwd, enunciado, timeout):
    binario = agente["bin"]
    cmd = [binario] if isinstance(binario, str) else list(binario)
    proveedor = agente["proveedor"]
    prompt = enunciado.read_text(encoding="utf-8")
    env = entorno_limpio()
    if proveedor == "ollama":
        extra = agente.get("args_extra", [])
        standalone = C.normalizar_bool(agente.get("standalone", True), True, "standalone")
        aislado = ["--standalone"] if standalone and "--standalone" not in extra else []
        cmd += ["run", *aislado, "--model", agente["modelo"], *extra,
                "--file", str(enunciado), "Resuelve la tarea del archivo adjunto en el directorio actual."]
        prompt = None
        env = C.entorno_opencode()
    elif proveedor == "anthropic":
        cmd += C.args_claude_en_directo(agente.get("args", []))
    elif proveedor == "codex":
        args = agente.get("args") or ["exec", "--sandbox", "workspace-write"]
        cmd += C.args_codex([*args, "--skip-git-repo-check"])
    else:
        raise ValueError(f"Proveedor desconocido: {proveedor}")
    return ejecutar(cmd, cwd=cwd, timeout=timeout, stdin_text=prompt, env=env)


def motivo(fase, resultado):
    if getattr(resultado, "timeout", False):
        return f"{fase}: tiempo máximo excedido"
    if resultado.returncode == 0:
        return ""
    detalle = redactar((resultado.stderr or resultado.stdout).strip())
    return f"{fase} (código {resultado.returncode}): {detalle}" if detalle else f"{fase}: código {resultado.returncode}"


def evaluar_caso(caso, agente, timeout_agente, timeout_pruebas, solo_preparar):
    with tempfile.TemporaryDirectory(prefix=f"evaluacion-{caso.name}-") as carpeta:
        temporal = Path(carpeta)
        trabajo = temporal / "trabajo"
        shutil.copytree(caso / "inicio", trabajo)
        enunciado = temporal / "ENUNCIADO.md"
        shutil.copyfile(caso / enunciado.name, enunciado)
        orden = json.loads((caso / "caso.json").read_text(encoding="utf-8"))["prueba"]
        if not orden or not isinstance(orden, list) or not all(isinstance(arg, str) for arg in orden):
            raise ValueError(f"Orden de prueba inválida en {caso.name}")
        cmd = expandir([arg.replace("{caso}", str(caso)) for arg in orden])
        print(f"Preparado: {caso.name}", flush=True)
        if solo_preparar:
            return None
        inicio = monotonic()
        fase = "Agente"
        try:
            fallo = motivo(fase, lanzar_agente(agente, trabajo, enunciado, timeout_agente))
            if not fallo:
                fase = "Pruebas"
                fallo = motivo(fase, ejecutar(cmd, cwd=trabajo, timeout=timeout_pruebas, env=entorno_limpio()))
        except OSError as exc:
            fallo = f"{fase}: {exc}"
        return {"caso": caso.name, "ok": not fallo, "tiempo": monotonic() - inicio, "motivo": fallo}


def escribir_informe(agente, resultados):
    fecha = date.today().isoformat()
    destino = LAB / "docs" / "evaluaciones" / f"{agente}-{fecha}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    filas = [f"# Evaluación de {agente} ({fecha})", "", f"Nota: **{evaluacion.nota(resultados):.2f}/10**", "",
             "| Caso | Resultado | Tiempo (s) | Motivo del fallo |", "| --- | --- | ---: | --- |"]
    for caso in resultados:
        estado = "Aprobado" if caso["ok"] else "Fallido"
        detalle = " ".join(caso["motivo"].split())[:500].replace("|", "&#124;") or "—"
        filas.append(f"| {caso['caso']} | {estado} | {caso['tiempo']:.2f} | {detalle} |")
    with tempfile.TemporaryDirectory(dir=destino.parent) as carpeta:
        borrador = Path(carpeta) / destino.name
        borrador.write_text("\n".join(filas) + "\n", encoding="utf-8")
        borrador.replace(destino)
    return destino


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agente")
    parser.add_argument("--solo-preparar", action="store_true")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", args.agente):
        parser.error("Nombre de agente inválido")

    cfg = {} if args.solo_preparar else C.cargar_config()
    agente = cfg.get("agentes", {}).get(args.agente)
    if not args.solo_preparar and not agente:
        parser.error(f"Agente sin configurar: {args.agente}")
    casos = sorted(ruta for ruta in (LAB / "evaluaciones" / "casos").iterdir() if ruta.is_dir())
    if not casos:
        parser.error("El banco de evaluación está vacío")
    resultados = [
        evaluar_caso(caso, agente, cfg.get("timeout_agente_s", 1500),
                     cfg.get("timeout_pruebas_s", 300), args.solo_preparar)
        for caso in casos
    ]
    if not args.solo_preparar:
        print(f"Informe: {escribir_informe(args.agente, resultados)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
