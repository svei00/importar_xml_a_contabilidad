"""
Pruebas de la Fase 10: origen del pago (forma 99 nunca asume banco), rutas
absolutas en el log y hoja EXCEPCIONES para cuentas PENDIENTE sin excepcion.
"""
import os
import sys

import pandas as pd
import pytest

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

from contabilidad.excepciones import ColectorDeExcepciones, BLOQUEANTE, INFORMATIVA
from contabilidad.formas_de_pago import decidir_contrapartida, CUENTA_PENDIENTE

UUID_A = "11111111-1111-1111-1111-111111111111"
BANCO = "10201001"
FORMAS_EEA = {"04": {"cuenta": "20501002", "tipo_poliza": "Diario"}}


def rep(forma="99"):
    import json
    pagos = [{"fecha_pago": "2026-08-10T10:00:00", "forma_pago": forma, "monto": 575.0,
              "parcialidad": 1, "imp_saldo_insoluto": 0.0, "moneda": "MXN"}]
    return {"uuid": UUID_A, "tipo": "P", "total": 575.0, "pagos_json": json.dumps(pagos)}


# --- Origen del pago (forma 99) --------------------------------------------
def test_forma_99_deja_contrapartida_pendiente_con_excepcion_bloqueante():
    fila, colector = rep(forma="99"), ColectorDeExcepciones()
    decidir_contrapartida(fila, FORMAS_EEA, BANCO, colector)
    assert fila["cuenta_contrapartida"] == CUENTA_PENDIENTE
    assert fila["cuenta_contrapartida"] != BANCO
    codigos = [(e.codigo, e.severidad) for e in colector.todas()]
    assert codigos == [("ORIGEN_DEL_PAGO_SIN_VERIFICAR", BLOQUEANTE)]


def test_forma_99_se_rechaza_aunque_la_empresa_la_configure():
    # Decision de Svei: ni configurando "99" en la empresa se le puede asumir banco.
    fila, colector = rep(forma="99"), ColectorDeExcepciones()
    decidir_contrapartida(fila, {"99": {"cuenta": BANCO, "tipo_poliza": "Egreso"}}, BANCO, colector)
    assert fila["cuenta_contrapartida"] == CUENTA_PENDIENTE
    assert [e.codigo for e in colector.todas()] == ["ORIGEN_DEL_PAGO_SIN_VERIFICAR"]


def test_pago_sin_movimiento_bancario_no_asigna_banco():
    # Cualquier forma sin mapeo (no solo 99) tampoco asume banco.
    fila, colector = rep(forma="01"), ColectorDeExcepciones()
    decidir_contrapartida(fila, FORMAS_EEA, BANCO, colector)
    assert fila["cuenta_contrapartida"] == CUENTA_PENDIENTE
    assert [e.codigo for e in colector.todas()] == ["FORMA_PAGO_SIN_MAPEO"]


# --- Rutas de salida y hoja EXCEPCIONES -------------------------------------
def _cfdi(uuid, cuenta, fecha="2026-08-06T10:00:00"):
    return {"uuid": uuid, "tipo": "I", "metodo_pago": "PUE", "concepto": "Servicio", "referencia": "F1",
            "rfc_emisor": "AAA010101AAA", "nombre_emisor": "Proveedor", "rfc_receptor": "EEA251205CR8",
            "nombre_receptor": "ECA", "fecha": fecha, "cuenta": cuenta, "total": 116.0, "iva_16": 16.0,
            "iva_8": 0.0, "ret_isr": 0.0, "ret_iva": 0.0, "ieps": 0.0, "subtotal": 100.0,
            "departamento": "General", "estado_sat": "VIGENTE"}


@pytest.fixture
def carpeta_export(tmp_path, monkeypatch):
    import contabilidad.export as export
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(export, "cargar_catalogo", lambda: None)
    (tmp_path / "settings.json").write_text('{"cuentas_default": {"bancos": "10201001"}}', encoding="utf-8")
    return export


def test_cuenta_pendiente_sin_excepcion_agrega_cuenta_sin_asignar(tmp_path, carpeta_export):
    export = carpeta_export
    df = pd.DataFrame([_cfdi(UUID_A, "PENDIENTE")])
    colector = ColectorDeExcepciones()
    assert colector.cuantas() == 0   # a proposito: nadie anoto nada todavia

    export.exportar(df, None, str(tmp_path), "Polizas_EGRESOS_EEA251205CR8_2026_08.xlsx",
                    {"total": 1}, colector)

    codigos = [e.codigo for e in colector.por_uuid(UUID_A)]
    assert "CUENTA_SIN_ASIGNAR" in codigos


def test_exportar_escribe_hoja_excepciones_con_cuenta_pendiente(tmp_path, carpeta_export):
    export = carpeta_export
    df = pd.DataFrame([_cfdi(UUID_A, "PENDIENTE")])
    colector = ColectorDeExcepciones()

    ruta, _txt = export.exportar(df, None, str(tmp_path), "Polizas_EGRESOS_EEA251205CR8_2026_08.xlsx",
                                 {"total": 1}, colector)
    hojas = pd.ExcelFile(ruta)
    assert "EXCEPCIONES" in hojas.sheet_names
    excepciones_df = pd.read_excel(hojas, "EXCEPCIONES")
    assert "CUENTA_SIN_ASIGNAR" in set(excepciones_df["Codigo"])


def test_las_rutas_impresas_son_absolutas(tmp_path, carpeta_export, capsys):
    export = carpeta_export
    df = pd.DataFrame([_cfdi(UUID_A, "60350000")])
    colector = ColectorDeExcepciones()

    export.exportar(df, None, str(tmp_path), "Polizas_EGRESOS_EEA251205CR8_2026_08.xlsx",
                    {"total": 1}, colector)
    salida = capsys.readouterr().out
    assert os.path.abspath(str(tmp_path)) in salida   # la ruta absoluta del Excel aparece en el log
    assert str(tmp_path) in salida and ".xlsx" in salida


def test_exportar_txt_sat_imprime_ruta_absoluta(tmp_path, monkeypatch, capsys):
    import contabilidad.diot as diot
    monkeypatch.chdir(tmp_path)
    df_diot = pd.DataFrame([{"RFC": "AAA010101AAA", "Base16": 100, "IVA_Acred16": 16, "DDB16": 0,
                            "Base8": 0, "IVA_Acred8": 0, "RetIVA": 0, "BaseExento": 0, "Base0": 0,
                            "TipoOperacion": "85"}])
    diot.exportar_txt_sat(df_diot, "08", "2026", "Normal", str(tmp_path))
    salida = capsys.readouterr().out
    assert str(tmp_path) in salida and os.path.isabs(str(tmp_path))


# --- output_path inexistente ------------------------------------------------
def test_output_path_inexistente_avisa_que_usa_app_dir(tmp_path):
    import main
    colector = ColectorDeExcepciones()
    carpeta_borrada = str(tmp_path / "no_existe")
    app_dir = str(tmp_path)

    resultado = main.resolver_output_dir(carpeta_borrada, app_dir, colector)

    assert resultado == app_dir
    assert [e.codigo for e in colector.todas()] == ["OUTPUT_PATH_INEXISTENTE"]
    assert colector.todas()[0].severidad == INFORMATIVA


def test_output_path_valido_no_avisa_nada():
    import main
    colector = ColectorDeExcepciones()
    resultado = main.resolver_output_dir(RAIZ_REPO, "no_importa", colector)
    assert resultado == RAIZ_REPO
    assert colector.cuantas() == 0


def test_output_path_vacio_usa_app_dir_sin_avisar():
    import main
    colector = ColectorDeExcepciones()
    resultado = main.resolver_output_dir("", "/app/dir", colector)
    assert resultado == "/app/dir"
    assert colector.cuantas() == 0
