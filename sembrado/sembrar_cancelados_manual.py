"""
Siembra la lista de cancelados manuales de EEA251205CR8 (Fase 11).

Caso de regresion: nomina de octubre 2026, CFDI 1738BBA3-CCCF-402D-AC23-DC6F02A3615F
(Lucero Olmos, semana 39, folio 2026-39). Svei ya sabe que el SAT lo tiene
CANCELADO; esto evita depender de la consulta en linea para ese UUID.

Correr UNA vez, con el venv del repo:

    venv\\Scripts\\python sembrar_cancelados_manual.py

Es seguro correrlo mas de una vez.
"""
from configuracion.config_empresa import obtener_config_empresa, guardar_valor_empresa

EMPRESA = "EEA251205CR8"
UUIDS_CANCELADOS = ["1738BBA3-CCCF-402D-AC23-DC6F02A3615F"]


def sembrar():
    actuales = set(obtener_config_empresa(EMPRESA).get("cancelados_manual", []))
    nuevos = {u.strip().upper() for u in UUIDS_CANCELADOS}
    combinados = sorted(actuales | nuevos)
    guardar_valor_empresa(EMPRESA, "cancelados_manual", combinados)
    print(f"cancelados_manual de {EMPRESA}: {combinados}")


if __name__ == "__main__":
    sembrar()
