"""
detector_reexpediciones.py - Caso D: mismo pago, UUID distinto.

Reglas (en este orden, solo para filas que aun no se omiten):
  1. El UUID ya esta contabilizado en un lote de OTRO periodo   -> reexpedicion.
  2. La llave de negocio (RFC+Serie+Folio+Total, o +Fecha para emisores de
     folio fijo) ya esta contabilizada en un lote de OTRO periodo -> reexpedicion.
  3. Dentro del mismo lote, un CFDI declara CfdiRelacionados con TipoRelacion
     04 (sustitucion) apuntando al UUID de otro CFDI del lote -> el sustituido
     es reexpedicion del que lo sustituye.

Fase 12 (caso Banamex): antes la regla 3 comparaba por llave de negocio
dentro del MISMO lote, igual que la 1/2. Eso asumia que dos CFDI con la misma
llave en un lote son siempre el mismo documento reenviado. Es falso: Banamex
reexpidio 6 comisiones bancarias con el mismo "folio" (en realidad el numero
de cuenta, fijo en todos sus CFDI) y totales parecidos, pero son 6 cargos
reales, no reexpediciones entre si. Sin una relacion CfdiRelacionados 04
explicita, dos CFDI con UUID distinto NUNCA se tratan como reexpedicion
mutua solo por compartir llave dentro del lote.

Una fila omitida NO genera poliza ni va a la DIOT; se avisa con la excepcion
REEXPEDICION para que Svei liga el XML al ADD de la poliza original.

Las busquedas en el registro se reciben como funciones (inyeccion de
dependencias) para que este archivo se pueda probar sin base de datos.
"""
import contabilidad.excepciones as exc
from contabilidad.llave_negocio import construir_llave, llave_es_utilizable

MOTIVO_REEXPEDICION = "reexpedicion"
_TIPOS_CON_LLAVE = ("I", "E")   # los REP (tipo P) se comparan solo por UUID


def _marcar_reexpedicion(fila, uuid_original, detalle, colector):
    """Omite la fila y deja constancia clara de a cual documento corresponde."""
    fila["omitir"] = True
    fila["motivo_omision"] = MOTIVO_REEXPEDICION
    fila["documento_original_uuid"] = uuid_original
    colector.agregar(
        exc.REEXPEDICION, exc.INFORMATIVA, fila.get("uuid", ""),
        f"UUID {fila.get('uuid', '')} es reexpedicion de {uuid_original} ({detalle}). "
        "No se genero poliza.",
        "Liga este XML con un AD a la poliza original en CONTPAQi.")


def _describir_previo(previo):
    """'poliza del 2026-07-15, lote 2026-07'."""
    return f"poliza del {str(previo['fecha_cfdi'])[:10]}, lote {previo['periodo']}"


def poner_llaves(filas, emisores_folio_fijo=None):
    """Calcula y guarda la llave de negocio de cada fila (la usa tambien el registro)."""
    for fila in filas:
        fila["llave_negocio"] = construir_llave(
            fila.get("rfc_emisor"), fila.get("serie"), fila.get("folio"), fila.get("total"),
            fecha=fila.get("fecha"), emisores_folio_fijo=emisores_folio_fijo)


def _detectar_contra_el_registro(filas, buscar_por_uuid, buscar_por_llave, colector):
    """Reglas 1 y 2: comparar contra lo ya contabilizado en otros periodos."""
    for fila in filas:
        if fila.get("omitir"):
            continue
        previo = buscar_por_uuid(fila.get("uuid", ""))
        if previo is None and fila.get("tipo") in _TIPOS_CON_LLAVE \
                and llave_es_utilizable(fila["llave_negocio"]):
            previo = buscar_por_llave(fila["llave_negocio"])
        if previo is not None:
            _marcar_reexpedicion(fila, previo["uuid"], _describir_previo(previo), colector)


def _detectar_por_relacion_04(filas, periodo_lote, colector):
    """
    Regla 3 (Fase 12): dentro del mismo lote, un CFDI con CfdiRelacionados
    TipoRelacion 04 declara explicitamente que SUSTITUYE a otro UUID. Solo esa
    relacion explicita marca una reexpedicion dentro del lote; compartir
    llave de negocio sin ella ya no basta (ver docstring del modulo).
    """
    por_uuid = {str(f.get("uuid", "")).strip().upper(): f for f in filas}
    for fila in filas:
        if fila.get("omitir"):
            continue
        for uuid_sustituido in fila.get("uuids_sustituidos_04") or []:
            sustituido = por_uuid.get(str(uuid_sustituido).strip().upper())
            if sustituido is None or sustituido is fila or sustituido.get("omitir"):
                continue
            detalle = f"sustituido por CfdiRelacionados TipoRelacion 04, mismo lote {periodo_lote}"
            _marcar_reexpedicion(sustituido, fila.get("uuid", ""), detalle, colector)


def detectar_reexpediciones(filas, periodo_lote, buscar_por_uuid, buscar_por_llave, colector,
                            emisores_folio_fijo=None):
    """
    Punto de entrada. Modifica las filas en su lugar:
      llave_negocio            siempre
      omitir / motivo_omision  si es reexpedicion
      documento_original_uuid  si es reexpedicion
    """
    poner_llaves(filas, emisores_folio_fijo)
    _detectar_contra_el_registro(filas, buscar_por_uuid, buscar_por_llave, colector)
    _detectar_por_relacion_04(filas, periodo_lote, colector)
