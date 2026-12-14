# CI cancelada (#259)

Corrige `ci.py`. Un check con conclusión `failure` cuenta como fallo salvo
si pertenece a una ejecución cancelada. La URL de detalles identifica la
ejecución mediante un segmento `/actions/runs/<id>`; consulta su estado con
`consultar_run(id)`, pasando el ID como texto. Ignora el fallo solo cuando
la ejecución esté completada y su conclusión sea `cancelled`. Si falta la
URL, el ID o la consulta falla, conserva el fallo original. Conserva la firma
de `fallos_ci` y el orden de los checks.
