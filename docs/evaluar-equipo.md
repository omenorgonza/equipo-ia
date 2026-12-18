# Evaluar la coordinación del equipo

[← Índice de la documentación](README.md)

Ejecuta `python3 equipo.py <proyecto> evaluar-equipo` desde la raíz del equipo.
El informe sale por pantalla. No lanza agentes, consume cuota ni consulta o modifica el tablero.
Lee los archivos conservados en `proyectos/<proyecto>/estado/`. Para que SQLite no cree archivos
auxiliares allí, consulta una copia temporal privada de `registro.db` y su WAL que elimina al terminar.

## Cómo interpretar las cifras

- **Sin intervención** es una estimación. «4 de 5» significa que cuatro de las cinco tareas
  integradas en `actividad_diaria` no tienen ningún desbloqueo registrado. Cada pareja de repositorio
  e issue cuenta una vez. El registro incluye desbloqueos automáticos y puede omitir intervenciones
  que no pasaron por un bloqueo. Con menos de cinco integraciones se muestra «datos insuficientes».
- **Reintentos por causa** agrupa los nuevos intentos anunciados en `vigilar.log` por el motivo
  registrado del fallo del agente o por error transitorio de red.
- **Esperas** cuenta los avisos de inicio de espera de CI y las pausas por cuota. No mide duración.
- **Relevos** cuenta los escalados por fallos, revisión o tamaño de los archivos.

Los tres recuentos del log incluyen tareas en curso y solo cubren el periodo conservado en ese
archivo. Un cero indica que no se encontraron eventos de ese tipo. Si falta una fuente o no se
puede leer, sus indicadores muestran «sin datos» y los demás siguen disponibles.
