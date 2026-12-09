"""
Pruebas de la Fase 8: DIOT agrupada solo por RFC, tipo de operacion por
config de empresa, exclusion silenciosa de contribuciones de gobierno,
redondeo Art. 20 CFF + invariante del SAT, y TXT en CRLF con 54 campos.

diot-2025-script (otro repo) es la fuente de verdad de estas reglas; aqui
solo se prueba que el puerto a este repo (que lee XML, no Excel) se
comporta igual.
"""
import json
import os
import sys

import pandas as pd
import pytest

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

import contabilidad.diot as diot
from contabilidad.diot import generar_diot, exportar_txt_sat
from contabilidad.diot_redondeo import redondear_cff, base_minima_para_iva

EMPRESA = "EEA251205CR8"


def fila(tipo="I", rfc="AAA010101AAA", nombre="Proveedor de prueba", metodo_pago="PUE",
         iva_16=0.0, iva_8=0.0, base_16=0.0, base_8=0.0, base_exento=0.0, base_tasa0=0.0,
         ret_iva=0.0, ret_iva_rep=0.0, cp="45000", total=0.0, pagos_json="[]"):
    return {
        "tipo": tipo, "metodo_pago": metodo_pago,
        "rfc_emisor": rfc, "nombre_emisor": nombre, "cp": cp,
        "iva_16": iva_16, "iva_8": iva_8, "base_16": base_16, "base_8": base_8,
        "base_exento": base_exento, "base_tasa0": base_tasa0,
        "ret_iva": ret_iva, "ret_iva_rep": ret_iva_rep,
        "total": total, "pagos_json": pagos_json,
    }


def _config(tipo_operacion=None, rfcs_excluidos=None):
    """Sustituye obtener_config_empresa para no depender de settings.json real."""
    return {
        "diot_tipo_operacion": tipo_operacion or {},
        "diot_rfcs_excluidos": rfcs_excluidos if rfcs_excluidos is not None else
            ["IMS421231I45", "INF7205011ZA", "SPC130227L99", "SAT970701NN3"],
    }


def _patch_config(monkeypatch, **kwargs):
    monkeypatch.setattr(diot, "obtener_config_empresa", lambda rfc: _config(**kwargs))


def _campos_de(ruta):
    with open(ruta, "rb") as f:
        contenido = f.read()
    lineas = contenido.split(b"\r\n")
    return [linea.decode("utf-8").split("|") for linea in lineas if linea]


# --- Caso TOGE (Eduardo Torres): REP 8% en campos 8 y 18 --------------------
def test_rep_8_por_ciento_sale_en_campos_8_y_18(tmp_path, monkeypatch):
    _patch_config(monkeypatch, tipo_operacion={"TOGE780305LJ4": "85"})
    df = pd.DataFrame([fila(tipo="P", rfc="TOGE780305LJ4", iva_8=882.40, base_8=11030.0,
                            total=11912.40)])
    diot_df = generar_diot(df, EMPRESA)
    ruta = exportar_txt_sat(diot_df, "10", 2026, "N", str(tmp_path))
    campos = _campos_de(ruta)[0]
    assert campos[7] == "11030"    # campo 8
    assert campos[17] == "882"     # campo 18


# --- Tipo de operacion por RFC ----------------------------------------------
def test_tipo_operacion_sale_del_mapa_por_rfc(tmp_path, monkeypatch):
    _patch_config(monkeypatch, tipo_operacion={
        "AAA010101AAA": "06", "BBB010101BBB": "02",
    })
    df = pd.DataFrame([
        fila(rfc="AAA010101AAA", iva_16=160, base_16=1000),
        fila(rfc="BBB010101BBB", iva_16=160, base_16=1000),
        fila(rfc="CCC010101CCC", iva_16=160, base_16=1000),  # sin mapa -> 85
    ])
    diot_df = generar_diot(df, EMPRESA)
    tipos = dict(zip(diot_df["RFC"], diot_df["TipoOperacion"]))
    assert tipos["AAA010101AAA"] == "06"
    assert tipos["BBB010101BBB"] == "02"
    assert tipos["CCC010101CCC"] == "85"


# --- Un solo renglon por RFC, aunque tenga factura y REP --------------------
def test_un_rfc_con_factura_y_rep_da_un_solo_renglon(monkeypatch):
    _patch_config(monkeypatch)
    df = pd.DataFrame([
        fila(tipo="I", rfc="TOGE780305LJ4", iva_16=100, base_16=625),
        fila(tipo="P", rfc="TOGE780305LJ4", iva_8=50, base_8=625),
    ])
    diot_df = generar_diot(df, EMPRESA)
    assert len(diot_df) == 1
    fila_unica = diot_df.iloc[0]
    assert fila_unica["IVA_Acred16"] == 100
    assert fila_unica["IVA_Acred8"] == 50


# --- Exentos y tasa 0 --------------------------------------------------------
def test_exento_va_al_campo_50_y_tasa_cero_al_51(tmp_path, monkeypatch):
    _patch_config(monkeypatch)
    df = pd.DataFrame([fila(base_exento=200, base_tasa0=150)])
    diot_df = generar_diot(df, EMPRESA)
    ruta = exportar_txt_sat(diot_df, "11", 2026, "N", str(tmp_path))
    campos = _campos_de(ruta)[0]
    assert campos[49] == "200"   # campo 50
    assert campos[50] == "150"   # campo 51


def test_proveedor_solo_exento_no_se_omite(monkeypatch):
    _patch_config(monkeypatch)
    df = pd.DataFrame([fila(rfc="DDD010101DDD", base_exento=100)])
    diot_df = generar_diot(df, EMPRESA)
    assert len(diot_df) == 1
    assert diot_df.iloc[0]["RFC"] == "DDD010101DDD"


# --- Retencion de IVA de REP al campo 48 ------------------------------------
def test_retencion_de_rep_suma_al_campo_48(tmp_path, monkeypatch):
    _patch_config(monkeypatch)
    df = pd.DataFrame([fila(tipo="P", iva_16=160, base_16=1000, ret_iva_rep=50)])
    diot_df = generar_diot(df, EMPRESA)
    ruta = exportar_txt_sat(diot_df, "11", 2026, "N", str(tmp_path))
    campos = _campos_de(ruta)[0]
    assert campos[47] == "50"   # campo 48


# --- Exclusion silenciosa de IMSS/INFONAVIT/SPC -----------------------------
def test_imss_infonavit_y_spc_no_salen_ni_se_avisan(monkeypatch, capsys):
    _patch_config(monkeypatch)
    df = pd.DataFrame([
        fila(rfc="IMS421231I45", nombre="IMSS", iva_16=1),
        fila(rfc="INF7205011ZA", nombre="INFONAVIT", iva_16=1),
        fila(rfc="SPC130227L99", nombre="Hacienda Jalisco", iva_16=1),
        fila(rfc="EEE010101EEE", nombre="Proveedor real", iva_16=160, base_16=1000),
    ])
    diot_df = generar_diot(df, EMPRESA)
    assert set(diot_df["RFC"]) == {"EEE010101EEE"}
    salida = capsys.readouterr().out
    assert "IMS421231I45" not in salida
    assert "INF7205011ZA" not in salida
    assert "SPC130227L99" not in salida


def test_aviso_lista_solo_proveedores_reales(monkeypatch, capsys):
    _patch_config(monkeypatch)
    df = pd.DataFrame([
        fila(rfc="FFF010101FFF", nombre="Proveedor en ceros"),   # queda en 0 -> se avisa
        fila(rfc="IMS421231I45", nombre="IMSS", iva_16=1),       # excluido -> nunca se avisa
    ])
    generar_diot(df, EMPRESA)
    salida = capsys.readouterr().out
    assert "FFF010101FFF" in salida
    assert "IMS421231I45" not in salida


# --- REP en moneda extranjera: se excluye con aviso -------------------------
def test_rep_en_moneda_extranjera_se_excluye_con_aviso(monkeypatch, capsys):
    _patch_config(monkeypatch)
    pago_usd = json.dumps([{"moneda_p": "USD", "monto": 500.0, "documentos": []}])
    df = pd.DataFrame([fila(tipo="P", rfc="GGG010101GGG", iva_16=80, base_16=500,
                            total=500.0, pagos_json=pago_usd)])
    diot_df = generar_diot(df, EMPRESA)
    assert diot_df.empty or "GGG010101GGG" not in set(diot_df["RFC"])
    salida = capsys.readouterr().out
    assert "GGG010101GGG" in salida and "USD" in salida


# --- Redondeo Art. 20 CFF ----------------------------------------------------
def test_redondeo_art_20_cff_050_baja_051_sube():
    assert redondear_cff(10.50) == 10
    assert redondear_cff(10.51) == 11
    assert redondear_cff(10.01) == 10
    assert redondear_cff(10.99) == 11


def test_base_minima_sube_cuando_trunc_del_sat_da_menos_que_el_iva():
    # Caso real de mayo 2026 (ver diot_redondeo.py): base 1254, IVA 201 ->
    # trunc(1254*0.16)=200 < 201 -> el SAT rechaza; la base debe subir a 1257.
    assert base_minima_para_iva(1254, 201, 16) == 1257
    assert base_minima_para_iva(2000, 160, 16) == 2000  # ya cumple, no sube


# --- Formato del archivo: CRLF y 54 campos ----------------------------------
def test_txt_termina_en_crlf_y_trae_54_campos(tmp_path, monkeypatch):
    _patch_config(monkeypatch)
    df = pd.DataFrame([fila(iva_16=160, base_16=1000)])
    diot_df = generar_diot(df, EMPRESA)
    ruta = exportar_txt_sat(diot_df, "11", 2026, "N", str(tmp_path))
    with open(ruta, "rb") as f:
        contenido = f.read()
    assert contenido.endswith(b"\r\n")
    assert b"\n" not in contenido.replace(b"\r\n", b"")
    campos = _campos_de(ruta)[0]
    assert len(campos) == 54
    assert campos[53] == ""   # campo 54 (Manifiesto) vacio
