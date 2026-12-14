def nota(resultados):
    casos = list(resultados or [])
    return round(10 * sum(bool(caso) for caso in casos) / len(casos), 2) if casos else 0.0
