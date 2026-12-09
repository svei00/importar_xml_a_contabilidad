import os
import json
import zipfile
import xml.etree.ElementTree as ET

import contabilidad.impuestos_del_cfdi as clasificar_impuestos


def _nombre_local(etiqueta):
    """'{http://...}Pago' -> 'Pago' (quita el namespace de la etiqueta XML)."""
    return etiqueta.split('}')[-1]


def extraer_pagos(raiz):
    """
    Lee los nodos <Pago> de un REP y devuelve una lista de diccionarios, uno por
    pago, cada uno con los documentos que liquida. Fases 2 y 3 los usan para:
      - saber que factura (IdDocumento) cancela cada pago  (caso A)
      - usar la FechaPago como fecha de poliza             (caso C)
      - decidir la contrapartida segun FormaDePagoP        (caso B)
    """
    pagos = []
    for nodo in raiz.iter():
        if _nombre_local(nodo.tag) != 'Pago':
            continue
        documentos = []
        for hijo in nodo.iter():
            if _nombre_local(hijo.tag) == 'DoctoRelacionado':
                documentos.append({
                    "id_documento": hijo.attrib.get("IdDocumento", ""),
                    "serie": hijo.attrib.get("Serie", ""),
                    "folio": hijo.attrib.get("Folio", ""),
                    "imp_pagado": float(hijo.attrib.get("ImpPagado", 0) or 0),
                    "imp_saldo_insoluto": float(hijo.attrib.get("ImpSaldoInsoluto", 0) or 0),
                    # Fase 7: se exponen, no se convierten aun (ver handoff DIOT).
                    "moneda_dr": hijo.attrib.get("MonedaDR", ""),
                    "equivalencia_dr": float(hijo.attrib.get("EquivalenciaDR", 0) or 0),
                })
        pagos.append({
            "fecha_pago": nodo.attrib.get("FechaPago", ""),
            "forma_pago": nodo.attrib.get("FormaDePagoP", ""),
            "monto": float(nodo.attrib.get("Monto", 0) or 0),
            # Fase 7: moneda del pago, expuesta para cuando se decida convertir.
            "moneda_p": nodo.attrib.get("MonedaP", ""),
            "tipo_cambio_p": float(nodo.attrib.get("TipoCambioP", 0) or 0),
            "documentos": documentos,
        })
    return pagos

def parse_xml(source):
    tree = ET.parse(source)
    root = tree.getroot()

    ns_cfdi = root.tag.split('}')[0] + '}' if '}' in root.tag else ''
    
    tipo = root.attrib.get("TipoDeComprobante", "")
    total = float(root.attrib.get("Total", 0))
    subtotal = float(root.attrib.get("SubTotal", 0))
    cp = root.attrib.get("LugarExpedicion", "")
    metodo_pago = root.attrib.get("MetodoPago", "")
    
    # NUEVO: Referencia base con guion (Ej. F-1234)
    serie = root.attrib.get("Serie", "")
    folio = root.attrib.get("Folio", "")
    referencia_xml = f"{serie}-{folio}".strip("-")

    em = root.find(f'{ns_cfdi}Emisor')
    re = root.find(f'{ns_cfdi}Receptor')
    rfc_emisor = em.attrib.get("Rfc", "") if em is not None else ""
    rfc_receptor = re.attrib.get("Rfc", "") if re is not None else ""

    # Fase 12: UUID que este CFDI declara SUSTITUIR (CfdiRelacionados con
    # TipoRelacion 04). Puede haber mas de un nodo CfdiRelacionados (uno por
    # tipo de relacion); solo interesa el/los de tipo 04.
    uuids_sustituidos_04 = []
    for nodo_rel in root.findall(f'{ns_cfdi}CfdiRelacionados'):
        if nodo_rel.attrib.get("TipoRelacion") == "04":
            for rel in nodo_rel.findall(f'{ns_cfdi}CfdiRelacionado'):
                u = str(rel.attrib.get("UUID", "")).strip().upper()
                if u:
                    uuids_sustituidos_04.append(u)

    uuid = None
    fecha_timbrado = ""
    for elem in root.iter():
        if elem.tag.endswith('TimbreFiscalDigital'):
            uuid = elem.attrib.get("UUID")
            fecha_timbrado = elem.attrib.get("FechaTimbrado", "")
            break

    concepto = ""
    clave_prod_serv = ""
    c = root.find(f'{ns_cfdi}Conceptos/{ns_cfdi}Concepto')
    if c is not None:
        concepto = c.attrib.get("Descripcion", "")
        clave_prod_serv = c.attrib.get("ClaveProdServ", "")

    # Fase 15: regimen fiscal del emisor (para RESICO PF, retenciones).
    regimen_fiscal_emisor = em.attrib.get("RegimenFiscal", "") if em is not None else ""

    departamento = "General"
    # Fase 7: una bolsa para lo que trae el comprobante (factura) y otra para
    # lo que trae el REP (TrasladoP/RetencionP); se combinan al final. Un
    # mismo XML solo llena una de las dos (factura O REP), nunca las dos.
    bolsa_factura = clasificar_impuestos.bolsa_vacia()
    bolsa_rep = clasificar_impuestos.bolsa_vacia()
    ret_iva, ret_isr = 0.0, 0.0
    monto_pago_rep = 0.0
    doctos_relacionados = []

    nodo_impuestos_global = root.find(f'./{ns_cfdi}Impuestos')
    if nodo_impuestos_global is not None:
        for t in nodo_impuestos_global.findall(f'.//{ns_cfdi}Traslado'):
            clasificar_impuestos.sumar_traslado(t.attrib, "", bolsa_factura)

        for r in nodo_impuestos_global.findall(f'.//{ns_cfdi}Retencion'):
            impuesto = r.attrib.get("Impuesto")
            importe = float(r.attrib.get("Importe", 0))
            if impuesto == "001": ret_isr += importe
            elif impuesto == "002": ret_iva += importe

    for elem in root.iter():
        tag = elem.tag.split('}')[-1]
        
        if tag == 'Receptor' and tipo == 'N':
            departamento = elem.attrib.get("Departamento", "General")
            
        elif tag == 'Pago':
            monto_pago_rep += float(elem.attrib.get("Monto", 0))
            metodo_pago = "PPD"
            
        elif tag == 'DoctoRelacionado':
            doc_id = elem.attrib.get("IdDocumento")
            if doc_id: doctos_relacionados.append(doc_id)
            
        elif tag == 'TrasladoP':
            # Antes solo miraba el 16% (bug que perdia el 8% de los REP,
            # ver Fase 7 del handoff). Se usa solo TrasladoP (suma por pago);
            # TrasladoDR (por documento) no se lee aqui para no contar doble
            # cuando un pago liquida mas de un documento.
            clasificar_impuestos.sumar_traslado(elem.attrib, "P", bolsa_rep)

        elif tag == 'RetencionP':
            clasificar_impuestos.sumar_retencion_rep(elem.attrib, bolsa_rep)

    iva_16 = bolsa_factura["iva_16"] + bolsa_rep["iva_16"]
    iva_8 = bolsa_factura["iva_8"] + bolsa_rep["iva_8"]
    ieps = bolsa_factura["ieps"] + bolsa_rep["ieps"]
    base_16 = bolsa_factura["base_16"] + bolsa_rep["base_16"]
    base_8 = bolsa_factura["base_8"] + bolsa_rep["base_8"]
    base_exento = bolsa_factura["base_exento"] + bolsa_rep["base_exento"]
    base_tasa0 = bolsa_factura["base_tasa0"] + bolsa_rep["base_tasa0"]
    ret_iva_rep = bolsa_rep["ret_iva_rep"]
    ret_isr_rep = bolsa_rep["ret_isr_rep"]
    # iva_exento NO es IVA (es la base de lo exento); se queda en 0 a
    # proposito para no romper pólizas que ya suman iva_16 + iva_8 +
    # iva_exento. La base exenta real vive en base_exento.
    iva_exento = 0.0

    if tipo == "P":
        total = monto_pago_rep
        # El UUID en el concepto se ve feo en el Listado de Pólizas; la trazabilidad
        # vive en la Referencia (RFC-APODO), el XML asociado (AD) y el Excel.
        concepto = "Complemento de Pago (REP)"
        referencia_xml = doctos_relacionados[0][:8] if doctos_relacionados else "REP"
    elif not metodo_pago:
        metodo_pago = "PUE" 
        
    return {
        "uuid": uuid, "tipo": tipo, "fecha": root.attrib.get("Fecha"),
        "metodo_pago": metodo_pago, "departamento": departamento, 
        "rfc_emisor": rfc_emisor, "rfc_receptor": rfc_receptor,
        "nombre_emisor": em.attrib.get("Nombre", "") if em is not None else "",
        "nombre_receptor": re.attrib.get("Nombre", "") if re is not None else "",
        "concepto": concepto, "subtotal": subtotal, "total": total, "cp": cp,
        "iva_16": iva_16, "iva_8": iva_8, "iva_exento": iva_exento, "ieps": ieps,
        "ret_iva": ret_iva, "ret_isr": ret_isr, "referencia": referencia_xml,
        # --- Datos nuevos (Fase 7): base por tasa y retenciones de REP ---
        "base_16": base_16, "base_8": base_8,
        "base_exento": base_exento, "base_tasa0": base_tasa0,
        "ret_iva_rep": ret_iva_rep, "ret_isr_rep": ret_isr_rep,
        # --- Datos nuevos (Fase 1) para las reglas contables de las fases 2 a 5 ---
        "serie": serie, "folio": folio,
        # Fase 12: ver detector_reexpediciones (caso D, sustitucion explicita).
        "uuids_sustituidos_04": uuids_sustituidos_04,
        # Fase 15: retenciones de CFDI recibidos (cuenta de ISR por actividad,
        # RETENCION_IVA_FALTANTE, RETENCION_ISR_RESICO_FALTANTE).
        "clave_prod_serv": clave_prod_serv, "regimen_fiscal_emisor": regimen_fiscal_emisor,
        "forma_pago": root.attrib.get("FormaPago", ""),
        "fecha_timbrado": fecha_timbrado,
        # Se guarda como texto JSON para que el Excel (hoja BASE) no truene con listas.
        "pagos_json": json.dumps(extraer_pagos(root)) if tipo == "P" else "",
    }

def load_folder(folder):
    rows = []
    fallidos = []   # (archivo, motivo) — NUNCA se tragan en silencio: se reportan.
    for f in os.listdir(folder):
        full_path = os.path.join(folder, f)
        if f.lower().endswith(".xml"):
            try:
                rows.append(parse_xml(full_path))
            except Exception as e:
                fallidos.append((f, str(e)))
        elif f.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(full_path, 'r') as z:
                    for xml_name in z.namelist():
                        if xml_name.lower().endswith(".xml"):
                            try:
                                with z.open(xml_name) as xml_file:
                                    rows.append(parse_xml(xml_file))
                            except Exception as e:
                                fallidos.append((f"{f} -> {xml_name}", str(e)))
            except Exception as e:
                fallidos.append((f, f"ZIP ilegible: {e}"))

    if fallidos:
        print(f"[AVISO] {len(fallidos)} XML NO se pudieron leer (no entraron en las pólizas):")
        for nombre, err in fallidos:
            print(f"   - {nombre}  ->  {err}")
    print(f"[OK] {len(rows)} CFDI leidos correctamente.")
    return rows

def es_pago(tipo): return tipo == "P"