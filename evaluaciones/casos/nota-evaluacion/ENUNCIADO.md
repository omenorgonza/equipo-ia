# Nota de evaluación (#280)

Amplía `nota` en `calificacion.py` para aceptar un iterable de resultados.
Un booleano vale 10 si es verdadero y 0 si es falso. Un valor numérico se
recorta a [0, 10]. Un diccionario usa `nota` si la tiene y, en su defecto,
`ok`; interpreta ese valor con las mismas reglas para números y booleanos.
Un diccionario vacío o un valor no numérico valen cero. Devuelve el promedio
redondeado a dos decimales. Para una entrada vacía o `None`, devuelve 0.
