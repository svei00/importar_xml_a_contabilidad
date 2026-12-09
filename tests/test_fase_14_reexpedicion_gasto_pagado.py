"""
Pruebas de la Fase 14: una reexpedicion (CfdiRelacionados TipoRelacion 04) de
un gasto que YA se pago en un periodo anterior (confirmado a mano por Svei en
'gastos_ya_pagados_manual' tras revisar el estado de cuenta) genera un Diario
de reclasificacion, NO un Egreso -que pagaria el banco una segunda vez-.
"""
import os
import sys

import pytest

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

import datos.db as db
import contabilidad.registro_contable as registro
from contabilidad.excepciones import ColectorDeExcepciones, INFORMATIVA
from contabilidad.reglas_contables import aplicar_reglas

EMPRESA = "EEA251205CR8"
BANCO = "10201001"
NO_DEDUCIBLE = "60381000"


@pytest.fixture
def carpeta_aislada(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db.init_db(EMPRESA)
    registro.crear_tablas(EMPRESA)
    return tmp_path


def fila_banamex(uuid="286223E7", fecha="2026-11-26T10:00:00", total=452.40, iva_16=62.40,
                 uuids_sustituidos_04=None):
    return {"uuid": uuid, "tipo": "I", "metodo_pago": "PUE", "fecha": fecha,
            "estado_sat": "VIGENTE", "rfc_emisor": "BNM840515VB1", "nombre_emisor": "Banamex",
            "serie": "", "folio": "0066070000010212380343", "concepto": "Comision bancaria",
            "cuenta": "60381000", "total": total, "iva_16": iva_16, "iva_8": 0.0,
            "ret_iva": 0.0, "ret_isr": 0.0, "forma_pago": "03",
            "uuids_sustituidos_04": uuids_sustituidos_04 if uuids_sustituidos_04 is not None else ["ORIGINAL1"]}


def _config(gastos_ya_pagados):
    return {"cuentas_default": {"bancos": BANCO}, "gastos_ya_pagados_manual": gastos_ya_pagados}


def test_reexpedicion_de_gasto_pagado_genera_diario_de_reclasificacion(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [fila_banamex()]
    config = _config({"286223E7": "2026-08"})

    aplicar_reglas(filas, config, colector, empresa_rfc=EMPRESA, tipo_operacion="egresos")

    assert filas[0]["tipo_poliza"] == "Diario"
    assert filas[0]["cuenta_contrapartida"] == NO_DEDUCIBLE
    excs = [e for e in colector.todas() if e.codigo == "REEXPEDICION_DE_GASTO_PAGADO"]
    assert len(excs) == 1 and excs[0].severidad == INFORMATIVA
    assert "2026-08" in excs[0].mensaje


def test_sin_confirmar_a_mano_se_comporta_como_egreso_normal(carpeta_aislada):
    # Sin la entrada en gastos_ya_pagados_manual, la app NO adivina nada: Egreso normal.
    colector = ColectorDeExcepciones()
    filas = [fila_banamex()]
    config = _config({})

    aplicar_reglas(filas, config, colector, empresa_rfc=EMPRESA, tipo_operacion="egresos")

    assert filas[0]["tipo_poliza"] == "Egreso"
    assert filas[0]["cuenta_contrapartida"] == BANCO
    assert not any(e.codigo == "REEXPEDICION_DE_GASTO_PAGADO" for e in colector.todas())


def test_periodo_original_no_anterior_no_aplica_la_regla(carpeta_aislada):
    # Defensa: si el periodo confirmado NO es anterior al lote, no se reclasifica a ciegas.
    colector = ColectorDeExcepciones()
    filas = [fila_banamex(fecha="2026-11-26T10:00:00")]
    config = _config({"286223E7": "2026-11"})   # mismo periodo del lote, no "anterior"

    aplicar_reglas(filas, config, colector, empresa_rfc=EMPRESA, tipo_operacion="egresos")

    assert filas[0]["tipo_poliza"] == "Egreso"
    assert filas[0]["cuenta_contrapartida"] == BANCO


def test_sin_relacion_04_no_aplica_aunque_este_confirmado(carpeta_aislada):
    # Defensa: sin CfdiRelacionados TipoRelacion 04, no se fuerza Diario aunque
    # el UUID este (por error) en la lista manual.
    colector = ColectorDeExcepciones()
    filas = [fila_banamex(uuids_sustituidos_04=[])]
    config = _config({"286223E7": "2026-08"})

    aplicar_reglas(filas, config, colector, empresa_rfc=EMPRESA, tipo_operacion="egresos")

    assert filas[0]["tipo_poliza"] == "Egreso"
    assert filas[0]["cuenta_contrapartida"] == BANCO
