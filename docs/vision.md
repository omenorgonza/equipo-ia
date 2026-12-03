# Visión: IA-Team como equipo de desarrollo para cualquier cliente

[← Índice de la documentación](README.md)

Estado: **propuesta de Óscar (03/12/2026)**. Este documento es el norte de las épicas del prototipo; no describe
todavía comportamiento implementado.

## La idea

Como en *El Equipo A*: llega un cliente con un problema (un proyecto) y le mandas al equipo. Óscar actúa de Product
Owner: divide el proyecto en épicas, elige cómo debe trabajar el equipo (supervisado, con autorun, quién revisa los
pases a `main`…) y el equipo desarrolla.

El equipo **se adapta al entorno del cliente** por confidencialidad: trabaja sobre sus repositorios, su tablero, sus
modelos de IA y su documentación, configurando todo lo posible sin tocar código.

## Dos modelos de negocio (no mezclarlos)

| | A · El equipo va a casa del cliente | B · El equipo con infraestructura propia |
|---|---|---|
| Qué es | IA-Team se instala y usa la infraestructura del cliente: repos, tablero, modelos, documentación | Servicio gestionado (tipo SaaS): modelos propios o de pago en servidores aislados por cliente, a través de un tercero |
| Confidencialidad | El código no sale de la infraestructura del cliente; no se almacena nada suyo | Hay que custodiar código y datos del cliente: aislamiento, copias, RGPD (encargado de tratamiento), contratos |
| Coste para el proveedor | Bajo: el cliente aporta la infraestructura | Alto: servidores con GPU por cliente, operación, disponibilidad, soporte |
| Cuándo | **Prototipo** | Después de validar A con clientes reales |

## Prototipo (modelo A)

### Qué tiene que demostrar

> Dar de alta un proyecto en una infraestructura que no es la de Óscar **en menos de una hora y sin tocar código**,
> y que el equipo complete varias tareas allí usando los modelos de esa infraestructura.

### Piezas

| Pieza | Para qué | Épica |
|---|---|---|
| Alta de proyectos fiable | Empezar con un cliente sin sorpresas | #84 |
| Adaptadores de código y tablero | Trabajar en el GitHub/GitLab y el tablero (GitHub Projects, GitLab, Jira, Trello, tablero local) del cliente | #90 |
| Motores configurables | Cualquier servidor compatible con la API de OpenAI (Ollama, vLLM, modelos del cliente) además de Claude y Codex | #91 |
| Reparto de papeles | Elegir qué motor es TL, Senior y Junior según cliente y presupuesto | #86 |
| Perfiles de trabajo | Supervisado / Equilibrado / Autónomo como punto de partida, ajustables | #92 |
| Autorun y paradas | Trabajar sin intervención salvo problemas | #87 |
| Épicas planificadas por el TL | El PO da funcionalidades, el TL crea las tarjetas | #88 |
| Estándares por proyecto | Respetar las normas de código del cliente | #73, #74 |
| Aislamiento por cliente | Credenciales, lecciones, registros y estado separados | #92 |
| Panel para varios proyectos | Ver de un vistazo qué cliente necesita atención | #85 |

### Perfiles de trabajo

| Perfil | Autorizar tarjetas | Integrar en `main` | Para |
|---|---|---|---|
| Supervisado | Óscar, una a una | Óscar | Clientes nuevos, zonas sensibles |
| Equilibrado | Autorun (tarjetas «Lista») | Óscar | Uso habitual |
| Autónomo | Autorun | Autointegrar fuera de zonas sensibles, con CI y revisión superadas | Proyectos maduros y de bajo riesgo |

### Aislamiento y confidencialidad

- Cada cliente en su propia carpeta de configuración: credenciales, tokens, registro, lecciones y estado propios.
  Hoy `lecciones/` es común a todos los proyectos: con clientes no puede filtrarse nada de uno a otro.
- Opción **«solo modelos del cliente o locales»**: ningún código sale hacia proveedores externos (Anthropic, OpenAI).
- Registro de qué motor procesó qué, para poder responder a un cliente que lo pregunte.

### Piloto

Un proyecto pequeño en el entorno del trabajo de Óscar (GitLab, modelos locales gpt-oss-120b y qwen3), **con
autorización previa de la empresa**.

## Pendiente de verificar antes de trabajar para clientes

- **Condiciones de uso de los planes actuales.** El equipo usa hoy planes de consumo personales (Claude Pro, sesión de
  ChatGPT Plus en Codex). Revisar si permiten trabajos comerciales para terceros; lo previsible es necesitar planes
  de equipo/empresa o API, con su coste.
- Modelo de contrato con el cliente (responsabilidad sobre el código entregado, propiedad intelectual).
- Requisitos de seguridad típicos de un cliente (acceso por VPN, cuentas de servicio, auditoría).

## Fuera del prototipo

Modelo B, facturación, multiusuario del lado del cliente, portal para el cliente (más allá de un informe de
progreso).
