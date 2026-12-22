#!/usr/bin/env python3
"""M5 de #469: dos proyectos simulados compiten por los motores del laboratorio, sin agentes ni cuota.

Cada proyecto es un proceso que importa el coordinador y pide turno con `Procesador.turno`; el agente es una espera.
Uso: python3 pruebas-dobles/ensayo/dos_proyectos.py   (sale con 1 si falla alguna comprobación)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parents[2]
PROYECTOS = {"alfa": 1, "beta": 101}          # nombre → primera issue
TAREAS = (("local", 3), ("codex", 1))         # (agente, tareas por proyecto); max_por_proveedor = 1
TRABAJO_S = 0.3
AGENTES = {"local": {"proveedor": "ollama"}, "codex": {"proveedor": "codex"}}


def turno_por_proceso():
    """Control: el semáforo de cada proceso de antes de M1 (#465), sin cerrojo común al laboratorio."""
    sems, cerrojo = {}, threading.Lock()

    @contextmanager
    def turno(estado, prov, maximo, proyecto, issue, agente, papel, al_esperar, al_latir):
        with cerrojo:
            sem = sems.setdefault(prov, threading.Semaphore(int(maximo)))
        if not sem.acquire(blocking=False):
            al_esperar()
            sem.acquire()
        try:
            yield
        finally:
            sem.release()
    return turno


def hijo(nombre: str, lab: Path, salida: Path, sin_cerrojo: bool) -> None:
    """Un proyecto: toma su plaza, espera la salida común y lanza todas sus tareas a la vez."""
    sys.path.insert(0, str(RAIZ))
    import coordinador as C
    from iateam import laboratorio

    C.LAB = lab
    if sin_cerrojo:
        C.laboratorio = SimpleNamespace(turno=turno_por_proceso())
    esperas, hechas = [], []

    def progreso(n, motor, papel=None, esperando=False):
        if esperando:
            esperas.append(n)
            (lab / f"espera-{motor}-{nombre}").touch()  # aviso al otro proyecto: ya estoy en cola
    C.progreso_motor = progreso
    C.progreso_actividad = lambda *a, **k: None
    proc = SimpleNamespace(cfg={"agentes": AGENTES, "max_por_proveedor": 1})
    otro = next(n for n in PROYECTOS if n != nombre)

    def tarea(numero: int, agente: str) -> None:
        with C.Procesador.turno(proc, numero, agente):
            # Con el turno de codex, espera a que el otro proyecto haga cola (sin depender del reloj de la CI)
            limite = time.time() + 20
            while (agente == "codex" and not sin_cerrojo and time.time() < limite
                   and not (lab / f"espera-codex-{otro}").exists()
                   and not (lab / f"hecha-codex-{otro}").exists()):
                time.sleep(0.01)
            ini = time.time()
            vistos = laboratorio.ocupantes(C.estado_lab_dir())
            time.sleep(TRABAJO_S)
            hechas.append(dict(proyecto=nombre, issue=numero, proveedor=AGENTES[agente]["proveedor"],
                               ini=ini, fin=time.time(), ocupantes=vistos))
            (lab / f"hecha-{agente}-{nombre}").touch()

    with laboratorio.plaza(C.estado_lab_dir()):
        salida.with_suffix(".plaza").touch()
        while not (lab / "arranque").exists():
            time.sleep(0.01)
        numero, hilos = PROYECTOS[nombre], []
        for agente, cuantas in TAREAS:
            for _ in range(cuantas):
                hilos.append(threading.Thread(target=tarea, args=(numero, agente)))
                numero += 1
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
    salida.write_text(json.dumps({"esperas": esperas, "hechas": hechas}), encoding="utf-8")


def solapes(hechas: list[dict], proveedor: str) -> list[tuple]:
    """Parejas de tareas del mismo proveedor que corrieron a la vez."""
    t = sorted((h for h in hechas if h["proveedor"] == proveedor), key=lambda h: h["ini"])
    return [(a["proyecto"], a["issue"], b["proyecto"], b["issue"]) for a, b in zip(t, t[1:]) if b["ini"] < a["fin"]]


def ronda(sin_cerrojo: bool) -> tuple[dict, dict]:
    """Lanza los dos proyectos en un laboratorio temporal; devuelve sus resultados y lo visto por el padre."""
    sys.path.insert(0, str(RAIZ))
    from iateam import laboratorio

    lab = Path(tempfile.mkdtemp(prefix="dos-proyectos-"))
    visto, procs = {}, {}
    try:
        for nombre in PROYECTOS:
            env = dict(os.environ, EQUIPO_IA_PROYECTO=nombre)
            orden = [sys.executable, str(Path(__file__).resolve()), "--hijo", nombre, str(lab),
                     str(lab / f"{nombre}.json")]
            procs[nombre] = subprocess.Popen(orden + (["--sin-cerrojo"] if sin_cerrojo else []), env=env, cwd=RAIZ)
        limite = time.time() + 60
        while not all((lab / f"{n}.plaza").exists() for n in PROYECTOS) and time.time() < limite:
            time.sleep(0.05)
        try:  # M3: con los dos activos, un tercer proyecto no arranca
            with laboratorio.plaza(lab / "estado"):
                visto["tercero"] = "arrancó"
        except SystemExit as e:
            visto["tercero"] = str(e)
        (lab / "arranque").touch()
        limite = time.time() + 60
        visto["codigos"] = {}
        for n, p in procs.items():
            try:
                visto["codigos"][n] = p.wait(timeout=max(0.1, limite - time.time()))
            except subprocess.TimeoutExpired:
                visto["codigos"][n] = "tiempo agotado"
        visto["ocupantes_al_final"] = laboratorio.ocupantes(lab / "estado")
        resultados = {n: json.loads((lab / f"{n}.json").read_text(encoding="utf-8"))
                      for n in PROYECTOS if (lab / f"{n}.json").exists()}
        return resultados, visto
    finally:  # pase lo que pase, ningún hijo sigue vivo ni queda el laboratorio temporal
        for p in procs.values():
            if p.poll() is None:
                p.kill()
                p.wait()
        shutil.rmtree(lab, ignore_errors=True)


def comprobar(resultados: dict, visto: dict) -> list[tuple[bool, str]]:
    """Las comprobaciones del ensayo: (resultado, mensaje)."""
    hechas = [h for r in resultados.values() for h in r["hechas"]]
    esperas = {n: r["esperas"] for n, r in resultados.items()}
    total = len(PROYECTOS) * sum(c for _, c in TAREAS)
    ollama = sorted((h for h in hechas if h["proveedor"] == "ollama"), key=lambda h: h["ini"])
    propios = all(any(o.get("proyecto") == h["proyecto"] and o.get("issue") == h["issue"] for o in h["ocupantes"])
                  for h in hechas)
    cruzado = any(c["ini"] < o["fin"] and o["ini"] < c["fin"] for c in hechas if c["proveedor"] == "codex"
                  for o in ollama)
    return [
        (set(visto["codigos"].values()) == {0} and len(hechas) == total,
         f"los dos proyectos terminan sus {total} tareas ({visto['codigos']})"),
        ("Ya hay 2 proyectos activos" in visto["tercero"], f"un tercer proyecto no arranca: {visto['tercero']!r}"),
        (not solapes(hechas, "ollama"), f"ollama (máx. 1): nunca dos tareas a la vez {solapes(hechas, 'ollama')}"),
        (not solapes(hechas, "codex"), f"codex (máx. 1): nunca dos tareas a la vez {solapes(hechas, 'codex')}"),
        ({h["proyecto"] for h in ollama} == set(PROYECTOS), "los dos proyectos usan el mismo ollama"),
        # Cada proyecto tiene una sola tarea de codex: si espera, es por el otro proyecto
        (any(h["issue"] in esperas.get(h["proyecto"], []) for h in hechas if h["proveedor"] == "codex"),
         f"codex: la tarea de un proyecto espera turno mientras la del otro trabaja ({esperas})"),
        (cruzado, "el turno es por proveedor: codex trabaja mientras ollama está ocupado"),
        (propios, "cada tarea ve su proyecto e issue entre los ocupantes del motor (lo que pinta el panel)"),
        (visto["ocupantes_al_final"] == [], "al terminar no queda ningún motor ocupado"),
    ]


def main() -> int:
    if sys.argv[1:2] == ["--hijo"]:
        hijo(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]), "--sin-cerrojo" in sys.argv)
        return 0
    fallos = 0
    for ok, msg in comprobar(*ronda(sin_cerrojo=False)):
        print(("OK  " if ok else "MAL ") + msg)
        fallos += not ok
    # Control: con el semáforo de cada proceso, los dos proyectos se pisan y el ensayo lo detecta
    resultados, _ = ronda(sin_cerrojo=True)
    pisados = solapes([h for r in resultados.values() for h in r["hechas"]], "ollama")
    print(("OK  " if pisados else "MAL ") + f"control sin cerrojo global: el ensayo ve proyectos a la vez {pisados}")
    fallos += not pisados
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
