# Dependencias entre tarjetas (#248)

Implementa en `orden.py` el orden de integración de tarjetas. Cada tarjeta
tiene un ID entero único y una lista `depende_de` con los IDs que deben integrarse
antes. Ignora los IDs ausentes (ya integrados). Entre las tarjetas disponibles
en cada paso, elige la que aparece primero en la entrada. Devuelve la lista
de IDs. Si hay un ciclo, lanza `ValueError` sin devolver un orden parcial.
