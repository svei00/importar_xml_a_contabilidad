"""
Pruebas de la Fase 16: posible factura de INGRESO duplicada. Caso real:
factura 4 (313A3B1A, PUE, 14/11) y factura 5 (54325C35, PPD, 19/11) a
Quanthika por el mismo total $136,827.80; el deposito del 18/11 decia
"PAGO ANTICIPO FACT 20264". Mismo receptor + mismo total + menos de 30 dias
de diferencia -> BLOQUEANTE en ambas hasta que Svei (o el estatus SAT,
Fase 11) diga cual es la correcta.
"""
import os
import sys

import pytest

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

import datos.db as db
import contabilidad.registro_contable as registro
from contabilidad.excepciones import ColectorDeExcepciones, BLOQUEANTE
from contabilidad.reglas_contables import aplicar_reglas

EMPRESA = "EEA251205CR8"
QUANTHIKA = "QUA200101AB1"


@pytest.fixture
def carpeta_aislada(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db.init_db(EMPRESA)
    registro.crear_tablas(EMPRESA)
    return tmp_path


def factura(uuid, metodo, fecha, total=136827.80, rfc_receptor=QUANTHIKA, estado="VIGENTE"):
    return {"uuid": uuid, "tipo": "I", "metodo_pago": metodo, "fecha": fecha,
            "estado_sat": estado, "rfc_receptor": rfc_receptor, "nombre_receptor": "Quanthika",
            "rfc_emisor": "EEA251205CR8", "serie": "", "folio": "F1", "concepto": "Venta",
            "cuenta": "40101000", "total": total, "iva_16": 0.0, "iva_8": 0.0,
            "ret_isr": 0.0, "ret_iva": 0.0}


def test_factura_4_y_5_quanthika_quedan_bloqueantes(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [
        factura("313A3B1A", "PUE", "2026-11-14T13:00:00"),
        factura("54325C35", "PPD", "2026-11-19T10:00:00"),
    ]
    aplicar_reglas(filas, {}, colector, empresa_rfc=EMPRESA, tipo_operacion="ingresos")

    excs = [e for e in colector.todas() if e.codigo == "POSIBLE_INGRESO_DUPLICADO"]
    assert len(excs) == 2
    assert all(e.severidad == BLOQUEANTE for e in excs)
    assert {e.uuid for e in excs} == {"313A3B1A", "54325C35"}


def test_distinto_receptor_no_se_marca(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [
        factura("U1", "PUE", "2026-11-14T13:00:00", rfc_receptor=QUANTHIKA),
        factura("U2", "PPD", "2026-11-19T10:00:00", rfc_receptor="OTRA010101AB1"),
    ]
    aplicar_reglas(filas, {}, colector, empresa_rfc=EMPRESA, tipo_operacion="ingresos")
    assert not any(e.codigo == "POSIBLE_INGRESO_DUPLICADO" for e in colector.todas())


def test_distinto_total_no_se_marca(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [
        factura("U1", "PUE", "2026-11-14T13:00:00", total=136827.80),
        factura("U2", "PPD", "2026-11-19T10:00:00", total=50000.00),
    ]
    aplicar_reglas(filas, {}, colector, empresa_rfc=EMPRESA, tipo_operacion="ingresos")
    assert not any(e.codigo == "POSIBLE_INGRESO_DUPLICADO" for e in colector.todas())


def test_mas_de_30_dias_no_se_marca(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [
        factura("U1", "PUE", "2026-10-01T13:00:00"),
        factura("U2", "PPD", "2026-11-19T10:00:00"),
    ]
    aplicar_reglas(filas, {}, colector, empresa_rfc=EMPRESA, tipo_operacion="ingresos")
    assert not any(e.codigo == "POSIBLE_INGRESO_DUPLICADO" for e in colector.todas())


def test_una_cancelada_por_sat_deja_de_avisar(carpeta_aislada):
    # El estatus SAT (Fase 11) ya dijo cual esta cancelada: esa se omite antes
    # de llegar aqui, asi que la que sobrevive ya no tiene con quien "duplicarse".
    colector = ColectorDeExcepciones()
    filas = [
        factura("313A3B1A", "PUE", "2026-11-14T13:00:00", estado="VIGENTE"),
        factura("54325C35", "PPD", "2026-11-19T10:00:00", estado="CANCELADO"),
    ]
    aplicar_reglas(filas, {}, colector, empresa_rfc=EMPRESA, tipo_operacion="ingresos")
    assert not any(e.codigo == "POSIBLE_INGRESO_DUPLICADO" for e in colector.todas())
