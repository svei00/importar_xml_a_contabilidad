"""
config_empresa.py - Configuracion por EMPRESA (no global).

Problema (bug B-12 de la auditoria): settings.json es global, asi que una
segunda empresa heredaria en silencio las cuentas de la primera. Las llaves
NUEVAS del plan viven aqui, en settings["empresas"][<RFC>].

Lectura:  obtener_config_empresa(rfc) = config global + lo de la empresa encima
          (lo de la empresa GANA).
Escritura: guardar_valor_empresa(rfc, llave, valor) escribe SOLO en el bloque
          de esa empresa. Nunca copia cuentas de otra empresa.
"""
from configuracion.config import load_settings, save_settings

# Valores por defecto de las llaves nuevas (si la empresa no define la suya).
VALORES_POR_DEFECTO = {
    "conceptos_ascii": True,   # regla H: conceptos del TXT en ASCII puro
    # RFC de emisores cuyo folio trae la fecha de pago embebida (IMSS: A-AAAAMM-REG-DDMMAAAA-LINEA).
    "rfcs_con_fecha_en_folio": ["IMS421231I45"],
    # Caso E: cuentas que la empresa retiro y que NUNCA deben usarse (aunque sigan en el catalogo).
    "cuentas_retiradas": [],
    # Si es True, avisa (sin bloquear) cuando el agrupador SAT no espeja el numero de cuenta.
    "catalogo_espejo_agrupador": False,
    # Fase 8 (DIOT): tipo de operacion del campo 2 por RFC de proveedor.
    # {RFC: "02"/"03"/"06"/"85"}; el que no esta aqui sale "85" (Otros).
    "diot_tipo_operacion": {},
    # Fase 8 (DIOT): RFC que NUNCA entran a la DIOT (contribuciones de
    # gobierno sin IVA: IMSS, INFONAVIT, Hacienda de Jalisco, el SAT mismo).
    # No se avisan como "omitidos sin IVA"; simplemente no son proveedores.
    "diot_rfcs_excluidos": ["IMS421231I45", "INF7205011ZA", "SPC130227L99", "SAT970701NN3"],
    # Fase 9 (guardarrailes de IA): bajo este umbral de confianza, la cuenta
    # propuesta por la IA NUNCA se usa (queda PENDIENTE con excepcion, nunca
    # "gastos_generales" en silencio).
    "ia_umbral_confianza": 0.60,
    # Fase 9: RFC que SI pueden liquidar un pasivo (cuenta 2xx), con la regla
    # de que concepto debe traer y a que cuenta va. Los RFC de
    # cuotas_patronales (IMSS/INFONAVIT) ya se aceptan aparte, sin necesitar
    # esto. Ejemplo de hoy: Hacienda de Jalisco por el ISN.
    "rfcs_liquidan_pasivo": {
        "SPC130227L99": {"concepto_contiene": "isn", "cuenta": "21304000"},
    },
    # Fase 11: UUID que Svei ya sabe que estan cancelados (gana sin consultar
    # al SAT; si el SAT TAMBIEN dice Cancelado da lo mismo). Comparar siempre
    # en mayusculas y sin espacios.
    "cancelados_manual": [],
    # Fase 12: RFC de emisores cuyo "folio" en realidad es un numero de cuenta
    # FIJO en todos sus CFDI (bancos). Para estos, llave_negocio.construir_llave
    # agrega la fecha de emision; si no, comisiones de meses distintos con el
    # mismo total se verian como la misma llave (caso real: Banamex, BBVA).
    "emisores_folio_fijo": ["BNM840515VB1", "BBA830831LJ2"],
    # Fase 14: UUID (del CFDI REEXPEDIDO, el que declara CfdiRelacionados
    # TipoRelacion 04) -> periodo 'AAAA-MM' en que Svei YA confirmo, revisando
    # el estado de cuenta, que ese gasto se pago (cargo a banco contabilizado
    # como no deducible 603-81). El original nunca se importo con su propio
    # UUID (era a publico en general), asi que esto NO se detecta solo: Svei
    # lo agrega a mano tras revisar el estado de cuenta. Mientras no este
    # aqui, la app sigue generando un Egreso normal (pagaria el banco de
    # nuevo si de verdad es un gasto no pagado antes).
    "gastos_ya_pagados_manual": {},
    # Fase 15: ClaveProdServ de compras a personas fisicas que SI deben traer
    # retencion de IVA (LIVA 1o.-A fr. II: arrendamiento de bienes SIN
    # operador). Lo que no este aqui NUNCA se marca RETENCION_IVA_FALTANTE
    # (un servicio CON operador, p. ej. 72102900, no lleva esta retencion).
    "claves_prodserv_retencion_iva": [
        "72141700", "72141701", "72141702", "72141703", "72141704",
        "72141705", "72141706", "72141707", "72141708", "72141709",
    ],
    # Fase 17: carpeta base donde Svei guarda la balanza de cada mes, en
    # subcarpetas 'NN. Mes' (ej. 'D:/Documents/Claude/ECA/08. Agosto'). Antes
    # de preguntar, la app busca ahi la balanza del mes anterior sola.
    "balanza_carpeta_base": "D:/Documents/Claude/ECA",
}


def _limpiar_rfc(rfc):
    """El RFC de empresa siempre en mayusculas y sin espacios."""
    return "".join(str(rfc).split()).upper()


def obtener_config_empresa(rfc):
    """Devuelve la configuracion efectiva de UNA empresa (un diccionario nuevo)."""
    settings = load_settings()
    config_global = {k: v for k, v in settings.items() if k != "empresas"}
    bloque_empresa = settings.get("empresas", {}).get(_limpiar_rfc(rfc), {})
    return {**VALORES_POR_DEFECTO, **config_global, **bloque_empresa}


def guardar_valor_empresa(rfc, llave, valor):
    """Guarda UNA llave en el bloque de la empresa; crea el bloque vacio si falta."""
    settings = load_settings()
    empresas = settings.setdefault("empresas", {})
    empresas.setdefault(_limpiar_rfc(rfc), {})[llave] = valor
    save_settings(settings)
