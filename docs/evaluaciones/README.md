# Evaluación de agentes

Con el proyecto y el agente configurados, ejecuta desde la raíz del laboratorio:

```bash
python3 equipo.py equipo-ia evaluar local-plus
```

Para local-plus, configura en el proyecto el binario de OpenCode y el modelo
de Ollama que quieras medir. Arranca Ollama antes de lanzar la evaluación.
El comando usa los tiempos máximos `timeout_agente_s` y `timeout_pruebas_s`
de la configuración.

Cada caso de `evaluaciones/casos/` contiene el enunciado, los archivos de
partida en `inicio/` y la orden de prueba en `caso.json`. La herramienta
prepara una copia temporal por caso, ejecuta el agente y, si este termina
correctamente, comprueba los cambios en esa copia. Los temporales se borran
al acabar cada caso.

El informe queda en `docs/evaluaciones/<agente>-<AAAA-MM-DD>.md`, con la nota
sobre 10 y una fila por caso con el resultado, el tiempo en segundos y el
motivo del fallo. Una evaluación del mismo agente y día sustituye el informe
del día.

Para comprobar el montaje sin lanzar el agente ni las pruebas:

```bash
python3 equipo.py equipo-ia evaluar local-plus --solo-preparar
```
