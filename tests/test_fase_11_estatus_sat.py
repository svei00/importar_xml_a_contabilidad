"""
Pruebas de la Fase 11: consulta real al SAT (POST SOAP, no GET), cancelados
manuales, aviso agregado para Desconocido y columnas nuevas en BASE.

Sin red: todo lo que toca sat_validator.requests.post se mockea.
"""
import os
import sys

import pandas as pd
import pytest

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

import datos.db as db
import datos.sat_validator as sv
from contabilidad.excepciones import ColectorDeExcepciones
from contabilidad.reglas_contables import aplicar_reglas
from contabilidad.resumen_corrida import desglose_corrida

EMPRESA = "EEA251205CR8"
UUID_CANCELADO_MANUAL = "1738BBA3-CCCF-402D-AC23-DC6F02A3615F"


@pytest.fixture(autouse=True)
def _cache_limpia():
    sv.limpiar_cache()
    yield
    sv.limpiar_cache()


# --- Armado del request SOAP ------------------------------------------------
def test_expresion_impresa_formato():
    expr = sv._expresion_impresa("abc-123", "A&B010101XXX", "RRR010101XXX", 2205.2)
    assert "tt=0000000002205.200000" in expr
    assert "re=A&amp;B010101XXX" in expr
    assert "id=abc-123" in expr


def test_usa_post_soap_con_soapaction(monkeypatch):
    llamadas = []

    class FakeResp:
        text = "<a:Estado>Vigente</a:Estado>"

    def fake_post(url, data=None, headers=None, timeout=None):
        llamadas.append((url, data, headers, timeout))
        return FakeResp()

    monkeypatch.setattr(sv.requests, "post", fake_post)
    resultado = sv.validar_detalle("u1", "EMI010101AAA", "REC010101AAA", 100.0)

    assert resultado["estado"] == sv.VIGENTE
    assert len(llamadas) == 1
    url, data, headers, timeout = llamadas[0]
    assert url == sv.URL
    assert headers["SOAPAction"] == sv.SOAP_ACTION
    assert b"Consulta" in data and b"expresionImpresa" in data


# --- Interpretar la respuesta ------------------------------------------------
def test_parsea_vigente_cancelado_no_encontrado():
    assert sv._parsear_estado("<a:Estado>Vigente</a:Estado>") == sv.VIGENTE
    assert sv._parsear_estado("<a:Estado>Cancelado</a:Estado>") == sv.CANCELADO
    assert sv._parsear_estado("<a:Estado>No Encontrado</a:Estado>") == sv.NO_ENCONTRADO


def test_respuesta_ilegible_o_excepcion_da_desconocido(monkeypatch):
    assert sv._parsear_estado("<basura/>") == sv.DESCONOCIDO
    assert sv._parsear_estado("") == sv.DESCONOCIDO

    def fake_post_que_truena(*a, **k):
        raise Exception("sin red")

    monkeypatch.setattr(sv.requests, "post", fake_post_que_truena)
    monkeypatch.setattr(sv.time, "sleep", lambda *a: None)
    resultado = sv.validar_detalle("u2", "A", "B", 1.0)
    assert resultado["estado"] == sv.DESCONOCIDO
    assert resultado["motivo"]


# --- Cancelados manuales (main.determinar_estados_sat) ----------------------
def test_cancelados_manual_gana_sin_consultar(monkeypatch):
    import main
    llamadas = []
    monkeypatch.setattr(main, "validar", lambda *a: (llamadas.append(1), "VIGENTE")[1])
    rows = [{"uuid": UUID_CANCELADO_MANUAL.lower(), "rfc_emisor": "X", "rfc_receptor": "Y", "total": 5000.0}]
    config_empresa = {"cancelados_manual": [UUID_CANCELADO_MANUAL]}

    resultados = main.determinar_estados_sat(rows, config_empresa)

    detalle = resultados[UUID_CANCELADO_MANUAL]
    assert detalle["estado"] == "CANCELADO"
    assert detalle["origen"] == "manual"
    assert llamadas == []   # no se consulto al SAT


def test_sin_cancelados_manual_si_consulta_al_sat(monkeypatch):
    import main
    llamadas = []
    monkeypatch.setattr(main, "validar", lambda *a: (llamadas.append(1), "VIGENTE")[1])
    rows = [{"uuid": "otro-uuid", "rfc_emisor": "X", "rfc_receptor": "Y", "total": 1.0}]

    resultados = main.determinar_estados_sat(rows, {"cancelados_manual": [UUID_CANCELADO_MANUAL]})

    assert resultados["OTRO-UUID"]["origen"] == "sat"
    assert len(llamadas) == 1


# --- Cancelado excluido de polizas/DIOT y visible en EXCEPCIONES -----------
def test_cancelado_excluido_de_polizas_y_diot_y_listado_en_excepciones():
    colector = ColectorDeExcepciones()
    filas = [
        {"uuid": "c1", "tipo": "I", "fecha": "2026-10-05T00:00:00", "estado_sat": "CANCELADO",
         "folio": "F1", "nombre_receptor": "ECA", "total": 100.0},
        {"uuid": "c2", "tipo": "I", "fecha": "2026-10-05T00:00:00", "estado_sat": "VIGENTE", "total": 100.0},
    ]
    aplicar_reglas(filas, {}, colector)
    assert filas[0]["omitir"] is True and filas[0]["motivo_omision"] == "cancelado"
    assert filas[1]["omitir"] is False
    assert "CANCELADO" in [e.codigo for e in colector.todas()]


# --- Desconocido: una sola advertencia agregada -----------------------------
def test_desconocido_una_sola_advertencia_agregada():
    # Mezclado con un CFDI vigente: NO son todos, asi que solo sale el aviso del conteo.
    colector = ColectorDeExcepciones()
    filas = [{"uuid": f"u{i}", "tipo": "I", "fecha": "2026-10-01T00:00:00", "estado_sat": "DESCONOCIDO",
             "total": 100.0} for i in range(7)]
    filas.append({"uuid": "v1", "tipo": "I", "fecha": "2026-10-01T00:00:00", "estado_sat": "VIGENTE",
                  "total": 100.0})
    aplicar_reglas(filas, {}, colector)
    de_desconocido = [e for e in colector.todas() if e.codigo == "ESTATUS_SAT_DESCONOCIDO"]
    assert len(de_desconocido) == 1
    assert "7 CFDI" in de_desconocido[0].mensaje
    assert all(not f["omitir"] for f in filas)   # se contabilizan igual


def test_todos_desconocidos_agrega_aviso_de_sin_red():
    colector = ColectorDeExcepciones()
    filas = [{"uuid": f"u{i}", "tipo": "I", "fecha": "2026-10-01T00:00:00", "estado_sat": "DESCONOCIDO",
             "total": 100.0} for i in range(18)]
    aplicar_reglas(filas, {}, colector)
    mensajes = [e.mensaje for e in colector.todas() if e.codigo == "ESTATUS_SAT_DESCONOCIDO"]
    assert len(mensajes) == 2
    assert any("ningun CFDI fue verificado" in m for m in mensajes)


def test_resumen_log_cuenta_cancelados():
    filas = ([{"omitir": True, "motivo_omision": "cancelado", "tipo": "I"} for _ in range(2)]
             + [{"omitir": False, "tipo": "I"}])
    desglose = desglose_corrida(filas)
    assert desglose["cancelados"] == 2


# --- Hoja BASE con las columnas nuevas ---------------------------------------
@pytest.fixture
def carpeta_export(tmp_path, monkeypatch):
    import contabilidad.export as export
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(export, "cargar_catalogo", lambda: None)
    (tmp_path / "settings.json").write_text('{"cuentas_default": {"bancos": "10201001"}}', encoding="utf-8")
    return export


def _cfdi_con_estatus(uuid, estado, cuenta="60350000", fecha="2026-10-05T10:00:00"):
    return {"uuid": uuid, "tipo": "I", "metodo_pago": "PUE", "concepto": "Servicio", "referencia": "F1",
            "rfc_emisor": "AAA010101AAA", "nombre_emisor": "Proveedor", "rfc_receptor": EMPRESA,
            "nombre_receptor": "ECA", "fecha": fecha, "cuenta": cuenta, "total": 116.0, "iva_16": 16.0,
            "iva_8": 0.0, "ret_isr": 0.0, "ret_iva": 0.0, "ieps": 0.0, "subtotal": 100.0,
            "departamento": "General", "estado_sat": estado, "fecha_consulta_sat": "2026-12-08 10:00"}


def test_base_tiene_columnas_estado_sat_y_fecha_consulta_sat(tmp_path, carpeta_export):
    export = carpeta_export
    df = pd.DataFrame([_cfdi_con_estatus("u1", "VIGENTE"), _cfdi_con_estatus("u2", "CANCELADO")])
    colector = ColectorDeExcepciones()

    ruta, _txt = export.exportar(df, None, str(tmp_path), "Polizas_EGRESOS_EEA251205CR8_2026_10.xlsx",
                                 {"total": 2}, colector)
    base = pd.read_excel(ruta, sheet_name="BASE")
    columnas = list(base.columns)
    assert "estado_sat" in columnas and "fecha_consulta_sat" in columnas
    assert columnas.index("estado_sat") == columnas.index("uuid") + 1
    assert set(base["estado_sat"]) == {"Vigente", "Cancelado"}


def test_fila_cancelado_se_pinta_de_rojo_en_base(tmp_path, carpeta_export):
    export = carpeta_export
    df = pd.DataFrame([_cfdi_con_estatus("u1", "VIGENTE"), _cfdi_con_estatus("u2", "CANCELADO")])
    colector = ColectorDeExcepciones()

    ruta, _txt = export.exportar(df, None, str(tmp_path), "Polizas_EGRESOS_EEA251205CR8_2026_10.xlsx",
                                 {"total": 2}, colector)
    import openpyxl
    wb = openpyxl.load_workbook(ruta)
    hoja = wb["BASE"]
    encabezados = [c.value for c in hoja[1]]
    col_estado = encabezados.index("estado_sat") + 1
    fila_vigente = next(f for f in range(2, hoja.max_row + 1) if hoja.cell(f, col_estado).value == "Vigente")
    fila_cancelado = next(f for f in range(2, hoja.max_row + 1) if hoja.cell(f, col_estado).value == "Cancelado")
    assert hoja.cell(fila_cancelado, 1).fill.start_color.rgb in ("00FFC7CE", "FFFFC7CE", "FFC7CE")
    assert hoja.cell(fila_vigente, 1).fill.start_color.rgb not in ("00FFC7CE", "FFFFC7CE", "FFC7CE")


# --- Regresion: nomina cancelada manualmente (caso de octubre 2026) --------
def test_regresion_nomina_cancelada_manual_no_genera_poliza(tmp_path, monkeypatch):
    import main
    monkeypatch.chdir(tmp_path)
    db.init_db(EMPRESA)
    monkeypatch.setattr(main, "validar", lambda *a: "VIGENTE")   # el SAT no debe ni llamarse

    rows = [{"uuid": UUID_CANCELADO_MANUAL, "tipo": "N", "fecha": "2026-10-20T00:00:00",
             "rfc_emisor": EMPRESA, "rfc_receptor": "XAXX010101000", "total": 5000.0,
             "concepto": "Nomina semana 39", "nombre_emisor": "ECA", "nombre_receptor": "Lucero Olmos",
             "cp": "45000", "subtotal": 5000.0, "iva_16": 0.0}]
    config_empresa = {"cancelados_manual": [UUID_CANCELADO_MANUAL]}
    log_data = {"nominas": 0, "pagos": 0, "cancelados": 0}

    enriched = main.clasificar_y_validar_filas(rows, "egresos", EMPRESA, None, {}, log_data,
                                                config_empresa=config_empresa)
    assert enriched[0]["estado_sat"] == "CANCELADO"
    assert enriched[0]["origen_estatus"] == "manual"
    assert log_data["cancelados"] == 1

    colector = ColectorDeExcepciones()
    aplicar_reglas(enriched, config_empresa, colector)
    assert enriched[0]["omitir"] is True and enriched[0]["motivo_omision"] == "cancelado"
    assert "CANCELADO" in [e.codigo for e in colector.todas()]
