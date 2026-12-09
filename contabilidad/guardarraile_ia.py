"""
Guardarrailes de la cuenta que propone la IA (Fase 9).

Problema real (noviembre 2026): la base de entrenamiento de EEA251205CR8
solo tenia 5 etiquetas con 4 cuentas, dos de ellas de PASIVO. Con eso
cualquier proveedor nuevo podia caer en una cuenta de pasivo ajena o en un
activo fijo que en realidad era un gasto. `predict()` nunca decia "no estoy
segura": siempre contestaba algo, y ese algo se usaba tal cual.

Este modulo es logica pura (nada de tkinter, nada de disco) para que se
pueda probar sin pickle ni base de datos: recibe la cuenta y la
probabilidad que ya calculo `ml_model.predict`, y decide si se usan o se
rechazan.
"""

CUENTA_PENDIENTE = "PENDIENTE"

CUENTA_IA_POCA_CONFIANZA = "CUENTA_IA_POCA_CONFIANZA"
CUENTA_IA_PASIVO_RECHAZADA = "CUENTA_IA_PASIVO_RECHAZADA"
CUENTA_IA_ACTIVO_FIJO_RECHAZADA = "CUENTA_IA_ACTIVO_FIJO_RECHAZADA"


def _rfcs_de_cuotas_patronales(config_empresa):
    return {str(rfc).strip().upper()
            for rfc in (config_empresa.get("cuotas_patronales") or {}).get("rfcs", {})}


def _rfcs_de_gobierno(config_empresa):
    """Mismos RFC que ya se excluyen de la DIOT (Fase 8): no son proveedores
    con IVA, asi que tampoco deberian terminar en un activo fijo."""
    return {str(rfc).strip().upper() for rfc in (config_empresa.get("diot_rfcs_excluidos") or [])}


def _cuenta_de_pasivo_permitida_por_concepto(rfc, concepto, config_empresa):
    """Si el RFC tiene una regla de pasivo por concepto (p.ej. SPC + 'isn'),
    devuelve la cuenta que SI debe usarse (ignora lo que propuso la IA).
    None si no aplica ninguna regla."""
    regla = (config_empresa.get("rfcs_liquidan_pasivo") or {}).get(str(rfc).strip().upper())
    if not regla:
        return None
    necesita = str(regla.get("concepto_contiene", "")).strip().lower()
    if necesita and necesita not in str(concepto or "").lower():
        return None
    return regla.get("cuenta")


def revisar_cuenta_de_ia(rfc, concepto, iva_16, iva_8, cuenta_ia, probabilidad, config_empresa):
    """
    Decide que hacer con la cuenta `cuenta_ia` que propuso la IA (con
    `probabilidad` de confianza, 0 a 1) para un CFDI de este `rfc`.

    Devuelve (cuenta_final, codigo_excepcion, mensaje):
      - Si se acepta: (cuenta_ia o la de la regla de concepto, None, None).
      - Si se rechaza: (CUENTA_PENDIENTE, codigo, mensaje para la excepcion).
    """
    rfc = str(rfc or "").strip().upper()
    umbral = float(config_empresa.get("ia_umbral_confianza", 0.60))

    if probabilidad < umbral:
        return (CUENTA_PENDIENTE, CUENTA_IA_POCA_CONFIANZA,
                f"La IA propuso la cuenta {cuenta_ia} para {rfc} con solo "
                f"{probabilidad:.0%} de confianza (umbral {umbral:.0%}); "
                f"queda pendiente de revisar a mano.")

    if str(cuenta_ia).startswith("2"):
        cuenta_por_concepto = _cuenta_de_pasivo_permitida_por_concepto(rfc, concepto, config_empresa)
        if cuenta_por_concepto:
            return cuenta_por_concepto, None, None
        if rfc not in _rfcs_de_cuotas_patronales(config_empresa):
            return (CUENTA_PENDIENTE, CUENTA_IA_PASIVO_RECHAZADA,
                    f"La IA propuso la cuenta de pasivo {cuenta_ia} para {rfc}, "
                    f"que no es un proveedor que liquide pasivo; queda pendiente.")

    if str(cuenta_ia).startswith("15"):
        sin_iva = (float(iva_16 or 0) + float(iva_8 or 0)) == 0
        if rfc in _rfcs_de_gobierno(config_empresa) or sin_iva:
            return (CUENTA_PENDIENTE, CUENTA_IA_ACTIVO_FIJO_RECHAZADA,
                    f"La IA propuso la cuenta de activo fijo {cuenta_ia} para {rfc} "
                    f"(gobierno o CFDI sin IVA); queda pendiente.")

    return cuenta_ia, None, None
