# HANDOFF: DIOT 8% / exentos / tasa 0 / retenciones, tipo de operación y cuentas de IA

Decisiones confirmadas por Svei (16/11/2026): forma 99 queda PENDIENTE; campo 54 vacío y redondeo según diot-2025-script (Art. 20 CFF: de 1 a 50 centavos baja, de 51 a 99 sube; por eso AXA 13,425.50 queda en 13425).

Para una sesión nueva de Claude Code. Solo se toca `importar_xml_a_contabilidad`.
Fases 7 a 10 (después de `test_fase_6_excepciones.py`). Una fase = un commit.
Leer antes: `ARQUITECTURA.md` §4 (diagnóstico DIOT, brechas G1-G13) y §6.4 (diseño DIOT v2).
Este documento no contradice ese diagnóstico: aterriza lo que el caso real de octubre 2026 mostró.

## 1. Contexto y caso de regresión

La corrida de recibidas de octubre 2026 (EEA251205CR8, 2026-10) dejó cuatro problemas:

1. La DIOT omitió a Eduardo Torres (TOGE780305LJ4) porque el parser ignora el 8% en los REP.
2. La DIOT pone tipo de operación 85 a todos los proveedores.
3. La IA propuso cuentas absurdas (pasivo como gasto, activo fijo para derechos).
4. Se asumió banco como origen de pagos sin movimiento bancario, y la ruta de salida confundió.

Carpeta de prueba: `$HOME/mnt/EEA251205CR8/Recibidas/2026/10` (XML reales, solo lectura; **no copiarlos al repo**, usar XML sintéticos en tests).

Datos del XML real que dispararon el bug (REP `355cb380-14d6-46db-901d-e877325e9e28.xml`):

- Pago 2026-10-24, `Monto=11912.40`, `FormaDePagoP=03`, `MonedaP=MXN`, un `DoctoRelacionado` (factura A-4176, UUID `FCB311AD-...`, PPD, 8%).
- `pago20:TrasladoP BaseP=11030.000000 ImporteP=882.400000 ImpuestoP=002 TasaOCuotaP=0.080000 TipoFactorP=Tasa`. El mismo importe está en `TrasladoDR`.
- Conceptos de la factura: renta de retroexcavadora y camión de volteo por hora (ClaveProdServ 72102900), es decir arrendamiento, tipo de operación 06.

### Líneas DIOT: hoy y esperadas

Mapa de campos: el de `diot.py` líneas 14-69 (idéntico al de `diot-2025-script/diot/layout_txt.py`). Campo N del SAT = `c[N-1]` en Python.
Campo 8 `c[7]` base RFN 8%; campo 12 `c[11]` base 16%; campo 18 `c[17]` IVA RFN 8%; campo 22 `c[21]` IVA 16%; campo 54 `c[53]` = vacío (decisión confirmada, ver bullet Campo 54 abajo).

Hoy (la corrida produjo solo estas dos; TOGE no aparece; el campo 54 sale "01" y la fase 8 lo corrige):

```
04|85|ASE931116231|||||||||13426||||||||||2148||||||||||||||||||||||||||||||||01
04|85|FAI131204TE7|||||||||327586||||||||||52414||||||||||||||||||||||||||||||||01
```

Esperadas después de las fases 7 y 8 (54 campos, verificadas contando campos):

```
04|85|ASE931116231|||||||||13425||||||||||2148||||||||||||||||||||||||||||||||
04|02|FAI131204TE7|||||||||327586||||||||||52414||||||||||||||||||||||||||||||||
04|85|TOGE780305LJ4|||||11030||||||||||882||||||||||||||||||||||||||||||||||||
```

- AXA no cambia (85, 16%).
- FAIMAQ cambia solo el campo 2 a 02 (enajenación de bienes: el camión).
- TOGE sale nueva: campo 2 = 85 (servicio con operador, confirmado por Svei), campo 8 = 11030, campo 18 = 882 (882.40 redondea a 882 por Art. 20 CFF; base 11030 ya cumple `trunc(11030*0.08)=882 >= 882`).
- Los renglones salen ordenados por RFC, un renglón por RFC.
- Campo 54: **decisión confirmada por Svei (16/11/2026): queda vacío**, como en `diot-2025-script` (fuente de verdad). Este repo escribe hoy "01" y la fase 8 lo corrige. Cierra el pendiente P1 de ARQUITECTURA §4.4.

Además, después de la fase 8 el aviso `[AVISO] N tercero(s) SIN IVA/base omitidos` ya no debe listar IMSS, INFONAVIT ni SPC (Hacienda Jalisco). Si no queda nadie, no se imprime.

## 2. Resumen de lo que ya hace diot-2025-script (fuente de verdad)

Ojo: ese repo **no lee XML**. Lee el libro Excel *Registro de Facturación* (hojas `RecibidasXML` y `PagosRecibidasXML`), donde las columnas ya vienen separadas por tasa. Se porta la regla, no el código de lectura.

| Tema | Dónde | Regla |
|---|---|---|
| 8% en facturas | `diot/facturas.py::importes_tasa_8` | A (bancarizada): base = SubTotal - Descuento; B o factura mixta 16%+8%: base = IVA8 / 0.08 |
| 8% en REP | `diot/rep.py::importes_de_rep`, columnas `IVA 8 Base` / `IVA 8 Importe` (`diot/columnas.py::columnas_de_rep`) | Importes por documento relacionado, divididos entre `EquivalenciaDR` (vacía o 0 = 1) |
| Región | `diot/region_fronteriza.py` | Todo 8% va a frontera NORTE (campos 8 y 18). Aviso si CP de expedición empieza con 24, 29, 30, 77, 86 |
| Exentos (campo 50) | `diot/facturas.py::es_factura_exenta`, `importe_exento`; REP: `IVA Excento Base` | Facturas: heurística del libro (colegiatura) mientras no haya base por tasa del XML. REP: base exenta convertida |
| Tasa 0 (campo 51) | `diot/rep.py::importes_de_rep` (`IVA Cero Base`) | Solo REP. Facturas: 0 con nota "capturar a mano" (decisión P4 de ese repo) |
| Retención IVA (campo 48) | `facturas.importes_de_factura` (`Retenido IVA`); `rep.py` suma todas las columnas `Ret IVA * Importe` (`columnas_de_retencion_iva`) | Se suma al campo 48 con aviso |
| Redondeo | `diot/redondeo.py::redondear_cff`, `base_minima_para_iva` | Art. 20 CFF por proveedor (0.01-0.50 baja, 0.51-0.99 sube; **no** `round()` bancario). Luego base mínima entera tal que `(base*tasa)//100 >= IVA` (validador SAT trunca; rechazó una carga en mayo 2026) |
| Tipo de operación | `diot/archivo_salida.py::cargar_tipos_operacion`, `diot/construir.py::armar_renglones` | `diot_rfc_op.csv` (columnas `RFC,Op`), por omisión 85. Un renglón por RFC |
| Renglón vacío | `construir.py::armar_renglones` + `ImportesEnteros.esta_vacio` | Se omite después de redondear |
| Avisos | `construir.py::revisar_factura/revisar_rep` | Mixta 16+8, REP sobre factura PUE (cuenta doble igual que el SAT), retención en REP, CP frontera sur |
| Archivo | `archivo_salida.py::escribir_txt` | UTF-8, separador `|`, fin de línea CRLF explícito |

Commits de referencia: `cc882fa` (fase 2, 8% RFN), `4c44706` (fase 3, exentos, tasa 0 y retenciones de REP), `2f0786e` (fase 4, conciliación; fuera de alcance aquí), `7959cbd` (Art. 20 CFF décimo párrafo).

## 3. Cosas que la verificación de este handoff corrigió o precisó

Léelas antes de implementar; cambian el plan:

- **`sembrar_historial` NO entrena la IA.** `sembrar_historial.py` guarda solo qué comprobantes ya se contabilizaron (registro de reexpediciones); su docstring dice a propósito que no guarda cuentas. La IA aprende solo de la tabla `etiquetas`, que se llena con el botón "Aprender del Excel corregido" (`main.py::learn_from_excel_ui`, línea ~360 `upsert_etiqueta`). Para que aprenda de meses buenos hay que cargar ahí el Excel/pólizas ya corregidos de meses anteriores, o poblar las cuentas fijas por proveedor (fase 9).
- **Por qué la IA aprendió pasivos.** `etiquetas` de EEA251205CR8 tiene 5 filas: 15401000 x1, 21101000 x1, 21103000 x2, 21304000 x1. `learn_from_excel_ui` toma la línea de mayor monto de cada póliza aprendible, y `prefijos_excluir` (`main.py:323`) solo excluye 101, 102, 105, 118, 119, 201, 205, 208, 209. Cuentas 211 y 213 (pasivos de cuotas e ISN) pasan el filtro y se aprendieron como si fueran gasto.
- **`alias_terceros.cuenta_gasto` está vacío para los 13 proveedores** de la BD de EEA251205CR8 (`empresas/EEA251205CR8/conta_ml.db`). La infraestructura de la Fase 4 existe (`db.py::set_alias_cuenta_gasto`, `get_cuentas_gasto`, `main.py:84`) pero nunca se sembró. No hay mapa en `settings.json` ni en `config_empresa.py`. FAIMAQ, AXA y Eduardo ya existen como alias (shortnames FAIMAQ, AXA, EDUARDO).
- **La forma de pago 99 ya avisa.** `formas_de_pago.py:26-30` mapea 99 a banco con `advertir: True` (excepción INFORMATIVA `FORMA_PAGO_ADVERTIDA`). Lo que falta no es el aviso sino que asume banco y no marca "verificar origen".
- **PENDIENTE sí registra excepción** cuando viene de `formas_de_pago.py` o `cuotas_patronales.py` (BLOQUEANTE al colector). Por eso la ausencia de la hoja EXCEPCIONES no se explica por el código actual: ver fase 10, punto de diagnóstico. Una cuenta PENDIENTE que viene de IA o de `cuentas_def` no registra nada en el colector.
- **El Excel solo con RESUMEN y BASE no es el flujo actual.** `export.py::exportar` (líneas 496-560) siempre escribe además POLIZAS_CONTPAQI. Si el archivo tenía solo dos hojas, o es una versión vieja, o `exportar` falló a medio escribir (pandas guarda lo escrito hasta la excepción). Reproducir primero (fase 10).
- **La póliza del REP también pierde el 8%.** `export.py:134` calcula `iva = iva_16 + iva_8`. Con `iva_8 = 0` en el REP de Eduardo, la póliza del pago no trae IVA acreditable de 882.40. Arreglar el parser (fase 7) corrige póliza y DIOT; hay que revisar que la póliza del REP cuadre con la base nueva (`export.py:378-384` calcula la base del REP solo con `iva_16`; revisar).
- **Hay otro bug de agrupación.** `diot.py::generar_diot` (líneas 115-128) agrupa por `(tipo_tercero, tipo_operacion, RFC)` y el tipo sale de palabras del primer concepto (`determinar_tipo_operacion`, líneas 84-104; en REP el concepto es "Complemento de Pago (REP)", siempre 85). Un RFC con facturas y REP puede partirse en dos renglones (06 y 85). La fase 8 lo cierra al agrupar solo por RFC.
- Redondeo actual: `_ent` (diot.py:195-201) usa `int(round(x))`, que en Python es redondeo bancario (0.5 baja a 0, 2.5 a 2). Es G5 de ARQUITECTURA; se cierra en fase 8. Decisión confirmada: `_ent` se reemplaza por `redondear_cff` y `base_minima_para_iva` de diot-2025-script; no queda ningún `round()` en la ruta de la DIOT.
- Fin de línea: `diot.py:222` abre con `open(filepath, "w", encoding="utf-8")` y escribe `"\n"` (línea 255). R6 de ARQUITECTURA; se cierra en fase 8.

## 4. Fase 7: parser de impuestos (8%, tasa 0, exento, RetencionP)

### Archivo y función
`xml_processor.py::parse_xml` (línea 42).

- Bloque global de traslados: líneas 83-99 (`for t in nodo_impuestos_global.findall('.//Traslado')`). Compara `TasaOCuota` como texto (`"0.160000"`).
- Bloque de REP: línea 115, `elif tag == 'TrasladoP'`, solo suma si `TasaOCuotaP == "0.160000"`. **Este es el bug.**
- Dict de retorno: líneas 130-144. Hoy `iva_exento` (línea 78) nunca se llena.

### Qué cambiar
1. Crear `impuestos_del_cfdi.py` (módulo nuevo, sin dependencias, solo stdlib) con una función pura `clasificar_traslado(impuesto, tipo_factor, tasa_texto, base, importe)` que devuelve una de: `iva_16`, `iva_8`, `iva_0`, `exento`, `ieps`, `otro`. La tasa se compara **como número** (`round(float(t), 6)`: 0.16, 0.08, 0.0), no como texto. `TipoFactor="Exento"` no trae `TasaOCuota` ni `Importe`: la base va a exento. `Tasa` con 0.000000 va a tasa 0 (base, importe 0).
2. En `parse_xml`, usar esa función en los dos lugares (traslado global de factura y `TrasladoP` de REP). Para REP leer `ImpuestoP`, `TipoFactorP`, `TasaOCuotaP`, `BaseP`, `ImporteP`.
3. **Agregar columnas nuevas al dict de retorno y conservar las actuales con el mismo significado** (ARQUITECTURA §6.4.1): `base_16`, `base_8`, `base_exento`, `base_tasa0`, `ret_iva_rep`, `ret_isr_rep`. Para REP, `iva_8` pasa a llenarse (lo usa `export.py:134`; es el fix de la póliza). Para factura, `iva_exento` sigue en 0 (no es IVA) y la base exenta va en `base_exento`.
4. `RetencionP` (nodo `pago20:RetencionesP/RetencionP`, `ImpuestoP` 001 ISR / 002 IVA, `ImporteP`): sumar a `ret_iva_rep` y `ret_isr_rep`. **No** sumarlas a `ret_iva`/`ret_isr` en esta fase: las pólizas de REP las usan en `export.py:380-382` y cambiarían asientos. Decidir con Svei si deben moverse (tema de póliza, no de DIOT).
5. Moneda: leer `MonedaP`, `TipoCambioP`, y por `DoctoRelacionado` `MonedaDR`, `EquivalenciaDR`. Guardarlos (en `pagos_json` ya existe una lista por pago; ver `extraer_pagos`, línea 11). **Esta fase no convierte** nada; solo expone. Con `MonedaP != MXN`, el REP debe quedar fuera de la DIOT con aviso en la fase 8 (regla de `diot/rep.py::motivo_para_excluir_rep`).
6. Base de factura: si el nodo `Traslado` trae `Base`, usarla; si no, respaldo IVA / tasa.
7. Cuidado con doble conteo: `TrasladoP` es la suma por pago; `TrasladoDR` es por documento. Con dos o más `DoctoRelacionado` en un mismo `Pago` ambos suman lo mismo. Usar solo `TrasladoP` (ya está en la moneda del pago) y no mezclar con `TrasladoDR`.

### Cómo lo resuelve diot-2025-script
`diot/rep.py::importes_de_rep` y `diot/facturas.py::importes_de_factura` entregan un `ImportesPorTasa` (`diot/acumulados.py`) con `base_16, iva_16, base_8, iva_8, exento, tasa_cero, iva_retenido`. Portar esa misma bolsa como estructura del parser.

### Test a agregar
`tests/test_fase_7_impuestos_parser.py`, con XML sintéticos escritos a `tmp_path` (ver cómo `test_fase_1_cimientos.py` arma XML):

- `test_rep_con_trasladop_8_llena_iva_8_y_base_8` (el caso Eduardo: BaseP 11030, ImporteP 882.40, 0.080000).
- `test_rep_con_trasladop_16_sigue_igual`.
- `test_rep_con_trasladop_exento_llena_base_exento`.
- `test_rep_con_trasladop_tasa_cero_llena_base_tasa0`.
- `test_rep_con_retencionp_llena_ret_iva_rep_sin_tocar_ret_iva`.
- `test_factura_con_traslado_exento_en_nodo_global`.
- `test_factura_con_traslado_0_por_ciento`.
- `test_tasa_se_compara_como_numero` (`0.16` y `0.160000` dan lo mismo).
- `test_columnas_existentes_no_cambian_en_factura_16` (regresión: `iva_16`, `iva_8`, `ret_iva`, `ret_isr`, `ieps`).

### Criterio de aceptación
Correr el parser sobre `355cb380-...xml` da `iva_8 = 882.4`, `base_8 = 11030`, `iva_16 = 0`. Las 9 pruebas pasan junto con las existentes. La póliza del REP de Eduardo ya incluye el IVA acreditable de 882.40.

Commit: `Fase 7: parser lee IVA 8 exento tasa 0 y retenciones de REP`

## 5. Fase 8: DIOT (columnas, exclusión silenciosa, tipo de operación por RFC, avisos)

### Archivo y función
`diot.py`: `generar_diot` (107-192), `determinar_tipo_operacion` (84-104), `_ent` (195-201), `exportar_txt_sat` (204-259). Llamada en `main.py:261-264`.

### Qué cambiar
1. **Agrupar solo por RFC** (clave del acumulador, líneas 115-128). Tipo de tercero siempre 04 (ARQUITECTURA §4.2 R5: 05 y 15 son código muerto).
2. **Acumular por tasa** leyendo las columnas nuevas de la fase 7: `base_16`/`iva_16`, `base_8`/`iva_8`, `base_exento` (campo 50), `base_tasa0` (campo 51), retenciones (campo 48: `ret_iva` de facturas PUE + `ret_iva_rep` de REP, con aviso). Si el XML no trae `Base`, respaldo IVA / tasa. Escribir 8% en campos 8 y 18 (`c[7]`, `c[17]`), exentos en 50 (`c[49]`), tasa 0 en 51 (`c[50]`). Quitar el comentario "el parser no captura iva_exento aún" (línea ~248).
3. **Redondeo**: portar `diot/redondeo.py` completo (`redondear_cff`, `base_minima_para_iva`) a un módulo nuevo `diot_redondeo.py` y reemplazar `_ent`. Aplicarlo por proveedor y luego la invariante de base mínima para 16% y 8%. Decisión confirmada (16/11/2026): diot-2025-script es la fuente de verdad; se usa la regla de Art. 20 CFF tal como está en `redondear_cff` (0.01 a 0.50 baja, 0.51 a 0.99 sube, a pesos enteros). Con esa regla la DIOT quedó unos 4 pesos distinta del portal, pero concilió en términos estrictos; la regla se mantiene.
4. **Tipo de operación por RFC**: leer `empresas.<RFC>.diot_tipo_operacion` de `settings.json` vía `config_empresa.obtener_config_empresa` (mapa `{RFC: "02"|"03"|"06"|"85"}`, 85 por omisión). Quitar `determinar_tipo_operacion` por palabras. Sembrar en `settings.json` para EEA251205CR8: `FAI131204TE7: "02"`, `TOGE780305LJ4: "85"` (servicio con operador), `ASE931116231: "85"`. No se porta el CSV: la app ya guarda configuración por empresa (`config_empresa.py`) y evitamos otro archivo suelto.
5. **Exclusión silenciosa de contribuciones**: nueva llave de empresa `diot_rfcs_excluidos` (por omisión, en `config_empresa.VALORES_POR_DEFECTO`): unión de `cuotas_patronales.rfcs` (IMS421231I45, INF7205011ZA), `SPC130227L99` (Hacienda Pública Jalisco) y el RFC del SAT. Esos RFC se excluyen antes de acumular y **no** se listan en el aviso. Mantener la omisión de renglones vacíos, pero ahora **después de redondear**, y ya no tirar a un proveedor que solo tiene exentos o tasa 0 (R4).
6. **Aviso solo de proveedores reales**: el `[AVISO] ... SIN IVA/base omitidos` solo lista RFC no excluidos que quedaron en cero. Avisos nuevos (como lista, impresos al final): REP en moneda distinta de MXN (excluido, con RFC y monto), IVA 8% con CP de expedición 24/29/30/77/86 (`diot/region_fronteriza.py`), factura mixta 16+8, retención de REP.
7. **Pólizas bloqueadas** (R1 de ARQUITECTURA) **fuera de alcance aquí**; no cambiar qué filas entran a `generar_diot`.
8. **Fin de línea** CRLF explícito: `open(..., "w", encoding="utf-8", newline="")` y escribir `"\r\n"` (como `diot/archivo_salida.py::escribir_txt`).
9. Quitar el generador muerto `export.py::generar_archivo_diot_sat` (323-431, R7) solo si se hace en este mismo commit sin tocar nada más; si estorba, dejarlo.

### Cómo lo resuelve diot-2025-script
`diot/construir.py::armar_renglones` y `redondear_proveedor`; `diot/layout_txt.py::armar_renglon` (campos 8, 12, 18, 22, 48, 50, 51); `diot/archivo_salida.py::cargar_tipos_operacion`; `diot/rep.py::motivo_para_excluir_rep` (moneda); `diot/region_fronteriza.py`.

### Test a agregar
`tests/test_fase_8_diot.py` (llamar `generar_diot` con un DataFrame sintético y leer el TXT que escribe `exportar_txt_sat` a `tmp_path`):

- `test_rep_8_por_ciento_sale_en_campos_8_y_18` (el renglón esperado de TOGE de la sección 1, comparado campo por campo).
- `test_tipo_operacion_sale_del_mapa_por_rfc` (06, 02 y 85 por omisión).
- `test_un_rfc_con_factura_y_rep_da_un_solo_renglon`.
- `test_exento_va_al_campo_50_y_tasa_cero_al_51`.
- `test_proveedor_solo_exento_no_se_omite`.
- `test_retencion_de_rep_suma_al_campo_48`.
- `test_imss_infonavit_y_spc_no_salen_ni_se_avisan` (capturar stdout con `capsys`: no debe aparecer `SIN IVA/base` si solo hay excluidos).
- `test_aviso_lista_solo_proveedores_reales`.
- `test_redondeo_art_20_cff_050_baja_051_sube`.
- `test_base_minima_sube_cuando_trunc_del_sat_da_menos_que_el_iva` (caso de mayo 2026: base 1254, IVA 201 queda en base 1257).
- `test_txt_termina_en_crlf_y_trae_54_campos` (leer en modo binario; el campo 54 de cada renglón va vacío).
- `test_rep_en_moneda_extranjera_se_excluye_con_aviso`.

### Criterio de aceptación
Con los XML de octubre (o su versión sintética en el test) el TXT trae las tres líneas de la sección 1. El aviso de omitidos no menciona IMSS, INFONAVIT ni SPC.

Commit: `Fase 8: DIOT con 8 por ciento exentos y tipo de operacion por RFC`

## 6. Fase 9: guardarraíles de cuentas de IA, cuentas fijas por proveedor, umbral

### Archivo y función
`main.py::clasificar_y_validar_filas` (52-105), líneas 83-88 (orden cuenta fija, IA, `gastos_generales`). `ml_model.py::predict` (62-76) y `train` (32-59). `db.py::set_alias_cuenta_gasto` (143), `get_cuentas_gasto` (155). `main.py:323` (`prefijos_excluir`). `export.py::generar_sugerencia` (221-233).

### Qué cambiar
1. **Cuentas fijas por proveedor, sembradas**. Mapa inicial de EEA251205CR8 (guardar con `set_alias_cuenta_gasto` desde un script de una sola corrida `sembrar_cuentas_gasto.py`, y también ofrecerlo en `administrar_alias_ui`, `main.py:541`):
   - `TME840315KT6` TELMEX -> `60350000`
   - `CFE370814QI0` CFE -> la que ya usa la empresa (`20101002`, según el registro; **confirmar con Svei** que es la cuenta de gasto y no de proveedor)
   - `ASE931116231` AXA -> `10901000` (seguros pagados por anticipado; la amortización a `60357000` es una póliza aparte, fuera de alcance)
   - `FAI131204TE7` FAIMAQ -> `15401000` (camión, equipo de transporte)
   - `TOGE780305LJ4` Eduardo Torres -> `60345000` (servicio de maquinaria con operador; cuenta del catálogo usada en octubre)
   - Cuentas de derechos de Jalisco: `60358000` otros impuestos y derechos; recargos `60359000`. **No** se fija por RFC SPC130227L99 (emite cosas distintas: derechos, recargos, ISN); se resuelve con la regla 3.
   Validar cada cuenta contra el catálogo (`catalogo_contpaqi.py`) antes de guardarla; si no existe, no se guarda y se avisa.
2. **Guardarraíl de grupo para tipo I de proveedor** (después de predecir, antes de asignar, `main.py:85-88`): una cuenta predicha que empiece con `2` (pasivo) se rechaza salvo que el RFC esté en `cuotas_patronales.rfcs` de la empresa o en una llave nueva `empresas.<RFC>.rfcs_liquidan_pasivo` (mapa `{RFC: {concepto_contiene: cuenta}}`, ej. SPC con concepto ISN -> `21304000`). Rechazada => `PENDIENTE` + excepción.
3. **Guardarraíl de activo fijo**: una cuenta `15x` predicha se rechaza si el emisor es un ente de gobierno (RFC en `diot_rfcs_excluidos` de la fase 8, o `SPC130227L99`) o el CFDI no trae IVA (`iva_16 + iva_8 == 0`). Rechazada => `PENDIENTE` + excepción.
4. **Umbral de confianza**: cambiar `ml_model.predict` para devolver `(cuenta, probabilidad)` usando `pipe.predict_proba` (`LogisticRegression` ya lo da) y la clase con mayor probabilidad. Llave `ia_umbral_confianza` (por omisión 0.60, `config_empresa.VALORES_POR_DEFECTO`). Bajo el umbral => `PENDIENTE`, nunca `gastos_generales` en silencio. Guardar la probabilidad en la fila (`r["ia_prob"]`) y mostrarla en la columna Sugerencia (`generar_sugerencia`: `"IA 0.82"` en vez de solo "IA"). Ajustar los demás llamadores de `predict` (buscar con `grep -n "predict(" *.py`).
5. **Excepciones**: toda cuenta que quede `PENDIENTE` por estas reglas se registra en el colector (`excepciones.py`). Agregar códigos `CUENTA_IA_PASIVO_RECHAZADA`, `CUENTA_IA_ACTIVO_FIJO_RECHAZADA`, `CUENTA_IA_POCA_CONFIANZA` (severidad BLOQUEANTE para que la ventana de revisión de la Fase 6 los muestre y la póliza no entre al TXT). `clasificar_y_validar_filas` hoy no recibe el colector: pasarlo como parámetro.
6. **Filtro de aprendizaje**: en `main.py:323` agregar a `prefijos_excluir` los prefijos de pasivo `211` y `213` (más `2` en general para recibidas), y borrar con `borrar_etiquetas_de_cuentas` las 3 etiquetas de pasivo ya aprendidas (21101000, 21103000 x2, 21304000) de EEA251205CR8 más la de 15401000 si es de un derecho de gobierno. Hacerlo desde el script de siembra, con aviso al usuario.
7. **Reentrenar con datos buenos** (cambia lo que se pensaba): `sembrar_historial` no sirve para esto. Cargar los Excel corregidos de ene-sep 2026 con "Aprender del Excel corregido" (acción manual de Svei) una vez aplicadas las reglas 2, 3 y 6. Documentarlo en `INSTRUCCIONES.md`.
8. La INFONAVIT con `PENDIENTE` en octubre es correcto y no se toca: balanza de septiembre, saldo 211-03-000 = 925.60 < 1,272.70 y sin movimiento bancario de octubre; probablemente es un CFDI reexpedido del pago de septiembre. `cuotas_patronales.py` ya lo maneja.

### Cómo lo resuelve diot-2025-script
No aplica (no tiene IA). El mapa por RFC sigue la misma idea que `diot_rfc_op.csv`: una tabla determinista le gana al modelo.

### Test a agregar
`tests/test_fase_9_guardarrailes_cuentas.py` (sin tkinter; `predict` se sustituye con `monkeypatch`):

- `test_cuenta_fija_por_rfc_le_gana_a_la_ia` (TELMEX -> 60350000).
- `test_ia_pasivo_en_factura_de_proveedor_se_rechaza_y_queda_pendiente`.
- `test_ia_pasivo_se_acepta_si_rfc_esta_en_cuotas_patronales`.
- `test_isn_de_spc_va_a_21304000_por_regla_de_concepto`.
- `test_ia_activo_fijo_en_cfdi_de_gobierno_sin_iva_se_rechaza`.
- `test_probabilidad_bajo_umbral_deja_pendiente_y_no_gastos_generales`.
- `test_sugerencia_muestra_la_probabilidad`.
- `test_no_se_aprenden_cuentas_de_pasivo` (prefijos).
- `test_cuenta_fija_inexistente_en_catalogo_no_se_guarda`.

### Criterio de aceptación
Con los XML de octubre: TELMEX -> 60350000, FAIMAQ -> 15401000, AXA x2 -> 10901000, Eduardo (REP y factura) -> 60345000; el CFDI de derechos de Jalisco no cae en 15401000 (queda PENDIENTE o 60358000/60359000 según su concepto); ningún tipo I de proveedor cae en un 2xx fuera de las excepciones configuradas. El log ya no imprime "Modelo entrenado con 5 ejemplos" como si fuera confiable (agregar aviso si hay menos de 30 ejemplos).

Commit: `Fase 9: guardarrailes de cuentas IA y cuentas fijas por proveedor`

## 7. Fase 10: origen del pago, rutas de salida y hoja EXCEPCIONES

### Archivo y función
`formas_de_pago.py::decidir_contrapartida` (76-91), `FORMAS_POR_DEFECTO` (26-30). `movimientos_banco.py::construir_movimientos_de_banco` (32-52). `main.py::process_folder` (168-295: `output_dir` en 190-192; DIOT 257-264; fin 276). `export.py::exportar` (496-565), `exportar_txt_contpaqi` (246).

### Qué cambiar
1. **Origen del pago (decisión confirmada por Svei, 16/11/2026)**. La forma de pago **99**, y cualquier pago que no pueda cruzarse con un movimiento bancario, deja la contrapartida **PENDIENTE**. Nunca se asigna banco ni `20501002` por omisión. En `formas_de_pago.py` (`FORMAS_POR_DEFECTO`, forma 99) deja de mapearse a banco: la contrapartida queda PENDIENTE y se registra excepción **BLOQUEANTE** `ORIGEN_DEL_PAGO_SIN_VERIFICAR` con el texto "verificar origen del pago". No se agrega 99 a `empresas.<RFC>.formas_pago` en `settings.json`. La excepción aparece en la ventana de revisión y en la hoja EXCEPCIONES, y la póliza no entra al TXT mientras la cuenta esté PENDIENTE. **Criterio de aceptación:** ningún pago forma 99 queda con cuenta de banco; el ISN (575.00, forma 99) y el REP de AXA salen PENDIENTE con excepción bloqueante. **Test:** `test_forma_99_deja_contrapartida_pendiente_con_excepcion_bloqueante`, más `test_pago_sin_movimiento_bancario_no_asigna_banco` (abajo).
2. **Rutas de salida**. Imprimir la ruta absoluta de cada archivo escrito: TXT de DIOT (`diot.py:258` hoy imprime solo `filename`), Excel (`export.py:filepath`), TXT de pólizas (`exportar_txt_contpaqi` debe devolver y `exportar` imprimir su ruta; ya la devuelve `txt_path` en `main.py:381`, revisar). Usar `os.path.abspath`. Mensaje final de `main.py:276` y diálogo de `main.py:280-284`: listar los tres archivos, no solo la carpeta. Mostrar también el `output_dir` efectivo y si se usó `settings.json` o el respaldo `APP_DIR` (líneas 190-192: si la carpeta de `output_path` no existe, cae a `APP_DIR` en silencio; agregar aviso). En la corrida de octubre `output_path` decía `D:/Downloads` mientras los archivos aparecieron en la carpeta elegida a mano: la UI y `settings.json` se desincronizan (`set_output_folder`, `main.py:421-428` y 464-466); reproducir y corregir.
3. **Hoja EXCEPCIONES**. Hay que **diagnosticar antes de cambiar**: correr octubre con el árbol actual y revisar (a) si `colector.cuantas()` fue 0 (PENDIENTE de IA/`cuentas_def` no registra excepción: el punto 5 de la fase 9 lo cierra), (b) si `exportar` lanzó una excepción a medio escribir (el `with pd.ExcelWriter` de `export.py:538` guarda lo escrito hasta el error y el traceback sale en el log). Cambio concreto independiente del diagnóstico: escribir EXCEPCIONES también cuando hay cuentas PENDIENTE sin excepción asociada (agregar excepción `CUENTA_SIN_ASIGNAR` por cada UUID con cuenta PENDIENTE, en `export.py` junto a `validar_balance_polizas`, `export.py:~125-135` y `polizas_para_txt.py::numeros_con_cuenta_sin_asignar`). Envolver `exportar` en `try/except` en `main.py:268` que imprima el traceback completo y diga cuáles archivos sí quedaron.
4. La hoja DIOT_LISTA (`export.py:551-554`) debe reflejar las columnas nuevas de la fase 8 (base 8, exento, tasa 0, retención, tipo de operación).

### Test a agregar
`tests/test_fase_10_origen_y_salidas.py`:

- `test_forma_99_deja_contrapartida_pendiente_con_excepcion_bloqueante`.
- `test_pago_sin_movimiento_bancario_no_asigna_banco` (forma 99 y cualquier pago sin movimiento; la contrapartida queda PENDIENTE).
- `test_cuenta_pendiente_sin_excepcion_agrega_cuenta_sin_asignar`.
- `test_exportar_escribe_hoja_excepciones_con_cuenta_pendiente` (leer el .xlsx con `openpyxl`, comprobar nombres de hoja).
- `test_las_rutas_impresas_son_absolutas` (`capsys` en `exportar_txt_sat` y `exportar`).
- `test_output_path_inexistente_avisa_que_usa_app_dir`.

### Criterio de aceptación
ISN (575.00, forma 99) y el REP de AXA salen con contrapartida PENDIENTE y una excepción visible en la ventana de revisión y en la hoja EXCEPCIONES. El log imprime tres rutas absolutas. Si algo falla al escribir el Excel, el log dice qué archivo quedó incompleto. Ningún pago forma 99 queda con cuenta de banco; la excepción es `ORIGEN_DEL_PAGO_SIN_VERIFICAR`, bloqueante.

Commit: `Fase 10: origen del pago, rutas absolutas y excepciones visibles`

## 8. Fuera de alcance / no tocar

- `cfdi-app` es otro código; no tocarlo.
- `diot-2025-script` es solo referencia; no modificarlo ni importarlo (no hay dependencia entre repos).
- Campo 54 del TXT: vacío (decisión confirmada por Svei el 16/11/2026; cierra P1 de ARQUITECTURA §4.4).
- Regla J de acreditamiento (efectivo mayor a 2,000, UsoCFDI S01), pólizas bloqueadas dentro de DIOT (R1), consecutivo N/C (R2), notas de crédito (R3), DIOT por fecha de pago (G1), conciliación DIOT contra pólizas (G11): siguen en ARQUITECTURA §6.4, otra etapa.
- Amortización de seguros (10901000 a 60357000): es una póliza manual aparte.
- Lectura de estados de cuenta (Parte 2 de la regla G): no existe; las excepciones de la fase 10 son la medida provisional.
- No copiar XML reales ni datos bancarios al repo (`.gitignore` ya ignora `stuff`).

## 9. Regla de commits

- Texto plano, sin comillas ni apóstrofes, máximo unas 10 palabras.
- Un commit por fase, sin mezclar fases. Verificar `pytest` completo antes de cada commit.
- Los mensajes sugeridos están al final de cada fase; si se ajustan, mantener la regla.
- La contrapartida de forma 99 ya está confirmada por Svei (16/11/2026): queda PENDIENTE. Implementar eso sin reabrirlo.


## 10. Fase 11: estatus SAT visible y cancelados

Caso de regresión: nómina de octubre 2026, CFDI 1738BBA3-CCCF-402D-AC23-DC6F02A3615F (Lucero Olmos, semana 39, folio 2026-39). El SAT lo tiene CANCELADO y la app lo trata como válido.

### 10.1 Origen de los CSV (dato, no tocar aquí)
Los CSV de `ECA/10. Octubre/` (`EEA251205CR8_Emitidas_2026_10_Nomina.csv`, `..._Recibidas_2026_10_Facturas.csv`, `..._Recibidas_2026_10_Pagos.csv`) NO los genera este repo. Los genera cfdi-app: `src/cfdi_app/exporters/csv_exporter.py:export_rows_to_csv`, llamada desde `core.py:export_tab_csv`, con columnas de `reports/csv_curation.py` (`CSV_INVOICE_COLUMNS`, `CSV_NOMINA_COLUMNS`, `CSV_PAGOS_COLUMNS`, líneas 268 a 298). Esos CSV hoy no llevan estatus SAT. El arreglo del CSV vive en `cfdi-app/HANDOFF_ESTATUS_SAT_CSV.md`; aquí NO se modifica cfdi-app y NO se importa nada de él. Esta app lee XML, no CSV, así que necesita su propia consulta al SAT (lo de abajo).

### 10.2 Causa raíz de DESCONOCIDO (todos los XML)
- `sat_validator.py:22` hace `session.get(URL, params=...)`, un HTTP GET al `.svc`. El servicio de consulta del SAT es SOAP: solo responde a un POST con envelope y cabecera SOAPAction. Un GET devuelve la página de ayuda/WSDL de WCF, que no contiene "vigente" ni "cancelado".
- `sat_validator.py:26-30`: como la respuesta no trae esas palabras, cae al `return "DESCONOCIDO"` (línea 30). No hay parseo del XML de respuesta; es una búsqueda de subcadena sobre texto.
- `sat_validator.py:19`: `tt` se manda como `r["total"]` (float de Python, p. ej. 2205.2). El SAT exige `tt` con 6 decimales y relleno de ceros a 17 caracteres (`0000000002205.200000`).
- `sat_validator.py:19`: el RFC con `&` no se escapa (hay RFC con `&`); el servicio corta el RFC y responde No Encontrado.
- No se usa `fe`: para el servicio `Consulta` no hace falta (el SAT lo usa en el QR del portal; cfdi-app lo verificó en vivo con 630 CFDI de octubre sin `fe`). No agregarlo salvo que el SAT lo exija en pruebas.
- Timeout 10 s con 3 reintentos solo para 5xx (`sat_validator.py:10-11`); `sat_validator.py:32-35` devuelve "ERROR" con un print. Un fallo de red NO se distingue de un resultado real en el Excel.
- Llamada: `main.py:67` (`validar(r["uuid"], r["rfc_emisor"], r["rfc_receptor"], r["total"])`), una consulta secuencial por CFDI, sin caché; guarda `r["estado_sat"]` y en `main.py:70-72` cuenta `log_data["cancelados"]`.
- Tratamiento posterior de CANCELADO (ya existe y funciona, solo nunca se dispara): `reglas_contables.py:272-273` llama `_marcar_cancelado` (líneas 55-62: `omitir=True`, `motivo_omision="cancelado"`, excepción INFORMATIVA `CANCELADO`), `resumen_corrida.py:26-27` cuenta cancelados. DESCONOCIDO/ERROR: `reglas_contables.py:76-82` (`_avisar_estatus_desconocido`) agrega una excepción INFORMATIVA por CFDI (de ahí las 7 líneas), llamada en `reglas_contables.py:277`.
- No existe lista manual de cancelados en ningún archivo (ni `settings.json` ni código).
- La columna `estado_sat` existe en SQLite (`db.py:23`) pero BASE no la muestra como estatus legible ni lleva fecha de consulta.

### 10.3 Cambios

1. `sat_validator.py` (reescribir `validar`, mantener la firma pública para no romper pruebas; agregar `validar_detalle` que devuelve dict):
   - POST a `https://consultaqr.facturaelectronica.sat.gob.mx/ConsultaCFDIService.svc`, cabeceras `Content-Type: text/xml; charset=utf-8` y `SOAPAction: http://tempuri.org/IConsultaCFDIService/Consulta`.
   - Body: envelope SOAP con `<tem:Consulta><tem:expresionImpresa><![CDATA[?re=EMISOR&rr=RECEPTOR&tt=TOTAL&id=UUID]]></tem:expresionImpresa></tem:Consulta>`, `xmlns:tem="http://tempuri.org/"`.
   - `tt = f"{float(total):017.6f}"`. RFC: `.strip().upper()` y `&` como `&amp;` (va dentro de CDATA en cfdi-app; copiar el criterio: reemplazar `&` por `&amp;` dentro de los RFC solamente). UUID `.strip()`.
   - Parsear la respuesta con regex o `xml.etree` sobre la etiqueta `Estado` (valores `Vigente`, `Cancelado`, `No Encontrado`); también leer `EsCancelable` y `EstatusCancelacion` si vienen. Cualquier otro valor o excepción: `Desconocido`.
   - Mapa a la salida de la app: Vigente, Cancelado, No encontrado, Desconocido (capitalización de esta lista, en `estado_sat`). Ajustar `main.py:70`, `reglas_contables.py:78,272` y `resumen_corrida.py` para comparar contra constantes definidas en `sat_validator.py` (`VIGENTE`, `CANCELADO`, `NO_ENCONTRADO`, `DESCONOCIDO`), sin literales sueltos. Atención: hoy comparan en mayúsculas ("CANCELADO"); migrar todo a las constantes y cubrir con prueba.
   - Timeout 15 s, 2 reintentos con espera (cualquier excepción, no solo 5xx). Respetar proxy del sistema (`requests` ya lo toma de variables de entorno). Sin lanzar excepciones: un fallo devuelve `Desconocido` y el motivo (texto corto) en el dict.
   - Hilos: hasta 6 consultas en paralelo con `ThreadPoolExecutor` en `clasificar_y_validar_filas` (`main.py:67`); cfdi-app mide ~20 consultas/s con 6 hilos. Caché en memoria por UUID durante la corrida (misma UUID no se consulta dos veces; Cancelado es definitivo, Vigente solo vale la corrida).
   - No imprimir un print por fallo; acumular.

2. Lista manual `cancelados_manual` por empresa en `settings.json`:
   ```
   "empresas_config": {"EEA251205CR8": {"cancelados_manual": ["1738BBA3-CCCF-402D-AC23-DC6F02A3615F"]}}
   ```
   Usar la estructura por empresa que ya use `config_empresa.py` (leerlo y ajustarse; si ya hay un dict por RFC, agregar la clave ahí). Regla: si el UUID (mayúsculas) está en la lista, `estado_sat = "Cancelado"` y NO se consulta al SAT; se marca `origen_estatus = "manual"`. Si el SAT responde Cancelado, gana el SAT. Sembrar `1738BBA3-CCCF-402D-AC23-DC6F02A3615F` en la lista de EEA251205CR8 (el dueño ya sabe que está cancelado). Comparar siempre en mayúsculas y sin espacios.

3. Hoja BASE (`export.py:539`): columnas nuevas `estado_sat` (Vigente / Cancelado / No encontrado / Desconocido) y `fecha_consulta_sat` (fecha y hora de la consulta, formato `YYYY-MM-DD HH:MM`; vacío si fue manual). Colocarlas junto a `uuid`. Fila Cancelado: relleno rojo claro y texto en rojo en la hoja BASE; respetar filas bandeadas del resto.

4. Exclusión: los Cancelado ya se excluyen de pólizas y DIOT por `reglas_contables.py:272-273`; verificar que también se excluyen de la nómina en modo `contpaqi` y del conteo de pólizas. Cada Cancelado se lista en EXCEPCIONES (código `CANCELADO`, ya existe en `excepciones.py:23`; subir de INFORMATIVA a ALERTA solo si ya hay nivel intermedio, si no mantener y NO bloquear la corrida). Mensaje: UUID, folio, receptor, total y la sugerencia "Revisa si debe cancelarse la póliza ya registrada". El resumen del log (`resumen_corrida.py:70`) ya imprime "N cancelados": verificar que sume los de `cancelados_manual`.

5. Desconocido: NO agregar una excepción INFORMATIVA por CFDI (quitar el efecto de `reglas_contables.py:76-82` por fila). En su lugar, una sola línea visible en el log y en la ventana de excepciones: "ATENCION: N CFDI sin estatus SAT confirmado" con la lista de UUID de los primeros 10 en el log y completa en una sola excepción agregada (`ESTATUS_SAT_DESCONOCIDO`, un registro con conteo). Esos CFDI se contabilizan (como hoy). Si TODOS salen Desconocido, mostrar además un aviso grande: "No se pudo consultar al SAT (red o servicio); ningún CFDI fue verificado".

6. `db.py:23` ya guarda `estado_sat`; agregar `fecha_consulta_sat TEXT` con migración segura (ALTER TABLE si falta la columna).

### 10.4 Pruebas: `tests/test_fase_11_estatus_sat.py` (pytest, sin red: inyectar el transporte/`requests.post` con monkeypatch)
- `test_expresion_impresa_formato`: total 2205.2 produce `tt=0000000002205.200000`; RFC con `&` escapado.
- `test_usa_post_soap_con_soapaction`: se llama a `post` (no `get`) con la cabecera SOAPAction exacta y el body con `Consulta`/`expresionImpresa`.
- `test_parsea_vigente_cancelado_no_encontrado`: tres respuestas SOAP de ejemplo dan Vigente, Cancelado, No encontrado.
- `test_respuesta_ilegible_o_excepcion_da_desconocido`.
- `test_cancelados_manual_gana_sin_consultar`: con el UUID 1738BBA3 en la lista, `estado_sat == "Cancelado"` y no hay llamada de red.
- `test_cancelado_excluido_de_polizas_y_diot_y_listado_en_excepciones`.
- `test_desconocido_una_sola_advertencia_agregada` (7 filas Desconocido producen 1 aviso con conteo 7, no 7 informativas).
- `test_base_tiene_columnas_estado_sat_y_fecha_consulta_sat` (leer el .xlsx con openpyxl).
- `test_resumen_log_cuenta_cancelados`.
- Prueba de regresión: nómina octubre 2026 con 1738BBA3 en `cancelados_manual` y respuesta SAT simulada vacía: sale Cancelado, la póliza de esa nómina no se genera y aparece en EXCEPCIONES.

### 10.5 Criterio de aceptación
- Al correr octubre 2026 de EEA251205CR8 con red, los 18 XML ya no salen todos Desconocido (el resultado es Vigente o Cancelado para los que el SAT conoce).
- 1738BBA3-CCCF-402D-AC23-DC6F02A3615F aparece como Cancelado (por SAT o por `cancelados_manual`), con fila roja en BASE, excluido de pólizas y DIOT, listado en EXCEPCIONES, y el log dice "1 cancelados".
- Sin red: no se cae la corrida; el log muestra una sola advertencia con el número de CFDI sin estatus.
- BASE trae `estado_sat` y `fecha_consulta_sat`. `pytest` completo en verde.
- Smoke test manual (opcional, por el dueño): una consulta real con un UUID vigente conocido devuelve Vigente.

Commit: `Fase 11: estatus SAT real y cancelados visibles`
Regla: mensaje en texto plano, sin comillas ni apóstrofes, máximo unas 10 palabras, un commit por fase, sin commits hasta que Svei lo indique. No tocar cfdi-app.

---

## 11. Hallazgos de la corrida de noviembre 2026 (agregados 08/12/2026)

Caso de regresión adicional: la corrida de noviembre 2026 de EEA251205CR8 (bóveda
`C:/AdminXML/BovedaCFDI/EEA251205CR8/{Emitidas,Recibidas}/2026/11`). No contradice las
fases 7-11 de arriba; les agrega las 12-18 de abajo, más una fase 0 independiente que no
necesita que las otras estén listas.

Resultado correcto de la DIOT de noviembre (campo 54 vacío, igual que la fase 8 ya pedía):

```
04|85|BNM840515VB1|||||||||1560||||||||||250||||||||||||||||||||||||||||||||
04|85|BBA830831LJ2|||||||||13||||||||||2||||||||||||||||||||||||||||||||
04|85|TME840315KT6|||||||||335||||||||||54||||||||||||||||||||||||||||||||
04|85|BEFJ700614K79|||||16100||||||||||1288||||||||||||||||||||||||||||||||||||
04|85|CFE370814QI0|||||||||2458||||||||||393||||||||||||||||||||||||||||||||
```

(Banamex 1560/250 = 3 comisiones reexpedidas de ago-oct más la de noviembre, cuyo CFDI
779C7978 está en la carpeta de diciembre. BBVA va por criterio de Svei aunque su CFDI trae
CP 06600 y régimen 616. La app hoy da Banamex 390/62, sin BBVA y con "01" en el campo 54;
esto último ya lo corrige la fase 8.)

### 11.1 Fase 0 (primero, independiente de las fases 7-18): arrancar sin consola

1. Crea `ImportarXML.vbs` copiando el patrón de `D:\repos\contpaqi_reporteador\Reporteador.vbs`,
   pero con el venv de este repo: usa `venv\Scripts\pythonw.exe main.py`, ventana oculta y sin
   esperar. Si no existe el venv o faltan librerías, ese es el único momento en que se abre una
   ventana visible para instalar (`requirements.txt`, créalo con pandas, scikit-learn,
   requests, openpyxl). Sin acentos dentro del `.vbs`.
2. `run.bat` deja de correr `pip install` en cada arranque; queda solo para depurar con consola.
3. Con `pythonw` no hay stdout: redirige `sys.stdout` y `sys.stderr` a la caja de texto de la
   ventana (ya existe un `Text` en `main.py`) y además a un archivo
   `log Importar XML a Contabilidad.txt` en la carpeta de salida de la corrida (se sobrescribe
   en cada corrida). Excepción no atrapada: `messagebox.showerror` con el resumen y el
   traceback completo al log.
4. Test: `test_log_se_escribe_en_archivo_sin_stdout` (simula `sys.stdout = None`).

Commit: `Fase 0 lanzador vbs sin consola y log a archivo`

### 11.2 Fase 12: reexpediciones de bancos con folio fijo

Problema: Banamex reexpidió 6 CFDI (3 comisiones de 452.40 y 3 de 0.00) con la misma serie y
folio (`CAPTACION` / `0066070000010212380343`, que es el número de cuenta) y el mismo total.
`llave_negocio.construir_llave` (RFC+Serie+Folio+Total) los trata como uno solo y omite 4, por
eso la DIOT dio 390 en lugar de 1170.

Cambio: dos CFDI con UUID distinto y ambos vigentes **no** son reexpedición entre sí, salvo que
uno relacione al otro con `TipoRelacion` 04. La llave de negocio solo sirve para comparar contra
lotes de otros periodos, y para emisores con folio fijo (lista en `settings.json`, de inicio
`BNM840515VB1` y `BBA830831LJ2`) agrega la fecha de emisión a la llave.

Test: `test_tres_comisiones_banamex_mismo_folio_se_contabilizan_las_tres`.

Commit: `Fase 12: folio fijo de banco agrega fecha a la llave de negocio`

### 11.3 Fase 13: CFDI de total cero

Los CFDI con Total 0.00 (Banamex "Servicios de Facturación", SubTotal 0.01 y Descuento 0.01) se
omiten sin póliza y sin DIOT, con aviso informativo (no bloqueante).

Test: `test_cfdi_total_cero_se_omite`.

Commit: `Fase 13: CFDI de total cero se omite con aviso informativo`

### 11.4 Fase 14: reexpedición de un gasto que ya se pagó

Las 3 comisiones reexpedidas el 26/11 (UUID `286223E7`, `61B17105`, `CCA9B3C0`) se pagaron en
agosto, septiembre y octubre y ya están en contabilidad como no deducibles (603-81) con cargo al
banco. La app quiere hacer un Egreso nuevo con banco: se pagaría dos veces.

Cambio: si el CFDI trae `CfdiRelacionados` `TipoRelacion` 04 y el UUID original **no** está en
el registro (era a público en general) y la fecha de emisión del original es de un periodo
anterior, no hagas Egreso: genera póliza de Diario de reclasificación (cargo a la cuenta de
gasto del proveedor y a `11801000` por el IVA; abono a `60381000`) y registra excepción
ADVERTENCIA `REEXPEDICION_DE_GASTO_PAGADO`. Para Banamex el original se puede leer de la tabla
del estado de cuenta o del propio `CfdiRelacionados`.

Test: `test_reexpedicion_de_gasto_pagado_genera_diario_de_reclasificacion`.

Commit: `Fase 14: reexpedicion de gasto pagado genera diario no egreso`

### 11.5 Fase 15: retenciones en CFDI recibidos

1. Hoy `ret_isr` (120.75 y 80.50 en las facturas 2658 y 2666 de Josefina Bejarano) no se
   registra. El Egreso debe quedar: gasto + IVA acreditable al debe; retención ISR, retención
   IVA y banco por el total al haber. Cuenta de retención ISR según el caso: arrendamiento
   `21603000`, honorarios `21604000`, RESICO PF art. 113-J por la actividad que corresponda; IVA
   retenido `21610000`. Agrega `ret_isr_arrendamiento` a `cuentas_default`.
2. Excepción BLOQUEANTE `RETENCION_IVA_FALTANTE` cuando el receptor es persona moral, el emisor
   es persona física (RFC de 13), y el concepto es arrendamiento de bienes, servicios personales
   independientes, autotransporte o comisiones (LIVA 1o.-A fr. II), y el CFDI no trae retención
   de IVA. Distinguir por `ClaveProdServ`: renta de equipo SIN operador (familia 7214170x, p.
   ej. 72141702 andamios de Josefina, régimen 626) sí lleva retención; servicio CON operador de
   actividad empresarial (p. ej. Eduardo Torres 72102900, régimen 612) no lleva retención de
   IVA. Lista de claves configurable en `settings.json`. Con IVA 8% de la región fronteriza la
   tasa de retención es 2/3 de 8% = 5.3333% (RMF 11.9.3 fr. IV). Caso real: las dos facturas de
   andamios de Josefina Bejarano (renta, régimen 626, sin retención de IVA).
3. Igual, ADVERTENCIA `RETENCION_ISR_RESICO_FALTANTE` cuando el emisor es régimen 626 persona
   física y no trae el 1.25%.
4. Hoja nueva RETENCIONES en el Excel: total por tipo para la declaración del mes.

Tests para los tres casos.

Commit: `Fase 15: retenciones ISR e IVA de CFDI recibidos`

### 11.6 Fase 16: posible factura de ingreso duplicada

Factura 4 (`313A3B1A`, PUE, 14/11) y factura 5 (`54325C35`, PPD, 19/11) a Quanthika por el mismo
total 136,827.80; el depósito del 18/11 dice "PAGO ANTICIPO FACT 20264". Si mismo receptor,
mismo total y menos de 30 días, excepción BLOQUEANTE `POSIBLE_INGRESO_DUPLICADO` hasta que el
estatus SAT (fase 11) diga cuál está cancelada.

Test con esos dos UUID.

Commit: `Fase 16: posible ingreso duplicado queda bloqueante`

### 11.7 Fase 17: la balanza ya no se pide a mano

1. Antes de abrir el diálogo, busca `Balanza de Comprobacion MM-AAAA.xlsx` del mes anterior en
   la carpeta del mes en curso y en la del mes anterior (patrón `D:\Documents\Claude\ECA\NN. Mes`,
   configurable por empresa). Si la encuentra con la fecha de corte correcta, la usa sin
   preguntar y lo dice en el log.
2. Si no la encuentra y `settings.json` trae `reporteador.python` y `reporteador.repo`, llama al
   reporteador por línea de comandos (ver el prompt del reporteador, comando `balanza`) para
   generarla en esa carpeta y la lee. Si falla, abre el diálogo como hoy.
3. Ruta de salida: por omisión la carpeta del mes del lote, no `D:/Downloads`.

Test: `test_balanza_del_mes_anterior_se_encuentra_sola`.

Commit: `Fase 17: la balanza del mes anterior se busca sola`

### 11.8 Fase 18: pago de cuotas SIPARE con recargos

Noviembre: IMSS 4,962.22 contra provisión 2,088.12 + 2,734.20 + 39.25 (216-11) y INFONAVIT
1,535.23 contra 1,504.10. La diferencia (100.65 y 31.13) son recargos y actualización (pago
19/11, vencía 17/11). Regla: si el concepto del CFDI dice "Recargos", la diferencia positiva
contra la provisión va a `60359000`, no a PENDIENTE; el IMSS se reparte en `21101000`,
`21102000` y `21611000` según los saldos de la balanza.

Test con esos importes.

Commit: `Fase 18: recargos de IMSS e INFONAVIT van a gasto`

### 11.9 Criterio de aceptación general (fases 12-18)

Con la bóveda de noviembre: DIOT igual a la de arriba, ninguna póliza de proveedor a cuentas
2xx, las 3 comisiones Banamex como Diario de reclasificación, Josefina con retenciones y la
excepción de IVA retenido, el IMSS y el INFONAVIT con recargos a `60359000`, y Quanthika
detenida por posible duplicado.

### 11.10 Estado de la IA al 07/12/2026 (por qué la fase 9 sigue necesaria)

- La base `empresas/EEA251205CR8/conta_ml.db` solo tenía 5 etiquetas de entrenamiento con 4
  cuentas (`15401000`, `21101000`, `21103000` x2, `21304000`). Con eso cualquier proveedor
  nuevo cae en una de esas cuentas: el entrenamiento con el Excel corregido nunca se aplicó. Por
  eso noviembre mandó a `21103000` (INFONAVIT por pagar) las facturas de Josefina Bejarano,
  Telmex, CFE y Banamex, el IMSS y el INFONAVIT quedaron PENDIENTE, y todos los CFDI salen con
  estatus DESCONOCIDO (confirma la necesidad de las fases 9 y 11).
- El 07/12 se sembró `alias_terceros.cuenta_gasto` a mano (respaldo
  `conta_ml.db.respaldo-2026-12-07`) como parche temporal, no como sustituto de la fase 9:
  `TME840315KT6` 60350000; `CFE370814QI0` 60352000 (tercero 20101002); `BEFJ700614K79` 60345000;
  `BNM840515VB1` y `BBA830831LJ2` 70110000; `SPC130227L99` 21304000; `FAI131204TE7` 15401000;
  `ASE931116231` 10901000; `TOGE780305LJ4` 60345000. Al implementar la fase 9 verifica que la
  cuenta fija por proveedor le gane a la IA corriendo noviembre otra vez, y no se pise esta
  siembra.
- El Excel de egresos de noviembre no trae hoja `POLIZAS_CONTPAQI`, solo RESUMEN y BASE, y
  `learn_from_excel_ui` toma la primera hoja si no la encuentra: el botón "Aprender" no habría
  podido aprender nada. Diagnosticar por qué no se escribió esa hoja (fase 10, punto 3) y hacer
  que "Aprender" falle con mensaje claro si no está, antes de usarlo.
- **No usar "Aprender del Excel corregido" hasta terminar la fase 9.** Cuando se termine: entrenar
  con los Excel corregidos de octubre y noviembre, y agregar un test que verifique que, con la
  bóveda de noviembre, ninguna factura de proveedor cae en cuentas 2xx.
- SQLite en la carpeta del repo: si se usa desde otra máquina o una carpeta montada, el borrado
  del `-journal` puede fallar; usar `journal_mode=WAL` o manejar el error con mensaje claro.

Regla de commits: igual que las fases 7-11 (texto plano, sin comillas ni apóstrofes, máximo
unas 10 palabras, un commit por fase, sin mezclar fases, `pytest` completo en verde antes de
cada commit). La fase 0 puede hacerse en cualquier momento, independiente del resto.
