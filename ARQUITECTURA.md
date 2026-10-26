# ARQUITECTURA — importar_xml_a_contabilidad

**Fecha:** 2026-11-12. **Arquitectura:** Fable 5.2 (con lectura de código por Sonnet 5.5 y
comparación DIOT por Opus 5.5). **Implementa:** Sonnet 5.5 u Opus 5.5, según la etapa (§9).

> Documento autosuficiente: quien lo siga NO necesita el transcript de la sesión.
> Describe la app **como está hoy en el código** (no como la describían los documentos
> viejos), lo que está mal, hacia dónde va y en qué orden.
> **Este documento no contiene código y quien lo escribió no codificó nada.**
> Si algo del repo contradice este documento, DETENTE y pregunta a Svei.

**Fuera de alcance — proyectos que NO comparten código con éste:** `cfdi-app` (PySide6),
`diot-2025-script`, `papeles-trabajo`, `registro-facturacion-xlm`, `CFDI_Renamer`,
`herramienta-fiscal-automation`, los blogs. De `diot-2025-script` se **porta el diseño**
(§6), nunca se importa ni se copia la carpeta.

---

## 0. Qué documento manda

| Documento | Estado | Para qué sirve hoy |
|---|---|---|
| **`ARQUITECTURA.md`** (éste) | **Vigente. Fuente de verdad** de estructura, deuda y roadmap | Leerlo primero |
| `HANDOFF_REGLAS_CONTABLES.md` | Vigente como **especificación de las reglas A–I** (Parte 1 completa) y del plan de estados de cuenta (Parte 2) | Detalle de cada regla, layouts de `cuentas.txt` y balanza, datos reales de agosto 2026 |
| `ROADMAP.md` | Vigente como **bitácora de decisiones fiscales cerradas** | No reabrirlas. Su sección "Pendiente acordado" queda absorbida en §8 y §9 de aquí |
| `HANDOFF_ORDEN_FOLIOS.md` | **Cerrado** (implementado; hoy se ordena por `fecha_poliza`) | Solo historia |
| `AUDITORIA_Y_ROADMAP.md` | **Reemplazado por éste.** Su mapa de módulos y su "no existe `tests/`" ya no son ciertos. Sus decisiones Q1–Q4 y el veredicto de tema (customtkinter) siguen válidos y están recogidos aquí | Solo historia |
| `README.md`, `INSTRUCCIONES.md` | Para el usuario final; `README.md` está desactualizado | Refrescar en la Etapa 7 |

---

## 1. Qué es la app (verificado contra el código el 2026-11-12)

App de escritorio **Python + Tkinter**, arranque **`run.bat`**. Lee CFDI 4.0 (XML o ZIP que
Svei descarga del SAT), valida estatus en el SAT, asigna cuentas, y entrega por corrida:

- Excel de revisión `Polizas_{INGRESOS|EGRESOS}_{RFC}_{AAAA}_{MM}.xlsx`
  (hojas RESUMEN, BASE, POLIZAS_CONTPAQI, MOVIMIENTOS_BANCO, DIOT_LISTA, EXCEPCIONES).
- TXT de pólizas de ancho fijo para CONTPAQi Contabilidad (windows-1252).
- TXT de DIOT 2025 (54 campos, `|`), solo en recibidas.

Tamaño: 31 módulos `.py` planos en la raíz (4,410 líneas) + 6 archivos de prueba (1,497
líneas). `python -m pytest -q` → **107 pasan, 10 se saltan** (los 10 necesitan XML reales:
variable `BOVEDA_CFDI` y archivos de `stuff/`).

**Dos empresas vivas:** `EEA251205CR8` y `GOOH841231EPA`. Cada una con su BD, modelo y
alias en `empresas/<RFC>/`. La configuración contable todavía es mayormente global (§5-D1).

---

## 2. Arquitectura actual

### 2.1 Capas (cómo está, no cómo debería)

```
┌──────────────────────────────────────────────────────────────────────┐
│ UI Tkinter        main.py (709 líneas)   ventana_excepciones.py      │
│                   ⚠ main.py también ORQUESTA y DECIDE (ver §5-D3)    │
├──────────────────────────────────────────────────────────────────────┤
│ Lectura           xml_processor   sat_validator   catalogo_contpaqi  │
│                   balanza_contpaqi                                   │
├──────────────────────────────────────────────────────────────────────┤
│ Decidir           reglas_contables (orquestador)                     │
│ (reglas A–I)      periodo_lote · detector_reexpediciones ·           │
│                   llave_negocio · cuenta_de_tercero · fecha_de_poliza│
│                   formas_de_pago · cuotas_patronales · excepciones   │
│                   ml_model (cuenta de gasto)                         │
├──────────────────────────────────────────────────────────────────────┤
│ Escribir          export (asientos + Excel + TXT) · polizas_para_txt │
│                   movimientos_banco · texto_contpaqi · terceros      │
│                   diot (agregado + TXT)                              │
├──────────────────────────────────────────────────────────────────────┤
│ Memoria           db (SQLite por empresa) · registro_contable ·      │
│                   registrar_corrida · sembrar_historial              │
│                   config (settings.json) · config_empresa            │
└──────────────────────────────────────────────────────────────────────┘
```

Lo que **sí** se logró con las fases 1–6: los módulos de reglas no importan Tkinter, no hay
ciclos de import, y **decidir** quedó separado de **escribir** (las reglas llenan columnas
de decisión; `export.generar_polizas` las lee). Ese principio se conserva.

### 2.2 Flujo de una corrida (`main.process_folder`, `main.py:168-294`)

1. `xml_processor.load_folder` → una fila (dict) por CFDI. Los XML ilegibles se reportan.
2. Empresa = RFC de **la primera fila** (`main.py:178-181`). ⚠ §5-D2.
3. `db.init_db`, catálogo, settings, `obtener_config_empresa`.
4. `clasificar_y_validar_filas` (`main.py:52`): estatus SAT + cuenta inicial + `upsert_factura`.
5. Solo recibidas: pide la balanza si el lote trae cuotas patronales.
6. `reglas_contables.aplicar_reglas`, en este orden: cancelados / nómina / estatus
   desconocido → fuera de periodo → reexpediciones y cuenta de tercero → fecha y forma de
   pago → cuotas patronales → validación de cuentas contra catálogo.
7. La IA olvida las etiquetas hacia cuentas rechazadas.
8. Regla I: si no queda nada que contabilizar, registra lote `sin_movimientos`, avisa y
   **no escribe archivos**.
9. Ventana de excepciones (si hay). Cancelar = no se genera nada.
10. Reentrena el modelo.
11. Solo recibidas: `diot.generar_diot` → consecutivo N/C → `exportar_txt_sat`.
12. `export.exportar`: ordena por `fecha_poliza`, arma asientos, marca `EnTXT`, valida
    cuadre (solo avisa), escribe Excel y TXT de pólizas sin las bloqueadas.
13. Anota el lote como `vigente` en el registro.

### 2.3 Persistencia

**SQLite por empresa** — `empresas/<RFC>/conta_ml.db`:

| Tabla | Qué guarda | Quién la escribe |
|---|---|---|
| `facturas` | Lo **visto** al parsear (se sobreescribe en cada corrida) | `main` vía `db.upsert_factura` |
| `etiquetas` | uuid → cuenta de gasto (lo que la IA aprende) | "Aprender de Excel corregido" |
| `alias_terceros` | rfc → alias, tipo C/P, `cuenta` (tercero), `cuenta_gasto` | Ventana Clientes/Proveedores |
| `historial_diot` | consecutivo N/C por mes | `db.get_tipo_diot_automatico` ⚠ §5-D7 |
| `lotes` | Una fila por corrida: tipo, periodo, estado (`vigente`/`reemplazado`/`historico`/`sin_movimientos`) | `registro_contable` |
| `documentos_contabilizados` | El **resultado** contable de cada CFDI por lote | `registrar_corrida` |
| `pagos_aplicados` | Qué factura canceló cada REP y en qué cuenta | `registrar_corrida` |

**`settings.json`** — global, ignorado por git. Llaves en la raíz (`catalogo_path`,
`cuentas_default`, `acredita_ieps`, `nomina_modo`, `balanza_path`, rutas recordadas) y un
bloque `empresas[<RFC>]` con las llaves nuevas (`formas_pago`, `cuotas_patronales`,
`cuentas_retiradas`, `conceptos_ascii`, `catalogo_espejo_agrupador`,
`rfcs_con_fecha_en_folio`).

**Modelo ML** — `empresas/<RFC>/modelo.pkl` (TF-IDF + regresión logística, por empresa a
propósito: las etiquetas son números de cuenta de UN catálogo).

⚠ `empresas/` y `settings.json` son rutas **relativas al directorio de trabajo** (§5-D4).

### 2.4 Cómo se decide la cuenta (precedencia real)

| Caso | Cuenta |
|---|---|
| Nómina (N) | `60010000` fija en `main.py:63` |
| Emitidas | `cuentas_default.ventas` (sin IA, sin alias) |
| Recibidas | 1) `alias_terceros.cuenta_gasto` del RFC → 2) IA de la empresa → 3) `gastos_generales` |
| REP | `bancos`, luego las reglas reparten por documento pagado |
| Cuota patronal | La regla F la pisa (pasivo o gasto según la balanza) |
| Siempre al final | Validación contra catálogo: inexistente, acumulativa, retirada o agrupador nivel 1 → `PENDIENTE` + excepción bloqueante |

La IA **aprende** solo desde "Aprender de Excel corregido" y **olvida** borrando etiquetas
hacia cuentas rechazadas. `predict` no tiene umbral de confianza: siempre contesta algo.

### 2.5 Reglas contables A–I

Implementadas y probadas. La especificación completa (disparador → acción → excepción →
prueba con agosto 2026) vive en `HANDOFF_REGLAS_CONTABLES.md` §4; no se duplica aquí.

| Regla | Módulo | En una línea |
|---|---|---|
| A | `cuenta_de_tercero.py` | El pago cancela la cuenta donde vive su factura |
| B | `formas_de_pago.py` | La forma de pago decide contrapartida y tipo de póliza |
| C | `fecha_de_poliza.py` | La fecha de la póliza es la del pago (REP, folio IMSS) |
| D | `detector_reexpediciones.py` + `llave_negocio.py` | Mismo pago con otro UUID no se contabiliza dos veces |
| E | `catalogo_contpaqi.py` | Cuenta inexistente/acumulativa/retirada se rechaza |
| F | `cuotas_patronales.py` + `balanza_contpaqi.py` | Cuota al pasivo solo si la balanza tiene saldo |
| G (parte 1) | `movimientos_banco.py` | Hoja con lo que fue a banco por día |
| H | `texto_contpaqi.py` | Conceptos en ASCII en el TXT |
| I | `resumen_corrida.py` | Mes vacío: aviso y ningún archivo |

---

## 3. Lo que está bien y NO se toca

- Layout de ancho fijo del TXT de pólizas (`P` / `M1` cuenta 31 caracteres, importe col 67 /
  `AD` + UUID). Cualquier cambio en `exportar_txt_contpaqi` se valida con `validar_layout.py`.
- Separación decidir/escribir y el colector de excepciones ("nada se resuelve en silencio").
- Registro por lotes con idempotencia (correr un mes dos veces no crea falsos duplicados).
- IVA en flujo de efectivo: PPD a 119-01 hasta su REP; el REP reclasifica a 118-01.
- IA por empresa; las `cuentas_default` son el esqueleto fijo de la póliza.
- Las decisiones fiscales cerradas de `ROADMAP.md` y las respuestas de Svei en
  `HANDOFF_REGLAS_CONTABLES.md` §2.

---

## 4. La DIOT hoy: diagnóstico

**Qué hace `diot.py` (259 líneas, sin una sola prueba):** agrega por
`(tipo tercero, tipo operación, RFC)` las facturas PUE y los REP del lote; base = IVA ÷ tasa;
omite al tercero con todo en cero (así salen IMSS, INFONAVIT, gobierno); escribe los campos
1, 2, 3, 5, 6, 8, 12, 13, 18, 22, 48, 50, 51 y 54. El mapa de campos es el oficial del SAT
(arreglado en el commit `57e91d9`) y coincide con el de `diot-2025-script`.

**El límite real está en el parser** (`xml_processor.parse_xml`, verificado línea por línea):

| Dato | Factura | REP |
|---|---|---|
| IVA 16% | Sí (traslado global, compara el texto `"0.160000"`) | Sí, solo `TrasladoP` |
| IVA 8% | Sí | **No** (`xml_processor.py:115-119` solo mira 16%) |
| Base del traslado | **No** (se reconstruye IVA ÷ tasa) | **No** |
| Exento (`TipoFactor="Exento"`) | **No** (`iva_exento` siempre 0, línea 78) | **No** |
| Tasa 0% | **No** | **No** |
| Retención de IVA | Sí | **No** (`RetencionDR` / `RetencionP`) |
| Impuestos por documento relacionado (`ImpuestosDR`) | — | **No** |
| Moneda / tipo de cambio / `EquivalenciaDR` | **No** | **No** |
| `UsoCFDI`, `ObjetoImp`, `Descuento`, `CfdiRelacionados` | **No** | — |

### 4.1 Brechas contra `diot-2025-script` (fases 1–5 de ese repo, 2026-11-11)

Ese repo saca la DIOT del libro *Registro de Facturación*; esta app la saca del XML. La
entrada es distinta, pero las **reglas fiscales** deben ser las mismas.

| # | Regla | `diot-2025-script` | Esta app | Gravedad |
|---|---|---|---|---|
| G1 | Mes en que entra un REP | Mes de `FechaPago` | Mes del lote (el de emisión más frecuente); pago de otro mes solo avisa | **Alta** |
| G2 | IVA 8% región fronteriza en REP | `IVA 8 Base/Importe` por documento (octubre: base 172,449.96) | Se pierde | **Alta** en clientes fronterizos |
| G3 | REP en moneda extranjera | Divide entre `EquivalenciaDR`; `MonedaP ≠ MXN` se excluye y se reporta | Suma el importe sin convertir | **Alta** cuando ocurre |
| G4 | Requisitos de acreditamiento (UsoCFDI G01/G03, bancarizado, efectivo ≤ 2,000, combustible) | Lo que no cumple queda fuera | No filtra nada: todo va al campo 22 | **Alta** (ver §4.3) |
| G5 | Redondeo | Art. 20 CFF por proveedor + base mínima tal que `trunc(base × tasa) ≥ IVA` (rechazo real del SAT, mayo 2026) | `int(round(x))` por campo (redondeo bancario), sin invariante | **Media-alta** |
| G6 | Exentos (campo 50) | Facturas (heurística del libro) + REP | Siempre vacío | Media |
| G7 | Tasa 0% (campo 51) | REP sí; facturas "capturar a mano" con aviso | Siempre vacío y **sin aviso** | Media |
| G8 | Retención de IVA de REP (campo 48) | Sí, con aviso | No | Media |
| G9 | REP que paga una factura PUE | Cuenta dos veces igual que el SAT, **con aviso** | Cuenta dos veces **sin aviso** | Media |
| G10 | Tipo de operación (campo 2) | Catálogo por RFC (`diot_rfc_op.csv`), 85 por omisión | Palabras del primer concepto; puede partir un RFC en varios renglones | Media |
| G11 | Conciliación | Por tasa, por bucket y por campo contra Resumen y Declaración | Ninguna | Media |
| G12 | Aviso de CP de la frontera sur (24, 29, 30, 77, 86) | Sí | No (lee el CP y no lo usa) | Baja |
| G13 | Pruebas | 44 pasan | 0 de DIOT | Media |

### 4.2 Riesgos propios de esta app (el otro repo no los tiene)

| # | Riesgo | Evidencia |
|---|---|---|
| R1 | **Las pólizas bloqueadas sí entran a la DIOT.** El TXT de pólizas las excluye; la DIOT usa todas las filas activas | `main.py:237-264` |
| R2 | **El consecutivo N/C sube en cada corrida**, aunque no se haya presentado nada: correr el mes dos veces produce `C1` | `db.py:263-277`, `main.py:262` |
| R3 | Nota de crédito: llena el campo 13 pero no reduce el IVA del 22; NC al 8% se pierde | `diot.py:155-158` |
| R4 | Proveedor que **solo** tiene exentos o tasa 0% se omite como si fuera IMSS | `diot.py:177-190` |
| R5 | Tipos de tercero 05/15 son código muerto: un emisor de CFDI nunca es XEXX ni XAXX. El 05 sale además sin número fiscal y con "USA" fijo | `diot.py:75-81`, `:232-234` |
| R6 | El fin de línea CRLF depende de que se corra en Windows | `diot.py:222,255` |
| R7 | Queda un segundo generador de DIOT muerto (109 líneas) | `export.py:323-431` |
| R8 | Retención de IVA de una factura PPD nunca llega al campo 48 (la factura se salta y el REP no la lee) | `diot.py:138`, parser |

### 4.3 El hallazgo que no es solo de la DIOT

G4 no se arregla dentro de `diot.py`. Hoy la **póliza** también manda a IVA acreditable
(118-01) el IVA de un gasto pagado en efectivo por más de $2,000 o con uso S01. Si la DIOT
lo excluye y la póliza no, DIOT y contabilidad dejan de cuadrar. La regla de acreditamiento
es una **regla contable nueva (regla J)** que decide una sola vez y alimenta a las dos
salidas. Necesita decisiones de Svei (§8, P3) y por eso va en su propia etapa.

### 4.4 Contradicción a resolver: campo 54

`diot-2025-script` deja el campo 54 **vacío** (y el TXT de julio 2026 se aceptó así). Esta
app escribe **"01"** fijo (antes escribía "1" y el SAT rechazó la carga). No se pudo
verificar cuál exige el validador. → §8, P1.

---

## 5. Deuda de arquitectura (fuera de la DIOT), por gravedad

| # | Problema | Evidencia | Gravedad |
|---|---|---|---|
| D1 | **Config por empresa a medias.** Las reglas leen la config de la empresa; `generar_polizas` lee `load_settings()` global. Con dos empresas vivas, `GOOH841231EPA` hereda banco, IVA, ventas y catálogo de EEA. Además la mezcla es superficial: un `cuentas_default` de empresa reemplaza el diccionario entero. `guardar_valor_empresa` existe pero nadie la llama: las llaves por empresa solo se editan a mano en el JSON | `export.py:41-72` vs `reglas_contables.py:70,149`; `config_empresa.py:32-45` | **Alta** |
| D2 | **Empresa tomada de la primera fila.** Una carpeta con XML de dos RFC se procesa entera bajo el primero. Decidido desde la auditoría (abortar listando RFCs) y nunca implementado | `main.py:178-181` | **Alta** (legal) |
| D3 | **Negocio dentro de `main.py`**: `process_folder` (127 líneas), `clasificar_y_validar_filas` (decide cuentas), `learn_from_excel_ui` (94 líneas: aprendizaje + regenerar TXT). No se puede probar sin Tkinter; los tests importan `main` y parchean | `main.py:52,168,296` | **Alta** |
| D4 | **Datos atados al directorio de trabajo.** Lanzar la app desde otra carpeta crea BD, settings y modelos nuevos y el historial "desaparece". `run.bat` ya se parchó una vez (commit `1dd19cd`) | `db.py:5-9`, `config.py:7`, `ml_model.py:12-18` | **Alta** |
| D5 | **La balanza guardada es global** y nada verifica que sea de esa empresa | `main.py:150-152` | **Alta** |
| D6 | **Regenerar el TXT desde el Excel corregido ignora los bloqueos** (no pasa `numeros_excluidos`) | `main.py:381` | Media |
| D7 | Empresa y tipo se deducen de `filename.split("_")[2]`; renombrar el Excel rompe aprendizaje y TXT. El nombre del TXT se arma en dos lugares | `main.py:306`, `export.py:260,504,254`, `main.py:269` | Media |
| D8 | **Validación de catálogo parcial.** IVA, retenciones, IEPS, ventas y banco de ventas no se validan. Y al revés: se valida `cuenta_tercero` de una factura PUE aunque la póliza no la use (posible bloqueo falso; deducido leyendo, sin reproducir) | `export.py:44-68`, `reglas_contables.py:117,226-234` | Media |
| D9 | **Excepciones tragadas** (`except: pass`), contra la regla de la casa | `main.py:253,293`; `db.py:75,91,219`; `export.py:500,507,510`; `ml_model.py:66,76` | Media |
| D10 | Catálogo leído por dos caminos; `config.cargar_catalogo` abre un segundo `Tk()` | `main.py:185,202`, `export.py:500`, `config.py:39-41` | Media |
| D11 | `generar_polizas`: 184 líneas en un solo `if/elif` | `export.py:36-219` | Media |
| D12 | Dinero en `float` y `REAL`; mitigado con `round(…, 2)` suelto y tolerancia de 1 centavo | parser, `db.py`, `export.py` | Media |
| D13 | Cuentas y constantes repetidas en el código (`20101999`, `10201000`, `60010000`; `CUENTA_PENDIENTE` y `_SIN_CUENTA` definidas en tres archivos cada una) | varios | Media |
| D14 | `sat_validator`: una sesión HTTP por CFDI, busca la palabra "vigente" en el texto, sin pruebas | `sat_validator.py:16-30` | Media |
| D15 | El modelo viejo no se borra cuando quedan menos de 2 cuentas: puede seguir proponiendo una cuenta rechazada (la validación la frena, pero el aviso reaparece) | `ml_model.py:46-50` | Baja |
| D16 | Código muerto: `dashboard.py` (roto), `modelo.pkl` en la raíz, `export.generar_archivo_diot_sat`, `import re` sin uso | — | Baja |
| D17 | No hay `requirements.txt`; `run.bat` instala sin versiones y oculta los errores de pip | `run.bat` | Media |
| D18 | Sin pruebas: `diot.py`, `parse_xml`, `sat_validator`, `ml_model`, `terceros`, `config`, y **ninguna prueba pasa el TXT generado por `validar_layout.py`** | `tests/` | Media |
| D19 | `numero_poliza_en_lote` existe en la tabla y nunca se llena | `registrar_corrida.py` | Baja |

Pendientes de la auditoría anterior que **siguen abiertos**: `DEFAULT_SETTINGS` completo
(B-1), `requirements.txt` (B-2), segundo `Tk()` (B-3), RFC dentro del Excel (B-5), guard de
lote mixto (B-6), borrar `dashboard.py` y `modelo.pkl` (B-8, B-9), config por empresa
(B-12), selector y alta de empresa, editor de cuentas, tema claro/oscuro, y la extracción
del pipeline. Todos están ubicados en una etapa del §9.

---

## 6. Arquitectura objetivo

### 6.1 Regla de dependencias (obligatoria desde ya)

```
UI  →  corrida (orquestación sin ventanas)  →  leer / decidir / escribir  →  memoria
```

- Solo la capa UI importa `tkinter`. La orquestación recibe datos y **callbacks**
  (`log`, `pedir_balanza`, `confirmar_excepciones`) y devuelve un resultado.
- Decidir nunca escribe archivos; escribir nunca decide.
- Toda la configuración llega como **un objeto ya resuelto de la empresa**; ningún módulo
  de decidir o escribir llama a `load_settings()` por su cuenta.
- Toda ruta de datos sale de **una sola función** que la ancla a la carpeta de la app.

### 6.2 Estructura de archivos

Los módulos existentes se quedan planos en la raíz (decisión previa de Svei; no se mueven
por moverlos). Se crean paquetes **solo cuando una etapa toca el área**:

| Paquete / módulo nuevo | Contenido | Etapa |
|---|---|---|
| `rutas_de_datos.py` | Dónde viven `settings.json` y `empresas/` (anclado a la app) | 0 |
| `diot/` (paquete; reemplaza a `diot.py` conservando `from diot import …`) | Ver §6.4 | 2–4 |
| `impuestos_del_cfdi.py` | Del XML a "importes por tasa" (factura y REP) | 2 |
| `corrida.py` | La corrida completa sin Tkinter | 5 |
| `clasificar_cuenta.py` | Precedencia alias → IA → default (sale de `main.py`) | 5 |
| `aprender_de_excel.py` | Aprendizaje desde el Excel corregido (sale de `main.py`) | 5 |
| `asientos/` (paquete) | Un módulo por tipo de asiento; `generar_polizas` queda como despachador | 5 |
| `acreditamiento.py` | Regla J | 6 |
| `ui/` (paquete) | Ventanas; `main.py` queda como arranque | 7 |

### 6.3 Configuración por empresa (cierra D1, D5, B-12)

- `settings.json` conserva en la raíz **solo** lo que es de la máquina: `output_path`,
  `empresa_activa`, `tema`.
- Todo lo contable y fiscal vive en `empresas[<RFC>]`: `catalogo_path`, `cuentas_default`,
  `acredita_ieps`, `nomina_modo`, `balanza_path`, `boveda_path`, rutas recordadas, y las
  llaves que ya están ahí.
- **Migración no destructiva al arrancar:** si hay llaves contables en la raíz y la empresa
  no las tiene, se copian a `EEA251205CR8` (la única para la que se configuraron) y se
  avisa en el Log. `GOOH841231EPA` arranca **vacía y avisada**; nunca hereda.
- La mezcla global + empresa se hace **llave por llave** dentro de `cuentas_default`
  (hoy un bloque de empresa pisa el diccionario completo).
- Una empresa sin catálogo o sin cuentas no puede procesar: aviso claro que manda a
  Configuración.

### 6.4 DIOT v2 — diseño (portado de `diot-2025-script`, alimentado por el XML)

**Principio:** la DIOT se arma con una función pura que recibe documentos ya resueltos y
devuelve `(renglones, resultado)`; el resultado trae avisos, documentos descartados con su
motivo y totales por tasa. Igual que `build_diot` del otro repo.

| Módulo del paquete `diot/` | Responsabilidad única | De dónde sale el diseño |
|---|---|---|
| `importes_por_tasa.py` | Estructura única para documento, proveedor y total: base 16, IVA 16, base 8, IVA 8, exento, tasa 0, IVA retenido, DDB 16, DDB 8 | `acumulados.py` (se le agregan DDB) |
| `universo.py` | Qué documentos entran a la DIOT del mes y, para los que no, **por qué** | Nuevo (reglas de §6.4.2) |
| `tipo_de_operacion.py` | Campo 2 por RFC desde `alias_terceros`; 85 por omisión | `diot_rfc_op.csv` |
| `redondeo.py` | Art. 20 CFF + base mínima con aritmética entera | `redondeo.py` (portar con sus 6 pruebas) |
| `layout_txt.py` | Constantes con el número de campo oficial, armado y lectura del renglón | `layout_txt.py` |
| `construir.py` | Función pura: documentos → renglones + resultado | `construir.py` |
| `validar_txt.py` | 54 campos, RFC con formato válido, un renglón por RFC, invariante de redondeo, solo enteros | Nuevo |
| `conciliar.py` | DIOT contra las pólizas de la misma corrida | Idea de `conciliacion.py`, otra fuente |
| `archivo_salida.py` | Nombre del TXT, UTF-8, CRLF explícito | `archivo_salida.py` |

**6.4.1 Lo que el parser debe entregar** (`impuestos_del_cfdi.py`, Etapa 2):

- **Factura (I y E):** por cada `Traslado` del nodo `Impuestos` del comprobante con
  Impuesto 002: `Base`, `TipoFactor`, `TasaOCuota`, `Importe`. La tasa se compara como
  número (0.16, 0.08, 0), no como texto. `TipoFactor="Exento"` → base exenta. Además:
  `Moneda`, `TipoCambio`, `UsoCFDI`, `Descuento`, y `CfdiRelacionados` (tipo de relación y
  UUID) para las notas de crédito.
- **REP:** por cada `DoctoRelacionado`, sus `TrasladoDR` y `RetencionDR` (base, tipo de
  factor, tasa, importe), más `MonedaDR`, `EquivalenciaDR`, y del `Pago`: `MonedaP`,
  `TipoCambioP`. Conversión a pesos: importe del documento ÷ `EquivalenciaDR` (vacía o 0
  = 1). Si `MonedaP ≠ MXN`: excepción informativa y el pago queda fuera de la DIOT hasta
  tener un caso real con qué probar `TipoCambioP` (misma decisión que el otro repo).
- Las columnas actuales (`iva_16`, `iva_8`, `ret_iva`, `ieps`) **se conservan** con el mismo
  significado para no mover las pólizas; lo nuevo va en columnas nuevas.
- Un REP de Pagos 1.0 (sin impuestos por documento) → excepción informativa: "no trae
  impuestos; su IVA no entró a la DIOT".

**6.4.2 Reglas del universo:**

1. Nunca entran: cancelados, reexpediciones, nómina, traslados, facturas PPD (entran por
   su REP), y **pólizas bloqueadas** (cierra R1; ver P4).
2. **El mes lo decide `fecha_poliza`** (que ya es la fecha del pago, regla C). Un documento
   cuya `fecha_poliza` cae en otro mes **no entra** a esta DIOT y la excepción dice a qué
   mes pertenece (cierra G1; ver P2).
3. Base = la `Base` del traslado del XML, por tasa. Se acaba el IVA ÷ tasa (que mete IEPS
   y pierde exentos). Si un XML no trae base, respaldo IVA ÷ tasa con aviso.
4. IVA 8% → región fronteriza **norte** (campos 8 y 18), con aviso si el CP de expedición
   empieza con 24, 29, 30, 77 u 86.
5. Exentos → campo 50; tasa 0% → campo 51; ambos de facturas y de REP. Un proveedor que
   solo tiene exentos o tasa 0% **sí sale** en la DIOT (cierra R4).
6. Retención de IVA → campo 48, de facturas PUE y de REP (cierra R8).
7. REP que paga una factura PUE: se detecta por UUID contra el registro; excepción
   informativa. Contar doble o no → P5.
8. Notas de crédito → P6. Mientras no se decida, se conserva el comportamiento de hoy
   (campo 13) y se agrega una excepción informativa por cada NC.
9. Un renglón por RFC. Tipo de tercero siempre 04 (se retira el código muerto de 05/15;
   si aparece un RFC genérico como emisor, excepción informativa).
10. Se omite el renglón que queda vacío **después** de redondear.
11. Siguen fuera, como hoy, los terceros sin IVA, sin exentos y sin tasa 0% (IMSS,
    INFONAVIT, gobierno), listados en el Log.

**6.4.3 Conciliación (hoja nueva `DIOT_CONCILIACION` en el Excel):**

- IVA acreditable de la DIOT (campos 22 + 18, antes de redondear) contra la suma de cargos
  a la cuenta de IVA acreditable en las pólizas del mes de la misma corrida.
- Retención de IVA (campo 48) contra los abonos a la cuenta de IVA retenido.
- Suma por campo del TXT ya redondeado.
- Documentos que la DIOT dejó fuera, con motivo e importe.
- Diferencia mayor a $1 → excepción informativa `DIOT_NO_CUADRA_CON_POLIZAS`.

**6.4.4 Tipo de declaración (cierra R2):** la app deja de incrementar sola el consecutivo.
Propuesta: el archivo sale como **N** y se sobreescribe en cada corrida; la complementaria
se pide explícitamente (→ P7).

### 6.5 Códigos de excepción nuevos

| Código | Severidad | Etapa |
|---|---|---|
| `LOTE_CON_VARIAS_EMPRESAS` | aborta la corrida | 1 |
| `EMPRESA_SIN_CONFIGURAR` | aborta la corrida | 1 |
| `REP_SIN_IMPUESTOS` | informativa | 2 |
| `MONEDA_EXTRANJERA_SIN_CONVERTIR` | informativa (fuera de DIOT) | 2 |
| `DIOT_DE_OTRO_PERIODO` | informativa | 3 |
| `DIOT_SIN_BLOQUEADAS` | informativa | 3 |
| `REP_SOBRE_FACTURA_PUE` | informativa | 3 |
| `CP_FRONTERA_SUR` | informativa | 3 |
| `NOTA_DE_CREDITO_EN_DIOT` | informativa | 3 |
| `DIOT_NO_CUADRA_CON_POLIZAS` | informativa | 4 |
| `IVA_NO_ACREDITABLE` | informativa | 6 |

---

## 7. Mejoras propuestas (resumen priorizado)

1. **DIOT por fecha de pago, con base del XML, 8% / exentos / 0% / retenciones de REP,
   redondeo del SAT y sin bloqueadas** (§6.4). Es lo que más riesgo fiscal quita.
2. **Config contable por empresa de verdad** (§6.3). Hoy la segunda empresa hereda las
   cuentas de la primera.
3. **Abortar el lote con XML de dos RFC** (D2).
4. **Datos anclados a la carpeta de la app** (D4) y `requirements.txt` con versiones (D17).
5. **Conciliación DIOT ↔ pólizas** en el Excel (§6.4.3): un control que hoy no existe.
6. **Sacar la corrida de `main.py`** (D3): habilita probar todo sin ventana y cambiar de GUI.
7. **Regla J de acreditamiento** (§4.3), una sola decisión para póliza y DIOT.
8. **Prueba automática del layout del TXT** contra `validar_layout.py` (D18): hoy la "regla
   de oro" del TXT no la vigila ninguna prueba.
9. Menores: validar también las cuentas de IVA y retenciones (D8), honrar bloqueos al
   regenerar el TXT (D6), RFC dentro del Excel (D7), umbral de confianza en la IA (cuenta
   poco segura → `gastos_generales` + excepción informativa en vez de adivinar), una sola
   sesión HTTP y caché para el SAT (D14), llenar `numero_poliza_en_lote` (D19).

No se propone: migrar a PySide6 (sigue diferido hasta decidir versión de paga), cambiar
todo el dinero a `Decimal` de golpe (se usa aritmética entera solo en el paquete `diot/`
nuevo, donde el redondeo es crítico), ni reorganizar en carpetas los módulos que funcionan.

---

## 8. Preguntas para Svei (contestar antes de la etapa que las usa)

| # | Pregunta | Recomendación | Bloquea |
|---|---|---|---|
| P1 | **Campo 54 (Manifiesto):** ¿"01" como hoy, o vacío como en `diot-2025-script` (julio se aceptó vacío)? | Conservar "01" hasta que una carga real con "01" falle; anotar el resultado | Etapa 3 |
| P2 | **Pago de otro mes en la carpeta** (REP con `FechaPago` de julio dentro de agosto): ¿fuera de la DIOT de agosto con aviso (lo fiscalmente correcto: es complementaria de julio), o dentro como hoy? | Fuera, con aviso que diga el mes | Etapa 3 |
| P3 | **Requisitos de acreditamiento:** ¿la app debe mandar a IVA no acreditable / gasto no deducible lo pagado en efectivo por más de $2,000, el combustible en efectivo y los usos distintos de G01/G03? ¿Qué cuentas? ¿O lo sigues corrigiendo a mano? | Sí, como regla J con excepción informativa, mismas cuentas para póliza y DIOT | Etapa 6 |
| P4 | **Póliza bloqueada:** ¿su IVA queda fuera de la DIOT (DIOT = lo que sí se contabilizó) o entra aunque la póliza no se haya generado? | Fuera, visible en la conciliación | Etapa 3 |
| P5 | **REP que paga una factura PUE:** ¿contar doble como el prellenado del SAT (lo que hace el otro repo) o contar una sola vez? | Una sola vez + aviso: aquí la DIOT debe cuadrar con las pólizas, no con el prellenado | Etapa 3 |
| P6 | **Notas de crédito recibidas:** ¿campo 13 (DDB) y además restar su IVA del 22? ¿En qué mes: emisión de la NC o cuando se aplica? | Decidir junto con el pendiente de NC de `ROADMAP.md` (la póliza de NC también reversa la cuenta equivocada si la factura era PUE) | Etapa 6 |
| P7 | **Normal o complementaria:** ¿siempre "N" y tú marcas cuando es complementaria, o prefieres que pregunte en cada corrida? | Siempre N; casilla "Complementaria" en la ventana previa | Etapa 3 |
| P8 | **Tipo de operación por proveedor:** ¿lo capturas en "Administrar Clientes y Proveedores" (columna nueva, 85 por omisión)? | Sí | Etapa 3 |
| P9 | `GOOH841231EPA` es persona física: ¿ya se procesa con esta app o solo existe la carpeta? Define la urgencia de la Etapa 1 | — | Etapa 1 |
| P10 | ¿Hay algún cliente con **moneda extranjera** o en **frontera sur** hoy? Define si esos casos se prueban con datos reales o solo sintéticos | — | Etapa 2 |

---

## 9. Roadmap

Cada etapa deja la app funcionando y se puede parar al final de cualquiera. Regla de
siempre: un cambio → una prueba → la app corre. Nunca mezclar refactor con cambio de
comportamiento. `python -m pytest -q` verde al cerrar cada etapa.

| Etapa | Contenido | Modelo | Criterio de salida |
|---|---|---|---|
| **0 — Higiene y candados** | `requirements.txt` con versiones (+ `!requirements.txt` en `.gitignore`, que hoy ignora `*.txt`) y `run.bat` sin ocultar pip. `rutas_de_datos.py` (D4). Borrar `dashboard.py`, `modelo.pkl` raíz y `export.generar_archivo_diot_sat`. `except: pass` → mensaje al Log sin cambiar el flujo (D9). Constantes repetidas a un solo lugar (D13). Prueba que pasa el TXT generado por `validar_layout.py` (D18). `DEFAULT_SETTINGS` completo (B-1). Quitar el segundo `Tk()` (D10) | Sonnet 5.5 | Lanzar la app desde otra carpeta usa los mismos datos. Mismas pólizas de agosto 2026 que antes (las 4 de la aceptación global). Clon limpio + `run.bat` abre sin errores |
| **1 — Empresa de verdad** | §6.3 con migración no destructiva. `generar_polizas` y todo `export` reciben la config de la empresa (D1). Balanza por empresa (D5). Aborta lote con varios RFC (D2). RFC dentro del Excel, hoja RESUMEN (D7). Regenerar TXT honra bloqueos (D6). Validar también IVA, retenciones, IEPS, ventas; no validar `cuenta_tercero` donde no se usa (D8) | Opus 5.5 (la migración y el paso de config tocan todo `export`) | El `settings.json` real migra sin perder nada. EEA produce pólizas idénticas a antes. Empresa nueva vacía no puede procesar y lo dice. Carpeta con dos RFC aborta listándolos |
| **2 — Parser de impuestos** | `impuestos_del_cfdi.py` según §6.4.1. Columnas nuevas visibles en la hoja BASE. Pruebas con XML sintéticos: 16%, 8%, exento, tasa 0%, mixta 16+8, retención, REP con dos documentos, REP en USD, Pagos 1.0 | Sonnet 5.5 | Las pólizas no cambian ni un centavo. La hoja BASE muestra base por tasa, exentos y tasa 0% |
| **3 — DIOT v2** | Paquete `diot/` según §6.4 (menos conciliación). Tipo de operación por RFC en `alias_terceros` + columna en la ventana. Sin consecutivo automático. Requiere P1, P2, P4, P5, P7, P8 | Opus 5.5 (núcleo `universo` + `construir`); Sonnet 5.5 (`redondeo`, `layout_txt`, `validar_txt`, `archivo_salida`, ventana) | DIOT de agosto 2026 de EEA igual a la de hoy en los campos que ya se llenaban, salvo diferencias explicadas una por una. Pruebas sintéticas de G1–G12 y R1–R8. `validar_txt` pasa sobre el archivo generado |
| **4 — Conciliación DIOT ↔ pólizas** | §6.4.3 | Sonnet 5.5 | Hoja `DIOT_CONCILIACION` cuadra en agosto 2026; un caso sintético descuadrado dispara la excepción |
| **5 — Corrida sin Tkinter** | `corrida.py`, `clasificar_cuenta.py`, `aprender_de_excel.py`, paquete `asientos/` (D3, D11). `main.py` solo ventanas | Opus 5.5 | Mismo lote → mismos archivos byte a byte (salvo fecha de generación). Un script corre el mes completo sin abrir ventana. Los tests ya no importan `main` |
| **6 — Acreditamiento y notas de crédito** | Regla J (`acreditamiento.py`) y NC en póliza y DIOT. Requiere P3 y P6 | Opus 5.5 diseña el detalle con Svei; Sonnet 5.5 implementa | Casos de prueba acordados con Svei, exactos en póliza y DIOT |
| **7 — UI** | Selector y alta de empresa estilo CONTPAQi, editor de cuentas por empresa con nombre del catálogo al lado, reagrupar la barra ("Catálogos" aparte de "Inteligencia Artificial"), tema claro/oscuro/sistema con customtkinter, `README.md` al día | Sonnet 5.5 | Los criterios de las Fases 2 y 3 de `AUDITORIA_Y_ROADMAP.md` §10 |
| **Parte 2 — Estados de cuenta** | Fases 7–9 de `HANDOFF_REGLAS_CONTABLES.md` §5 (ingesta, conciliación, pólizas sin CFDI) | Opus 5.5 diseña con un estado de cuenta real | Sin cambio; va **después** de la Etapa 5 (necesita la corrida sin ventanas) |

**Por qué este orden:** 0 y 1 quitan riesgos que ya están activos (datos que "desaparecen",
segunda empresa con cuentas ajenas) y son baratos. 2–4 son la DIOT, en el orden en que
cada una se puede verificar sola. 5 es el refactor grande y se hace cuando ya hay pruebas
de DIOT que lo protejan. 6 espera decisiones fiscales. 7 es lo único puramente visual.

---

## 10. Reglas para quien implemente

**Estilo de código de Svei (obligatorias, íntegras):**

- Funciones pequeñas de propósito único.
- Comentarios explicativos estilo "profesor de salón de clases" — el código debe poder
  debuggearse en una sesión fresca de IA sin contexto previo.
- Nombres en lenguaje natural, descriptivos.
- Prohibidos los patrones ingeniosos-pero-crípticos.
- Archivos chicos, arquitectura modular, separación de responsabilidades (SRP).
- Carpetas: lowercase kebab-case. Python: snake_case. Sin espacios, acentos ni caracteres
  especiales en nombres de archivos. (Python no importa carpetas con guiones: los paquetes
  de código van en una sola palabra o snake_case — `diot`, `asientos`, `ui`.)

**Proceso:**

- Proponer y acordar antes de implementar. No reescribir lo que funciona.
- Si algo fiscal o de CONTPAQi no se puede verificar, decirlo y pedir probarlo en una
  empresa de prueba. La app corre **en producción con datos fiscales reales**: ante la duda
  entre mejorar y no romper, no romper.
- Los XML, Excel, balanzas y estados de cuenta reales **nunca** entran al repo. Las pruebas
  usan datos sintéticos; las de aceptación leen de `BOVEDA_CFDI` y se saltan si no existe.

**Git:** sin ramas, todo directo en `main`. Los cambios se dejan sin commitear y se entrega
el comando para que Svei lo corra. PowerShell 5.1: encadenar con `;`. Mensaje de **una
línea**, entre comillas simples, sin acentos ni caracteres especiales, **sin**
`Co-Authored-By`.

---

## 11. Cómo se verificó este documento

- Código leído completo por un subagente (todos los `.py` y `tests/`); los hallazgos de
  gravedad alta se confirmaron después contra el archivo (`xml_processor.py` y `diot.py`
  completos; `main.py`, `export.py` y `config_empresa.py` por búsqueda).
- `python -m pytest -q` en este repo: 107 pasan, 10 se saltan. En `diot-2025-script`: 44 pasan.
- **No verificado:** los flujos con XML reales (las 10 pruebas saltadas); el posible
  bloqueo falso de D8; qué exige el validador del SAT en el campo 54; el catálogo oficial
  de tipos de operación (el propio `diot.py` duda entre 08 y 85); si el SAT rechaza un RFC
  repetido; la macro VBA del otro repo.
