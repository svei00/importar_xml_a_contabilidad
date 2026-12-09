"""
Siembra el tipo de operacion (campo 2 de la DIOT) por RFC de proveedor para
EEA251205CR8 (Fase 8 del handoff). Correr UNA vez, con el venv del repo:

    venv\\Scripts\\python sembrar_tipo_operacion_diot.py

Escribe en settings.json (empresas.EEA251205CR8.diot_tipo_operacion). No se
ejecuta solo con importarlo: solo corre si se invoca directamente, para que
nunca toque el settings.json real sin que alguien lo pida a proposito.
"""
from configuracion.config_empresa import guardar_valor_empresa

EMPRESA = "EEA251205CR8"

# Decisiones de Svei (handoff Fase 8): 85 es el valor por omision (Otros),
# asi que solo hace falta sembrar los que NO son 85.
TIPO_OPERACION_POR_RFC = {
    "FAI131204TE7": "02",   # FAIMAQ, enajenacion de bienes (el camion)
    "TOGE780305LJ4": "85",  # Eduardo Torres, servicio con operador con confirmado
    "ASE931116231": "85",   # AXA
}


def sembrar():
    guardar_valor_empresa(EMPRESA, "diot_tipo_operacion", TIPO_OPERACION_POR_RFC)
    print(f"Tipo de operacion sembrado para {EMPRESA}: {TIPO_OPERACION_POR_RFC}")


if __name__ == "__main__":
    sembrar()
