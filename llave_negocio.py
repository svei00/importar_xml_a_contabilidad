"""
llave_negocio.py - La "huella" de un comprobante, independiente de su UUID.

Problema (caso D): el mismo pago puede llegar timbrado varias veces, cada una con
un UUID distinto (reexpedicion). Ejemplo real: INFONAVIT folio PP347188, mismo
emisor, mismo importe 495.86, tres UUID. Comparar solo UUID no lo detecta.

La llave de negocio es:  RFC_EMISOR | SERIE | FOLIO | TOTAL
Ejemplo:                 INF7205011ZA||PP347188|495.86

Fase 12: algunos emisores (bancos como Banamex/BBVA) usan como "folio" el
numero de cuenta, que es FIJO en TODOS sus CFDI; sin la fecha, dos comisiones
de meses distintos con el mismo total se verian como la misma llave y
detector_reexpediciones.py las confundiria con una reexpedicion entre
periodos (regla 1/2, contra el registro). Para esos RFC (lista en
settings.json, llave 'emisores_folio_fijo') la llave agrega la fecha de
emision. Para todos los demas emisores la llave no cambia.
"""


def _mayusculas_sin_espacios(texto):
    """'  pp 3471 88 ' -> 'PP347188'."""
    return "".join(str(texto or "").split()).upper()


def construir_llave(rfc_emisor, serie, folio, total, fecha=None, emisores_folio_fijo=None):
    """Arma la llave de negocio con todos sus datos normalizados."""
    rfc = _mayusculas_sin_espacios(rfc_emisor)
    serie_limpia = _mayusculas_sin_espacios(serie)
    folio_limpio = _mayusculas_sin_espacios(folio)
    try:
        total_texto = f"{float(total):.2f}"
    except (TypeError, ValueError):
        total_texto = "0.00"
    llave = f"{rfc}|{serie_limpia}|{folio_limpio}|{total_texto}"

    rfcs_folio_fijo = {_mayusculas_sin_espacios(r) for r in (emisores_folio_fijo or [])}
    if rfc in rfcs_folio_fijo:
        llave += f"|{str(fecha or '')[:10]}"
    return llave


def llave_es_utilizable(llave):
    """
    Una llave sin folio NI serie no identifica nada (muchos comprobantes no
    traen folio); compararlas produciria falsas reexpediciones.
    """
    partes = llave.split("|")
    return len(partes) in (4, 5) and bool(partes[0]) and (bool(partes[1]) or bool(partes[2]))
