# Formato de los estándares del proyecto

Copia los archivos del perfil directamente en `.equipo-ia/estandares/` en
la raíz del repositorio. El lector carga los archivos `.md` de esa carpeta
en UTF-8. Para leer este perfil desde su ubicación en el equipo-ia, usa
`leer_estandares(raiz, Path("plantillas/estandares/python"))`.

Cada regla empieza con un encabezado de nivel dos que contiene solo su
ID, por ejemplo `## NOM-01`. El ID tiene un prefijo de letras mayúsculas,
un guion y dos dígitos. El texto puede ocupar varios párrafos y termina
al empezar otra regla, la sección de bloqueantes o el fin del archivo.
Los IDs son únicos en toda la carpeta.

La sección empieza con la línea literal `bloquea:`, sin marca de
encabezado. Debajo se escribe una viñeta `- NOM-01` por cada ID cuya
infracción bloquea la revisión. Los IDs pueden estar definidos en
cualquier archivo de la carpeta. Una lista vacía permite que todas las
reglas de un archivo sean orientativas, salvo que se citen en otra
lista. El lector avisa de las referencias sin definición y, si un ID
se repite, conserva la primera definición en orden de archivo y línea.
