"""
reglas_contables.py - Orquestador de las reglas contables (corre ANTES de armar polizas).

Principio rector del proyecto: separar DECIDIR de ESCRIBIR.
  - Aqui se DECIDE (que filas se omiten, a que periodo pertenece cada una...).
  - export.generar_polizas solo ESCRIBE los asientos con lo ya decidido.

Cada fila (diccionario de un CFDI) sale de aqui con estas columnas nuevas:
  periodo          'AAAA-MM' propio del CFDI
  omitir           True si NO debe generar poliza ni DIOT
  motivo_omision   'cancelado' | 'nomina' | ''   (por que se omitio)

Fase 1 implementa: cancelados (B-11), nomina en modo CONTPAQi, periodo del lote
y estatus SAT desconocido.
Fase 2 agrega (solo si se conoce la empresa y el tipo de corrida, porque necesita
el registro de lo ya contabilizado):
  llave_negocio            huella RFC|SERIE|FOLIO|TOTAL del comprobante
  motivo_omision           'reexpedicion' (caso D)
  documento_original_uuid  a cual documento corresponde la reexpedicion
  cuenta_tercero           donde vive el saldo del proveedor/cliente (caso A)
  aplicaciones_pago        para un REP: texto JSON con que factura cancela cada
                           linea y contra que cuenta (caso A)
Fase 3 agrega:
  fecha_poliza             fecha del pago (REP) o de pago embebida en el folio del IMSS (caso C)
  tipo_poliza              Egreso o Diario segun la forma de pago (caso B)
  cuenta_contrapartida     banco, cuenta del socio (tarjeta) o PENDIENTE (caso B)
Fase 4 agrega (caso E): cada cuenta decidida (principal, de tercero, contrapartida y las
lineas de pago de un REP) se valida contra el catalogo de CONTPAQi. Una cuenta que no
existe, es acumulativa, esta retirada o tiene agrupador de nivel 1 se cambia por
PENDIENTE (la original queda en <campo>_rechazada) y se registra CUENTA_INVALIDA.
Fase 5 agrega (caso F): un pago de cuota patronal (IMSS, INFONAVIT) se carga al pasivo solo si la
balanza del cierre del mes anterior muestra saldo por pagar; si no, va directo al gasto.
Las fases siguientes agregan sus reglas en aplicar_reglas(), una despues de otra.

Sin Tkinter ni ventanas: solo datos adentro, datos afuera.
"""
import json
from datetime import datetime
import contabilidad.excepciones as exc
import contabilidad.registro_contable as registro_contable
import datos.sat_validator as sat_validator
from datos.db import get_cuentas_por_tipo
from contabilidad.periodo_lote import periodo_de_fecha, determinar_periodo, filas_fuera_de_periodo
from contabilidad.detector_reexpediciones import detectar_reexpediciones
from contabilidad.cuenta_de_tercero import (cuenta_para_documento_nuevo, resolver_cuenta_de_documento,
                               armar_aplicaciones_pago)
from contabilidad.fecha_de_poliza import (decidir_fecha_poliza, avisar_si_el_pago_es_de_otro_periodo,
                             avisar_saldo_insoluto)
from contabilidad.formas_de_pago import necesita_contrapartida, decidir_contrapartida
from datos.catalogo_contpaqi import cuentas_acumulativas, validar_cuenta, advertencia_de_espejo
from contabilidad.cuotas_patronales import aplicar_regla_de_cuotas
from contabilidad.retenciones_cfdi import cuenta_retencion_isr, requiere_retencion_iva, es_resico_pf

MOTIVO_CANCELADO = "cancelado"
MOTIVO_NOMINA = "nomina"
MOTIVO_TOTAL_CERO = "total_cero"


def _marcar_cancelado(fila, colector):
    """Regla B-11: un CFDI cancelado NO entra a polizas ni a DIOT."""
    fila["omitir"] = True
    fila["motivo_omision"] = MOTIVO_CANCELADO
    folio = fila.get("folio", "") or fila.get("serie", "")
    receptor = fila.get("nombre_receptor", "")
    total = fila.get("total", "")
    colector.agregar(
        exc.CANCELADO, exc.INFORMATIVA, fila.get("uuid", ""),
        f"CFDI cancelado en el SAT (folio {folio}, {receptor}, ${total}): "
        "se excluyo de polizas y DIOT.",
        "Revisa si ya habia una poliza registrada de este CFDI y, de ser asi, si debe cancelarse.")


def _marcar_total_cero(fila, colector):
    """
    Fase 13: CFDI con Total 0.00 (caso real: Banamex "Servicios de
    Facturacion", SubTotal 0.01 y Descuento 0.01). No mueve dinero ni genera
    deduccion real; se omite sin poliza ni DIOT, solo un aviso informativo
    (no bloquea nada, a diferencia de una cuenta sin asignar).
    """
    fila["omitir"] = True
    fila["motivo_omision"] = MOTIVO_TOTAL_CERO
    emisor = fila.get("nombre_emisor", "")
    colector.agregar(
        exc.CFDI_TOTAL_CERO, exc.INFORMATIVA, fila.get("uuid", ""),
        f"CFDI con Total $0.00 ({emisor}): no genera poliza ni entra a la DIOT.",
        "Si de verdad hubo un movimiento, pide al emisor que corrija el XML.")


def _marcar_nomina_si_corresponde(fila, config_empresa):
    """
    Con nomina_modo = 'contpaqi' (default) la poliza de nomina la hace CONTPAQi
    Nominas; esta app no la duplica. Con 'xml' si la arma.
    """
    modo = str(config_empresa.get("nomina_modo", "contpaqi")).lower()
    if fila.get("tipo") == "N" and modo != "xml":
        fila["omitir"] = True
        fila["motivo_omision"] = MOTIVO_NOMINA


ESTADOS_SIN_CONFIRMAR = (sat_validator.DESCONOCIDO, sat_validator.NO_ENCONTRADO, "ERROR")


def _avisar_estatus_desconocido_agregado(filas_sin_confirmar, colector, total_filas=0):
    """
    Fase 11: antes esto agregaba una excepcion INFORMATIVA por CADA CFDI sin
    estatus confirmado (si fallaba la red para 18 XML, salian 18 avisos
    identicos, uno por fila). Ahora es UNA sola excepcion con el conteo total
    y los primeros 10 UUID; el resto de los CFDI se sigue contabilizando
    igual, solo que sin verificacion del SAT.

    Si TODOS los CFDI del lote salieron sin confirmar, es casi seguro que el
    servicio del SAT no respondio (red o servicio caido), no que los 18 CFDI
    tengan algo raro: ahi se agrega un segundo aviso, mas directo.
    """
    if not filas_sin_confirmar:
        return
    uuids = [str(f.get("uuid", "")) for f in filas_sin_confirmar]
    primeros = ", ".join(u[:8] for u in uuids[:10])
    extra = f" y {len(uuids) - 10} mas" if len(uuids) > 10 else ""
    mensaje = f"ATENCION: {len(uuids)} CFDI sin estatus SAT confirmado: {primeros}{extra}."
    colector.agregar(
        exc.ESTATUS_SAT_DESCONOCIDO, exc.INFORMATIVA, "", mensaje,
        "Revisa manualmente que estos CFDI sigan vigentes; no se pudo consultar el SAT.")

    if total_filas and len(filas_sin_confirmar) == total_filas:
        colector.agregar(
            exc.ESTATUS_SAT_DESCONOCIDO, exc.INFORMATIVA, "",
            "No se pudo consultar al SAT (red o servicio); ningun CFDI fue verificado.",
            "Revisa tu conexion a internet o si el servicio del SAT esta caido, y vuelve a correr el mes.")


def _avisar_fuera_de_periodo(filas, periodo, colector):
    """Avisa (sin omitir) los CFDI cuyo mes de emision no es el del lote."""
    for uuid, periodo_propio in filas_fuera_de_periodo(filas, periodo):
        colector.agregar(
            exc.FUERA_DE_PERIODO, exc.INFORMATIVA, uuid,
            f"Emitido en {periodo_propio}, pero el lote es de {periodo}.",
            "Verifica que corresponda a este mes; podria ser una reexpedicion.")


def _cuenta_default_de_tercero(fila, es_egresos, cuentas_default):
    """Cuenta 'varios' cuando el proveedor/cliente no tiene cuenta propia."""
    if es_egresos:
        return cuentas_default.get("proveedores", "20101999")
    if str(fila.get("rfc_receptor", "")).strip().upper() == "XEXX010101000":
        return cuentas_default.get("clientes_extranjero", "10502000")
    return cuentas_default.get("clientes", "10501999")


def _rfc_del_tercero(fila, es_egresos):
    """En compras el tercero es el emisor; en ventas es el receptor."""
    return fila.get("rfc_emisor") if es_egresos else fila.get("rfc_receptor")


def _asignar_cuentas_de_terceros(filas, empresa_rfc, es_egresos, cuentas_default, colector):
    """
    Caso A. Primero las facturas/notas (su cuenta se decide hoy: alias o default);
    despues los REP, que cancelan la cuenta donde vive cada factura que pagan.
    """
    cuentas_alias = get_cuentas_por_tipo(empresa_rfc, "P" if es_egresos else "C")
    cuentas_de_esta_corrida = {}

    for fila in filas:
        if fila.get("omitir") or fila.get("tipo") in ("P", "N"):
            continue
        default = _cuenta_default_de_tercero(fila, es_egresos, cuentas_default)
        cuenta = cuenta_para_documento_nuevo(_rfc_del_tercero(fila, es_egresos), cuentas_alias, default)
        fila["cuenta_tercero"] = cuenta
        cuentas_de_esta_corrida[str(fila.get("uuid", "")).upper()] = cuenta

    for fila in filas:
        if fila.get("omitir") or fila.get("tipo") != "P":
            continue
        default = _cuenta_default_de_tercero(fila, es_egresos, cuentas_default)
        rfc_tercero = _rfc_del_tercero(fila, es_egresos)

        def resolver(id_documento, rfc=rfc_tercero, cuenta_default=default):
            return resolver_cuenta_de_documento(
                id_documento, rfc, cuentas_de_esta_corrida,
                lambda uuid: registro_contable.buscar_cuenta_de_documento(empresa_rfc, uuid),
                cuentas_alias, cuenta_default)

        aplicaciones = armar_aplicaciones_pago(fila, resolver, default, colector)
        fila["aplicaciones_pago"] = json.dumps(aplicaciones)
        fila["cuenta_tercero"] = aplicaciones[0]["cuenta"]


def _marcar_reexpedicion_de_gasto_pagado(fila, cuenta_no_deducible, periodo_original, colector):
    """
    Fase 14: este CFDI reexpide (CfdiRelacionados TipoRelacion 04) un gasto que
    YA se pago en un periodo anterior (el original era a publico en general,
    nunca se importo con su propio UUID; Svei lo confirmo a mano revisando el
    estado de cuenta, ver 'gastos_ya_pagados_manual'). Un Egreso normal
    pagaria el banco OTRA VEZ: en vez de eso, Diario de reclasificacion
    (cargo al gasto y al IVA, igual que un Egreso; abono a la cuenta de gasto
    no deducible donde ya quedo el pago original, NO a banco).
    """
    fila["tipo_poliza"] = "Diario"
    fila["cuenta_contrapartida"] = cuenta_no_deducible
    colector.agregar(
        exc.REEXPEDICION_DE_GASTO_PAGADO, exc.INFORMATIVA, fila.get("uuid", ""),
        f"CFDI reexpedido de un gasto ya pagado en {periodo_original}: se genero Diario de "
        "reclasificacion (no Egreso) para no pagar el banco dos veces.",
        f"Verifica que {cuenta_no_deducible} ya tenga este gasto desde {periodo_original}.")


def _aplicar_fecha_y_forma_de_pago(filas, periodo_lote, config_empresa, es_egresos, colector):
    """
    Fase 3. Cada fila activa sale con:
      fecha_poliza           fecha del PAGO en un REP; fecha de pago del folio en el IMSS; si no, la de emision
      tipo_poliza           (solo compras que mueven dinero) Egreso o Diario
      cuenta_contrapartida  (solo compras que mueven dinero) banco, cuenta del socio o PENDIENTE
    Fase 14: si el CFDI esta en 'gastos_ya_pagados_manual' (reexpedicion de un
    gasto de un periodo anterior ya pagado), tipo_poliza/cuenta_contrapartida
    se fuerzan a Diario/cuenta no deducible en vez de preguntarle a la forma
    de pago (no hay movimiento de banco que decidir: ya se movio antes).
    """
    rfcs_con_fecha = {str(r).strip().upper() for r in config_empresa.get("rfcs_con_fecha_en_folio", [])}
    cuenta_banco = config_empresa.get("cuentas_default", {}).get("bancos", "10201000")
    cuenta_no_deducible = config_empresa.get("cuentas_default", {}).get("gastos_no_deducibles", "60381000")
    formas_config = config_empresa.get("formas_pago", {})
    gastos_ya_pagados = {str(u).strip().upper(): str(p).strip()
                         for u, p in (config_empresa.get("gastos_ya_pagados_manual", {}) or {}).items()}

    for fila in filas:
        if fila.get("omitir"):
            continue
        fila["fecha_poliza"] = decidir_fecha_poliza(fila, rfcs_con_fecha, colector)
        avisar_si_el_pago_es_de_otro_periodo(fila, periodo_lote, colector)
        if fila.get("tipo") == "P":
            avisar_saldo_insoluto(fila, colector)
        if es_egresos and necesita_contrapartida(fila):
            periodo_original = gastos_ya_pagados.get(str(fila.get("uuid", "")).strip().upper())
            if periodo_original and periodo_original < periodo_lote and fila.get("uuids_sustituidos_04"):
                _marcar_reexpedicion_de_gasto_pagado(fila, cuenta_no_deducible, periodo_original, colector)
            else:
                decidir_contrapartida(fila, formas_config, cuenta_banco, colector)


CUENTA_PENDIENTE = "PENDIENTE"
_SIN_CUENTA = ("", "0", "nan", "None", CUENTA_PENDIENTE)

_SUGERENCIA_POR_CAMPO = {
    "cuenta": "Asigna la cuenta correcta como 'Cuenta gasto' del proveedor en Administrar "
              "Clientes y Proveedores (o corrige el Excel y usa 'Aprender').",
    "cuenta_tercero": "Corrige la 'Cuenta tercero' de este proveedor o cliente en Administrar Clientes y Proveedores.",
    "cuenta_contrapartida": "Corrige la cuenta de esa forma de pago en 'formas_pago' de la empresa (settings.json).",
}


def _rechazar_cuenta(fila, campo, cuenta, motivo, colector):
    """Cambia la cuenta mala por PENDIENTE, guarda la original y deja la excepcion BLOQUEANTE."""
    fila[campo + "_rechazada"] = cuenta
    colector.agregar(
        exc.CUENTA_INVALIDA, exc.BLOQUEANTE, fila.get("uuid", ""),
        f"La cuenta {cuenta} ({campo}) {motivo}.", _SUGERENCIA_POR_CAMPO.get(campo, ""))
    return CUENTA_PENDIENTE


def _revisar_una_cuenta(fila, campo, cuenta, reglas, colector):
    """Devuelve la cuenta que debe quedar: la misma si sirve, PENDIENTE si no."""
    cuenta = str(cuenta).strip()
    if cuenta in _SIN_CUENTA:
        return cuenta
    catalogo, acumulativas, retiradas, pedir_espejo = reglas
    rechazo = validar_cuenta(cuenta, catalogo, acumulativas, retiradas)
    if rechazo is not None:
        return _rechazar_cuenta(fila, campo, cuenta, rechazo[1], colector)
    if pedir_espejo:
        aviso = advertencia_de_espejo(cuenta, catalogo)
        if aviso:
            colector.agregar(exc.CUENTA_FUERA_DE_ESPEJO, exc.INFORMATIVA, fila.get("uuid", ""),
                             f"Cuenta {cuenta}: {aviso}.", "Solo informativo; confirma que sea la cuenta que quieres.")
    return cuenta


def _revisar_lineas_de_pago(fila, reglas, colector):
    """Las cuentas de cada linea de un REP (caso A) tambien deben ser validas."""
    lineas = json.loads(fila.get("aplicaciones_pago") or "[]")
    for linea in lineas:
        linea["cuenta"] = _revisar_una_cuenta(fila, "cuenta_tercero", linea["cuenta"], reglas, colector)
    fila["aplicaciones_pago"] = json.dumps(lineas)
    if lineas:
        fila["cuenta_tercero"] = lineas[0]["cuenta"]


def _validar_cuentas_de_las_filas(filas, catalogo, config_empresa, colector):
    """Caso E: ninguna cuenta mala llega a una poliza sin que se vea."""
    if catalogo is None:
        colector.agregar(
            exc.CATALOGO_NO_DISPONIBLE, exc.INFORMATIVA, "",
            "No hay catalogo de cuentas legible: las cuentas NO se validaron.",
            "Revisa la ruta del catalogo en Configuracion (debe ser el cuentas.txt de CONTPAQi).")
        return
    reglas = (catalogo, cuentas_acumulativas(catalogo),
              config_empresa.get("cuentas_retiradas", []),
              bool(config_empresa.get("catalogo_espejo_agrupador")))

    for fila in filas:
        if fila.get("omitir"):
            continue
        tipo = fila.get("tipo")
        if tipo in ("I", "E", "N") and fila.get("cuenta") is not None:
            fila["cuenta"] = _revisar_una_cuenta(fila, "cuenta", fila["cuenta"], reglas, colector)
        if tipo == "P" and fila.get("aplicaciones_pago"):
            _revisar_lineas_de_pago(fila, reglas, colector)
        elif tipo in ("I", "E") and fila.get("cuenta_tercero"):
            fila["cuenta_tercero"] = _revisar_una_cuenta(fila, "cuenta_tercero", fila["cuenta_tercero"], reglas, colector)
        if fila.get("cuenta_contrapartida"):
            fila["cuenta_contrapartida"] = _revisar_una_cuenta(
                fila, "cuenta_contrapartida", fila["cuenta_contrapartida"], reglas, colector)


def _aplicar_retenciones(filas, config_empresa, colector):
    """
    Fase 15: retenciones ISR/IVA de compras a personas fisicas.
      cuenta_ret_isr            donde se abona el ISR retenido (arrendamiento u honorarios)
      RETENCION_IVA_FALTANTE    BLOQUEANTE: debia traer retencion de IVA y no trae
      RETENCION_ISR_RESICO_FALTANTE  ADVERTENCIA (informativa): emisor RESICO PF sin el 1.25%
    """
    cuentas_default = config_empresa.get("cuentas_default", {})
    claves_arrendamiento = config_empresa.get("claves_prodserv_retencion_iva")
    c_ret_iva = cuentas_default.get("ret_iva", "21610000")

    for fila in filas:
        if fila.get("omitir") or fila.get("tipo") not in ("I", "E"):
            continue
        rfc_emisor = fila.get("rfc_emisor", "")
        rfc_receptor = fila.get("rfc_receptor", "")
        clave = fila.get("clave_prod_serv", "")
        ret_isr_v = float(fila.get("ret_isr", 0) or 0)
        ret_iva_v = float(fila.get("ret_iva", 0) or 0)

        if ret_isr_v > 0:
            fila["cuenta_ret_isr"] = cuenta_retencion_isr(clave, cuentas_default, claves_arrendamiento)
        if ret_iva_v > 0:
            fila["cuenta_ret_iva"] = c_ret_iva

        if ret_iva_v == 0 and requiere_retencion_iva(rfc_emisor, rfc_receptor, clave, claves_arrendamiento):
            colector.agregar(
                exc.RETENCION_IVA_FALTANTE, exc.BLOQUEANTE, fila.get("uuid", ""),
                f"CFDI de {fila.get('nombre_emisor', '')} (ClaveProdServ {clave}) debia traer "
                "retencion de IVA (LIVA 1o.-A fr. II) y no la trae.",
                "Pide al emisor que corrija el CFDI, o confirma que SI aplique retencion antes de continuar.")

        if ret_isr_v == 0 and es_resico_pf(rfc_emisor, fila.get("regimen_fiscal_emisor", "")):
            colector.agregar(
                exc.RETENCION_ISR_RESICO_FALTANTE, exc.INFORMATIVA, fila.get("uuid", ""),
                f"CFDI de {fila.get('nombre_emisor', '')} (RESICO PF, regimen 626) no trae "
                "retencion de ISR (1.25%, LISR 113-J).",
                "Confirma si este CFDI debia traer la retencion del 1.25%.")


def _dias_entre(fecha_a, fecha_b):
    """Dias de diferencia entre dos fechas ISO ('2026-11-14T13:48:09...'); None si alguna es ilegible."""
    try:
        a = datetime.fromisoformat(str(fecha_a)[:19])
        b = datetime.fromisoformat(str(fecha_b)[:19])
        return abs((a - b).days)
    except ValueError:
        return None


def _es_posible_ingreso_duplicado(fila_a, fila_b):
    if str(fila_a.get("uuid", "")).strip().upper() == str(fila_b.get("uuid", "")).strip().upper():
        return False
    rfc_a = str(fila_a.get("rfc_receptor", "")).strip().upper()
    rfc_b = str(fila_b.get("rfc_receptor", "")).strip().upper()
    if not rfc_a or rfc_a != rfc_b:
        return False
    try:
        total_a = round(float(fila_a.get("total", 0) or 0), 2)
        total_b = round(float(fila_b.get("total", 0) or 0), 2)
    except (TypeError, ValueError):
        return False
    if total_a <= 0 or total_a != total_b:
        return False
    dias = _dias_entre(fila_a.get("fecha"), fila_b.get("fecha"))
    return dias is not None and dias < 30


def _marcar_posible_ingreso_duplicado(fila, otro_uuid, colector):
    colector.agregar(
        exc.POSIBLE_INGRESO_DUPLICADO, exc.BLOQUEANTE, fila.get("uuid", ""),
        f"Mismo receptor y mismo total (${fila.get('total', '')}) que el UUID {otro_uuid}, "
        "emitidas con menos de 30 dias de diferencia: posible factura duplicada.",
        "Confirma cual factura es la correcta, o espera el estatus SAT (Fase 11): "
        "la que salga cancelada deja de avisarse sola.")


def _detectar_posible_ingreso_duplicado(filas, colector):
    """
    Fase 16: dos facturas de INGRESOS al mismo receptor, mismo total, emitidas
    con menos de 30 dias de diferencia, son sospechosas de ser la misma venta
    duplicada (caso real: Quanthika, factura 4 PUE del 14/11 y factura 5 PPD
    del 19/11, ambas $136,827.80). BLOQUEANTE en AMBAS hasta que Svei decida
    cual es la correcta. Si el estatus SAT (Fase 11) ya cancelo una de las
    dos, esa queda omitida ANTES de llegar aqui y deja de contar para esta
    regla: el aviso se resuelve solo en cuanto el SAT dice cual es.
    """
    activas = [f for f in filas if not f.get("omitir") and f.get("tipo") == "I"]
    for i, fila_a in enumerate(activas):
        for fila_b in activas[i + 1:]:
            if _es_posible_ingreso_duplicado(fila_a, fila_b):
                _marcar_posible_ingreso_duplicado(fila_a, fila_b.get("uuid", ""), colector)
                _marcar_posible_ingreso_duplicado(fila_b, fila_a.get("uuid", ""), colector)


def _aplicar_reglas_del_registro(filas, periodo_lote, empresa_rfc, tipo_operacion,
                                 config_empresa, colector):
    """Reglas de la Fase 2: reexpediciones (D) y cuenta de tercero / pagos (A)."""
    es_egresos = tipo_operacion == "egresos"
    registro_contable.crear_tablas(empresa_rfc)

    detectar_reexpediciones(
        filas, periodo_lote,
        lambda uuid: registro_contable.buscar_documento_por_uuid(
            empresa_rfc, uuid, tipo_operacion, periodo_lote),
        lambda llave: registro_contable.buscar_documento_por_llave(
            empresa_rfc, llave, tipo_operacion, periodo_lote),
        colector,
        emisores_folio_fijo=config_empresa.get("emisores_folio_fijo", []))

    _asignar_cuentas_de_terceros(
        filas, empresa_rfc, es_egresos, config_empresa.get("cuentas_default", {}), colector)


def aplicar_reglas(filas, config_empresa, colector, empresa_rfc=None, tipo_operacion=None,
                   catalogo=None, balanza=None):
    """
    Aplica, en orden, las reglas de decision a TODAS las filas (modifica los
    diccionarios en su lugar) y devuelve el periodo del lote ('AAAA-MM').
    Si se da empresa_rfc y tipo_operacion ('ingresos'/'egresos') tambien aplica
    las reglas que consultan el registro de lo ya contabilizado (Fase 2).
    `catalogo` es el diccionario de catalogo_contpaqi.leer_catalogo (None = no validar).
    `balanza` es el resultado de balanza_contpaqi.leer_balanza (None = sin balanza).
    """
    periodo_lote = determinar_periodo(filas)
    sin_confirmar = []
    total_evaluados = 0

    for fila in filas:
        fila["periodo"] = periodo_de_fecha(fila.get("fecha"))
        fila["omitir"] = False
        fila["motivo_omision"] = ""

        if fila.get("estado_sat") == sat_validator.CANCELADO:
            _marcar_cancelado(fila, colector)
            continue

        if fila.get("tipo") in ("I", "E") and float(fila.get("total", 0) or 0) == 0:
            _marcar_total_cero(fila, colector)
            continue

        total_evaluados += 1
        _marcar_nomina_si_corresponde(fila, config_empresa)
        if fila.get("estado_sat") in ESTADOS_SIN_CONFIRMAR:
            sin_confirmar.append(fila)

    _avisar_estatus_desconocido_agregado(sin_confirmar, colector, total_evaluados)
    _avisar_fuera_de_periodo(filas, periodo_lote, colector)

    if empresa_rfc and tipo_operacion:
        _aplicar_reglas_del_registro(filas, periodo_lote, empresa_rfc, tipo_operacion,
                                     config_empresa, colector)
        _aplicar_fecha_y_forma_de_pago(filas, periodo_lote, config_empresa,
                                       tipo_operacion == "egresos", colector)
        if tipo_operacion == "egresos":
            aplicar_regla_de_cuotas(filas, config_empresa, balanza, colector)
            _aplicar_retenciones(filas, config_empresa, colector)
        elif tipo_operacion == "ingresos":
            _detectar_posible_ingreso_duplicado(filas, colector)
        _validar_cuentas_de_las_filas(filas, catalogo, config_empresa, colector)
    return periodo_lote
