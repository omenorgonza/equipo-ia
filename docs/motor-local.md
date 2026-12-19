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
