# Ensayo completo por grupos

[← Índice de la documentación](README.md)

El [ensayo completo](ci-y-pruebas.md#el-ensayo-completo-del-equipo-check-ensayos) repasa el equipo de punta a punta
contra el GitHub simulado. Antes era un solo script que tardaba unos 15 minutos en GitHub. Ahora está repartido en
**grupos independientes**: cada uno monta su propio laboratorio simulado, así que la CI los lanza **a la vez**
(un job por grupo) y el resultado llega en lo que tarda el grupo más lento.

## Ensayo local antes de subir la rama

Con `"ensayo_local": true` en la configuración del proyecto, el coordinador usa el selector rápido de la CI
tras la entrega del autor. Si se omite la clave, se desactiva o falta el script, se salta este paso.
Si el cambio afecta a todos los grupos o supera `ensayo_local_max_grupos` (3 por defecto), el coordinador
anota el motivo y deja que la CI los ejecute en paralelo. En los demás casos, los grupos se ejecutan
en serie con un presupuesto conjunto de `timeout_pruebas_s` por pasada.

Al primer fallo, el autor recibe un extracto del log y puede corregir una vez. Se recalculan los grupos
con los cambios nuevos. Si vuelve a fallar o se agota el tiempo, se anota y continúan las verificaciones
habituales y la subida. La CI conserva la decisión final.

## Cómo está organizado

Todo vive en `pruebas-dobles/`:

| Archivo | Qué hace |
|---|---|
| [`ensayo_completo.sh`](../pruebas-dobles/ensayo_completo.sh) | Lanzador: todos los grupos, uno solo, a la vez, la lista y el total. |
| [`ensayo/montaje.sh`](../pruebas-dobles/ensayo/montaje.sh) | Montaje común (secciones 1 a 4): laboratorio simulado con su propio Ollama simulado, ensayos del tablero, multiproyecto y CI como juez. Lo ejecutan todos los grupos. |
| [`ensayo/ayudas.sh`](../pruebas-dobles/ensayo/ayudas.sh) | Funciones que usan varios grupos (`comprobar_rev`, `config_demo`, `diag_tarea`, `ci_demo`…) y `revlib.py` entero. Solo define cosas. |
| `ensayo/NN-nombre.sh` | Un archivo por grupo, con sus secciones en el orden de siempre. |

Los grupos actuales (`bash pruebas-dobles/ensayo_completo.sh --lista` los enseña con sus secciones):

| Grupo | Archivo | Secciones |
|---|---|---|
| 1 | `01-conflictos-y-specs.sh` | 4 ter, 4 quater, 4 quater bis, bis², ter: conflictos con la base, commits ajenos, tareas de specs, CI cancelada por `ensayo:completo` (#259) y cola |
| 2 | `02-revision.sh` | 4 quinquies, 4 quinquies bis: revisión entre agentes y criterio de revisión |
| 3 | `03-revision-converge.sh` | 4 quinquies ter: revisión que converge y revisión antes de la PR |
| 4 | `04-fallos-junior.sh` | 4 septies: fallos del junior, reintentos, escalado y cuotas |
| 5 | `05-motores.sh` | 4 novies, 4 novies bis, 4 novies ter: Codex, segundo local, cadena de escalado, turnos de GPU, desbordes y [dos proyectos compitiendo por los motores](#dos-proyectos-compiten-por-los-motores-m5-de-469) |
| 6 | `06-cola-y-panel.sh` | 4 bis, 4 sexies, 4 octies, 4 decies, 4 decies ter y 5, 5b, 5c, 5a bis, 5d, 5e: tablero, cola de To Do (con [solapes encadenados](#solapes-encadenados-y-ci-cancelada-s3-de-335)) y panel |
| 7 | `07-grandes-y-agente.sh` | 4 decies bis, 5f: tareas grandes y agente asignado |
| 8 | `08-avisos.sh` | 4 undecies (1.ª parte): diagnósticos, traductor, cuotas y actualización automática |
| 9 | `09-avisos-y-movil.sh` | 4 undecies (2.ª parte), 4 duodecies: avisos de punta a punta y órdenes desde el móvil |
| 10 | `10-estandares-y-vigia.sh` | 6, 6 bis, 7: estándares, vigía de escrituras fuera del worktree y compilación |

Algunas secciones van juntas porque una comprueba el estado que deja otra. Por ejemplo, el panel (5) mira las
dependencias de 4 octies y la cola de 4 decies, y 4 novies bis usa la configuración de motores de 4 novies. La
cabecera de cada archivo lo explica.

### Solapes encadenados y CI cancelada (S3 de #335)

[`ensayo/solapes_encadenados.py`](../pruebas-dobles/ensayo/solapes_encadenados.py) (sección 4 decies ter del grupo
6) recorre una cola de punta a punta sin red, sin agentes y sin gastar cuota. El propio script hace de `gh`. La
lectura es la misma del panel y del coordinador (`lectura_panel`):

- #1 y #2 están en Review, con las PR #101 (`a.py`) y #102 (`b.py`). En To Do, #3 toca `a.py`, `b.py` y
  `c.py`, y #4 toca `c.py`. Son **dos solapes encadenados**: #3 espera a las dos PR y #4 espera a #3.
- La CI de la PR #101 se **cancela**: la tarjeta queda en «CI pendiente», no en fallo real, y no se propone
  `--desde agente`. Cuando llega la **ejecución sustituta** en verde, cuenta la nueva y la PR pasa a integrar.
- Al integrar la PR #101, Siguiente de #3 solo nombra la PR #102. Al integrar la PR #102, #3 queda 🟢
  independiente y #4 sigue en cola tras #3.

En cada lectura comprueba el motivo único de cada tarjeta (S1, `motivos`), que el distintivo repite el texto de
Siguiente y que Siguiente nombra todas las PR que frenan la tarjeta (S2). Sin la lógica de S1 falta `motivos`, y
sin la de S2 #3 solo nombra la primera PR: en los dos casos el ensayo falla. Para lanzarlo solo:
`python3 pruebas-dobles/ensayo/solapes_encadenados.py`.

### Dos proyectos compiten por los motores (M5 de #469)

[`ensayo/dos_proyectos.py`](../pruebas-dobles/ensayo/dos_proyectos.py) (sección 4 novies ter del grupo 5) lanza
dos proyectos simulados, `alfa` y `beta`, sin agentes reales y sin gastar cuota. Cada proyecto es un proceso que
importa el coordinador con su `EQUIPO_IA_PROYECTO` y pide turno con el `Procesador.turno` de verdad, que usa el
cerrojo global del laboratorio (`iateam/laboratorio.turno`, M1 de #465). El «agente» es una espera de 0,3 s.
Todo pasa en un laboratorio temporal, así que no toca el `estado/` del repositorio.

- Cada proyecto lanza a la vez tres tareas de `ollama` y una de `codex`, con `max_por_proveedor: 1`.
- **Turnos comunes**: entre los dos proyectos, nunca corren dos tareas del mismo proveedor a la vez. La tarea de
  codex de un proyecto espera mientras trabaja la del otro.
- **Por proveedor**: codex trabaja mientras ollama está ocupado.
- **Lo que ve el panel**: durante su turno, cada tarea aparece entre los ocupantes del motor con su proyecto y su
  issue (M4). Al terminar no queda ningún motor ocupado.
- **Máximo 2 proyectos** (M3): con `alfa` y `beta` activos, un tercer proyecto no arranca.
- **Control sin cerrojo global**: el script repite la ronda cambiando el cerrojo por el semáforo de cada proceso
  que había antes de M1. Los dos proyectos se pisan en ollama y el ensayo tiene que detectarlo. Si no lo detecta,
  la comprobación no vale y el script falla.

Para comprobarlo a mano, cambia el `with laboratorio.turno(...)` de `Procesador.turno` en `coordinador.py` por
el semáforo de antes de #465 (`git show ea30c1f^:coordinador.py`). La comprobación «ollama (máx. 1)» sale como
`MAL` y el script acaba con código 1. Para lanzarlo solo: `python3 pruebas-dobles/ensayo/dos_proyectos.py`.

## Cómo lanzarlo

```bash
bash pruebas-dobles/ensayo_completo.sh                 # todos los grupos, uno tras otro (/tmp/sim-ci-gN)
bash pruebas-dobles/ensayo_completo.sh --paralelo      # todos a la vez; la salida de cada uno, en /tmp/sim-ci-gN-salida.log
bash pruebas-dobles/ensayo_completo.sh --grupo 6       # solo el grupo 6 (lo que hace cada job de la CI)
bash pruebas-dobles/ensayo_completo.sh --grupo 6 /tmp/otra   # en otra carpeta: /tmp/otra-g6
bash pruebas-dobles/ensayo_completo.sh --lista         # grupos y secciones
```

Cada grupo deja `<sim>-gN-salida.log` y `<sim>-gN-recuento.txt` (OK propios, OK del montaje, fallos, código de
salida y segundos). Al terminar, el lanzador suma los recuentos y acaba con `RESULTADO: todo en verde` o con los
grupos que fallaron. Para repetir un fallo, lanza solo su grupo con `--grupo N`: tarda unos minutos en vez del
ensayo entero.

- **Sin opciones** el ensayo entero tarda algo más que antes, porque cada grupo monta su laboratorio (secciones
  1 a 4). Para ir rápido en local, usa `--paralelo` o lanza solo el grupo que tocas.
- **`--paralelo`** lanza todos los grupos a la vez, montaje incluido. En un PC con pocos núcleos puede no ir mucho
  más rápido que en serie.
- **Cada grupo tiene su propio Ollama simulado** en un puerto libre que elige al montar (lo guarda en
  `<sim>-gN.ollama-puerto`) y al terminar para solo ese. `montar_simulacion.sh` usa un puerto fijo y mata todos los
  `fake_ollama.py`, así que `montaje.sh` ejecuta una copia adaptada, sin ese `pkill` y con el puerto del grupo (si el
  script cambia y la adaptación deja de encajar, el montaje falla y lo dice). Por eso puedes lanzar a mano dos
  `--grupo` a la vez, o dos ensayos enteros, **siempre que usen carpetas distintas** (`--grupo 4 /tmp/ensayo-a` y
  `--grupo 5 /tmp/ensayo-b`). Con la misma carpeta y el mismo grupo sí se pisarían: es el mismo laboratorio.

## En la CI

`ci-equipo.yml` tiene un job `ensayo (grupo N)` por grupo, en matriz y sin `fail-fast`, para ver todos los
fallos de una vez. Cada job sube su recuento como artefacto. El job **`ensayos`**, que es el check de siempre,
espera a todos. Comprueba el tamaño de los módulos Python, suma los recuentos con `--total`, imprime el total de
OK y falla si algún grupo no terminó en verde, si falta su recuento o si el total baja de `OK_MINIMO`. Ese mínimo
son los 387 OK del ensayo en un solo script.

### Pruebas por niveles (#224)

Cada PR paga solo el ensayo que necesita. Las unitarias y la comprobación de tamaños corren siempre.

| Nivel | Cuándo | Grupos del ensayo |
|---|---|---|
| **Rápido** | PR sin etiqueta (subtareas intermedias) y push a `main` | Solo los afectados por los archivos de la PR. Unos 1-3 min. |
| **Completo** | PR con la etiqueta `ensayo:completo` | Todos, con `--total` y `OK_MINIMO`. |
| **Nocturno** | Cada noche sobre `main` (03:17 UTC) o a mano: Actions → ci-equipo → *Run workflow* | Todos, como el completo. |

- **Quién pone `ensayo:completo`:** el coordinador, al crear la PR (`iateam/niveles.py`). La pone en las
  tarjetas sueltas y en la última subtarea de una feature (la última de la sección «Subtareas» de la madre). Las
  subtareas intermedias se quedan en el rápido. Si no puede saber si una hija es la última, pide el completo. Si
  GitHub falla al etiquetar, la tarea sigue y queda una línea en el log para ponerla a mano. Poner o quitar la
  etiqueta a mano vuelve a lanzar la CI con el nivel nuevo.
- **Qué grupos se lanzan** lo decide [`herramientas/grupos_afectados.py`](../herramientas/grupos_afectados.py)
  con su `MAPA`. Un `NN-*.sh` lanza su grupo, y los módulos con grupo propio lanzan ese grupo (`panel.py` → 6).
  `docs/`, `pruebas/` y las lecciones no lanzan ninguno. El montaje común (`montaje.sh`, `ayudas.sh`, `comun.sh`),
  los dobles compartidos y el propio workflow lanzan todos. **Un archivo que no está en el mapa lanza todos**
  (`coordinador.py`, `iateam/`…): ante la duda, se prueba todo. El job `seleccion` deja en su log y en el resumen
  de la ejecución qué grupos se lanzan, cuáles se saltan y por qué archivo. Para verlo en local:
  `git diff --name-only main... | python3 herramientas/grupos_afectados.py -`.
- **El juez del rápido** (`grupos_afectados.py --comprobar`) exige que cada grupo lanzado tenga su recuento con
  código 0. No aplica `OK_MINIMO`, porque solo corre una parte del ensayo. Si no hay ningún grupo afectado,
  bastan los tamaños y las unitarias.
- **El rápido acepta un riesgo a propósito:** un módulo también puede romper grupos que no son el suyo (los grupos
  2, 7, 8 y 9 también importan `panel.py`). Por eso la última subtarea pasa siempre el completo antes de cerrar la
  feature, y el nocturno revisa `main` cada noche. Si un grupo depende de verdad de otro módulo, añádelo a su
  entrada del `MAPA`.

El total cuenta **una sola vez** el montaje común, igual que el script único, que montaba una vez: sus
comprobaciones salen como `MONTAJE OK` (no como `OK`) en todos los grupos, cada recuento las guarda aparte
(`montaje=`) y `--total` suma los OK propios de cada grupo más el montaje de uno solo (el menor). Así, las diez
repeticiones del montaje no pueden tapar una comprobación perdida al mover secciones entre grupos.

## Dónde añadir comprobaciones nuevas

1. **Busca el grupo del tema** (la tabla de arriba o `--lista`) y añade la comprobación en su archivo, junto a la
   sección que toca. Una sección nueva va con su `echo "== …"`, para que salga en `--lista` y en el log.
2. **Usa `ok "mensaje"` y `mal "mensaje"`** (o un `python3 - <<'PY' && ok … || mal …`). En los grupos, `ok`
   escribe una línea `OK `; en `montaje.sh`, una `MONTAJE OK ` (cuenta una vez en el total, no una por grupo).
3. **Una función que solo usa tu grupo se define en su archivo.** Si la necesitan varios grupos, va a
   `ayudas.sh`. Lo mismo con lo que añadas a `revlib.py`.
4. **No dependas de otro grupo.** Cada grupo parte del montaje común, sin lo que hayan hecho los demás. Si tu
   comprobación necesita el estado que deja otra sección, ponla en el mismo grupo, detrás de esa sección.
5. **Puertos y carpetas**: usa rutas bajo `$S` (cada grupo tiene la suya) y pide un puerto libre al sistema
   (`bind` al puerto 0), como hace el montaje con el Ollama simulado. Para hablar con él usa `$FAKE_OLLAMA`, no
   el 11999. Los puertos fijos que ya hay (8791 en el grupo 6 y 8793 en el 7) son de un solo grupo.
6. **Un grupo que tarde mucho más que los demás alarga toda la CI.** Si pasa, pártelo: crea
   `ensayo/NN-nombre.sh` con el número siguiente. La matriz de `ci-equipo.yml` sale de los `NN-*.sh` que haya
   (`grupos_afectados.py`), y en el completo el job `ensayos` falla si un grupo no tiene recuento, así que no se
   queda fuera sin que se note. Si el grupo nuevo prueba un módulo concreto, añádelo al `MAPA` del selector.

## Demo de cierre de #335 · Pausa y reanudación (#492)

Ensayo ejecutado en memoria con el proyecto ficticio `demo` y una sola tarjeta,
`O/R#1`. El panel y la cola leen la misma tarjeta. El doble del motor registra
una creación de PR por llamada, incluso si se repite, y deja la tarjeta en revisión.
Los contadores son acumulados.

| Paso | Resultado observado | Lanzamientos | PR creadas |
| --- | --- | ---: | ---: |
| Leer el panel con «Pruebas fallidas» y pasar la cola | La ficha indica `fallo_real` y propone `reanudar 1`. Sigue en To Do sin movimientos. | 0 | 0 |
| Vaciar solo el bloqueo y pasar la cola | La #1 pasa por Doing y llega a Testing / Review con la PR #11. | 1 | 1 |
| Repetir la pasada sin reiniciar los dobles | La selección queda vacía y la #1 sigue en Testing / Review. | 1 | 1 |

Después, con «CI en rojo: test» en la tarjeta, un `FAILURE` vigente en la PR #11
dio `fallo_real` y «reanudar 1 --desde agente». Sin borrar ese aviso, al simular
`CANCELLED` y después `SUCCESS` para el mismo check y SHA, el panel devolvió
`pr_por_integrar` y «integrar la PR #11».

### Reproducción desde la raíz del worktree

Ejecuta el bloque completo con Python 3. Las aserciones comprueban los recuentos
y motivos. La salida muestra las recomendaciones y el estado tras cada pasada.

```bash
python3 -B - <<'PY'
from contextlib import ExitStack
from pruebas.test_espera import C, P, T, Mock, patch, tarjeta, pr, K

cfg = dict(repo="O/R", tablero=dict(owner="o", numero=1), gh_bin=[],
           fuente_cola="tablero", autores_autorizados=["demo"], agentes={},
           solapes=dict(respetar=False), max_trabajadores=1, max_por_proveedor=1)
it = dict(tarjeta(1, T.TODO), creada="2026-01-01", autor="demo",
          bloqueo="Pruebas fallidas")
motor, github = Mock(), Mock()
motor.dependencias_de.return_value = []
def trabajar(issue):
    assert issue["number"] == 1 and it["estado"] == T.DOING
    github.crear_pr(1, 11)
    cola.a_review(1)
    return "revision"

def panel(prs):
    lectura = dict(items=[it], siguiente=T.recomendar([it], prs))
    P.cacheado.side_effect = lambda k, *_: lectura if k == "items:demo" else {}
    ficha = P.estado_proyecto("demo")["tarjetas"][it["estado"]][0]
    print(ficha["numero"], ficha["motivo"], ficha["siguiente"])
    return ficha["motivo"]

with ExitStack() as pila:
    def doble(obj, nombre, valor=None):
        return pila.enter_context(patch.object(obj, nombre, return_value=valor))

    for nombre in ("sincronizar_agentes_cfg gestion_automatica integracion_automatica "
                   "avisos_del_equipo actualizar_siguiente obtener toca_planificar").split():
        doble(C, nombre)
    doble(C, "db", Mock()).return_value.execute.return_value.fetchall.return_value = []
    doble(C, "reservar", True)
    doble(C.V, "reconciliar")
    doble(C.V, "descartar", False)
    doble(C.A, "reintentar_desatascos")
    doble(C.A, "guardar_cola_diaria")
    doble(C.CUOTAS, "motor_sin_cuota", False)
    doble(C.SV, "esperar_agentes")
    doble(P.E, "cfg_proyecto", cfg)
    doble(P.E, "coordinador_activo", False)
    doble(P, "datos_repo", dict(alertas={}, ci={}, secreto=True))
    for nombre in ("cacheado", "prs_registro", "progreso_tareas"):
        doble(P, nombre, {})
    t = doble(T, "Tablero", Mock()).return_value
    t.items.return_value = [it]
    t.item_de_issue.return_value = it
    t.mover.side_effect = lambda id, estado: it.update(estado=estado)
    cola = C.ColaTablero(cfg, github)
    motor.procesar.side_effect = trabajar
    assert panel({}) == "fallo_real"
    for bloqueo, esperado in [(it["bloqueo"], 0), ("", 1), ("", 1)]:
        it["bloqueo"] = bloqueo
        print(C._procesar_cola(cfg, motor, cola, ExitStack()), it["estado"])
        if not esperado:
            assert it["estado"] == T.TODO
            t.mover.assert_not_called()
        assert motor.procesar.call_count == github.crear_pr.call_count == esperado
    assert it["estado"] == T.REVIEW
    it["bloqueo"] = "CI en rojo: test"
    for resultados, motivo in [(("FAILURE",), "fallo_real"),
                               (("CANCELLED", "SUCCESS"), "pr_por_integrar")]:
        checks = [dict(name="test", conclusion=r, headSha="abc") for r in resultados]
        assert panel({K: pr(T.estado_ci(checks, "abc")["estado"])}) == motivo
PY
```

**Alcance.** Se ejecutaron `estado_proyecto`, la recomendación, la clasificación
de CI y la selección y el despacho de `_procesar_cola`. Se inyectó la lectura
del tablero y se simuló la retirada del bloqueo. Quedan sin comprobar el clic y
la vista en navegador, la persistencia tras reiniciar y la creación efectiva de PR
en GitHub. No hubo llamadas a motores ni consumo de cuota. La épica #335 queda
pendiente de decisión del equipo.
