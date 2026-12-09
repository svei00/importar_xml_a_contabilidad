"""
sat_validator.py - Consulta real al servicio de verificacion de CFDI del SAT.

Bug de la corrida de octubre 2026 (ver HANDOFF, Fase 11): esto hacia un GET al
mismo .svc que el SAT solo responde por SOAP (un POST con envelope y cabecera
SOAPAction). Un GET devuelve la pagina de ayuda WSDL de WCF, que nunca trae
"vigente" ni "cancelado" en el texto: por eso TODOS los 18 XML de octubre
salieron Desconocido, sin que fuera un problema de red ni de los CFDI.

Usar SIEMPRE las constantes VIGENTE/CANCELADO/NO_ENCONTRADO/DESCONOCIDO de
este modulo (nunca literales sueltos como "VIGENTE" escritos a mano en otro
archivo): si algun dia cambia la capitalizacion o se agrega un estatus nuevo,
solo hay que tocarlo aqui.
"""
import re
import time

import requests

URL = "https://consultaqr.facturaelectronica.sat.gob.mx/ConsultaCFDIService.svc"
SOAP_ACTION = "http://tempuri.org/IConsultaCFDIService/Consulta"

VIGENTE = "VIGENTE"
CANCELADO = "CANCELADO"
NO_ENCONTRADO = "NO_ENCONTRADO"
DESCONOCIDO = "DESCONOCIDO"

TIMEOUT_SEGUNDOS = 15
REINTENTOS = 2

# Cache en memoria de la corrida actual: la misma UUID no se consulta dos
# veces (p.ej. si aparece en Emitidas y en un REP de otro mes). Se limpia al
# empezar cada corrida con limpiar_cache(); un error de red NO se guarda,
# para que una proxima corrida (con red) si pueda resolverlo.
_cache_corrida = {}


def _escapar_rfc(valor):
    return str(valor or "").strip().upper().replace("&", "&amp;")


def _expresion_impresa(uuid, re_emisor, rr_receptor, total):
    """
    '?re=EMISOR&rr=RECEPTOR&tt=TOTAL&id=UUID', como lo pide el SAT: tt con 6
    decimales y 20 caracteres totales (ceros a la izquierda; 2205.2 ->
    0000000002205.200000), RFC en mayusculas con & escapado a &amp;.
    """
    tt = f"{float(total or 0):020.6f}"
    return (f"?re={_escapar_rfc(re_emisor)}&rr={_escapar_rfc(rr_receptor)}"
            f"&tt={tt}&id={str(uuid or '').strip()}")


def _cuerpo_soap(expresion_impresa):
    return (
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:tem="http://tempuri.org/">'
        "<soapenv:Header/><soapenv:Body><tem:Consulta>"
        f"<tem:expresionImpresa><![CDATA[{expresion_impresa}]]></tem:expresionImpresa>"
        "</tem:Consulta></soapenv:Body></soapenv:Envelope>"
    )


def _parsear_estado(texto_respuesta):
    """Lee la etiqueta <...:Estado>...</...:Estado> del XML de respuesta (el
    SAT usa distintos prefijos de namespace segun el ambiente; por eso regex
    en vez de exigir un prefijo exacto)."""
    m = re.search(r"<[^<>:]*:?Estado[^>]*>([^<]*)</[^<>:]*:?Estado>",
                 texto_respuesta or "", re.IGNORECASE)
    if not m:
        return DESCONOCIDO
    valor = m.group(1).strip().lower()
    if valor == "vigente":
        return VIGENTE
    if valor == "cancelado":
        return CANCELADO
    if "no encontrado" in valor:
        return NO_ENCONTRADO
    return DESCONOCIDO


def validar_detalle(uuid, re_emisor, rr_receptor, total):
    """
    Devuelve {"estado": VIGENTE|CANCELADO|NO_ENCONTRADO|DESCONOCIDO, "motivo": str}.
    Nunca lanza: un fallo de red da DESCONOCIDO con el motivo del error (antes
    el llamador recibia "ERROR", indistinguible en el Excel de un Desconocido real).
    """
    uuid_norm = str(uuid or "").strip().upper()
    if uuid_norm and uuid_norm in _cache_corrida:
        return _cache_corrida[uuid_norm]

    cuerpo = _cuerpo_soap(_expresion_impresa(uuid, re_emisor, rr_receptor, total))
    headers = {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": SOAP_ACTION}

    motivo = ""
    for intento in range(REINTENTOS + 1):
        try:
            r = requests.post(URL, data=cuerpo.encode("utf-8"), headers=headers,
                              timeout=TIMEOUT_SEGUNDOS)
            resultado = {"estado": _parsear_estado(r.text), "motivo": ""}
            if uuid_norm:
                _cache_corrida[uuid_norm] = resultado
            return resultado
        except Exception as e:
            motivo = str(e)
            if intento < REINTENTOS:
                time.sleep(0.5 * (intento + 1))

    return {"estado": DESCONOCIDO, "motivo": motivo}


def validar(uuid, re, rr, tt):
    """Firma publica sin cambios: main.py y las pruebas viejas la siguen usando igual."""
    return validar_detalle(uuid, re, rr, tt)["estado"]


def limpiar_cache():
    """Vacia la cache de la corrida (llamar al empezar cada corrida y en pruebas)."""
    _cache_corrida.clear()
