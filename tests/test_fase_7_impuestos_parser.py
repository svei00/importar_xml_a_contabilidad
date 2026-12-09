"""
Pruebas de la Fase 7: el parser deja de perder el IVA 8%, los exentos, la
tasa 0% y las retenciones de REP (ver HANDOFF_DIOT_8_EXENTOS_Y_CUENTAS.md).

XML sintéticos, escritos a tmp_path; nunca XML reales (regla de la casa).
"""
import os
import sys

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

from contabilidad.impuestos_del_cfdi import clasificar_traslado, bolsa_vacia, sumar_traslado
from datos.xml_processor import parse_xml


def _escribir(tmp_path, nombre, contenido):
    ruta = tmp_path / nombre
    ruta.write_text(contenido, encoding="utf-8")
    return str(ruta)


def _factura(impuestos_interior, uuid="UUID-FACTURA"):
    """Comprobante I minimo con un bloque de Impuestos/Traslados a la medida."""
    return f"""<Comprobante TipoDeComprobante="I" Fecha="2026-11-10T00:00:00"
    Total="100.00" SubTotal="100.00" LugarExpedicion="45000" MetodoPago="PUE">
  <Emisor Rfc="AAA010101AAA" Nombre="Emisor Test"/>
  <Receptor Rfc="BBB010101BBB" Nombre="Receptor Test"/>
  <Conceptos><Concepto Descripcion="Servicio de prueba"/></Conceptos>
  <Impuestos>
    <Traslados>
      {impuestos_interior}
    </Traslados>
  </Impuestos>
  <Complemento>
    <TimbreFiscalDigital UUID="{uuid}" FechaTimbrado="2026-11-10T00:00:00"/>
  </Complemento>
</Comprobante>"""


def _factura_con_retencion(traslado_xml, retencion_xml, uuid="UUID-FACTURA-RET"):
    return f"""<Comprobante TipoDeComprobante="I" Fecha="2026-11-10T00:00:00"
    Total="100.00" SubTotal="100.00" LugarExpedicion="45000" MetodoPago="PUE">
  <Emisor Rfc="AAA010101AAA" Nombre="Emisor Test"/>
  <Receptor Rfc="BBB010101BBB" Nombre="Receptor Test"/>
  <Conceptos><Concepto Descripcion="Servicio de prueba"/></Conceptos>
  <Impuestos>
    <Retenciones>
      {retencion_xml}
    </Retenciones>
    <Traslados>
      {traslado_xml}
    </Traslados>
  </Impuestos>
  <Complemento>
    <TimbreFiscalDigital UUID="{uuid}" FechaTimbrado="2026-11-10T00:00:00"/>
  </Complemento>
</Comprobante>"""


def _rep(pago_interior, uuid="UUID-REP"):
    """Comprobante P (REP) minimo con un <pago20:Pago> a la medida."""
    return f"""<Comprobante TipoDeComprobante="P" Fecha="2026-10-24T00:00:00"
    xmlns:pago20="http://www.sat.gob.mx/Pagos20">
  <Emisor Rfc="AAA010101AAA" Nombre="Emisor Test"/>
  <Receptor Rfc="BBB010101BBB" Nombre="Receptor Test"/>
  <Complemento>
    <TimbreFiscalDigital UUID="{uuid}" FechaTimbrado="2026-10-24T00:00:00"/>
    <pago20:Pagos>
      {pago_interior}
    </pago20:Pagos>
  </Complemento>
</Comprobante>"""


# --- Caso Eduardo Torres: REP con 8%, el bug original de la Fase 7 ---------
def test_rep_con_trasladop_8_llena_iva_8_y_base_8(tmp_path):
    pago = """<pago20:Pago FechaPago="2026-10-24T00:00:00" FormaDePagoP="03"
                 MonedaP="MXN" Monto="11912.40">
        <pago20:DoctoRelacionado IdDocumento="FCB311AD-0000-0000-0000-000000000000"
            Serie="A" Folio="4176" ImpPagado="11912.40" ImpSaldoInsoluto="0.00"/>
        <pago20:ImpuestosP><pago20:TrasladosP>
          <pago20:TrasladoP BaseP="11030.000000" ImpuestoP="002" TipoFactorP="Tasa"
              TasaOCuotaP="0.080000" ImporteP="882.400000"/>
        </pago20:TrasladosP></pago20:ImpuestosP>
      </pago20:Pago>"""
    ruta = _escribir(tmp_path, "rep_eduardo.xml", _rep(pago))
    fila = parse_xml(ruta)
    assert round(fila["iva_8"], 2) == 882.40
    assert round(fila["base_8"], 2) == 11030.00
    assert fila["iva_16"] == 0.0


def test_rep_con_trasladop_16_sigue_igual(tmp_path):
    pago = """<pago20:Pago FechaPago="2026-10-24T00:00:00" FormaDePagoP="03"
                 MonedaP="MXN" Monto="1160.00">
        <pago20:ImpuestosP><pago20:TrasladosP>
          <pago20:TrasladoP BaseP="1000.000000" ImpuestoP="002" TipoFactorP="Tasa"
              TasaOCuotaP="0.160000" ImporteP="160.000000"/>
        </pago20:TrasladosP></pago20:ImpuestosP>
      </pago20:Pago>"""
    ruta = _escribir(tmp_path, "rep_16.xml", _rep(pago))
    fila = parse_xml(ruta)
    assert round(fila["iva_16"], 2) == 160.00
    assert round(fila["base_16"], 2) == 1000.00
    assert fila["iva_8"] == 0.0


def test_rep_con_trasladop_exento_llena_base_exento(tmp_path):
    pago = """<pago20:Pago FechaPago="2026-10-24T00:00:00" FormaDePagoP="03"
                 MonedaP="MXN" Monto="500.00">
        <pago20:ImpuestosP><pago20:TrasladosP>
          <pago20:TrasladoP BaseP="500.000000" ImpuestoP="002" TipoFactorP="Exento"/>
        </pago20:TrasladosP></pago20:ImpuestosP>
      </pago20:Pago>"""
    ruta = _escribir(tmp_path, "rep_exento.xml", _rep(pago))
    fila = parse_xml(ruta)
    assert round(fila["base_exento"], 2) == 500.00
    assert fila["iva_16"] == 0.0 and fila["iva_8"] == 0.0


def test_rep_con_trasladop_tasa_cero_llena_base_tasa0(tmp_path):
    pago = """<pago20:Pago FechaPago="2026-10-24T00:00:00" FormaDePagoP="03"
                 MonedaP="MXN" Monto="300.00">
        <pago20:ImpuestosP><pago20:TrasladosP>
          <pago20:TrasladoP BaseP="300.000000" ImpuestoP="002" TipoFactorP="Tasa"
              TasaOCuotaP="0.000000" ImporteP="0.000000"/>
        </pago20:TrasladosP></pago20:ImpuestosP>
      </pago20:Pago>"""
    ruta = _escribir(tmp_path, "rep_tasa0.xml", _rep(pago))
    fila = parse_xml(ruta)
    assert round(fila["base_tasa0"], 2) == 300.00
    assert fila["base_exento"] == 0.0


def test_rep_con_retencionp_llena_ret_iva_rep_sin_tocar_ret_iva(tmp_path):
    pago = """<pago20:Pago FechaPago="2026-10-24T00:00:00" FormaDePagoP="03"
                 MonedaP="MXN" Monto="1050.00">
        <pago20:ImpuestosP>
          <pago20:TrasladosP>
            <pago20:TrasladoP BaseP="1000.000000" ImpuestoP="002" TipoFactorP="Tasa"
                TasaOCuotaP="0.160000" ImporteP="160.000000"/>
          </pago20:TrasladosP>
          <pago20:RetencionesP>
            <pago20:RetencionP ImpuestoP="002" ImporteP="50.000000"/>
            <pago20:RetencionP ImpuestoP="001" ImporteP="30.000000"/>
          </pago20:RetencionesP>
        </pago20:ImpuestosP>
      </pago20:Pago>"""
    ruta = _escribir(tmp_path, "rep_retencion.xml", _rep(pago))
    fila = parse_xml(ruta)
    assert round(fila["ret_iva_rep"], 2) == 50.00
    assert round(fila["ret_isr_rep"], 2) == 30.00
    # Esta fase NO los suma a ret_iva/ret_isr (esos alimentan la poliza de
    # hoy); solo quedan expuestos en las columnas nuevas.
    assert fila["ret_iva"] == 0.0 and fila["ret_isr"] == 0.0


# --- Factura (I/E): exento y tasa 0 en el nodo global de Impuestos ---------
def test_factura_con_traslado_exento_en_nodo_global(tmp_path):
    traslado = '<Traslado Base="200.00" Impuesto="002" TipoFactor="Exento"/>'
    ruta = _escribir(tmp_path, "factura_exenta.xml", _factura(traslado))
    fila = parse_xml(ruta)
    assert round(fila["base_exento"], 2) == 200.00
    # iva_exento NO es IVA: se queda en 0 a proposito (decision de la Fase 7).
    assert fila["iva_exento"] == 0.0
    assert fila["iva_16"] == 0.0


def test_factura_con_traslado_0_por_ciento(tmp_path):
    traslado = ('<Traslado Base="150.00" Impuesto="002" TipoFactor="Tasa" '
                'TasaOCuota="0.000000" Importe="0.00"/>')
    ruta = _escribir(tmp_path, "factura_tasa0.xml", _factura(traslado))
    fila = parse_xml(ruta)
    assert round(fila["base_tasa0"], 2) == 150.00
    assert fila["base_exento"] == 0.0


# --- La tasa se compara como numero, no como texto -------------------------
def test_tasa_se_compara_como_numero():
    assert clasificar_traslado("002", "Tasa", "0.16", 100, 16) == "iva_16"
    assert clasificar_traslado("002", "Tasa", "0.160000", 100, 16) == "iva_16"
    assert clasificar_traslado("002", "Tasa", "0.08", 100, 8) == "iva_8"
    assert clasificar_traslado("002", "Tasa", "0.080000", 100, 8) == "iva_8"


def test_sumar_traslado_usa_la_base_del_xml_si_viene():
    bolsa = bolsa_vacia()
    categoria = sumar_traslado(
        {"Impuesto": "002", "TipoFactor": "Tasa", "TasaOCuota": "0.160000",
         "Base": "1000.00", "Importe": "160.00"},
        "", bolsa,
    )
    assert categoria == "iva_16"
    assert bolsa["base_16"] == 1000.00
    assert bolsa["iva_16"] == 160.00


def test_sumar_traslado_respalda_base_con_importe_sobre_tasa_si_no_hay_base():
    bolsa = bolsa_vacia()
    sumar_traslado(
        {"Impuesto": "002", "TipoFactor": "Tasa", "TasaOCuota": "0.160000",
         "Importe": "160.00"},
        "", bolsa,
    )
    assert round(bolsa["base_16"], 2) == 1000.00


# --- Regresion: las columnas que ya existian no cambian en una factura 16% -
def test_columnas_existentes_no_cambian_en_factura_16(tmp_path):
    traslado = ('<Traslado Base="1000.00" Impuesto="002" TipoFactor="Tasa" '
                'TasaOCuota="0.160000" Importe="160.00"/>'
                '<Traslado Impuesto="003" Importe="20.00"/>')
    retencion = '<Retencion Impuesto="001" Importe="12.50"/><Retencion Impuesto="002" Importe="10.00"/>'
    ruta = _escribir(tmp_path, "factura_16_completa.xml", _factura_con_retencion(traslado, retencion))
    fila = parse_xml(ruta)
    assert round(fila["iva_16"], 2) == 160.00
    assert fila["iva_8"] == 0.0
    assert round(fila["ieps"], 2) == 20.00
    assert round(fila["ret_isr"], 2) == 12.50
    assert round(fila["ret_iva"], 2) == 10.00
