# Arquitectura

## ARQ-01

Mantén la lógica de dominio independiente de la CLI, la red y la
persistencia. Los adaptadores traducen las entradas y salidas y llaman a
la lógica de aplicación. Ensambla las dependencias en el punto de entrada.

## ARQ-02

Ejecuta la lectura de configuración, la escritura de archivos y el
arranque de procesos desde funciones que se llamen explícitamente.
Importar un módulo debe ser suficiente para usar sus definiciones sin
disparar esas operaciones.

## ARQ-03

Limita los módulos Python nuevos a 800 líneas físicas, incluidas las líneas
en blanco y los comentarios. Divide los módulos por responsabilidad antes de
superar el límite. Los módulos que ya superaban las 800 líneas tienen un tope
individual que solo puede bajar cuando se reducen.

bloquea:
- ARQ-01
- ARQ-02
- ARQ-03
