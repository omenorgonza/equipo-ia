"""Ensayo S3 (#335): cola con dos solapes encadenados y una CI cancelada y sustituida, con `gh` simulado.

Sin red, sin agentes y sin cuota: este mismo archivo hace de `gh` (`python3 solapes_encadenados.py gh …`).
Uso: python3 pruebas-dobles/ensayo/solapes_encadenados.py   (sale con 1 y el motivo si algo no cuadra)
"""
import json
import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
REPO = "o/cola"
URL_RUN = f"https://github.com/{REPO}/actions/runs/"


def gh_simulado(args: list[str]) -> int:
    """Responde solo a `pr list` y a `api …/actions/runs/N`; cualquier otra orden falla."""
    estado = json.loads(Path(os.environ["COLA_GH_ESTADO"]).read_text(encoding="utf-8"))
    if args[:2] == ["pr", "list"] and args[args.index("--repo") + 1] == REPO:
        print(json.dumps(estado["prs"]))
        return 0
    if len(args) == 2 and args[0] == "api" and args[1].startswith(f"repos/{REPO}/actions/runs/"):
        print(json.dumps(estado["runs"][args[1].rsplit("/", 1)[1]]))
        return 0
    print(f"gh simulado: orden no prevista {args}", file=sys.stderr)
    return 1


if len(sys.argv) > 1 and sys.argv[1] == "gh":
    sys.exit(gh_simulado(sys.argv[2:]))

sys.path[:0] = [str(RAIZ), str(RAIZ / "repo-plantilla" / ".equipo-ia")]
from iateam import orden_integracion as O  # noqa: E402

T = O.T


def tarjeta(n, estado, archivos, prioridad):
    return dict(numero=n, repo=REPO, estado=estado, titulo=f"Tarea {n}", abierta=True, etiquetas=[],
                bloqueo="", item_id=str(n), url=f"https://x/{n}", prioridad=prioridad, creada=f"2026-12-0{n}",
                cuerpo="### Archivos permitidos\n" + "\n".join(archivos) + "\n### Dependencias\n")


def check(run, conclusion, sha):
    return dict(name="ensayos", status="COMPLETED", conclusion=conclusion, detailsUrl=f"{URL_RUN}{run}/job/1",
                startedAt=f"2026-12-18T10:{run % 100:02d}:00Z", headSha=sha)


def pr_gh(n, archivos, checks):
    return dict(number=100 + n, url=f"https://x/pull/{100 + n}", headRefName=f"agente/claude/issue-{n}",
                headRefOid=f"sha{n}", body="", isDraft=False, mergeable="MERGEABLE", statusCheckRollup=checks,
                files=[{"path": a} for a in archivos])


class GitHubSinRelaciones:
    """Doble de C.GH: ninguna dependencia nativa (la cola solo espera por solapes)."""

    def __init__(self, _cfg):
        pass

    def bloqueada_por(self, _n):
        return []

    def issue(self, _n):
        return {"state": "OPEN"}


class TableroSimulado:
    gh_bin = [sys.executable, str(Path(__file__).resolve()), "gh"]
    env = None
    campos = {}


def leer(items, estado, ruta):
    ruta.write_text(json.dumps(estado), encoding="utf-8")
    rec = O.lectura_panel(TableroSimulado(), items, [REPO], False, True, GitHubSinRelaciones, None, False)["siguiente"]
    assert not rec.get("error") and not rec.get("error_prs"), rec
    texto = {n: rec["tarjetas"][(REPO, n)] for n in range(1, 5)}
    motivo = {n: rec["motivos"].get((REPO, n)) for n in range(1, 5)}
    for k, d in rec["distintivos"].items():  # S1: el distintivo repite el motivo de Siguiente, no da otro
        assert d["tipo"] != "en_cola" or d["motivo"] == rec["tarjetas"][k], (k, d, rec["tarjetas"][k])
    # y al revés: cada tarjeta en cola conserva su distintivo (que no desaparezcan sin avisar)
    con_distintivo = {n for (_, n), d in rec["distintivos"].items() if d["tipo"] == "en_cola"}
    en_cola = {e["numero"] for e in rec["en_cola"]}
    assert con_distintivo == en_cola == {n for n in motivo if motivo[n] == "solape"}, (con_distintivo, rec)
    assert not any("--desde agente" in (a["comando"] or "") or a["tipo"] == "reanudar" for a in rec["acciones"]), rec
    return rec, texto, motivo


def ensayar(ruta: Path) -> None:
    items = [tarjeta(1, T.REVIEW, ["a.py"], "P1"), tarjeta(2, T.REVIEW, ["b.py"], "P2"),
             tarjeta(3, T.TODO, ["a.py", "b.py", "c.py"], "P2"), tarjeta(4, T.TODO, ["c.py"], "P2")]
    cancelada = check(5001, "CANCELLED", "sha1")
    estado = {"prs": [pr_gh(1, ["a.py"], [cancelada]), pr_gh(2, ["b.py"], [check(6001, "SUCCESS", "sha2")])],
              "runs": {"5001": dict(status="completed", conclusion="cancelled", head_sha="sha1"),
                       "5002": dict(status="completed", conclusion="success", head_sha="sha1"),
                       "6001": dict(status="completed", conclusion="success", head_sha="sha2")}}

    print("1) CI de la PR #101 cancelada, aún sin sustituta")
    rec, texto, motivo = leer(items, estado, ruta)
    assert motivo[1] == "ci_pendiente" and "PR #101" in texto[1], (motivo, texto[1])
    assert [a["numero"] for a in rec["acciones"]] == [2], rec["acciones"]
    assert motivo[3] == motivo[4] == "solape", motivo
    assert "PR #101" in texto[3] and "PR #102" in texto[3], texto[3]  # S2: las dos PR que la frenan
    assert "tras #3" in texto[4] and "va antes en To Do" in texto[4], texto[4]  # segundo solape, encadenado

    print("2) Llega la ejecución sustituta en verde: cuenta la nueva, no la cancelada")
    estado["prs"][0]["statusCheckRollup"] = [cancelada, check(5002, "SUCCESS", "sha1")]
    rec, texto, motivo = leer(items, estado, ruta)
    assert motivo[1] == motivo[2] == "pr_por_integrar", motivo
    assert [a["numero"] for a in rec["acciones"]] == [1, 2] and texto[1].startswith("▶ 1 · integrar la PR #101"), texto
    assert rec["resumen"].startswith("Siguiente paso: integrar la PR #101"), rec["resumen"]

    print("3) Se integra la PR #101: #3 sigue en cola solo por la PR #102 y #4 sigue tras #3")
    items[0].update(estado=T.DONE, abierta=False)
    del estado["prs"][0]
    rec, texto, motivo = leer(items, estado, ruta)
    assert motivo[3] == "solape" and "PR #102" in texto[3] and "PR #101" not in texto[3], texto[3]
    assert motivo[4] == "solape" and "tras #3" in texto[4], texto[4]
    assert [a["numero"] for a in rec["acciones"]] == [2], rec["acciones"]

    print("4) Se integra la PR #102: #3 queda libre y #4 sigue encadenada tras #3")
    items[1].update(estado=T.DONE, abierta=False)
    estado["prs"].clear()
    rec, texto, motivo = leer(items, estado, ruta)
    assert motivo[3] is None and texto[3].startswith("🟢 independiente"), (motivo, texto[3])
    assert motivo[4] == "solape" and "tras #3" in texto[4], texto[4]
    assert [e["numero"] for e in rec["en_cola"]] == [4] and not rec["acciones"], rec


with tempfile.TemporaryDirectory() as carpeta:
    os.environ["COLA_GH_ESTADO"] = str(Path(carpeta) / "gh.json")
    ensayar(Path(os.environ["COLA_GH_ESTADO"]))
print("Solapes encadenados y CI cancelada sustituida: todo cuadra")
