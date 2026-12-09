"""
Siembra las cuentas de gasto fijas por proveedor de EEA251205CR8 (Fase 9),
y borra de la tabla etiquetas las que la IA aprendio mal en noviembre 2026
porque la base de entrenamiento solo tenia 5 ejemplos, dos de ellos pasivo.

Correr UNA vez, con el venv del repo:

    venv\\Scripts\\python sembrar_cuentas_gasto.py

Es seguro correrlo mas de una vez (sembrar la misma cuenta dos veces no
hace nada distinto). No se ejecuta solo con importarlo.

Nota: estos mismos valores ya se sembraron A MANO el 07/12/2026 (respaldo
conta_ml.db.respaldo-2026-12-07) como parche temporal. Este script los deja
reproducibles en el repo; no deberia cambiar nada si se vuelve a correr.
"""
from datos.catalogo_contpaqi import leer_catalogo_si_es_valido, validar_cuenta, cuentas_acumulativas
from configuracion.config_empresa import obtener_config_empresa
from datos.db import ensure_alias, set_alias_cuenta_gasto, borrar_etiquetas_de_cuentas

EMPRESA = "EEA251205CR8"

# rfc -> (cuenta de gasto, nombre para el alias)
CUENTA_GASTO_POR_RFC = {
    "TME840315KT6": ("60350000", "TELMEX"),
    "CFE370814QI0": ("60352000", "CFE"),
    "BEFJ700614K79": ("60345000", "Eduardo Torres (otro RFC)"),
    "BNM840515VB1": ("70110000", "Banamex"),
    "BBA830831LJ2": ("70110000", "BBVA"),
    "SPC130227L99": ("21304000", "Hacienda Publica Jalisco (ISN)"),
    "FAI131204TE7": ("15401000", "FAIMAQ"),
    "ASE931116231": ("10901000", "AXA"),
    "TOGE780305LJ4": ("60345000", "Eduardo Torres"),
}

# Las etiquetas de pasivo que la IA aprendio mal (ver HANDOFF_DIOT_8..., Fase 9,
# "Estado de la IA al 07/12/2026"): 21101000, 21103000 x2, 21304000.
CUENTAS_DE_PASIVO_A_OLVIDAR = ["21101000", "21103000", "21304000"]


def sembrar():
    config = obtener_config_empresa(EMPRESA)
    catalogo, aviso_catalogo = leer_catalogo_si_es_valido(config.get("catalogo_path", ""))
    if catalogo is None:
        print(f"AVISO: no se pudo validar contra el catalogo ({aviso_catalogo}). "
              f"Se siembra sin validar; revisa a mano.")
    acumulativas = cuentas_acumulativas(catalogo) if catalogo else set()
    cuentas_retiradas = config.get("cuentas_retiradas", [])

    for rfc, (cuenta, nombre) in CUENTA_GASTO_POR_RFC.items():
        if catalogo is not None:
            rechazo = validar_cuenta(cuenta, catalogo, acumulativas, cuentas_retiradas)
            if rechazo is not None:
                print(f"NO se sembro {rfc} ({nombre}) -> {cuenta}: {rechazo[1]}")
                continue
        ensure_alias(EMPRESA, rfc, nombre, nombre[:10], tipo="P")
        set_alias_cuenta_gasto(EMPRESA, rfc, cuenta)
        print(f"Sembrado: {rfc} ({nombre}) -> {cuenta}")

    borradas = borrar_etiquetas_de_cuentas(EMPRESA, CUENTAS_DE_PASIVO_A_OLVIDAR)
    print(f"Se borraron {borradas} etiqueta(s) de pasivo que la IA habia aprendido mal.")


if __name__ == "__main__":
    sembrar()
