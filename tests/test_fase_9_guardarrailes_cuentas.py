"""
Pruebas de la Fase 9: guardarrailes de la cuenta que propone la IA (pasivo,
activo fijo, umbral de confianza) y cuentas fijas por proveedor que le
ganan a la IA.
"""
import os
import sys

import pandas as pd
import pytest

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

import datos.db as db
import main
from datos.catalogo_contpaqi import validar_cuenta
from contabilidad.guardarraile_ia import (revisar_cuenta_de_ia, CUENTA_PENDIENTE,
                             CUENTA_IA_PASIVO_RECHAZADA, CUENTA_IA_ACTIVO_FIJO_RECHAZADA,
                             CUENTA_IA_POCA_CONFIANZA)
from contabilidad.export import generar_sugerencia

EMPRESA = "EEA251205CR8"
CONFIG_POR_DEFECTO = {
    "ia_umbral_confianza": 0.60,
    "diot_rfcs_excluidos": ["IMS421231I45", "INF7205011ZA", "SPC130227L99", "SAT970701NN3"],
    "rfcs_liquidan_pasivo": {"SPC130227L99": {"concepto_contiene": "isn", "cuenta": "21304000"}},
    "cuotas_patronales": {"rfcs": {"IMS421231I45": {}, "INF7205011ZA": {}}},
}


@pytest.fixture
def carpeta_aislada(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db.init_db(EMPRESA)
    return tmp_path


# --- guardarraile_ia.revisar_cuenta_de_ia (logica pura) ---------------------
def test_ia_pasivo_en_factura_de_proveedor_se_rechaza_y_queda_pendiente():
    cuenta, codigo, _ = revisar_cuenta_de_ia(
        "TME840315KT6", "Servicio de internet", 0, 0, "21101000", 0.95, CONFIG_POR_DEFECTO)
    assert cuenta == CUENTA_PENDIENTE
    assert codigo == CUENTA_IA_PASIVO_RECHAZADA


def test_ia_pasivo_se_acepta_si_rfc_esta_en_cuotas_patronales():
    cuenta, codigo, _ = revisar_cuenta_de_ia(
        "IMS421231I45", "Cuota IMSS", 0, 0, "21101000", 0.95, CONFIG_POR_DEFECTO)
    assert cuenta == "21101000"
    assert codigo is None


def test_isn_de_spc_va_a_21304000_por_regla_de_concepto():
    # No importa lo que haya predicho la IA: la regla de concepto manda.
    cuenta, codigo, _ = revisar_cuenta_de_ia(
        "SPC130227L99", "Pago de ISN noviembre", 0, 0, "21199999", 0.95, CONFIG_POR_DEFECTO)
    assert cuenta == "21304000"
    assert codigo is None


def test_isn_de_spc_sin_concepto_isn_no_aplica_la_regla():
    cuenta, codigo, _ = revisar_cuenta_de_ia(
        "SPC130227L99", "Derechos varios", 0, 0, "21199999", 0.95, CONFIG_POR_DEFECTO)
    assert cuenta == CUENTA_PENDIENTE
    assert codigo == CUENTA_IA_PASIVO_RECHAZADA


def test_ia_activo_fijo_en_cfdi_de_gobierno_sin_iva_se_rechaza():
    cuenta, codigo, _ = revisar_cuenta_de_ia(
        "SAT970701NN3", "Derechos", 0, 0, "15401000", 0.95, CONFIG_POR_DEFECTO)
    assert cuenta == CUENTA_PENDIENTE
    assert codigo == CUENTA_IA_ACTIVO_FIJO_RECHAZADA


def test_ia_activo_fijo_sin_iva_en_proveedor_normal_se_rechaza():
    cuenta, codigo, _ = revisar_cuenta_de_ia(
        "FAI131204TE7", "Compra de equipo", 0, 0, "15401000", 0.95, CONFIG_POR_DEFECTO)
    assert cuenta == CUENTA_PENDIENTE
    assert codigo == CUENTA_IA_ACTIVO_FIJO_RECHAZADA


def test_ia_activo_fijo_con_iva_en_proveedor_normal_se_acepta():
    cuenta, codigo, _ = revisar_cuenta_de_ia(
        "FAI131204TE7", "Compra de camion", 1000, 0, "15401000", 0.95, CONFIG_POR_DEFECTO)
    assert cuenta == "15401000"
    assert codigo is None


def test_probabilidad_bajo_umbral_deja_pendiente_y_no_gastos_generales():
    cuenta, codigo, _ = revisar_cuenta_de_ia(
        "AAA010101AAA", "Servicio", 0, 0, "60040001", 0.40, CONFIG_POR_DEFECTO)
    assert cuenta == CUENTA_PENDIENTE
    assert codigo == CUENTA_IA_POCA_CONFIANZA


def test_cuenta_normal_con_buena_confianza_se_acepta():
    cuenta, codigo, _ = revisar_cuenta_de_ia(
        "AAA010101AAA", "Servicio", 0, 0, "60040001", 0.95, CONFIG_POR_DEFECTO)
    assert cuenta == "60040001"
    assert codigo is None


# --- Integracion con main.clasificar_y_validar_filas ------------------------
def _fila(rfc="AAA010101AAA", concepto="Servicio", iva_16=0.0, iva_8=0.0):
    return {"uuid": "u1", "tipo": "I", "rfc_emisor": rfc, "rfc_receptor": EMPRESA,
            "total": 100.0, "concepto": concepto, "nombre_emisor": "Proveedor",
            "cp": "45000", "fecha": "2026-11-10T00:00:00", "nombre_receptor": "ECA",
            "subtotal": 100.0, "iva_16": iva_16, "iva_8": iva_8}


def test_cuenta_fija_por_rfc_le_gana_a_la_ia(carpeta_aislada, monkeypatch):
    llamadas_ia = []
    monkeypatch.setattr(main, "validar", lambda *a: "VIGENTE")
    monkeypatch.setattr(main, "predict", lambda *a: (llamadas_ia.append(1), ("21101000", 0.95))[1])
    log = {"nominas": 0, "pagos": 0, "cancelados": 0}
    filas = main.clasificar_y_validar_filas(
        [_fila(rfc="TME840315KT6")], "egresos", EMPRESA, None, {}, log,
        cuentas_gasto_fijas={"TME840315KT6": "60350000"}, config_empresa=CONFIG_POR_DEFECTO)
    assert filas[0]["cuenta"] == "60350000"
    assert llamadas_ia == []   # la IA ni se consulta: la cuenta fija ya gano


def test_probabilidad_baja_en_main_no_cae_en_gastos_generales(carpeta_aislada, monkeypatch):
    monkeypatch.setattr(main, "validar", lambda *a: "VIGENTE")
    monkeypatch.setattr(main, "predict", lambda *a: ("60040001", 0.30))
    log = {"nominas": 0, "pagos": 0, "cancelados": 0}
    cuentas_def = {"gastos_generales": "60000000"}
    filas = main.clasificar_y_validar_filas(
        [_fila()], "egresos", EMPRESA, None, cuentas_def, log,
        config_empresa=CONFIG_POR_DEFECTO)
    assert filas[0]["cuenta"] == "PENDIENTE"
    assert filas[0]["cuenta"] != "60000000"


def test_main_registra_excepcion_bloqueante_cuando_rechaza_pasivo(carpeta_aislada, monkeypatch):
    from contabilidad.excepciones import ColectorDeExcepciones, BLOQUEANTE
    monkeypatch.setattr(main, "validar", lambda *a: "VIGENTE")
    monkeypatch.setattr(main, "predict", lambda *a: ("21101000", 0.95))
    log = {"nominas": 0, "pagos": 0, "cancelados": 0}
    colector = ColectorDeExcepciones()
    filas = main.clasificar_y_validar_filas(
        [_fila()], "egresos", EMPRESA, None, {}, log,
        config_empresa=CONFIG_POR_DEFECTO, colector=colector)
    assert filas[0]["cuenta"] == "PENDIENTE"
    codigos = [e.codigo for e in colector.todas()]
    assert "CUENTA_IA_PASIVO_RECHAZADA" in codigos
    assert colector.bloqueantes()


# --- Sugerencia muestra la probabilidad -------------------------------------
def test_sugerencia_muestra_la_probabilidad():
    assert generar_sugerencia({"cuenta": "60350000", "ia_prob": 0.82}, None) == "🧠 IA 0.82"


def test_sugerencia_sin_probabilidad_sigue_igual():
    assert generar_sugerencia({"cuenta": "60350000"}, None) == "🧠 IA"


# --- Cuenta fija inexistente en el catalogo no se guarda --------------------
def test_cuenta_fija_inexistente_en_catalogo_no_se_guarda():
    catalogo = {"60350000": {"cuenta_mayor": "", "agrupador": "603.50"}}
    rechazo = validar_cuenta("99999999", catalogo, set(), [])
    assert rechazo is not None   # no existe en el catalogo: no se debe sembrar


# --- No se aprenden cuentas de pasivo (prefijo 2) ---------------------------
def test_no_se_aprenden_cuentas_de_pasivo(carpeta_aislada, monkeypatch):
    rfc = "AAA010101AAA"
    db.init_db(rfc)
    excel_path = carpeta_aislada / f"Polizas_EGRESOS_{rfc}_2026_11.xlsx"
    df = pd.DataFrame([
        # Poliza 1: SOLO una cuenta de pasivo -> no debe aprenderse nada de ella.
        {"Numero": 1, "Tipo": "EGRESOS", "Fecha": "2026-11-10", "Cuenta": "21101000",
         "Referencia": "X", "Debe": 100.0, "Haber": 0.0, "Concepto": "Cuota IMSS", "UUID": "u-pasivo"},
        # Poliza 2: cuenta de gasto normal -> SI debe aprenderse.
        {"Numero": 2, "Tipo": "EGRESOS", "Fecha": "2026-11-11", "Cuenta": "60350000",
         "Referencia": "Y", "Debe": 50.0, "Haber": 0.0, "Concepto": "Telefono", "UUID": "u-bueno"},
    ])
    with pd.ExcelWriter(excel_path) as writer:
        df.to_excel(writer, sheet_name="POLIZAS_CONTPAQI", index=False)

    monkeypatch.setattr(main, "filedialog", type("F", (), {"askopenfilename": staticmethod(lambda **k: str(excel_path))}))
    monkeypatch.setattr(main.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(main, "train", lambda *a, **k: None)

    main.learn_from_excel_ui()

    conn = db.get_conn(rfc)
    etiquetas = dict(conn.execute("SELECT uuid, cuenta FROM etiquetas").fetchall())
    conn.close()
    assert "u-pasivo" not in etiquetas
    assert etiquetas.get("u-bueno") == "60350000"
