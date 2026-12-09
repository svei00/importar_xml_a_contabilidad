"""
Pruebas de la Fase 13: un CFDI con Total 0.00 se omite sin poliza ni DIOT,
con un aviso informativo (no bloqueante). Caso real: Banamex emite
"Servicios de Facturacion" con SubTotal 0.01 y Descuento 0.01 (Total 0.00).
"""
import os
import sys

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

from contabilidad.excepciones import ColectorDeExcepciones, INFORMATIVA
from contabilidad.reglas_contables import aplicar_reglas


def fila(uuid, tipo="I", total=0.0, estado="VIGENTE", fecha="2026-11-10T10:00:00",
        nombre_emisor="Banamex"):
    return {"uuid": uuid, "tipo": tipo, "fecha": fecha, "estado_sat": estado,
            "total": total, "nombre_emisor": nombre_emisor}


def test_cfdi_total_cero_se_omite():
    colector = ColectorDeExcepciones()
    filas = [fila("Z1", total=0.0), fila("Z2", total=100.0)]
    aplicar_reglas(filas, {}, colector)

    por_uuid = {f["uuid"]: f for f in filas}
    assert por_uuid["Z1"]["omitir"] is True
    assert por_uuid["Z1"]["motivo_omision"] == "total_cero"
    assert not por_uuid["Z2"]["omitir"]


def test_cfdi_total_cero_agrega_excepcion_informativa_no_bloqueante():
    colector = ColectorDeExcepciones()
    filas = [fila("Z1", total=0.0)]
    aplicar_reglas(filas, {}, colector)

    excs = [e for e in colector.todas() if e.codigo == "CFDI_TOTAL_CERO"]
    assert len(excs) == 1
    assert excs[0].severidad == INFORMATIVA
    assert colector.bloqueantes() == []


def test_cfdi_total_cero_no_se_marca_cancelado():
    # Son motivos distintos: total_cero no debe pisar ni confundirse con cancelado.
    colector = ColectorDeExcepciones()
    filas = [fila("Z1", total=0.0)]
    aplicar_reglas(filas, {}, colector)
    assert filas[0]["motivo_omision"] == "total_cero"
    assert "CANCELADO" not in [e.codigo for e in colector.todas()]


def test_rep_con_total_cero_no_se_omite():
    # Un REP (tipo P) SIEMPRE trae Total 0 a nivel comprobante; la regla de la
    # Fase 13 es solo para facturas (I) y notas de credito (E), no para REP.
    colector = ColectorDeExcepciones()
    filas = [fila("P1", tipo="P", total=0.0)]
    aplicar_reglas(filas, {}, colector)
    assert not filas[0]["omitir"]
