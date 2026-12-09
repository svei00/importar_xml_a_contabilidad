import json
import pandas as pd
import os

from contabilidad.diot_redondeo import redondear_cff, base_minima_para_iva
from configuracion.config_empresa import obtener_config_empresa

# ---------------------------------------------------------------------------
# DIOT 2025 (carga por lotes, 54 columnas separadas por pipe).
#
# Fase 8 (HANDOFF_DIOT_8_EXENTOS_Y_CUENTAS.md): esta version reemplaza a la
# anterior. diot-2025-script (otro repo) es la fuente de verdad de las
# reglas de la DIOT (decision de Svei); aqui se porta su diseno adaptado a
# que la entrada es XML y no el libro de Excel. Si se encuentra un error en
# una regla que tambien existe alla, el fix se hace alla primero.
#
# Reglas clave:
#   * UNA fila por RFC de proveedor (agregado del mes); ya no se separa por
#     tipo de operacion (antes un mismo RFC con factura y REP podia salir en
#     dos renglones distintos).
#   * Tipo de tercero SIEMPRE 04 (nacional). 05/15 eran codigo muerto: un
#     emisor de CFDI nunca es XEXX ni XAXX.
#   * Base CONTABLE = flujo de efectivo (PUE pagadas en el mes + REP
#     recibidos). Las PPD NO pagadas (sin REP) NO se incluyen.
#   * RFC de contribuciones de gobierno (IMSS, INFONAVIT, etc.) NUNCA entran:
#     no son proveedores con IVA (ver diot_rfcs_excluidos en config_empresa).
#   * Col 54 "Manifiesto efectos fiscales" queda VACIA (decision confirmada
#     por Svei 16/11/2026; diot-2025-script tambien la deja vacia).
#
# Mapa OFICIAL de las 54 columnas -- "Instructivo para el armado del archivo de
# carga masiva - DIOT", SAT, enero 2025, seccion 3. (1-index del SAT -> 0-index
# de Python). El bloque de IVA se divide en TRES secciones: 3.3 IVA
# ACREDITABLE, 3.4 IVA NO ACREDITABLE, 3.5 Datos adicionales.
#
# 3.1 Datos del tercero declarado
#   1  c[0]  Tipo de tercero (04 nacional, siempre en este generador)
#   2  c[1]  Tipo de operacion (nacional: 02/03/06/08/85)
#   3  c[2]  RFC
#
# 3.2 Valor de los actos o actividades   [Valor total, DDB] x 5 secciones
#   8  c[7]  Valor total pagado / Region Fronteriza Norte 8%
#  12  c[11] Valor total pagado / tasa general 16%           <-- BASE principal
#  13  c[12] DDB / tasa general 16%                          <-- notas de credito
#
# 3.3 IVA ACREDITABLE   [Exclusiv. gravadas, Asociado a proporcion] x 5 secciones
#  18  c[17] Exclusivamente de actividades gravadas / RFN 8%  <-- IVA ACRED 8%
#  22  c[21] Exclusivamente de actividades gravadas / 16%     <-- IVA ACRED 16%
#
# 3.5 Datos adicionales
#  48  c[47] IVA retenido por el contribuyente
#  50  c[49] Actos o actividades pagados por los que no se pagara el IVA (exentos)
#  51  c[50] Demas actos o actividades pagados a la tasa del 0% de IVA
#  54  c[53] Manifiesto efectos fiscales = VACIO (decision de Svei)
# (las demas reservadas: van vacias pero con su pipe).
# ---------------------------------------------------------------------------

TIPO_TERCERO_NACIONAL = "04"
TIPO_OPERACION_POR_OMISION = "85"

CAMPO_TIPO_TERCERO = 1
CAMPO_TIPO_OPERACION = 2
CAMPO_RFC = 3
CAMPO_VALOR_ACTOS_8_NORTE = 8
CAMPO_VALOR_ACTOS_16 = 12
CAMPO_DDB_16 = 13
CAMPO_IVA_ACREDITABLE_8_NORTE = 18
CAMPO_IVA_ACREDITABLE_16 = 22
CAMPO_IVA_RETENIDO = 48
CAMPO_ACTOS_EXENTOS = 50
CAMPO_ACTOS_TASA_CERO = 51
TOTAL_DE_CAMPOS = 54

# Region del estimulo fiscal de IVA 8% (misma decision que diot-2025-script,
# diot/region_fronteriza.py, P2 2026-11-11): todo el 8% se reporta como
# frontera NORTE; si el CP de expedicion es de la frontera SUR, solo se avisa.
PREFIJOS_CP_FRONTERA_SUR = {"24", "29", "30", "77", "86"}


def _aviso_si_parece_frontera_sur(rfc, codigo_postal):
    cp = str(codigo_postal or "").strip()
    if cp[:2] not in PREFIJOS_CP_FRONTERA_SUR:
        return None
    return (f"{rfc} trae IVA 8% y expide desde CP {cp} (¿frontera SUR?). "
            f"El TXT lo reporta como frontera NORTE: revisar.")


def _moneda_extranjera_del_rep(r):
    """None si el REP esta en MXN (o no es REP); si no, la moneda que trae."""
    if str(r.get("tipo", "")).strip().upper() != "P":
        return None
    try:
        pagos = json.loads(r.get("pagos_json") or "[]")
    except (TypeError, ValueError):
        return None
    for pago in pagos:
        moneda = str(pago.get("moneda_p") or "").strip().upper()
        if moneda and moneda != "MXN":
            return moneda
    return None


def _bolsa_vacia(rfc, nombre):
    return {
        "RFC": rfc, "Nombre": str(nombre), "cp": "",
        "base_16": 0.0, "iva_16": 0.0, "ddb_16": 0.0,
        "base_8": 0.0, "iva_8": 0.0,
        "exento": 0.0, "tasa_cero": 0.0, "iva_retenido": 0.0,
    }


def generar_diot(df, empresa_rfc):
    """
    Agrega los comprobantes RECIBIDOS en UNA fila por RFC de proveedor, sobre
    base de FLUJO (PUE pagadas + REP), devolviendo el DataFrame que se ve en
    el Excel (pestaña DIOT_LISTA) y que consume exportar_txt_sat.

    empresa_rfc decide, via settings.json (empresas.<rfc>.diot_tipo_operacion
    y .diot_rfcs_excluidos), el tipo de operacion por proveedor y que RFC se
    excluyen por ser contribuciones de gobierno sin IVA.
    """
    config = obtener_config_empresa(empresa_rfc)
    tipos_operacion = config.get("diot_tipo_operacion") or {}
    rfcs_excluidos = {str(r).strip().upper() for r in (config.get("diot_rfcs_excluidos") or [])}

    acc = {}
    avisos = []

    def slot(rfc, nombre):
        if rfc not in acc:
            acc[rfc] = _bolsa_vacia(rfc, nombre)
        return acc[rfc]

    for _, r in df.iterrows():
        tipo = str(r.get("tipo", "")).strip().upper()
        metodo = str(r.get("metodo_pago", "")).strip().upper()

        # Nominas y traslados nunca van a DIOT.
        if tipo in ("N", "T"):
            continue
        # PPD sin pagar (factura I marcada PPD) NO entra: entrara via su REP.
        if tipo == "I" and metodo == "PPD":
            continue
        # Solo cuentan: facturas PUE (pagadas) y los REP (tipo P). Las notas
        # de credito (E) tambien se leen, aparte, mas abajo.
        if tipo not in ("I", "P", "E"):
            continue

        rfc = str(r.get("rfc_emisor", "")).strip().upper()
        if not rfc or rfc in rfcs_excluidos:
            continue

        # Un REP en moneda distinta de MXN no se convierte aun (Fase 7 solo
        # lo expone); se excluye con aviso en vez de sumarlo sin convertir.
        moneda = _moneda_extranjera_del_rep(r)
        if moneda:
            monto = float(r.get("total", 0) or 0)
            avisos.append(f"{rfc}: REP en {moneda} por {monto:,.2f} excluido de la DIOT "
                          f"(no se convierte a MXN todavia).")
            continue

        nombre = r.get("nombre_emisor", "")
        s = slot(rfc, nombre)
        if not s["cp"]:
            s["cp"] = r.get("cp", "")

        iva_16 = float(r.get("iva_16", 0) or 0)
        iva_8 = float(r.get("iva_8", 0) or 0)
        base_16 = float(r.get("base_16", 0) or 0)
        base_8 = float(r.get("base_8", 0) or 0)
        exento = float(r.get("base_exento", 0) or 0)
        tasa_cero = float(r.get("base_tasa0", 0) or 0)
        # Retencion de IVA: de la factura PUE (ret_iva) o del REP (ret_iva_rep,
        # Fase 7). Cierra R8: antes la retencion de una PPD se perdia porque
        # la factura se saltaba y el REP no la leia.
        ret_iva = float(r.get("ret_iva", 0) or 0) + float(r.get("ret_iva_rep", 0) or 0)

        if tipo == "E":
            # Nota de credito recibida: se conserva el comportamiento de hoy
            # (campo 13, DDB) mientras no se decida la regla completa (P6 del
            # handoff: restar tambien del IVA acreditable). Se avisa siempre.
            ddb = base_16 if base_16 else (iva_16 / 0.16 if iva_16 else 0.0)
            if ddb:
                s["ddb_16"] += ddb
                avisos.append(f"{rfc}: nota de credito recibida por {ddb:,.2f} "
                              f"(campo 13); no se resto del IVA acreditable.")
            continue

        s["base_16"] += base_16
        s["iva_16"] += iva_16
        s["base_8"] += base_8
        s["iva_8"] += iva_8
        s["exento"] += exento
        s["tasa_cero"] += tasa_cero
        s["iva_retenido"] += ret_iva

        if iva_16 and iva_8:
            aviso_mixta = (f"{rfc} tiene una factura o REP con IVA 16% e IVA 8% a la vez: "
                           f"verificar contra el XML.")
            if aviso_mixta not in avisos:
                avisos.append(aviso_mixta)
        if iva_8:
            aviso_frontera = _aviso_si_parece_frontera_sur(rfc, s["cp"])
            if aviso_frontera and aviso_frontera not in avisos:
                avisos.append(aviso_frontera)
        if ret_iva:
            aviso_ret = f"{rfc}: retencion de IVA por {ret_iva:,.2f} (sumada al campo 48)."
            if aviso_ret not in avisos:
                avisos.append(aviso_ret)

    filas, omitidos = [], []
    for rfc in sorted(acc):
        s = acc[rfc]
        base_16 = redondear_cff(s["base_16"])
        iva_16 = redondear_cff(s["iva_16"])
        ddb_16 = redondear_cff(s["ddb_16"])
        base_8 = redondear_cff(s["base_8"])
        iva_8 = redondear_cff(s["iva_8"])
        exento = redondear_cff(s["exento"])
        tasa_cero = redondear_cff(s["tasa_cero"])
        iva_retenido = redondear_cff(s["iva_retenido"])

        # Invariante del validador del SAT: sube la base al minimo entero tal
        # que trunc(base x tasa) >= iva (ver diot_redondeo.py).
        base_16 = base_minima_para_iva(base_16, iva_16, 16)
        base_8 = base_minima_para_iva(base_8, iva_8, 8)

        # Se omite el renglon SOLO si, ya redondeado, todo quedo en cero
        # (R4: un proveedor que solo tiene exentos o tasa 0% SI sale).
        if not any((base_16, iva_16, ddb_16, base_8, iva_8, exento, tasa_cero, iva_retenido)):
            omitidos.append((rfc, s["Nombre"]))
            continue

        filas.append({
            "RFC": rfc, "Nombre": s["Nombre"],
            "TipoOperacion": tipos_operacion.get(rfc, TIPO_OPERACION_POR_OMISION),
            "Base16": base_16, "IVA_Acred16": iva_16, "DDB16": ddb_16,
            "Base8": base_8, "IVA_Acred8": iva_8,
            "BaseExento": exento, "Base0": tasa_cero,
            "RetIVA": iva_retenido,
        })

    for aviso in avisos:
        print(f"[AVISO] {aviso}")

    if omitidos:
        print(f"[AVISO] {len(omitidos)} tercero(s) SIN IVA/base omitidos de la DIOT "
              f"(no son operaciones de proveedor con IVA; revisa si alguno es proveedor EXENTO):")
        for rfc, nom in omitidos:
            print(f"   - {rfc}  {str(nom)[:45]}")

    return pd.DataFrame(filas)


def exportar_txt_sat(df_diot, mes, anio, tipo_decl, output_dir):
    """
    Escribe el TXT de carga por lotes (54 columnas, pipe, CRLF explicito).
    Una linea por fila ya agregada de generar_diot. Devuelve la ruta del
    archivo (o None si vacio).
    """
    if df_diot is None or df_diot.empty:
        print("[AVISO] DIOT vacía: no se generó archivo.")
        return None

    meses_str = {"01": "Ene", "02": "Feb", "03": "Mar", "04": "Abr", "05": "May",
                 "06": "Jun", "07": "Jul", "08": "Ago", "09": "Sep", "10": "Oct",
                 "11": "Nov", "12": "Dic"}
    mes_str = str(mes).zfill(2)
    nombre_mes = meses_str.get(mes_str, "Mes")
    filename = f"{mes_str}. {nombre_mes} {anio} {tipo_decl} DIOT.txt"
    filepath = os.path.join(output_dir, filename)

    n = 0
    # newline="" + "\r\n" explicito: el fin de linea no depende de que se
    # corra en Windows (R6 de ARQUITECTURA).
    with open(filepath, "w", encoding="utf-8", newline="") as f:
        for _, r in df_diot.iterrows():
            c = [""] * TOTAL_DE_CAMPOS

            c[CAMPO_TIPO_TERCERO - 1] = TIPO_TERCERO_NACIONAL
            c[CAMPO_TIPO_OPERACION - 1] = str(r.get("TipoOperacion", TIPO_OPERACION_POR_OMISION))
            c[CAMPO_RFC - 1] = str(r.get("RFC", ""))

            if r.get("Base16") or r.get("IVA_Acred16"):
                c[CAMPO_VALOR_ACTOS_16 - 1] = str(int(r.get("Base16", 0)))
                c[CAMPO_IVA_ACREDITABLE_16 - 1] = str(int(r.get("IVA_Acred16", 0)))
            if r.get("DDB16"):
                c[CAMPO_DDB_16 - 1] = str(int(r.get("DDB16", 0)))
            if r.get("Base8") or r.get("IVA_Acred8"):
                c[CAMPO_VALOR_ACTOS_8_NORTE - 1] = str(int(r.get("Base8", 0)))
                c[CAMPO_IVA_ACREDITABLE_8_NORTE - 1] = str(int(r.get("IVA_Acred8", 0)))
            if r.get("RetIVA"):
                c[CAMPO_IVA_RETENIDO - 1] = str(int(r.get("RetIVA", 0)))
            if r.get("BaseExento"):
                c[CAMPO_ACTOS_EXENTOS - 1] = str(int(r.get("BaseExento", 0)))
            if r.get("Base0"):
                c[CAMPO_ACTOS_TASA_CERO - 1] = str(int(r.get("Base0", 0)))

            # Campo 54 (Manifiesto efectos fiscales): vacio a proposito,
            # decision confirmada por Svei el 16/11/2026.

            f.write("|".join(c) + "\r\n")
            n += 1

    print(f"[OK] DIOT (54 col, {n} terceros agregados) generada: {os.path.abspath(filepath)}")
    return filepath
