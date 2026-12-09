"""
Pruebas de la Fase 12: folio fijo de banco agrega fecha a la llave de negocio,
y la reexpedicion dentro del mismo lote ya solo cuenta con una relacion
CfdiRelacionados TipoRelacion 04 explicita (caso real: Banamex reexpidio 6
comisiones con el mismo "folio" -el numero de cuenta, fijo- y las llaves las
confundian entre si).
"""
import os
import sys

import pytest

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

from contabilidad.excepciones import ColectorDeExcepciones
from contabilidad.llave_negocio import construir_llave, llave_es_utilizable
from contabilidad.detector_reexpediciones import detectar_reexpediciones

BANAMEX = "BNM840515VB1"
FOLIO_FIJO = [BANAMEX, "BBA830831LJ2"]


def sin_previo(_):
    return None


def fila_cfdi(uuid, rfc="EEA", folio="PP1", total=100.0, fecha="2026-11-07T10:00:00",
             tipo="I", uuids_sustituidos_04=None):
    return {"uuid": uuid, "tipo": tipo, "rfc_emisor": rfc, "serie": "", "folio": folio,
            "total": total, "fecha": fecha, "omitir": False, "motivo_omision": "",
            "uuids_sustituidos_04": uuids_sustituidos_04 or []}


# --- Llave de negocio con fecha para emisores de folio fijo -----------------
def test_emisor_folio_fijo_agrega_fecha_a_la_llave():
    llave = construir_llave(BANAMEX, "", "0066070000010212380343", 452.40,
                            fecha="2026-11-05T10:00:00", emisores_folio_fijo=FOLIO_FIJO)
    assert llave == "BNM840515VB1||0066070000010212380343|452.40|2026-11-05"


def test_emisor_normal_no_agrega_fecha():
    llave = construir_llave("AAA010101AAA", "", "77", 100.0,
                            fecha="2026-11-05T10:00:00", emisores_folio_fijo=FOLIO_FIJO)
    assert llave == "AAA010101AAA||77|100.00"


def test_llave_con_fecha_sigue_siendo_utilizable():
    llave = construir_llave(BANAMEX, "", "0066070000010212380343", 452.40,
                            fecha="2026-11-05", emisores_folio_fijo=FOLIO_FIJO)
    assert llave_es_utilizable(llave)


# --- Caso Banamex: 3 comisiones, mismo folio (cuenta), sin relacion 04 ------
def test_tres_comisiones_banamex_mismo_folio_se_contabilizan_las_tres():
    filas = [
        fila_cfdi("C1", rfc=BANAMEX, folio="0066070000010212380343", total=452.40,
                 fecha="2026-08-15T10:00:00"),
        fila_cfdi("C2", rfc=BANAMEX, folio="0066070000010212380343", total=452.40,
                 fecha="2026-09-15T10:00:00"),
        fila_cfdi("C3", rfc=BANAMEX, folio="0066070000010212380343", total=452.40,
                 fecha="2026-11-10T10:00:00"),
    ]
    colector = ColectorDeExcepciones()
    detectar_reexpediciones(filas, "2026-11", sin_previo, sin_previo, colector,
                            emisores_folio_fijo=FOLIO_FIJO)
    assert not any(f["omitir"] for f in filas)
    assert colector.cuantas() == 0


def test_banamex_folio_fijo_no_cruza_periodos_por_llave_sin_fecha():
    # Sin la fecha en la llave, esta comision se hubiera visto igual a una de
    # OTRO periodo con el mismo total; con fecha, no hace match.
    filas = [fila_cfdi("NOV", rfc=BANAMEX, folio="0066070000010212380343", total=452.40,
                       fecha="2026-11-10T10:00:00")]
    previo_de_octubre = {"uuid": "OCT", "fecha_cfdi": "2026-10-10", "periodo": "2026-10"}

    def buscar_por_llave(llave):
        # La llave de octubre (con SU fecha) nunca es igual a la de noviembre.
        llave_octubre = construir_llave(BANAMEX, "", "0066070000010212380343", 452.40,
                                        fecha="2026-10-10", emisores_folio_fijo=FOLIO_FIJO)
        return previo_de_octubre if llave == llave_octubre else None

    colector = ColectorDeExcepciones()
    detectar_reexpediciones(filas, "2026-11", sin_previo, buscar_por_llave, colector,
                            emisores_folio_fijo=FOLIO_FIJO)
    assert not filas[0]["omitir"]


# --- Sustitucion explicita (CfdiRelacionados TipoRelacion 04) ---------------
def test_relacion_04_dentro_del_lote_si_marca_reexpedicion():
    filas = [
        fila_cfdi("NUEVO", uuids_sustituidos_04=["VIEJO"], fecha="2026-11-09T10:00:00"),
        fila_cfdi("VIEJO", fecha="2026-11-02T10:00:00"),
    ]
    colector = ColectorDeExcepciones()
    detectar_reexpediciones(filas, "2026-11", sin_previo, sin_previo, colector)
    por_uuid = {f["uuid"]: f for f in filas}
    assert not por_uuid["NUEVO"]["omitir"]
    assert por_uuid["VIEJO"]["omitir"]
    assert por_uuid["VIEJO"]["documento_original_uuid"] == "NUEVO"
    assert colector.todas()[0].codigo == "REEXPEDICION"


def test_relacion_04_a_uuid_que_no_esta_en_el_lote_no_truena():
    filas = [fila_cfdi("NUEVO", uuids_sustituidos_04=["NO-ESTA-AQUI"])]
    colector = ColectorDeExcepciones()
    detectar_reexpediciones(filas, "2026-11", sin_previo, sin_previo, colector)
    assert not filas[0]["omitir"]
    assert colector.cuantas() == 0
