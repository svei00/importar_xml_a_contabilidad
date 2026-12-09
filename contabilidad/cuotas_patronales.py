"""
cuotas_patronales.py - Caso F: pago de cuota sin provision.

Problema: el IMSS de julio se pago en agosto y la app cargo el pago a
211-01-000 "IMSS por pagar". Pero esa cuenta estaba en CERO porque julio no se
provisiono; el cargo la dejo con un saldo deudor falso. Si no hay provision que
cancelar, el pago debe ir DIRECTO al gasto (603-26-000).

Regla (para cada CFDI PUE de un emisor configurado como cuota patronal):
  saldo disponible = saldo acreedor del pasivo en la balanza del cierre del mes
                     anterior - lo que esta misma corrida ya cargo a esa cuenta
  * saldo >= importe          -> cargo al pasivo (cancela la provision)
  * saldo = 0                 -> cargo directo al gasto + aviso PASIVO_SIN_SALDO
  * 0 < saldo < importe       -> PENDIENTE + aviso BLOQUEANTE (pago parcial: decide Svei)
  * no hay balanza utilizable -> segun 'sin_balanza': 'gasto_directo' (default, con aviso)
                                 o 'pendiente' (bloqueante)

Configuracion por empresa (settings.json -> empresas -> <RFC> -> cuotas_patronales):
    {"sin_balanza": "gasto_directo",
     "rfcs": {"IMS421231I45": {"cuenta_pasivo": "21101000", "cuenta_gasto": "60326000"},
              "INF7205011ZA": {"cuenta_pasivo": "21103000", "cuenta_gasto": "60327000"}}}

Fase 18: si el CONCEPTO del CFDI dice "Recargos" y el pago es MAYOR que el
saldo disponible (en vez del caso normal "cabe completo" o "no cabe nada"),
la diferencia es recargos/actualizacion y va a la cuenta de gasto
'cuenta_gasto_recargos' (60359000 por defecto), NO a PENDIENTE: un recargo no
es una provision pendiente de decidir, es un gasto ya conocido.

Tambien desde la Fase 18, 'cuenta_pasivo' puede ser una LISTA (ej. IMSS
repartido en varias cuentas: cuotas obrero-patronales, retiro/cesantia,
etc.) en vez de una sola cuenta. El pago se reparte EN ORDEN, cada cuenta
hasta su propio saldo en la balanza; si sobra despues de agotarlas todas (y
hay recargo), el sobrante va al gasto de recargos. Con una sola cuenta
(el caso de siempre, ej. INFONAVIT) el comportamiento es IDENTICO al de
antes de la Fase 18.

Sin Tkinter ni archivos: la balanza llega ya leida (balanza_contpaqi.leer_balanza).
"""
import json
import contabilidad.excepciones as exc
from datos.balanza_contpaqi import saldo_acreedor

TOLERANCIA_PESOS = 0.01
CUENTA_PENDIENTE = "PENDIENTE"
MODO_GASTO_DIRECTO = "gasto_directo"
MODO_PENDIENTE = "pendiente"
CUENTA_GASTO_RECARGOS_POR_DEFECTO = "60359000"


def cuentas_por_rfc(config_empresa):
    """{RFC: {'cuenta_pasivo', 'cuenta_gasto'}} de la empresa (vacio si no configuro nada)."""
    rfcs = (config_empresa.get("cuotas_patronales") or {}).get("rfcs") or {}
    return {str(rfc).strip().upper(): cuentas for rfc, cuentas in rfcs.items()}


def modo_sin_balanza(config_empresa):
    """Que hacer cuando no hay balanza: 'gasto_directo' (default) o 'pendiente'."""
    modo = (config_empresa.get("cuotas_patronales") or {}).get("sin_balanza", MODO_GASTO_DIRECTO)
    return modo if modo in (MODO_GASTO_DIRECTO, MODO_PENDIENTE) else MODO_GASTO_DIRECTO


def es_pago_de_cuota(fila, rfcs_de_cuotas):
    """Compra PUE (ya pagada) de un emisor configurado como cuota patronal."""
    return (fila.get("tipo") == "I" and fila.get("metodo_pago") == "PUE"
            and str(fila.get("rfc_emisor", "")).strip().upper() in rfcs_de_cuotas)


def _cargar_al_gasto(fila, cuentas, aviso, colector):
    fila["cuenta"] = cuentas["cuenta_gasto"]
    colector.agregar(exc.PASIVO_SIN_SALDO, exc.INFORMATIVA, fila.get("uuid", ""), aviso,
                     "Si el mes anterior si se provisiono, revisa que la balanza sea la correcta.")


def _dejar_pendiente(fila, codigo, mensaje, sugerencia, colector):
    fila["cuenta"] = CUENTA_PENDIENTE
    colector.agregar(codigo, exc.BLOQUEANTE, fila.get("uuid", ""), mensaje, sugerencia)


def _decidir_sin_balanza(fila, cuentas, modo, colector):
    mensaje = ("No hay balanza del cierre del mes anterior: no se puede saber si "
               f"{cuentas['cuenta_pasivo']} tiene saldo.")
    if modo == MODO_PENDIENTE:
        _dejar_pendiente(fila, exc.BALANZA_NO_DISPONIBLE, mensaje + " La cuenta quedo PENDIENTE.",
                         "Selecciona la balanza del mes anterior y vuelve a correr.", colector)
        return
    colector.agregar(exc.BALANZA_NO_DISPONIBLE, exc.INFORMATIVA, fila.get("uuid", ""),
                     mensaje + f" Se cargo directo al gasto {cuentas['cuenta_gasto']}.",
                     "Selecciona la balanza del mes anterior para validarlo.")
    fila["cuenta"] = cuentas["cuenta_gasto"]


def _es_concepto_de_recargos(fila):
    """'Pago de recargos y actualizacion' / 'RECARGOS SIPARE' / etc: basta que diga 'recargo'."""
    return "recargo" in str(fila.get("concepto", "")).lower()


def _cuentas_pasivo_lista(cuentas):
    """'cuenta_pasivo' puede ser una cuenta (string, el caso de siempre) o varias (lista, Fase 18)."""
    pasivo = cuentas.get("cuenta_pasivo")
    return list(pasivo) if isinstance(pasivo, (list, tuple)) else [pasivo]


def _repartir_en_pasivos(pasivos, saldos_disponibles, importe):
    """
    Reparte 'importe' entre 'pasivos' EN ORDEN, cada cuenta hasta su propio
    saldo disponible. Devuelve (lineas, restante): 'lineas' es [(cuenta,
    importe_cargado), ...] con lo que SI cupo; 'restante' es lo que no cupo
    en ninguna cuenta de pasivo (0.0 si cupo completo).
    """
    restante = round(importe, 2)
    lineas = []
    for cuenta in pasivos:
        if restante <= TOLERANCIA_PESOS:
            break
        disponible = max(round(saldos_disponibles.get(cuenta, 0.0), 2), 0.0)
        usado = min(disponible, restante)
        if usado > 0:
            lineas.append((cuenta, round(usado, 2)))
        restante = round(restante - usado, 2)
    return lineas, max(restante, 0.0)


def _decidir_con_balanza(fila, cuentas, saldos_disponibles, importe, cuenta_gasto_recargos, colector):
    """
    'saldos_disponibles' es {cuenta_pasivo: saldo} para TODAS las cuentas de
    pasivo de este RFC (ya restando lo que esta misma corrida ya cargo
    antes). Devuelve {cuenta: importe_cargado} con lo que SI se cargo a cada
    pasivo, para que aplicar_regla_de_cuotas actualice lo ya usado.
    """
    pasivos = _cuentas_pasivo_lista(cuentas)
    lineas, restante = _repartir_en_pasivos(pasivos, saldos_disponibles, importe)

    if restante <= TOLERANCIA_PESOS:
        # Cabe completo en el pasivo (una o varias cuentas).
        if len(pasivos) == 1:
            fila["cuenta"] = pasivos[0]   # Fase 5, sin cambios: una sola cuenta de cargo.
        else:
            fila["cuenta_lineas"] = json.dumps([{"cuenta": c, "importe": i} for c, i in lineas])
            fila["cuenta"] = lineas[0][0] if lineas else pasivos[0]
        return dict(lineas)

    if _es_concepto_de_recargos(fila):
        lineas_con_recargo = lineas + [(cuenta_gasto_recargos, restante)]
        fila["cuenta_lineas"] = json.dumps([{"cuenta": c, "importe": i} for c, i in lineas_con_recargo])
        fila["cuenta"] = lineas[0][0] if lineas else cuenta_gasto_recargos
        colector.agregar(
            exc.RECARGO_CUOTA_PATRONAL, exc.INFORMATIVA, fila.get("uuid", ""),
            f"Pago con recargos: ${restante:.2f} de diferencia contra la provision se "
            f"cargo al gasto {cuenta_gasto_recargos}, no a PENDIENTE.",
            "Confirma que de verdad sea recargo/actualizacion (SIPARE) y no otra diferencia.")
        return dict(lineas)

    if not lineas:
        _cargar_al_gasto(fila, cuentas,
                         f"{pasivos[0]} no tiene saldo por pagar: el pago de {importe:.2f} "
                         f"se cargo directo al gasto {cuentas['cuenta_gasto']}.", colector)
        return {}
    _dejar_pendiente(
        fila, exc.PASIVO_SALDO_PARCIAL,
        f"{pasivos[0]} tiene saldo parcial pero el pago es {importe:.2f}: "
        "solo una parte esta provisionada.",
        "Decide cuanto va al pasivo y cuanto al gasto; la poliza quedo PENDIENTE.", colector)
    return {}


def aplicar_regla_de_cuotas(filas, config_empresa, balanza, colector):
    """
    Decide la cuenta (pasivo o gasto) de cada pago de cuota patronal. Modifica
    fila['cuenta'] (o fila['cuenta_lineas'] si hay mas de una cuenta de cargo,
    Fase 18). `balanza` es el resultado de leer_balanza o None.
    """
    por_rfc = cuentas_por_rfc(config_empresa)
    if not por_rfc:
        return
    cuenta_gasto_recargos = (config_empresa.get("cuotas_patronales") or {}).get(
        "cuenta_gasto_recargos", CUENTA_GASTO_RECARGOS_POR_DEFECTO)
    ya_cargado_al_pasivo = {}   # lo que esta corrida ya cancelo en cada cuenta de pasivo

    pagos = [f for f in filas if not f.get("omitir") and es_pago_de_cuota(f, por_rfc)]
    # En orden cronologico: el primer pago del mes "usa" la provision, el siguiente ya no la encuentra.
    pagos.sort(key=lambda f: (str(f.get("fecha_poliza") or f.get("fecha", "")), str(f.get("uuid", ""))))

    for fila in pagos:
        cuentas = por_rfc[str(fila["rfc_emisor"]).strip().upper()]
        importe = round(float(fila.get("total", 0) or 0), 2)
        if balanza is None:
            _decidir_sin_balanza(fila, cuentas, modo_sin_balanza(config_empresa), colector)
            continue
        pasivos = _cuentas_pasivo_lista(cuentas)
        saldos_disponibles = {
            cuenta: round(saldo_acreedor(balanza, cuenta) - ya_cargado_al_pasivo.get(cuenta, 0.0), 2)
            for cuenta in pasivos}
        cargado_por_cuenta = _decidir_con_balanza(fila, cuentas, saldos_disponibles, importe,
                                                  cuenta_gasto_recargos, colector)
        for cuenta, importe_cargado in cargado_por_cuenta.items():
            ya_cargado_al_pasivo[cuenta] = ya_cargado_al_pasivo.get(cuenta, 0.0) + importe_cargado
