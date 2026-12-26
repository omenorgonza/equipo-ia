"""Actividad y esperas del equipo en el pie del panel."""


def con_solapes(grupos, todo, repo, cola):
    """La cola del coordinador solo identifica números del repositorio principal."""
    for t in grupos.get(todo, []):
        espera = cola.get(str(t["numero"]))
        if isinstance(espera, dict) and (not repo or (t["repo"] or "").lower() == repo):
            t["solape"] = espera.get("texto")
    return grupos


def _actividad(pg):
    paso = pg.get("paso")
    if paso == "integrar":
        return f"Integrando PR #{pg['pr']}" if pg.get("pr") else "Integrando PR"
    if paso == "ci":
        return "CI pendiente"
    if paso == "agente":
        return f"{pg.get('agente') or 'Agente'} trabajando"
    return paso or "En curso"


def mensajes(proyectos, vivas):
    """Genera una línea por tarjeta viva y recoge también el trabajo sin tarjeta visible."""
    todo, _, revision = vivas
    lineas = []
    for p in proyectos:
        nombre = p["nombre"]
        cuotas = {c["motor"]: c["texto"] for c in p.get("sin_cuota", [])}
        vistos = set()
        for columna in vivas:
            for t in p.get("tarjetas", {}).get(columna, []):
                n = t["numero"]
                if t.get("progreso"):
                    vistos.add(n)
                    texto = _actividad(t["progreso"])
                elif t.get("que_ha_pasado"):
                    texto = f"En pausa · {t['que_ha_pasado']}"
                elif columna == todo and t.get("agente") in cuotas:
                    texto = f"{t['agente']} · {cuotas[t['agente']]}"
                elif columna == todo and t.get("solape"):
                    texto = t["solape"]
                elif t.get("espera"):
                    texto = "Espera a " + ", ".join(d["texto"] for d in t["espera"])
                elif columna == todo and p.get("activo") is False and not t.get("motivo"):
                    texto = "Espera al coordinador parado"
                else:
                    texto = t.get("siguiente") or ("PR para revisar" if columna == revision else columna)
                lineas.append(f"{nombre} #{n} · {texto}")
        for pg in p.get("progreso", []):
            if pg["numero"] not in vistos:
                lineas.append(f"{nombre} #{pg['numero']} · {_actividad(pg)}")
    return lineas or ["Equipo en espera"]


def insertar(pagina):
    """Conecta el rótulo al refresco habitual del panel."""
    return pagina.replace("datos = nuevos;", "datos = nuevos; actualizarTeletipo(datos.teletipo);").replace(
        "</body>", PIE + "</body>")


PIE = """
<style>
body { padding-bottom: 4rem }
#teletipo { position: fixed; inset: auto 0 0; z-index: 3; overflow: hidden;
  color: var(--ink); background: var(--card); border-top: 2px solid var(--accent);
  padding: .65rem 0; white-space: nowrap }
#teletipo div { display: flex; width: max-content }
#teletipo span { padding: 0 2rem; min-width: 100vw }
#teletipo .movil { animation: noticias var(--duracion) linear infinite }
@keyframes noticias { to { transform: translateX(-50%) } }
#teletipo:hover div, #teletipo:focus-within div { animation-play-state: paused }
@media (prefers-reduced-motion: reduce) {
  #teletipo { overflow-x: auto }
  #teletipo .movil { animation: none }
  #teletipo [aria-hidden] { display: none }
}
</style>
<aside id="teletipo" aria-label="Actividad del equipo" tabindex="0" hidden>
  <div><span></span><span aria-hidden="true"></span></div>
</aside>
<script>
function actualizarTeletipo(mensajes) {
  const pie = document.getElementById('teletipo');
  const pista = pie.firstElementChild;
  const texto = mensajes.join('     •     ');
  if (pista.firstElementChild.textContent === texto) return;
  pie.hidden = false;
  for (const copia of pista.children) copia.textContent = texto;
  pista.classList.toggle('movil', texto !== 'Equipo en espera');
  pista.style.setProperty('--duracion', pista.firstElementChild.offsetWidth / 48 + 's');
}
</script>
"""
