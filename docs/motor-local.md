# Selección de Qwen4 en local-plus

[← Índice de la documentación](README.md)

Para activarla, copia la lista de `_ejemplo_variantes` de `config.example.json`
en `agentes.local-plus.variantes` de tu configuración. Instala ambas variantes
en Ollama y registra sus identificadores en OpenCode.

Antes de cada tarea local se elige la primera variante que alcanza su mínimo
de RAM libre o que ya está cargada en Ollama. El ejemplo da prioridad a
`qwen4-64k` desde 21 GiB y después a `batiai/qwen4-35b:iq3` desde 10 GiB.
Ajusta los mínimos según la memoria que aporte tu gráfica. Si ninguna cabe,
`NoDisponible` activa el escalado habitual.

Una variante sin `ram_minima_gb` o con 0 se elige al momento, sin mirar la memoria,
y las variantes que van detrás dejan de probarse. Si no se puede leer la RAM,
se usa la primera variante. Sin variantes o con la lista vacía se conservan
`modelo` y `ram_minima_gb` del agente; con Ollama remoto se usa el modelo del agente.

## Razonamiento, salida y tiempo por agente

El ejemplo de `local-plus` propone tres ajustes opcionales para Qwen4.
Para aplicarlos a una instalación existente, cópialos a `agentes.local-plus`
en `config.json`.

- `razonamiento: "low"` configura `provider.<proveedor>.models.<modelo>.options.reasoningEffort`
  para la variante elegida. OpenCode lo recibe en `OPENCODE_CONFIG_CONTENT`
  y lo combina con la configuración del laboratorio sin escribir en `opencode.json`.
  El proveedor debe admitir ese nivel de razonamiento.
- `max_salida_tokens: 32768` fija `OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX`
  para ese proceso. El límite propio del modelo puede reducir la salida efectiva.
- `timeout_agente_s: 2700` permite 45 minutos por invocación. Si se omite,
  se usa el tiempo global. Este ajuste vale para cualquier proveedor.

Consulta las [opciones de modelo](https://opencode.ai/docs/models/#model-options),
la [configuración en línea](https://opencode.ai/docs/config/#inline-config)
y las [variables experimentales de la CLI](https://opencode.ai/docs/cli/#experimental)
de OpenCode. La variable de salida es experimental y depende de la versión instalada.

## Arranque automático de Ollama

Si Ollama no responde en el puerto HTTP local 11434, el motor lanza
`ollama serve`. La opción global `ollama_arranque_s` fija cuántos segundos
de espera se reparten entre sondeos, con una pausa de un segundo antes de
cada uno. El valor predeterminado es 30. Puedes aumentarlo si Windows tarda
en detectar la GPU. Usa un entero positivo.

Antes de escalar, el motor hace un último sondeo sin pausa adicional.
El tiempo de las consultas se suma al de las pausas.
