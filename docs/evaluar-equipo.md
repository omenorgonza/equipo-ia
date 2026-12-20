# Evaluar la coordinación del equipo

[← Índice de la documentación](README.md)

Ejecuta `python3 equipo.py <proyecto> evaluar-equipo` desde la raíz del equipo.
Añade `--dias 7` para incluir hoy y los seis días naturales anteriores, según la fecha local.
El periodo de «Sin intervención humana» se aplica a la primera entrada registrada en revisión.
Para las líneas con `[HH:MM:SS]`, el informe parte de la fecha de última modificación del log
y retrocede un día cada vez que la hora aumenta al leer hacia atrás. Es una estimación que
puede omitir días sin actividad. Las fechas explícitas `[AAAA-MM-DD HH:MM:SS]` tienen prioridad.
Las líneas que no se pueden fechar se excluyen y se cuentan como «sin fecha».
Sin `--dias` se usa todo el historial disponible, también en el panel.

Hoy el coordinador escribe sus líneas de ciclo solo con `[HH:MM:SS]`, sin fecha: con `--dias`,
esas fechas son la estimación anterior, no fechas literales del log. Además, el recuento
«sin fecha» también cuenta las líneas que no son eventos (la salida de los agentes y
las trazas de error): con `--dias` puede ser alto y confundir, aunque los indicadores
no cambian. Y si pasan más de 24 horas entre eventos o dos días consecutivos comparten
hora, esos días quedan fuera de la estimación y las tareas antiguas pueden recibir
fechas más recientes.

El informe sale por pantalla. No lanza agentes, consume cuota ni consulta o modifica el tablero.
Lee los archivos conservados en `proyectos/<proyecto>/estado/`. Para que SQLite no cree archivos
auxiliares allí, consulta una copia temporal privada de `registro.db` y su WAL que elimina al terminar.

## Cómo interpretar las cifras

- **Sin intervención humana** estima cuántas tarjetas llegaron a Testing / Review sin ayuda.
  Cuenta una vez cada número del proyecto en `revision` de los resúmenes `Ciclo` de `vigilar.log`.
  Ni una integración, ni `ya_en_revision`, ni una ronda entre agentes acreditan la entrada.
  Para cruzar los ciclos con `actividad_diaria` de `registro.db`, usa la fecha explícita o,
  si el coordinador solo escribe la hora, la estimación por medianoches descrita arriba.
  Sin ciclos que se puedan fechar o sin registro, muestra «sin datos».
  Una orden aplicada, una aceptación de Óscar o una reanudación manual registrada hasta la
  primera revisión cuenta como ayuda, aunque ese día también haya reanudaciones automáticas.
  Cada reanudación automática solo explica un desbloqueo de esa tarjeta. El detalle del log
  y su resumen de ciclo cuentan una sola vez. Si algún desbloqueo anterior
  o de ese día carece de origen comprobable, o el número no identifica un único repositorio,
  la tarjeta queda en el total como desconocida. Así, «1 de 3» con una desconocida indica una
  sin ayuda registrada, una con ayuda y una incierta. Con menos de cinco se avisa de la muestra pequeña.
  SQLite agrupa los desbloqueos por día. Si el log no los distingue, pueden faltar ayudas externas.
- **Reintentos por causa** agrupa los nuevos intentos anunciados en `vigilar.log` por el motivo
  registrado del fallo del agente o por error transitorio de red.
- **Esperas** cuenta los avisos de inicio de espera de CI y las pausas por cuota. No mide duración.
- **Relevos** cuenta los escalados por fallos, revisión o tamaño de los archivos.

Los tres recuentos del log incluyen tareas en curso y solo cubren el periodo conservado en ese
archivo. Un cero indica que no se encontraron eventos de ese tipo. Si falta una fuente o no se
puede leer, sus indicadores muestran «sin datos» y los demás siguen disponibles.

## Conclusiones

Al final del informe hay una conclusión para el equipo y otra para cada autor. Cada una cita la
evidencia que la sostiene: tareas con su número, causas de los fallos y atascos. Son solo sugerencias:
el informe no cambia agentes, configuración ni tablero.

- **Fallo propio**: el agente falló un intento o se escaló por fallos, o su PR acabó con la CI en rojo.
  Cuenta en su contra.
- **Atasco entre roles**: conflicto entre tareas (PR con conflictos) o revisión sin acuerdo entre
  autor y revisor (escalado o rondas agotadas). Se cuenta para el equipo y no en contra del autor.
- **CI**: cuenta el último desenlace de cada tarea. Solo el bloqueo por CI en rojo es un fallo real.
  «CI cancelada y sustituida en verde» exige que el log acredite la cancelación con una línea
  `#N: ejecución <id> de la CI cancelada` durante la espera y que la CI acabe en verde. Un commit
  nuevo o la etiqueta `ensayo:completo` con la CI en marcha no prueban que se cancelara nada: si
  luego hay verde, cuenta como «CI relanzada en verde sin constancia de cancelación». Hoy el
  coordinador descarta las ejecuciones canceladas sin anotarlo, así que en logs reales verás esa
  segunda categoría. Si la etiqueta llega antes de la primera CI, cuenta como «CI en verde».
  «CI pendiente» indica que la tarea espera a la CI y aún no hay resultado. Ninguna de estas, salvo
  el rojo, cuenta como fallo.

Cada autor recibe uno de estos veredictos según cuántas tareas suyas del log tuvieron algún fallo propio:

| Tareas con fallo propio | Conclusión |
| --- | --- |
| Menos de 5 tareas en el log | recopilar más datos (nunca se sugiere un sustituto) |
| 50 % o más | probar sustituto |
| Del 20 % al 50 % | ajustar |
| Menos del 20 % | mantener |

El equipo necesita también 5 tareas. Cada tipo de atasco y estado de CI muestra el total y hasta cinco ejemplos.
Si al menos dos tareas se atascan entre roles y representan el 20 % o más del total, la conclusión es
«ajustar la coordinación». Si no, es «mantener la coordinación».

### Demo sin cuota

`python3 pruebas-dobles/historial/demo.py` ejecuta `evaluar-equipo` sobre una copia de
[`pruebas-dobles/historial/vigilar.txt`](../pruebas-dobles/historial/vigilar.txt). No lanza agentes ni
procesos, y comprueba que no cambia ningún archivo. En la demo, `claude` tiene dos atascos entre roles
(#6 y #7) y aun así se mantiene. `local` falla en 3 de 5 tareas, así que la conclusión es probar
sustituto. `local-plus` solo tiene 2 tareas, así que hay que recopilar más datos. En #8, el log
anota que la primera ejecución quedó cancelada y la sustituta acabó en verde. En #12 llega un commit
nuevo con la CI en marcha, pero nada acredita una cancelación, así que el informe no la afirma.
Ninguna de las dos cuenta como fallo, y el rojo real de #3 sí.
La CI de #11 sigue pendiente y no se presenta como resuelta.
El grupo 11 del ensayo lanza esta demo.

## Consulta en el panel

Pulsa **Evaluar equipo** junto a los ajustes del proyecto. La ventana muestra el mismo informe
que la terminal y desglosa los eventos de `vigilar.log` que identifican al agente. Para cada
autor cuenta reintentos y relevos hacia otro agente. Para cada revisor cuenta rondas de revisión.
Un agente puede aparecer en ambos roles. Las esperas y los reintentos de red sin agente solo
figuran en el total del equipo. Si no hay eventos atribuibles a un rol, aparece «sin datos».

Cada apertura consulta `GET /api/proyecto/<nombre>/evaluar-equipo` en modo de solo lectura.
