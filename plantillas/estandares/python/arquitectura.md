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

bloquea:
- ARQ-01
- ARQ-02
