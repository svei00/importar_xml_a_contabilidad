"""
retenciones_cfdi.py - Fase 15: retenciones ISR/IVA de CFDI RECIBIDOS (compras
a personas fisicas: arrendamiento, honorarios, servicios con retencion).

Caso real: las facturas 2658 y 2666 de Josefina Bejarano (renta de andamios,
ClaveProdServ 72141702, regimen 626 RESICO PF) traen ret_isr (120.75 y 80.50)
que la poliza no mandaba a ninguna cuenta de retencion especifica.

La cuenta de retencion ISR depende de la ACTIVIDAD (arrendamiento vs
honorarios/servicios profesionales), no del regimen fiscal: un RESICO PF que
renta tambien va a la cuenta de arrendamiento; uno que cobra honorarios va a
la de honorarios. El regimen (626, RESICO PF) solo importa para la Fase 15.3
(¿trajo el 1.25% de ISR?).

ClaveProdServ: familia 7214170x = renta de equipo SIN operador (LIVA 1o.-A
fr. II: SI lleva retencion de IVA). Un servicio CON operador de actividad
empresarial (ej. 72102900) NO lleva retencion de IVA. La lista de claves que
SI requieren retencion de IVA es configurable por empresa en settings.json
(llave 'claves_prodserv_retencion_iva'); lo que no esta en la lista nunca se
marca como RETENCION_IVA_FALTANTE (nada se adivina sin una clave conocida).
"""

CLAVES_ARRENDAMIENTO_POR_DEFECTO = ("72141700", "72141701", "72141702", "72141703",
                                    "72141704", "72141705", "72141706", "72141707",
                                    "72141708", "72141709")

REGIMEN_RESICO_PF = "626"


def _empieza_con_alguna(clave, prefijos):
    clave = str(clave or "").strip()
    return bool(clave) and any(clave.startswith(str(p).strip()) for p in prefijos)


def es_persona_fisica(rfc):
    return len(str(rfc or "").strip()) == 13


def es_persona_moral(rfc):
    return len(str(rfc or "").strip()) == 12


def es_arrendamiento_sin_operador(clave_prod_serv, claves_arrendamiento=None):
    """Renta de equipo/bienes SIN operador: la familia que SI lleva retencion de IVA."""
    return _empieza_con_alguna(clave_prod_serv, claves_arrendamiento or CLAVES_ARRENDAMIENTO_POR_DEFECTO)


def cuenta_retencion_isr(clave_prod_serv, cuentas_default, claves_arrendamiento=None):
    """
    Arrendamiento -> cuentas_default['ret_isr_arrendamiento'] (21603000 por defecto).
    Cualquier otro servicio de persona fisica (honorarios, RESICO por
    actividad distinta a renta) -> cuentas_default['ret_isr_honorarios'] (21604000).
    """
    cuentas_default = cuentas_default or {}
    if es_arrendamiento_sin_operador(clave_prod_serv, claves_arrendamiento):
        return cuentas_default.get("ret_isr_arrendamiento", "21603000")
    return cuentas_default.get("ret_isr_honorarios", "21604000")


def requiere_retencion_iva(rfc_emisor, rfc_receptor, clave_prod_serv, claves_con_retencion_iva=None):
    """
    LIVA 1o.-A fr. II: persona moral que recibe de persona fisica un servicio
    de los que llevan retencion de IVA (arrendamiento sin operador, servicios
    personales independientes, autotransporte, comisiones). Solo las claves
    en la lista configurable disparan la regla; una clave desconocida NUNCA
    se asume que requiere retencion.
    """
    if not (es_persona_moral(rfc_receptor) and es_persona_fisica(rfc_emisor)):
        return False
    return _empieza_con_alguna(clave_prod_serv, claves_con_retencion_iva or CLAVES_ARRENDAMIENTO_POR_DEFECTO)


def es_resico_pf(rfc_emisor, regimen_fiscal_emisor):
    return es_persona_fisica(rfc_emisor) and str(regimen_fiscal_emisor or "").strip() == REGIMEN_RESICO_PF


def resumen_retenciones(filas):
    """
    Totales por tipo de retencion (hoja RETENCIONES del Excel, Fase 15.4).
    Solo cuenta filas activas (no omitidas); cada fila ya trae 'cuenta_ret_isr'
    (puesta por reglas_contables.aplicar_reglas) cuando tuvo ISR retenido.
    """
    totales = {}
    for fila in filas:
        if fila.get("omitir"):
            continue
        ret_isr = float(fila.get("ret_isr", 0) or 0)
        if ret_isr > 0:
            clave = ("ISR", fila.get("cuenta_ret_isr") or "")
            totales[clave] = totales.get(clave, 0.0) + ret_isr
        ret_iva = float(fila.get("ret_iva", 0) or 0)
        if ret_iva > 0:
            clave = ("IVA", fila.get("cuenta_ret_iva") or "")
            totales[clave] = totales.get(clave, 0.0) + ret_iva

    filas_resumen = []
    for (tipo, cuenta), total in sorted(totales.items()):
        filas_resumen.append({"Tipo": f"Retencion {tipo}", "Cuenta": cuenta, "Total": round(total, 2)})
    return filas_resumen
