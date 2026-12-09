"""
Pruebas de la Fase 15: retenciones ISR/IVA de CFDI RECIBIDOS.

Casos reales:
  - Josefina Bejarano (renta de andamios, ClaveProdServ 72141702, RESICO PF
    regimen 626): trae ret_isr (120.75 y 80.50) pero NO trae retencion de
    IVA, que si le corresponde (arrendamiento sin operador, LIVA 1o.-A fr. II).
  - Eduardo Torres (servicio CON operador, ClaveProdServ 72102900, regimen
    612): NO lleva retencion de IVA, y como no es RESICO tampoco se avisa el 1.25%.
"""
import os
import sys

import pytest

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

import datos.db as db
import contabilidad.registro_contable as registro
from contabilidad.excepciones import ColectorDeExcepciones, BLOQUEANTE, INFORMATIVA
from contabilidad.reglas_contables import aplicar_reglas
from contabilidad.retenciones_cfdi import (cuenta_retencion_isr, requiere_retencion_iva, es_resico_pf,
                              resumen_retenciones)

EMPRESA = "EEA251205CR8"
MORAL = "EEA251205CR8"          # receptor persona moral (12 caracteres)
JOSEFINA = "BEXJ850101AB1"      # emisor persona fisica (13), RESICO 626
EDUARDO = "TOGE780305LJ4"       # emisor persona fisica (13), regimen 612


@pytest.fixture
def carpeta_aislada(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db.init_db(EMPRESA)
    registro.crear_tablas(EMPRESA)
    return tmp_path


def factura(uuid, rfc_emisor, nombre_emisor, clave_prod_serv, regimen_fiscal_emisor,
           ret_isr=0.0, ret_iva=0.0, total=575.0, iva_16=79.31, fecha="2026-11-10T10:00:00"):
    return {"uuid": uuid, "tipo": "I", "metodo_pago": "PUE", "fecha": fecha,
            "estado_sat": "VIGENTE", "rfc_emisor": rfc_emisor, "rfc_receptor": MORAL,
            "nombre_emisor": nombre_emisor, "clave_prod_serv": clave_prod_serv,
            "regimen_fiscal_emisor": regimen_fiscal_emisor, "serie": "", "folio": "F1",
            "concepto": "Servicio", "cuenta": "60350000", "total": total, "iva_16": iva_16,
            "iva_8": 0.0, "ret_isr": ret_isr, "ret_iva": ret_iva, "forma_pago": "03"}


def _config():
    return {"cuentas_default": {"bancos": "10201001"}}


# --- retenciones_cfdi.py: funciones puras ----------------------------------
def test_cuenta_retencion_isr_arrendamiento_vs_honorarios():
    assert cuenta_retencion_isr("72141702", {}) == "21603000"
    assert cuenta_retencion_isr("72102900", {}) == "21604000"


def test_requiere_retencion_iva_solo_arrendamiento_persona_moral_fisica():
    assert requiere_retencion_iva(JOSEFINA, MORAL, "72141702") is True
    assert requiere_retencion_iva(EDUARDO, MORAL, "72102900") is False   # con operador, no en la lista
    assert requiere_retencion_iva(JOSEFINA, "AAA010101AAA1", "72141702") is False  # receptor persona fisica


def test_es_resico_pf():
    assert es_resico_pf(JOSEFINA, "626") is True
    assert es_resico_pf(EDUARDO, "612") is False
    assert es_resico_pf("AAA010101AAA", "626") is False   # persona moral (12), no aplica


# --- Caso Josefina: arrendamiento, ISR si, IVA falta (BLOQUEANTE) ----------
def test_arrendamiento_registra_cuenta_de_isr_arrendamiento(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [factura("J1", JOSEFINA, "Josefina Bejarano", "72141702", "626", ret_isr=120.75)]
    aplicar_reglas(filas, _config(), colector, empresa_rfc=EMPRESA, tipo_operacion="egresos")
    assert filas[0]["cuenta_ret_isr"] == "21603000"


def test_arrendamiento_sin_retencion_iva_es_bloqueante(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [factura("J1", JOSEFINA, "Josefina Bejarano", "72141702", "626", ret_isr=120.75, ret_iva=0.0)]
    aplicar_reglas(filas, _config(), colector, empresa_rfc=EMPRESA, tipo_operacion="egresos")
    excs = [e for e in colector.todas() if e.codigo == "RETENCION_IVA_FALTANTE"]
    assert len(excs) == 1 and excs[0].severidad == BLOQUEANTE


def test_arrendamiento_con_retencion_iva_no_avisa_nada(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [factura("J1", JOSEFINA, "Josefina Bejarano", "72141702", "626",
                     ret_isr=120.75, ret_iva=47.59)]
    aplicar_reglas(filas, _config(), colector, empresa_rfc=EMPRESA, tipo_operacion="egresos")
    assert not any(e.codigo == "RETENCION_IVA_FALTANTE" for e in colector.todas())
    assert filas[0]["cuenta_ret_iva"] == "21610000"


# --- Caso Eduardo: servicio con operador, ni IVA ni RESICO se avisan -------
def test_servicio_con_operador_no_avisa_retencion_iva_faltante(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [factura("E1", EDUARDO, "Eduardo Torres", "72102900", "612", ret_isr=0.0, ret_iva=0.0)]
    aplicar_reglas(filas, _config(), colector, empresa_rfc=EMPRESA, tipo_operacion="egresos")
    assert not any(e.codigo == "RETENCION_IVA_FALTANTE" for e in colector.todas())
    assert not any(e.codigo == "RETENCION_ISR_RESICO_FALTANTE" for e in colector.todas())


# --- RESICO sin el 1.25% de ISR: ADVERTENCIA (informativa, no bloquea) -----
def test_resico_sin_isr_avisa_pero_no_bloquea(carpeta_aislada):
    colector = ColectorDeExcepciones()
    filas = [factura("J2", JOSEFINA, "Josefina Bejarano", "72141702", "626",
                     ret_isr=0.0, ret_iva=47.59)]
    aplicar_reglas(filas, _config(), colector, empresa_rfc=EMPRESA, tipo_operacion="egresos")
    excs = [e for e in colector.todas() if e.codigo == "RETENCION_ISR_RESICO_FALTANTE"]
    assert len(excs) == 1 and excs[0].severidad == INFORMATIVA
    assert colector.bloqueantes() == []


# --- Hoja RETENCIONES (resumen por tipo) ------------------------------------
def test_resumen_retenciones_agrupa_por_tipo_y_cuenta():
    filas = [
        {"omitir": False, "ret_isr": 120.75, "cuenta_ret_isr": "21603000", "ret_iva": 0.0},
        {"omitir": False, "ret_isr": 80.50, "cuenta_ret_isr": "21603000", "ret_iva": 0.0},
        {"omitir": False, "ret_isr": 0.0, "ret_iva": 47.59, "cuenta_ret_iva": "21610000"},
        {"omitir": True, "ret_isr": 999.0, "cuenta_ret_isr": "21604000", "ret_iva": 0.0},
    ]
    resumen = resumen_retenciones(filas)
    por_tipo = {f["Tipo"]: f for f in resumen}
    assert por_tipo["Retencion ISR"]["Cuenta"] == "21603000"
    assert por_tipo["Retencion ISR"]["Total"] == pytest.approx(201.25)
    assert por_tipo["Retencion IVA"]["Total"] == pytest.approx(47.59)
    assert len(resumen) == 2   # la fila omitida no cuenta
