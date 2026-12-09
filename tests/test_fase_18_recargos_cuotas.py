"""
Pruebas de la Fase 18: pago de cuotas SIPARE con recargos.

Noviembre real: IMSS 4,962.22 contra provision 2,088.12 + 2,734.20 + 39.25
(= 4,861.57, repartida en 3 cuentas de pasivo) e INFONAVIT 1,535.23 contra
1,504.10 (una sola cuenta). La diferencia (100.65 y 31.13) son recargos y
actualizacion (pago 19/11, vencia 17/11): si el concepto dice "Recargos", esa
diferencia va a la cuenta de gasto 60359000, NO a PENDIENTE.
"""
import os
import sys

import pytest
from openpyxl import Workbook

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

from contabilidad.excepciones import ColectorDeExcepciones
from datos.balanza_contpaqi import leer_balanza
from contabilidad.cuotas_patronales import aplicar_regla_de_cuotas

CUOTAS_IMSS_MULTI_INFONAVIT = {
    "sin_balanza": "gasto_directo",
    "rfcs": {
        "IMS421231I45": {"cuenta_pasivo": ["21101000", "21102000", "21611000"],
                         "cuenta_gasto": "60326000"},
        "INF7205011ZA": {"cuenta_pasivo": "21103000", "cuenta_gasto": "60327000"},
    },
}


def crear_balanza(tmp_path, filas):
    libro = Workbook()
    hoja = libro.active
    hoja.append(["CONTPAQ i", None, None, "Empresa de prueba", None, None, None, "Hoja: 1"])
    hoja.append(["Balanza de comprobación al 31/Oct/2026", None, None, None, None, None, None, "Fecha: 08/Nov/2026"])
    for _ in range(5):
        hoja.append([None] * 8)
    for cuenta, deudor, acreedor in filas:
        hoja.append([cuenta, "Nombre", None, None, 0, 0, deudor, acreedor])
    hoja.append([None] * 8)
    hoja.append([None, "Sumas Iguales:", 1, None, 0, 0, 1, None])
    ruta = tmp_path / "balanza.xlsx"
    libro.save(ruta)
    return leer_balanza(str(ruta))


def fila_pago(uuid, total, concepto, rfc, fecha="2026-11-19"):
    return {"uuid": uuid, "tipo": "I", "metodo_pago": "PUE", "rfc_emisor": rfc, "total": total,
            "concepto": concepto, "fecha_poliza": fecha, "fecha": fecha + "T10:00:00",
            "cuenta": "60000000", "omitir": False}


def test_imss_con_recargo_reparte_3_pasivos_y_manda_diferencia_a_gasto(tmp_path):
    balanza = crear_balanza(tmp_path, [
        ("211-01-000", None, 2088.12),
        ("211-02-000", None, 2734.20),
        ("216-11-000", None, 39.25),
    ])
    filas = [fila_pago("IMSS-NOV", 4962.22, "Pago de cuotas IMSS con recargos y actualizacion",
                      "IMS421231I45")]
    colector = ColectorDeExcepciones()
    aplicar_regla_de_cuotas(filas, {"cuotas_patronales": CUOTAS_IMSS_MULTI_INFONAVIT}, balanza, colector)

    assert [e.codigo for e in colector.todas()] == ["RECARGO_CUOTA_PATRONAL"]
    assert colector.todas()[0].severidad == "informativa"

    import json
    lineas = json.loads(filas[0]["cuenta_lineas"])
    assert lineas == [
        {"cuenta": "21101000", "importe": 2088.12},
        {"cuenta": "21102000", "importe": 2734.20},
        {"cuenta": "21611000", "importe": 39.25},
        {"cuenta": "60359000", "importe": 100.65},
    ]


def test_infonavit_con_recargo_manda_diferencia_a_gasto(tmp_path):
    balanza = crear_balanza(tmp_path, [("211-03-000", None, 1504.10)])
    filas = [fila_pago("INFONAVIT-NOV", 1535.23, "Pago de aportaciones con recargos",
                      "INF7205011ZA")]
    colector = ColectorDeExcepciones()
    aplicar_regla_de_cuotas(filas, {"cuotas_patronales": CUOTAS_IMSS_MULTI_INFONAVIT}, balanza, colector)

    assert [e.codigo for e in colector.todas()] == ["RECARGO_CUOTA_PATRONAL"]
    import json
    lineas = json.loads(filas[0]["cuenta_lineas"])
    assert lineas == [
        {"cuenta": "21103000", "importe": 1504.10},
        {"cuenta": "60359000", "importe": 31.13},
    ]


def test_sin_concepto_de_recargos_sigue_quedando_pendiente(tmp_path):
    """Si NO dice 'Recargos', el comportamiento de la Fase 5 no cambia: PENDIENTE."""
    balanza = crear_balanza(tmp_path, [("211-03-000", None, 1504.10)])
    filas = [fila_pago("INFONAVIT-SIN-RECARGO", 1535.23, "Pago de aportaciones patronales",
                      "INF7205011ZA")]
    colector = ColectorDeExcepciones()
    aplicar_regla_de_cuotas(filas, {"cuotas_patronales": CUOTAS_IMSS_MULTI_INFONAVIT}, balanza, colector)

    assert filas[0]["cuenta"] == "PENDIENTE"
    assert [(e.codigo, e.severidad) for e in colector.todas()] == [("PASIVO_SALDO_PARCIAL", "bloqueante")]


def test_pago_exacto_con_pasivo_de_una_sola_cuenta_no_cambia(tmp_path):
    """Una sola cuenta de pasivo y el pago cabe completo: igual que antes de la Fase 18."""
    balanza = crear_balanza(tmp_path, [("211-03-000", None, 2000.0)])
    filas = [fila_pago("INFONAVIT-OK", 1504.10, "Pago de aportaciones patronales", "INF7205011ZA")]
    colector = ColectorDeExcepciones()
    aplicar_regla_de_cuotas(filas, {"cuotas_patronales": CUOTAS_IMSS_MULTI_INFONAVIT}, balanza, colector)

    assert filas[0]["cuenta"] == "21103000"
    assert "cuenta_lineas" not in filas[0]
    assert colector.todas() == []


# --- Integracion con export.py: la poliza SI sale con varias cuentas de cargo ----
def test_export_genera_varias_lineas_de_cargo_con_cuenta_lineas(tmp_path, monkeypatch):
    import json
    import pandas as pd
    monkeypatch.chdir(tmp_path)
    from contabilidad.export import generar_polizas

    cuenta_lineas = json.dumps([
        {"cuenta": "21101000", "importe": 2088.12},
        {"cuenta": "21102000", "importe": 2734.20},
        {"cuenta": "21611000", "importe": 39.25},
        {"cuenta": "60359000", "importe": 100.65},
    ])
    df = pd.DataFrame([{
        "uuid": "IMSS-NOV", "tipo": "I", "metodo_pago": "PUE", "concepto": "Pago de cuotas IMSS",
        "referencia": "X", "rfc_emisor": "IMS421231I45", "nombre_emisor": "IMSS",
        "rfc_receptor": "EEA251205CR8", "nombre_receptor": "ECA", "fecha": "2026-11-19T10:00:00",
        "cuenta": "21101000", "cuenta_lineas": cuenta_lineas, "total": 4962.22,
        "iva_16": 0.0, "iva_8": 0.0, "ret_isr": 0.0, "ret_iva": 0.0, "ieps": 0.0, "subtotal": 4962.22,
        "departamento": "General", "fecha_poliza": "2026-11-19", "tipo_poliza": "Egreso",
        "cuenta_contrapartida": "10201000"}])
    polizas = generar_polizas(df, is_egresos=True)

    for cuenta, importe in [("21101000", 2088.12), ("21102000", 2734.20),
                            ("21611000", 39.25), ("60359000", 100.65)]:
        fila = polizas[polizas["Cuenta"] == cuenta]
        assert len(fila) == 1 and round(fila.iloc[0]["Debe"], 2) == importe
    assert round(polizas["Debe"].sum(), 2) == round(polizas["Haber"].sum(), 2) == 4962.22


def test_cuenta_gasto_recargos_configurable(tmp_path):
    balanza = crear_balanza(tmp_path, [("211-03-000", None, 1504.10)])
    config = {"cuotas_patronales": {**CUOTAS_IMSS_MULTI_INFONAVIT, "cuenta_gasto_recargos": "60399000"}}
    filas = [fila_pago("INFONAVIT-OTRA-CTA", 1535.23, "Pago con recargos", "INF7205011ZA")]
    colector = ColectorDeExcepciones()
    aplicar_regla_de_cuotas(filas, config, balanza, colector)

    import json
    lineas = json.loads(filas[0]["cuenta_lineas"])
    assert lineas[-1] == {"cuenta": "60399000", "importe": 31.13}
