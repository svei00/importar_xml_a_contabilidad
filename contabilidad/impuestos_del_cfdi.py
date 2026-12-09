"""
Impuestos del CFDI - Fase 7

De un nodo Traslado (factura) o TrasladoP (REP) se saca SIEMPRE la misma
bolsa de importes por tasa: 16%, 8%, exento y tasa 0%, mas IEPS. Antes el
parser solo miraba el 16% y perdia el 8%, los exentos y la tasa 0% (ver
HANDOFF_DIOT_8_EXENTOS_Y_CUENTAS.md, Fase 7).

Este modulo no depende de nada mas (ni de xml_processor, ni de pandas): son
funciones puras sobre diccionarios de atributos XML, para poder probarlas
sin armar un CFDI completo.
"""

# Las tasas del SAT llegan como texto ("0.160000"); se comparan como numero
# para que "0.16" y "0.160000" den lo mismo (antes se comparaba como texto
# y cualquier variante en los decimales se perdia).
TASA_IVA_16 = 0.16
TASA_IVA_8 = 0.08
TASA_IVA_0 = 0.0
TOLERANCIA_TASA = 1e-6


def clasificar_traslado(impuesto, tipo_factor, tasa_texto, base, importe):
    """
    Dice a que categoria pertenece un Traslado o TrasladoP: 'iva_16',
    'iva_8', 'iva_0', 'exento', 'ieps' u 'otro'.

    TipoFactor "Exento" no trae TasaOCuota ni Importe (el SAT los omite en
    ese caso): la base va a exento sin importar la tasa. Los parametros
    base/importe no se usan para clasificar (solo la tasa); se reciben
    aqui para que la firma sea clara desde el llamador, pero quien de
    verdad los usa es sumar_traslado.
    """
    if impuesto == "003":
        return "ieps"
    if impuesto != "002":
        return "otro"
    if tipo_factor == "Exento":
        return "exento"

    tasa = _tasa_como_numero(tasa_texto)
    if abs(tasa - TASA_IVA_16) < TOLERANCIA_TASA:
        return "iva_16"
    if abs(tasa - TASA_IVA_8) < TOLERANCIA_TASA:
        return "iva_8"
    if abs(tasa - TASA_IVA_0) < TOLERANCIA_TASA:
        return "iva_0"
    return "otro"


def _tasa_como_numero(tasa_texto):
    if tasa_texto in (None, ""):
        return 0.0
    try:
        return round(float(tasa_texto), 6)
    except (TypeError, ValueError):
        return 0.0


def _base_del_traslado(base_texto, importe, tasa):
    """
    Usa la Base del XML si vino; si no, el respaldo de siempre (IVA / tasa).
    Con tasa 0% o exento no hay division posible: sin Base, la base queda
    en 0 (no hay forma de reconstruirla a partir del importe).
    """
    if base_texto not in (None, ""):
        try:
            return float(base_texto)
        except (TypeError, ValueError):
            pass
    if tasa:
        return importe / tasa
    return 0.0


def bolsa_vacia():
    """La bolsa de importes por tasa que acumula un documento completo."""
    return {
        "iva_16": 0.0, "iva_8": 0.0, "ieps": 0.0,
        "base_16": 0.0, "base_8": 0.0, "base_exento": 0.0, "base_tasa0": 0.0,
        "ret_iva_rep": 0.0, "ret_isr_rep": 0.0,
    }


def sumar_traslado(attrib, sufijo, bolsa):
    """
    Lee un Traslado (sufijo "") o un TrasladoP de REP (sufijo "P") y suma
    lo que corresponda en la bolsa. Devuelve la categoria, por si el
    llamador quiere avisar algo (p. ej. "trae IEPS").
    """
    impuesto = attrib.get(f"Impuesto{sufijo}")
    tipo_factor = attrib.get(f"TipoFactor{sufijo}")
    tasa_texto = attrib.get(f"TasaOCuota{sufijo}")
    base_texto = attrib.get(f"Base{sufijo}")
    importe = float(attrib.get(f"Importe{sufijo}", 0) or 0)

    categoria = clasificar_traslado(impuesto, tipo_factor, tasa_texto, base_texto, importe)
    tasa = _tasa_como_numero(tasa_texto)
    base = _base_del_traslado(base_texto, importe, tasa)

    if categoria == "iva_16":
        bolsa["iva_16"] += importe
        bolsa["base_16"] += base
    elif categoria == "iva_8":
        bolsa["iva_8"] += importe
        bolsa["base_8"] += base
    elif categoria == "iva_0":
        bolsa["base_tasa0"] += base
    elif categoria == "exento":
        bolsa["base_exento"] += base
    elif categoria == "ieps":
        bolsa["ieps"] += importe

    return categoria


def sumar_retencion_rep(attrib, bolsa):
    """
    RetencionP de un REP (pago20:RetencionesP/RetencionP). Esta fase solo
    expone ret_iva_rep/ret_isr_rep; NO los suma a ret_iva/ret_isr (esos
    alimentan la poliza del REP hoy y cambiarian asientos ya conocidos;
    decision pendiente con Svei, ver HANDOFF_DIOT_8_EXENTOS_Y_CUENTAS.md).
    """
    impuesto = attrib.get("ImpuestoP")
    importe = float(attrib.get("ImporteP", 0) or 0)
    if impuesto == "001":
        bolsa["ret_isr_rep"] += importe
    elif impuesto == "002":
        bolsa["ret_iva_rep"] += importe
