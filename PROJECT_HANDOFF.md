# SERMAR CRM — Informe técnico de continuidad

| | |
|---|---|
| **Fecha del informe** | 10/11/2026 (redacción original) |
| **Última actualización** | **25/12/2026**: `0.11.0`, logo y colores de SERMAR; `0.10.0`, Cobranzas con el trabajo y los días de deuda, en la rama `cobranzas-detalle`; `0.9.0`, orden de trabajo más simple, integrada en `main` (PR #5) (§7.1). **24/12/2026**: `0.8.0`, simplificación de precintos, certificados y órdenes (migración `0008`), en la rama `simplificacion-precintos-certificados-ordenes`; se integra en `main` por pull request (comprobar con `git log main`) (§3.1, §7.1). **23/12/2026**: alineación de la documentación con el repositorio (solo documentación): `0.7.0` ya está integrada en `main` = `origin/main` = `certificados-precintado` (`085bb9c`); suite verificada: 786 aprobadas y 1 omitida (§3.7, §3.9). **19/11/2026 (tarde)**: Certificados de precintado (`0.7.0`, migración `0007`), desarrollados en la rama `certificados-precintado` e integrados en `main` el mismo día por *fast-forward* (§3.1, §3.9). **19/11/2026**: Tarifadas y certificados (`0.5.0`), Recepción digital con Tailscale Funnel (`0.6.0`), migraciones `0005`–`0006`, integración de `recepcion-digital` en `main` (§3.9, §3.10). *Antecedente:* 11/11/2026: entorno nuevo `H:\SERMAR-LIMPIO`, repositorio Git, T0 completada, decisiones del entorno de desarrollo; 17/11/2026: rama `tarifadas-certificados` (estado preservado en el commit `3d0f323`) |
| **Versión de la aplicación** | `0.11.0` en la rama `cobranzas-detalle`; `0.9.0` en `main` (`73d92d7`, PR #5). *Antecedente:* `0.7.0` = `certificados-precintado` (`APP_VERSION` en `app/core/config.py`). *Antecedentes:* `0.4.5` (10/11/2026), `0.5.0` (Tarifadas, 17/11/2026), `0.6.0` (Recepción digital; fue la versión de `main` hasta la integración de `0.7.0`, 19/11/2026) |
| **Carpeta de trabajo** | `H:\SERMAR-LIMPIO` (copia de desarrollo). La carpeta anterior `H:\SERMAR` fue eliminada |
| **Repositorio** | Git, remoto `origin` (GitHub). Al 23/12/2026: el código de `main` = `origin/main` es el de `085bb9c` (*feat: agregar certificados de precintado*, `0.7.0`), donde sigue `certificados-precintado`; después solo se agregaron a `main` merges de pull requests de documentación (PR #1, merge `50d963c`, 23/12/2026). Commit actual: `git log -1 main` (§3.9). *Antecedentes:* el 19/11/2026 `recepcion-digital` se integró en `main` por *fast-forward* en `f23d8cc` y, tras un commit de documentación, `main` = `origin/main` = `0371b6b`; antes de esa integración, `main` estaba en `a43c1c2` (Tarifadas integrada) |
| **Último paquete `.zip` entregado** (antecedente) | `SERMAR_eliminar.zip`. Desde la versión en Git, el código vive en el repositorio |
| **Estado de las pruebas** | **`0.11.0` (25/12/2026): 762 pruebas, todas aprobadas, ninguna omitida.** *Antecedentes:* **`0.8.0` (24/12/2026): 717 pruebas: 715 aprobadas y 2 omitidas.** *Antecedente, `0.7.0`:* 787 pruebas automatizadas: **786 aprobadas y 1 omitida** (la verificación opcional con lista local de `tests/test_higiene_datos.py`), en unos **9 minutos**, con 1 aviso `StarletteDeprecationWarning` (P11). Vale para `main` y `certificados-precintado` (mismo código: `085bb9c`; los commits posteriores de `main` son solo documentación). Último resultado verificado: **23/12/2026**, Windows 11, Python 3.11.9, entorno `.venv` de `H:\SERMAR-LIMPIO`. Es una referencia: cambia al agregar pruebas. En una PC **sin Tailscale instalado** se omite además `tests/test_tailscale_funnel.py::test_programa_oficial_instalado_se_acepta` (solo lee la firma del programa instalado) y el resultado es **785 aprobadas y 2 omitidas** (así dio el 23/12/2026 en una corrida en esta copia sin Tailscale en *Archivos de programa*). Antecedentes: 786 y 1 el 19/11/2026 en la rama `certificados-precintado`; 753 y 1 (754 pruebas) el 19/11/2026 en `recepcion-digital`, cuando `main` estaba en `0.6.0`; 392 aprobadas y 1 omitida el 17/11/2026 (rama `tarifadas-certificados`); 269 y 1 el 11/11/2026 en `main`; antes del saneamiento de privacidad eran 265 pruebas en Linux, Python 3.12.3 |
| **Origen de este documento** | Análisis del historial completo de la conversación de desarrollo y relevamiento del código (comandos de solo lectura). No se modificó código para generarlo. La actualización del 11/11/2026 agrega lo verificado en el entorno nuevo y las decisiones del usuario sobre ese entorno. La del 19/11/2026 agrega Tarifadas, Recepción digital y Tailscale Funnel, a partir del código, `README.md`, `docs/` y lo que informó el usuario sobre la notebook del taller. La del 23/12/2026 alinea el estado con el repositorio (Git, pruebas, rutas y esquema), sin cambios de código |
| **Idioma del proyecto** | Español (código, nombres de tablas, mensajes y documentación) |

## Cómo leer las marcas de verificación

Este informe diferencia lo que está confirmado de lo que no. **Implementado no significa verificado.**

| Marca | Significado |
|---|---|
| **[A]** | Verificado por pruebas automatizadas (`pytest`): originalmente en Linux; desde el 11/11/2026 la suite completa también pasa en Windows 11 con Python 3.11.9. |
| **[R]** | Verificado manualmente por el agente anterior sobre una **copia** de la base importada del Excel real, en Linux (nunca en producción). |
| **[U]** | Confirmado por el usuario: lo usó en su instalación Windows y lo reportó. |
| **[?]** | **No verificado.** Puede funcionar o no. No asumir que funciona. |

Las pruebas automatizadas usan `TestClient` de Starlette: **no ejecutan JavaScript ni abren un navegador**, y no prueban los scripts `.bat` ni la instalación de la notebook del taller. Todo lo que dependa de eso es **[?]** salvo que se indique lo contrario. *(Antecedente: en la redacción original tampoco corrían en Windows; desde el 11/11/2026 sí.)*

---

## 0. Resumen ejecutivo (leer primero)

1. SERMAR CRM es una aplicación web local (FastAPI + Jinja2 + HTMX + SQLite) para un taller familiar de taxímetros en Comodoro Rivadavia, Chubut, Argentina. Corre en una notebook Windows y se accede por navegador desde la red local.
2. Se completaron las etapas 1 a 5 de 8 del plan original (ver §3.1), más varios cambios pedidos por el usuario durante las pruebas (ver §3.1, filas «Cambios posteriores»).
3. **Quedan pendientes**: agenda, seguimiento comercial, reportes, pantalla de usuarios, pantalla de backups/restauración, configuración fiscal por pantalla, exportaciones y el cierre (pruebas integrales, instalación definitiva).
4. Hay **dos instalaciones distintas** (§3.9): la **copia de desarrollo** en `H:\SERMAR-LIMPIO` (esta; sus datos se pueden modificar o recrear) y la **base operativa** en la notebook del taller, que usa el padre del usuario. No confundirlas. El usuario prueba el sistema y reporta problemas de uso reales. Ya reportó tres (ver §4.1: E3, E8, E9) y todos eran defectos de diseño del agente anterior, no errores del usuario. **Sospechar de la usabilidad, no del usuario.** *(Antecedente: hasta el 10/11/2026 el usuario trabajaba en `H:\SERMAR`, carpeta ya eliminada.)*
5. **Resuelto (T0):** las pruebas tenían datos personales reales copiados del Excel; se reemplazaron por valores ficticios y `tests/test_higiene_datos.py` lo controla (§4.1 E12, §4.2 P1).
6. **T1 y T2 completadas** según lo informado por el usuario (19/11/2026). **P2 sigue pendiente de resolución y verificación:** 5 filtros con `onchange="..."` en 4 pantallas probablemente no funcionan por la política de seguridad, y esos atributos siguen en las plantillas del repositorio (§4.2, P2). T2 no se registra como su corrección técnica.
7. **Resuelto (T0):** el proyecto está en Git, con el historial saneado y publicado en `origin` (GitHub). Ver §3.9.
8. Nunca se ejecutó el sistema en un navegador real durante el desarrollo (el agente anterior no tenía uno). La apariencia, el diseño responsive, la impresión y las interacciones HTMX son **[?]** salvo lo que el usuario confirmó.
9. Hay reglas de negocio **críticas** codificadas y protegidas por pruebas (§1.4). No relajarlas para avanzar más rápido.
10. Nunca editar migraciones ya aplicadas (`0001`–`0007`). Los datos de **esta copia de desarrollo** (`H:\SERMAR-LIMPIO\data`) se pueden usar para pruebas; la base de la notebook del taller no se toca desde acá y **nunca se le copian datos de desarrollo**.
11. **Después del Bloque 1 se agregaron dos módulos** pedidos por el usuario (no estaban en la especificación original): **Tarifadas y certificados** (`0.5.0`: campañas de cambio de tarifa, certificado PDF, WhatsApp asistido) y **Recepción digital por QR** (`0.6.0`: formulario público para celular, panel interno «Recepciones», publicación con **Tailscale Funnel**). Ambos están probados en desarrollo y, según el usuario, en la notebook del taller (acceso externo, envío de recepciones, cierre y reinicio del servicio). Ver §3.1 y §3.10. Después se agregó un tercero, **Certificados de precintado** (`0.7.0`, migración `0007`), ya integrado en `main`: tiene pruebas automáticas, y se llevó a la notebook del taller (confirmado por el usuario el 24/12/2026).
    **En la `0.8.0` se retiraron** Tarifadas y Certificados de precintado (se conservan sus tablas y filas) y los reemplaza un certificado rápido desde la orden; los precintos y la entrega de órdenes se simplificaron (§1.4.5, §1.4.7).
12. **El CRM sigue sin exponerse a Internet** (puerto 8000, red local). Lo único público es el formulario de la recepción, que escucha en `127.0.0.1:8001` y publica Tailscale Funnel. Nunca publicar el 8000 ni usar `tailscale funnel reset` (§3.10).

---

## 1. Descripción del proyecto

### 1.1 Objetivo del CRM

Reemplazar un archivo Excel por un sistema propio que centralice la información del taller y **conserve el historial completo** de cada cliente, licencia, vehículo y taxímetro. La especificación original (documento «PROYECTO: SERMAR CRM» que el usuario entregó al inicio) pidió explícitamente:

- No un CRM genérico, sino uno adaptado a la operatoria real del taller.
- Sencillo de usar por alguien sin conocimientos informáticos.
- Funcionamiento **sin Internet** y **sin pagar hosting ni servicios externos**.
- Un sistema real para usar «durante muchos años», no una demostración.
- Trabajo por etapas, con pruebas automatizadas después de cada módulo, y sin declarar terminada una etapa cuyas pruebas no pasan.

### 1.2 El negocio y sus necesidades

**SERMAR** es un taller familiar en Comodoro Rivadavia, Chubut, Argentina. Hoy trabajan dos personas (el usuario y su padre). Actividad:

- Distribución oficial de taxímetros **FUL-MAR**; venta de taxímetros y accesorios.
- Instalación, programación y configuración de taxímetros; **cambios de tarifa**.
- Reparación y mantenimiento de equipos; electricidad automotriz.
- Posventa; atención a propietarios de taxis y pequeñas flotas.
- Compraventa e intermediación de taxímetros usados.

Cartera: ~140 clientes según la especificación; el Excel real trae 189 filas con datos. Marcas de taxímetro: FUL-MAR, DIGITAC y otras.

Necesidades que surgieron durante las pruebas del usuario (importantes para entender la prioridad de usabilidad):

- El padre del usuario **conoce a los clientes por el número de licencia**, no por el nombre: las órdenes de trabajo deben crearse eligiendo primero la licencia.
- Una licencia (y su titular) puede tener **varios vehículos y varios taxímetros a la vez**.
- Al crear una orden, el sistema debe **traer solo** el titular, el vehículo y el taxímetro ya vinculados.
- El **dueño de cada taxímetro es el titular de la licencia** donde está instalado.
- Un administrador debe poder **eliminar** órdenes y presupuestos (decisión explícita del usuario, con confirmación; ver §1.4.9).

### 1.3 Funcionalidades principales (según la especificación)

| Módulo de la especificación | Resumen |
|---|---|
| Dashboard | Indicadores y accesos rápidos |
| Clientes / titulares | Alta, edición, búsqueda, historial |
| Licencias | Titulares históricos, vehículos, taxímetros, precintos |
| Vehículos | Por patente, asignaciones |
| Taxímetros | Por ID_RELOJ, propiedad, instalaciones, precintos, transacciones |
| Órdenes de trabajo | Con servicios, repuestos, mano de obra, fotos, vista imprimible |
| Inventario | Productos, stock, movimientos |
| Servicios y tarifario | Catálogo con precios con vigencia |
| Presupuestos y pagos | Con IVA configurable, señas, pagos parciales, saldos |
| Agenda | Turnos, instalaciones programadas, recordatorios |
| Seguimiento comercial | Oportunidades de venta, campañas de renovación |
| Reportes | Facturación, rentabilidad, stock, etc., con exportación CSV |
| Importación del Excel | Con vista previa, validación y detección de duplicados |
| Backups | Manual, automático, restauración, validación |

Agregados después, a pedido del usuario (no estaban en la especificación original):

| Módulo | Resumen |
|---|---|
| Tarifadas y certificados (`0.5.0`) — **retirado en la `0.8.0`** | *Antecedente:* Campañas de cambio de tarifa; tarifada respaldada por la orden de cambio de tarifa; certificado PDF versionado; WhatsApp asistido; seguimiento del impreso, firma y entrega |
| Recepción digital (`0.6.0`) | Formulario público por QR para dejar un taxímetro; panel interno «Recepciones» que vincula con licencias y genera la orden de trabajo; publicación con Tailscale Funnel |
| Certificados de precintado (`0.7.0`) — **retirado en la `0.8.0`** | *Antecedente:* Certificado `CP-AAAA-0001` cuando se coloca un precinto nuevo (rotura de precinto o nueva instalación); mismo PDF que las tarifadas; anulación por administrador con reemplazo |
| Certificado rápido desde la orden (`0.8.0`) | Formulario prellenado y editable en la orden; PDF en el momento, sin validaciones; copia opcional como adjunto |

El estado real de cada uno está en §3.2 y §3.10.

### 1.4 Reglas de negocio

El texto completo y la ubicación en el código de cada regla están en `docs/reglas_de_negocio.md`. Resumen de lo esencial. «BD» = restricción de la base de datos; «Servicio» = capa `app/services/`.

#### 1.4.1 Cuatro conceptos que NO se mezclan
1. **Titularidad** de la licencia → tabla `licencia_titulares` (historial).
2. **Propiedad** del taxímetro → tabla `propiedad_equipo` (historial).
3. **Instalación** (qué vehículo y taxímetro usa una licencia) → tabla `asignaciones` (historial).
4. **Ubicación física** del taxímetro → columna `equipos.ubicacion`.

#### 1.4.2 Historiales: «vigente» y «desconocido»
- **Vigente = `fecha_fin IS NULL`.** Cambiar algo cierra el período (`fecha_fin`) y abre otro. **Nunca se sobrescribe.**
- **Fecha `NULL` en `fecha_inicio`/`fecha_colocacion` = desconocida.** No se inventan fechas. Los datos importados del Excel tienen fecha desconocida y `origen = 'importado'`.
- Columna `origen`: `'manual'` o `'importado'`.

#### 1.4.3 SERMAR como entidad
- SERMAR es una fila de `entidades` con `es_propia = 1` (única, BD: índice `uq_entidades_es_propia`). Se crea al iniciar (`sembrar_datos_base`).
- Puede ser comprador, vendedor, propietario de equipos y prestador de servicios.
- **No puede ser titular de una licencia** (Servicio: `licencias._titular_valido`). No se crea automáticamente como titular de nada.

#### 1.4.4 Titular, propiedad y unidades
- Un titular puede tener varias licencias (decisión original).
- Una licencia puede tener **varias «unidades»** vigentes a la vez (cada una: un vehículo, un taxímetro, o ambos). Cambio posterior pedido por el usuario (migración `0004`).
- **Un taxímetro está en una sola unidad a la vez** (BD: `uq_asignaciones_equipo_vigente`).
- **Un vehículo está en una sola licencia a la vez**, salvo **excepción autorizada por un administrador con motivo** (tabla `asignacion_excepciones`: quién, cuándo, a qué asignación). **Dentro de la misma licencia el mismo vehículo no puede repetirse ni con excepción** (Servicio: `asignaciones.cambiar`).
- **El dueño de un taxímetro instalado es el titular de la licencia.** Al instalarlo sin dueño se le asigna el titular; si el titular cambia, el equipo lo acompaña (todos los equipos de todas las unidades); si el dueño real es otro (p. ej. una venta pendiente de registrar) se **respeta** y se crea el aviso `propietario_distinto` (Servicio: `propiedad.py`, `asignaciones.py`, `licencias.cambiar_titular`).
- Los períodos de asignación no se superponen y no hay fechas futuras (Servicio).

#### 1.4.5 Precintos (reglas de la `0.8.0`)
- **De cada taxímetro importa solo el último precinto**: una fila en uso (BD: `uq_precintos_vigente`) que se **sobrescribe** al cargar otro número (`precintos.cambiar_precinto`); el anterior queda en `registro_actividad`. Es la excepción a «nunca se sobrescribe» de §1.4.2, decidida por el usuario.
- **Los números se pueden repetir.** Ningún trabajo exige precinto. Retirar un taxímetro de una unidad no toca su precinto.
- Las filas retiradas por versiones anteriores se conservan y no se muestran.
- *Antecedente (hasta `0.7.0`):* cada número se usaba una sola vez y cada cambio de tarifa o instalación exigía uno nuevo.
- **ID_RELOJ NO es único** (decisión aprobada): se permiten repetidos, se marcan `requiere_revision` y se genera una alerta `id_reloj_repetido` en `alertas_revision`.

#### 1.4.6 Compraventa de taxímetros (`transacciones_equipo`)
- Tipos: `venta_sermar`, `compra_sermar`, `entre_taxistas`, `intermediacion` (única que admite comisión de SERMAR).
- Solo el **propietario actual** puede vender.
- **Concretar** una operación cambia la **propiedad** y nada más: no toca precintos ni instalaciones. Estados: `pendiente` → `concretada` / `anulada` (solo las pendientes se anulan; una concretada se corrige con una operación nueva).

#### 1.4.7 Órdenes de trabajo
- Número `OT-AAAA-0001`, reinicia cada año, **transaccional** (tabla `secuencias`; probado con 8 hilos). Los números de órdenes eliminadas **no se reutilizan**.
- Los renglones guardan **precio y costo congelados** al cargarse. Cambiar la tarifa o el costo no altera lo ya cargado.
- Los repuestos **descuentan stock al cargarse** y lo devuelven si se quitan.
- **Orden entregada o cancelada = bloqueada.** Solo un administrador puede reabrirla.
- **Tres tipos** (`0.8.0`): Reparación (por defecto), Diagnóstico y Nueva instalación. Las órdenes viejas conservan su tipo.
- **Entregar no exige registros técnicos** (`0.8.0`). Precinto y cambio de unidad son opcionales y se cargan desde la propia orden (`ordenes.registrar_cambio_precinto`, `registrar_cambio_asignacion`). El cliente sigue siendo obligatorio.
- **Certificado rápido** desde la orden (`certificado_orden.py`): prellenado, editable, sin validaciones; copia opcional como adjunto.
- Una orden **sin renglones** con un presupuesto **aprobado** vinculado muestra un aviso al entregar; no bloquea (`0.8.0`).
- Cancelar exige que no haya pagos vigentes.
- Una orden se crea **por número de licencia** (trae titular y unidades; si hay una sola unidad se completa; si hay varias, se elige). El número tipeado se resuelve **también en el servidor** (`ordenes._resolver_vinculos`). Mientras está abierta se pueden corregir cliente, licencia, vehículo y taxímetro (`ordenes.vincular`) con límites: no se cambia el cliente si hay pagos o presupuestos, ni se cambia la licencia/taxímetro si ya hay precintos o cambios registrados desde la orden (completar una licencia vacía sí).

#### 1.4.8 Presupuestos, IVA y pagos
- Número `PR-AAAA-0001`. Estados: `borrador`, `enviado`, `aprobado`, `rechazado`. Aprobado/rechazado: solo un administrador reabre (a borrador).
- Tres modos de precio: `final` (sin desglose de IVA), `final_discriminado` (precio final mostrando el IVA contenido), `neto_mas_iva`. Alícuota configurable por presupuesto (en puntos básicos: 21 % = 2100). Descuento y bonificación se restan **antes** del IVA. Redondeo: mitad hacia arriba al centavo. **Criterio fiscal pendiente de revisar con el contador del usuario.** No hay facturación electrónica ni integración con ARCA (decisión explícita).
- **Un presupuesto vinculado a una orden NO carga la orden solo.** Se aprueba y se carga con el botón «Cargar un presupuesto aprobado» (decisión **confirmada por el usuario**: «dejémoslo así»). Solo en una orden **vacía**, para no duplicar importes.
- **Dinero siempre en centavos enteros** (`app/core/dinero.py`). Nunca `float`.
- **Pagos:** parciales, señas y saldo. Un pago no puede superar el saldo; uno de tipo «saldo» debe cancelarlo exacto. **Nunca se borran: se anulan con motivo** (solo administrador). La seña hecha sobre un presupuesto cuenta para la orden vinculada sin duplicarse.
- El total de una orden es la **suma de sus renglones**, no el monto del presupuesto. Una orden sin renglones con pagos muestra «Anticipo recibido», no «a favor».

#### 1.4.9 Eliminación definitiva (excepción a «nunca se borra»)
- Aplica **solo** a órdenes de trabajo y presupuestos. Solo administradores. Con pantalla de confirmación (`GET /ordenes/{id}/eliminar`, `GET /presupuestos/{id}/eliminar`).
- **Bloquea** si hay pagos vigentes (se anulan primero).
- Se **borra**: renglones, pagos ya anulados, adjuntos (base y disco; el disco recién después de confirmar la transacción).
- Se **conserva sin orden asociada**: precintos, cambios de unidad, movimientos de stock, compraventas, presupuestos vinculados.
- En órdenes, el administrador elige si los repuestos vuelven al stock.
- `registro_actividad` guarda una **copia** de lo eliminado (quién, cuándo, contenido).
- Cubre las **10 claves foráneas** que apuntan a órdenes/presupuestos.

#### 1.4.10 Inventario
- `productos.stock` solo cambia mediante `movimientos_inventario`; es siempre igual a la suma de sus movimientos (hay una vista de control). Nunca negativo (BD: `stock_no_negativo`; Servicio: `UPDATE` condicional, probado con consumo concurrente).

#### 1.4.11 Importación del Excel
Reglas completas en `docs/importacion.md`. Esenciales: el archivo original no se modifica (se copia a `data/imports/`); los valores originales se guardan en `import_filas.datos`; no se inventan datos; **duplicados y conflictos quedan «retenidos»** y no se importan; **nombres iguales no se fusionan** (se crean personas separadas y se avisa); backup `sermar_preimportacion_*` antes de importar; la importación es **todo o nada**.

#### 1.4.12 Reglas originales de la especificación (14)
Todas implementadas y cubiertas por pruebas: (1) un titular, varias licencias; (2) una licencia cambia de titular; (3) de vehículo; (4) de taxímetro; (5) un taxímetro cambia de propietario; (6) se vende entre taxistas; (7) un vehículo cambia de licencia; (8) todo cambio conserva historial; (9) los precintos tienen historial; (10) las reparaciones se asocian a una orden; (11) sin instalaciones simultáneas incompatibles; (12) los cambios no borran historia; (13) las órdenes cerradas conservan importes; (14) los registros dudosos se pueden revisar (`/revision`). **[A]**

---

## 2. Arquitectura

### 2.1 Lenguajes y frameworks

| Capa | Tecnología |
|---|---|
| Lenguaje | Python (requerido ≥ 3.11 por la especificación). Suite de pruebas pasando con **3.11.9 en Windows 11** (11/11/2026) y, antes, con 3.12.3 en Linux |
| Web | FastAPI + Starlette (sesiones por cookie firmada), Uvicorn |
| Plantillas | Jinja2 (HTML en `app/templates/`) |
| Interactividad | HTMX 2.0.4 **incluido localmente** en `app/static/js/htmx.min.js` (el sistema funciona sin Internet) + `app/static/js/app.js` mínimo |
| ORM y migraciones | SQLAlchemy 2.x (estilo `Mapped`), Alembic |
| Validación | Pydantic (uso mínimo: `app/schemas/backup.py`) |
| Contraseñas | Argon2id (`argon2-cffi`) |
| Excel | `openpyxl` (lectura de `.xlsx` en el importador) |
| PDF del certificado | Generado por código propio (`app/services/certificado_pdf.py`), sin dependencias nuevas |
| Código QR | `segno` (desde `0.6.0`; QR local en PNG/SVG, sin servicios externos) |
| Publicación de la recepción | **Tailscale Funnel** (programa externo instalado en la PC con el instalador oficial; no es una dependencia de Python) |
| Estilos | CSS propio en `app/static/css/app.css` (sin frameworks) |
| Pruebas | `pytest`, `httpx` (requerido por `TestClient`) |

Decisiones explícitas del usuario: **no usar React, microservicios ni servicios pagos.** Docker Compose era «opcional» y **no se implementó**.

### 2.2 Base de datos

- **SQLite** en `data/database/sermar.db`. Pragmas por conexión (`app/core/db.py`): `foreign_keys=ON`, `journal_mode=WAL`, `synchronous=FULL`, `busy_timeout=10000`.
- **34 tablas** (26 hasta la `0004`, 4 de la `0005`, 3 de la `0006` y 1 de la `0007`; más `alembic_version`, 35 en `sqlite_master`), todas con migraciones Alembic en `migrations/versions/` (en modo *batch* para SQLite):

| Grupo | Tablas |
|---|---|
| Personas y licencias | `entidades`, `licencias`, `licencia_titulares` |
| Equipos y vehículos | `vehiculos`, `equipos`, `propiedad_equipo`, `precintos`, `asignaciones`, `asignacion_excepciones` |
| Operaciones | `transacciones_equipo`, `ordenes_trabajo`, `orden_items` |
| Catálogos y stock | `servicios`, `servicio_precios`, `productos`, `movimientos_inventario` |
| Dinero | `presupuestos`, `presupuesto_items`, `pagos` |
| Sistema | `usuarios`, `registro_actividad`, `secuencias`, `adjuntos`, `alertas_revision` |
| Importador | `import_lotes`, `import_filas` |
| Tarifadas (`0005`; módulo retirado, tablas conservadas) | `campanas_tarifa`, `campana_items`, `certificados`, `tarifada_eventos` |
| Recepción digital (`0006`) | `recepciones`, `recepcion_eventos`, `recepcion_habilitacion` (una sola fila, creada **deshabilitada**) |
| Certificados de precintado (`0007`; módulo retirado, tabla conservada) | `certificados_precinto` |

- **Migraciones** (cadena lineal `0001`–`0008`; con el código actual `alembic_version` debe terminar en `0008`; *antecedente:* hasta el 17/11/2026 terminaba en `0004` y hasta `0.6.0` en `0006`). La copia de desarrollo está en `0008` (24/12/2026). La notebook del taller tiene la `0.7.0` (confirmado por el usuario, 24/12/2026): se espera la `0007`, a comprobar con `primera_vez.bat`:

| Revisión | Contenido |
|---|---|
| `0001_esquema_inicial` | Tablas base (entidades, licencias, vehículos, equipos, asignaciones, precintos, usuarios, adjuntos, alertas, secuencias, actividad) |
| `0002_precinto_unico_vigente_e_importador` | Un precinto vigente por equipo; tablas del importador |
| `0003_operaciones_ordenes_inventario_` | Compraventas, servicios/tarifas, inventario, órdenes, presupuestos, pagos; convierte `orden_id`/`transaccion_id` en claves foráneas; **completa la propiedad de los equipos instalados según la regla del titular** (SQL de datos incluido) |
| `0004_una_licencia_puede_tener_varias_` | Reemplaza el índice único «una asignación vigente por licencia» por uno común |
| `0005_tarifadas_y_certificados` | Tablas de campañas, renglones, certificados y eventos; triggers de conservación. Corre dentro de un `SAVEPOINT` (un corte no deja nada a medias), limpia restos vacíos de un intento anterior y se detiene sin tocar nada si encuentra datos o una estructura distinta |
| `0006_recepciones` | Solo **agrega** `recepciones`, `recepcion_eventos` y `recepcion_habilitacion`, con índices (incluido el único del comprobante) y triggers de conservación (una recepción no se borra; sus datos originales y su historial no cambian). No toca `ordenes_trabajo`: el vínculo vive en `recepciones.orden_id` (único). Mismo esquema de `SAVEPOINT` que la `0005`; la vuelta atrás se niega si hay recepciones |
| `0007_certificados_precinto` | Solo **agrega** `certificados_precinto`, con sus índices y tres triggers de conservación; no modifica tablas existentes. Corre en un `SAVEPOINT`, se detiene si encuentra la tabla de un intento anterior y verifica lo creado; la vuelta atrás se niega si hay certificados emitidos |
| `0008_retirar_triggers_tarifadas` | Quita los tres triggers `trg_ordenes_tarifada_*` de `ordenes_trabajo`. **No borra ni modifica tablas ni filas.** `SAVEPOINT` y verificación; la vuelta atrás los recrea |

- **Restricciones clave** (índices únicos parciales): `uq_entidades_es_propia`, `uq_licencia_titulares_vigente`, `uq_propiedad_equipo_vigente`, `uq_asignaciones_equipo_vigente`, `uq_precintos_vigente`, `uq_servicio_precios_vigente`. Únicos comunes: `licencias.numero`, `vehiculos.patente_normalizada`, `usuarios.username`, `ordenes_trabajo.numero`, `presupuestos.numero`, `productos.codigo`, `servicios.nombre`, `secuencias(clave, anio)`.
- **Valores permitidos** (estados, tipos) se guardan como texto con restricciones `CHECK` generadas desde `app/models/constantes.py`. **Agregar o renombrar un valor exige una migración** (ver §6.4).
- Las migraciones de SQLite **no son transaccionales** para DDL: por eso el arranque hace un backup `sermar_premigracion_*` antes de migrar (`app/services/inicializacion.py`).

### 2.3 Estructura de carpetas

```
SERMAR-LIMPIO/                (H:\SERMAR-LIMPIO)
├─ app/
│  ├─ main.py                 Fábrica `crear_app(iniciar_scheduler=True)`; middleware de sesión y cabeceras de seguridad
│  ├─ core/                   Configuración, base de datos, seguridad, dinero, texto, migraciones, errores
│  │   config.py db.py seguridad.py dinero.py texto.py migraciones.py errores.py web.py
│  ├─ models/                 SQLAlchemy 2: base.py, constantes.py, usuario.py, entidad.py, licencia.py, vehiculo.py,
│  │                          equipo.py, asignacion.py, sistema.py, importacion.py, taller.py, normalizacion.py,
│  │                          tarifada.py, recepcion.py, certificado_precinto.py
│  ├─ services/               TODA la lógica de negocio (ver §2.9)
│  ├─ api/                    Rutas HTTP finas: un archivo por módulo + deps.py (auth, CSRF) + comun.py (utilidades)
│  ├─ schemas/                Pydantic (solo backup)
│  ├─ templates/              Jinja2: layout.html, macros.html, base.html + una carpeta por módulo
│  └─ static/                 css/app.css, js/app.js, js/htmx.min.js (+ licencia de htmx)
├─ migrations/                env.py, script.py.mako, versions/0001..0008
├─ scripts/                   sermar.py (CLI), actualizar.py (actualizador), recepcion.py (supervisor de la recepción digital) y .bat de Windows
├─ tests/                     pytest (35 archivos de pruebas + conftest.py; ayudantes/ con el Tailscale simulado y el supervisor de prueba)
├─ docs/                      actualizar_notebook.md, decisiones.md, importacion.md, migracion_a_otra_pc.md, reglas_de_negocio.md, taller.ejemplo.json
│                             (CERTIFICADO_MODELO.doc existe solo en la PC: ignorado por git, tiene datos del taller)
│                             ai-handoff/: informes de auditoría fechados (instantáneas históricas; no reemplazan a este informe)
├─ data/                      Datos (ignorado por git; ver §2.7 y §3.9). En esta copia: datos de desarrollo. No versionar.
├─ alembic.ini  pytest.ini  requirements.txt  requirements-dev.txt  .env.example  .gitignore
├─ actualizar.bat             Actualiza SERMAR desde GitHub (§3.11)
├─ run.bat                    Inicia el CRM en Windows (puerto 8000)
├─ run_recepcion.bat          Abre la recepción digital (127.0.0.1:8001 + Tailscale Funnel; `--sin-tunel` para probar)
├─ stop_recepcion.bat         Pide el cierre de la recepción digital abierta
├─ AGENTS.md  CLAUDE.md       Instrucciones para agentes de código (mismo contenido)
├─ PROJECT_HANDOFF.md         Este informe
└─ README.md
```

Tamaño aproximado (medición del 10/11/2026, antes de Tarifadas y Recepción digital): `app/` ≈ 6.300 líneas de Python; plantillas ≈ 1.230 líneas (55 archivos); pruebas ≈ 3.390 líneas. Solo la Recepción digital agregó ≈ 7.400 líneas entre código, plantillas, pruebas y documentación. No se volvió a medir.

### 2.4 Dependencias (versiones fijadas con `~=`)

`requirements.txt`:
```
fastapi~=0.162.0
uvicorn~=0.54.0
SQLAlchemy~=2.1.8
alembic~=1.20.1
pydantic~=2.14.3
Jinja2~=3.1.6
python-multipart~=0.0.33
itsdangerous~=2.2.0
argon2-cffi~=25.1.0
openpyxl~=3.1.5
segno~=1.6.6          # desde 0.6.0 (código QR de la recepción digital)
```
`requirements-dev.txt`: `-r requirements.txt`, `pytest~=9.2.0`, `httpx~=0.28.1`.

Starlette (dependencia de FastAPI) quedó en `1.10.0` en el entorno de pruebas (también en el `.venv` de `H:\SERMAR-LIMPIO`). Las pruebas emiten **1 advertencia**: `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` **[?]** No se investigó si `httpx2` es instalable ni si hay que migrar antes de una versión futura de Starlette.

**Lección aprendida (error E3):** `openpyxl` faltaba en `requirements.txt` y las pruebas pasaban igual porque estaba instalado en el entorno de desarrollo. **Verificar siempre las dependencias en un entorno limpio** creado solo desde `requirements.txt`.

### 2.5 Cómo se ejecuta

**Windows (producción real del usuario) — scripts del proyecto:**

| Acción | Comando |
|---|---|
| Instalar | `scripts\install.bat` (crea `.venv` e instala `requirements.txt`) |
| Crear el primer administrador | `scripts\crear_admin.bat` (o `scripts\sermar.bat crear-admin`) |
| Iniciar el servidor | `run.bat` |
| Reinstalar dependencias | `scripts\actualizar_dependencias.bat` |
| Backup manual | `scripts\backup.bat` (o `scripts\sermar.bat backup`) |

`run.bat` ejecuta exactamente:
```
".venv\Scripts\python.exe" -m uvicorn app.main:crear_app --factory --host 0.0.0.0 --port 8000
```
Acceso: `http://localhost:8000` en la notebook; desde otro dispositivo de la red: `http://<IP-de-la-notebook>:8000`. Requiere permitir Python en el firewall de Windows **solo en red privada**.

**Recepción digital (desde `0.6.0`), proceso aparte:**

| Acción | Comando |
|---|---|
| Abrir el formulario y publicarlo | `run_recepcion.bat` (supervisor `scripts/recepcion.py`: servidor público en `127.0.0.1:8001` + `tailscale funnel` en primer plano) |
| Probar sin publicar | `run_recepcion.bat --sin-tunel` (solo en esta PC, HTTP, sin Tailscale) |
| Cerrar | Ctrl+C en su ventana o `stop_recepcion.bat` |

El CRM y la recepción son independientes: cerrar uno no cierra el otro. Detalle en §3.10.

**Desarrollo (vigente desde el 11/11/2026) — Windows, en `H:\SERMAR-LIMPIO`:**
```bat
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest        :: no usa data\: el fixture `sistema` crea una carpeta temporal
scripts\sermar.bat crear-admin            :: pide usuario, nombre y contraseña (la contraseña no se ve al tipear)
run.bat                                   :: solo para probar una funcionalidad; cerrar la ventana al terminar
```
Se usa la carpeta de datos por defecto (`H:\SERMAR-LIMPIO\data`), sin definir `SERMAR_DATA_DIR` y sin bases separadas. Reglas del entorno en §3.9.

*Antecedente:* en el entorno anterior (Linux) se desarrollaba con `SERMAR_DATA_DIR=./data_dev` y `uvicorn --host 127.0.0.1 --port 8000`. Ya no se usa `data_dev`.

**[A]** `pytest` y el arranque con `TestClient` (que ejecuta el ciclo de vida con migraciones y backup previo) están verificados. **[R]** Uvicorn real con `curl` se verificó en la Etapa 2 (Linux). **[?]** La opción `--reload` no se probó.

### 2.6 Cómo se inicia y se detiene el servidor

- **Inicio:** `crear_app()` registra un *lifespan* que ejecuta `inicializar_sistema()` (`app/services/inicializacion.py`): crea las carpetas de `data/`; limpia `data/tmp` (>2 días); **si hay migraciones pendientes hace antes un backup `sermar_premigracion_*`**; ejecuta `upgrade_to_head()`; siembra la entidad SERMAR. Luego inicia el hilo `BackupAutomatico` (`app/services/backup_auto.py`).
- **Detención:** cerrar la ventana de `run.bat` o `Ctrl+C`. No hay servicio de Windows. Los datos están seguros ante cortes (SQLite WAL con `synchronous=FULL`). El hilo de backup es *daemon*.
- **Backup automático:** si `backup_auto_activo`, cada 24 h (configurable) **solo mientras el servidor esté abierto**. Retención de los últimos 30 automáticos. **[?]** No se verificó en uso real prolongado.

### 2.7 Datos y configuración (`data/`)

Toda la información vive en `data/` (o en la carpeta de la variable `SERMAR_DATA_DIR`), **separada del código**. En la copia de desarrollo es `H:\SERMAR-LIMPIO\data` (§3.9):

```
data/database/sermar.db        Base SQLite (+ -wal/-shm mientras corre)
data/uploads/<tipo>/<id>/...   Fotos y documentos (nombres UUID)
data/backups/                  ZIPs: sermar_backup_*, sermar_auto_*, sermar_prerestore_*, sermar_premigracion_*, sermar_preimportacion_*
data/imports/                  Copias de trabajo de los Excel importados
data/exports/                  (reservada; sin uso todavía)
data/config/settings.json      Ajustes (ver abajo). Incluye la identidad Tailscale de ESTA PC: propio de cada máquina
data/config/taller.json        Datos del taller que imprime el certificado (desde 0.5.0; NO va en los backups; se copia a mano)
data/config/secret.key         Clave de firma de sesiones (NO va en los backups; no versionar; no compartir)
data/tmp/                      Temporales
```

`data/config/settings.json` (valores por defecto en `app/core/config.py: SETTINGS_DEFECTO`): `backup_dir_externo` (""), `backup_auto_activo` (true), `backup_auto_cada_horas` (24), `backup_retencion_auto` (30), `sesion_horas` (12), `cookie_https` (false), `iva_modo_defecto` ("final"), `iva_alicuota_bp_defecto` (2100), `recepcion_hostname` ("": nombre de esta PC en Tailscale, lo verifica un administrador desde SERMAR; no se escribe a mano), `recepcion_puerto` (8001; nunca 8000). Un `recepcion_cookie_https` viejo (de la época de Cloudflare) se ignora y se borra al guardar.

Variables de entorno (también se lee un `.env` opcional en la raíz; ver `.env.example`): `SERMAR_DATA_DIR`, `SERMAR_SECRET_KEY`.

### 2.8 Seguridad implementada

- Contraseñas con **Argon2id**; bloqueo de 15 min tras 5 intentos fallidos (`app/services/usuarios.py`).
- Sesión por cookie firmada `sermar_sesion` (`HttpOnly`, `SameSite=Lax`, 12 h por defecto, **sin `Secure`** porque la red local usa HTTP). `sesion_version` invalida sesiones al cambiar la contraseña.
- **CSRF** en todos los POST: encabezado `X-CSRF-Token` (HTMX lo envía por `hx-headers` en `layout.html`) o campo oculto `csrf_token` (`app/api/deps.py: verificar_csrf`).
- Cabeceras (`app/main.py`): `Content-Security-Policy: default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`. **Consecuencia importante: no se permiten scripts ni manejadores de eventos en línea** (ver defecto probable P2).
- Adjuntos: lista blanca de extensiones, verificación de firma del archivo, límite 15 MB, ruta resuelta dentro de `data/uploads` (anti *path traversal*).
- Restauración de backups: verifica rutas del ZIP y hashes SHA-256.
- Registro de actividad en `registro_actividad` (se escribe; **no hay pantalla para consultarlo**).
- El sistema **no debe exponerse a Internet** (requisito de la especificación). Sigue vigente para el CRM (puerto 8000). **Excepción aprobada por el usuario (`0.6.0`):** solo el formulario de la recepción digital, servido por una aplicación aparte (`crear_app_publica`, únicamente las rutas `/recepcion`) en `127.0.0.1:8001` y publicado por Tailscale Funnel. Tiene su propia clave de sesión, CSRF, comprobante de un solo uso, límites por IP y globales y tamaño máximo de 32 KB. Detalle en §3.10.

### 2.9 Capas y convenciones técnicas

- **Rutas finas (`app/api/*.py`)** → validan sesión/permiso y llaman a **servicios**.
- **Servicios (`app/services/*.py`)** → **toda la lógica de negocio y las validaciones**. Lanzan `ErrorValidacion(mensaje)` (`app/core/errores.py`) con mensajes en español pensados para el usuario final.
- **Patrón de ruta POST:** `intentar(db, accion)` o `ejecutar(request, db, accion, ok, destino)` de `app/api/comun.py` (hace `commit`, convierte `ErrorValidacion` e `IntegrityError` en mensaje, `flash` y redirección 303).
- Los servicios **no hacen `commit`** (lo hace la ruta o `session_scope`), salvo `usuarios.autenticar` y `importacion.confirmar` (documentado en sus docstrings).

Módulos de servicio y su responsabilidad:

| Archivo | Responsabilidad |
|---|---|
| `entidades.py` | Clientes/titulares; unidades y licencias de un cliente |
| `licencias.py` | Licencias, cambio de titular, listado, búsqueda por número |
| `vehiculos.py` / `equipos.py` | Alta/edición/listado; detección de ID_RELOJ repetido |
| `asignaciones.py` | Unidades de una licencia (agregar/modificar/retirar), excepciones |
| `precintos.py` | Cambio y retiro de precintos |
| `propiedad.py` | Propiedad de equipos; regla del titular |
| `transacciones.py` | Compraventas |
| `ordenes.py` | Órdenes: creación, vínculos, renglones, estados, entrega, eliminación |
| `items.py` | Resolución común de renglones (precio/costo congelados) |
| `servicios.py` | Catálogo y tarifario con vigencia |
| `inventario.py` | Productos y libro de movimientos |
| `presupuestos.py` | Presupuestos, IVA, eliminación |
| `pagos.py` | Pagos, anulación, saldos, deuda por cliente |
| `adjuntos.py` | Fotos y documentos |
| `alertas.py` | Avisos «Para revisar» |
| `busqueda.py` | Búsqueda global |
| `dashboard.py` | Indicadores de la portada |
| `importacion.py` | Importador de Excel/CSV |
| `backup.py` / `backup_auto.py` | Backup, verificación, restauración; programador automático |
| `usuarios.py` | Alta, autenticación, cambio de contraseña, bloqueo |
| `auditoria.py` | Registro de actividad |
| `secuencias.py` | Numeración transaccional OT-/PR- |
| `inicializacion.py` | Arranque |
| `comun.py` | Paginación, filtros, normalización de entradas |
| `certificado_orden.py` | Certificado rápido de la orden: datos prellenados, aviso de titular, PDF y copia como adjunto (`0.8.0`) |
| `certificado_pdf.py` | PDF del certificado de tarifa (datos del taller desde `data/config/taller.json`) |
| `recepciones.py` | Recepciones: validación, coincidencias con SERMAR, estados, vínculo con licencia, generación de la orden, aviso de privacidad (`0.6.0`) |
| `servicio_recepcion.py` | Supervisor de la recepción: verificaciones previas, arranque/cierre del servidor público y de Funnel, habilitación administrativa |
| `tailscale.py` | Consultas y verificación de Tailscale (ejecutable firmado, identidad de la PC, estado de Serve/Funnel) |
| `qr.py` | Código QR del formulario (`segno`) |
| `telefonos.py` | Normalización y guardado del WhatsApp del cliente (estaba en `tarifadas.py`; `0.8.0`) |
| `limite.py` | Límites de envíos por IP y globales del formulario público |

Fuera de `app/services/`: `app/core/procesos.py` (mutex, evento y Job Object de Windows para la recepción; sin cierres por PID).

---

## 3. Estado actual

### 3.1 Cronología y etapas

El plan original tenía 8 etapas. El usuario pidió después agruparlas en 3 bloques (Bloque 1 = etapas 4 y 5; Bloque 2 = etapas 6 y 7; Bloque 3 = etapa 8).

| Hito | Contenido | Versión | Pruebas |
|---|---|---|---|
| **Etapa 1** | Análisis funcional, arquitectura, modelo de datos, plan. El usuario aprobó **12 decisiones** (ver `docs/decisiones.md`) | — | — |
| **Etapa 2** | Backend, modelos, migración `0001`, login/roles/auditoría, backup y restauración (se adelantó desde la etapa 7 por decisión aprobada), CLI `scripts/sermar.py` | 0.2.0 | 71 |
| **Etapa 3** | Interfaz base, dashboard, clientes, licencias, vehículos, taxímetros, búsqueda global, «Para revisar», **importador de Excel**, migración `0002` | 0.3.0 | 121 |
| Corrección | Falta de `openpyxl` en `requirements.txt` y `.bat` corregidos | 0.3.0 | 121 |
| **Bloque 1** (etapas 4 y 5) | Operaciones sobre equipos, compraventas, órdenes, servicios/tarifas, inventario, presupuestos, pagos, cobranzas, adjuntos; migración `0003` | 0.4.0 | 188 |
| Cambio posterior | **Varias unidades por licencia** (migración `0004`) | 0.4.1 | 205 |
| Cambio posterior | Corrección presupuesto vinculado ↔ orden (reportado por el usuario) | 0.4.2 | 212 |
| Cambio posterior | Órdenes que traen solas licencia/vehículo/taxímetro y son editables (reportado por el usuario) | 0.4.3 | 228 |
| Cambio posterior | **Órdenes creadas por número de licencia** (pedido del usuario) | 0.4.4 | 243 |
| Cambio posterior | **Eliminar** órdenes y presupuestos, solo administradores (pedido del usuario) | 0.4.5 | 265 |
| Repositorio Git (09-10/11/2026) | Código llevado a Git y publicado en `origin` (GitHub); limpieza de carpetas duplicadas en la raíz (§3.9) | 0.4.5 | — |
| Saneamiento de privacidad (T0, 11/11/2026) | Datos reales de `tests/` reemplazados por ficticios; nuevo `tests/test_higiene_datos.py` (sin cambios en la aplicación); historial Git saneado | 0.4.5 | 269 aprobadas, 1 omitida |
| Entorno nuevo (11/11/2026) | Desarrollo trasladado a `H:\SERMAR-LIMPIO`; suite verificada allí | 0.4.5 | 269 aprobadas, 1 omitida |
| **Tarifadas y certificados** (17/11/2026, pedido del usuario) | Campañas, tarifada respaldada por la orden de cambio de tarifa, certificado PDF versionado, WhatsApp asistido, datos del taller en `taller.json` local; migración `0005`. Rama `tarifadas-certificados`, integrada en `main` como `a43c1c2` | 0.5.0 | 392 aprobadas, 1 omitida |
| **Recepción digital por QR** (18/11/2026, pedido del usuario) | Formulario público, panel «Recepciones», QR, migración `0006`, supervisor de procesos. Primera versión publicada con Cloudflare Tunnel (commit `695817a`) | 0.6.0 | — |
| T1 y T2 (fecha no registrada; informado el 19/11/2026) | Completadas según el usuario. No incluyen una corrección registrada de P2, que sigue pendiente (§4.2) | — | — |
| **Tailscale Funnel** (18-19/11/2026, decisión del usuario) | Reemplaza a Cloudflare como único mecanismo de publicación; identidad de la PC verificada; correcciones de dos auditorías (commit `b295783`). Probado por el usuario en la notebook del taller | 0.6.0 | 753 aprobadas, 1 omitida |
| **Certificados de precintado** (19/11/2026, pedido del usuario) | Módulo independiente: certificado `CP-AAAA-0001` solo con precinto nuevo (rotura de precinto o nueva instalación), mismo PDF que las tarifadas, anulación por administrador con reemplazo; migración `0007`. Desarrollado en la rama `certificados-precintado` (`085bb9c`) e **integrado en `main`** por *fast-forward* el mismo día; publicado en `origin/main`. Verificación manual en navegador y del PDF impreso: **[?]** pendiente | 0.7.0 | 786 aprobadas, 1 omitida |
| Alineación documental (23/12/2026) | Documentación actualizada al estado real del repositorio; suite repetida sobre `085bb9c` (= `main`). Sin cambios de código | 0.7.0 | 786 aprobadas, 1 omitida |
| **Simplificación** (24/12/2026, pedido del usuario) | Precintos: solo el último, repetidos permitidos. Órdenes: tres tipos, entrega sin exigencias. Se retiran Tarifadas y Certificados de precintado (datos conservados; migración `0008`). Certificado rápido desde la orden. Rama `simplificacion-precintos-certificados-ordenes` | 0.8.0 | 717 pruebas: 715 aprobadas y 2 omitidas |
| **Bloque 2** | Agenda, seguimiento comercial, reportes, usuarios, backups web, exportaciones | — | **No iniciado** |
| **Bloque 3** | Pruebas integrales, seguridad, instalación definitiva | — | **No iniciado** |

> El usuario preguntó «¿Arranco?» con el Bloque 2 y **no respondió**: pidió este informe. **El orden interno de las tareas del Bloque 2 no está confirmado por el usuario.** *(19/11/2026: en lugar del Bloque 2 se hicieron Tarifadas, Recepción digital y Certificados de precintado, pedidos por el usuario. El Bloque 2 sigue sin iniciar al 23/12/2026.)*

### 3.2 Especificación original → estado real

| # | Módulo / requisito | Estado | Observaciones |
|---|---|---|---|
| 1 | Dashboard | **Parcial** | Tiene: clientes, licencias, vehículos, taxímetros, órdenes abiertas, listas para entregar, presupuestos pendientes (enviados), entregadas del mes, saldo a cobrar, cobrado del mes (solo admin), poco stock, avisos, y 3 botones rápidos. **Faltan:** «clientes pendientes de seguimiento» (depende del seguimiento comercial) y más accesos rápidos. |
| 2 | Clientes / titulares | **Parcial** | Alta, edición, búsqueda, historial de licencias, unidades en servicio, taxímetros propios, órdenes y presupuestos. **No lista las compraventas** del cliente. |
| 3 | Licencias | **Parcial** | Titular actual e historial, unidades, historial de asignaciones, cambio de titular. **No lista las órdenes** de la licencia ni el historial completo de precintos (solo el vigente por unidad; el historial está en la ficha del taxímetro). No se puede editar el número. |
| 4 | Vehículos | **Parcial** | Ficha e historial de asignaciones. **No muestra «historial técnico»** (órdenes). |
| 5 | Taxímetros | Implementado | Propiedad, instalaciones, precintos, compraventas, órdenes, adjuntos (documentación y fotos). |
| 6 | Órdenes de trabajo | Implementado | Incluye vista imprimible. |
| 7 | Inventario | Implementado | |
| 8 | Servicios y tarifario | Implementado | Edita solo el administrador. |
| 9 | Presupuestos y pagos | **Parcial** | Implementado. **«Separar ingresos de costos»**: el costo se guarda congelado por renglón pero **no hay reporte** que lo use. |
| 10 | Agenda | **No implementado** | Sin tablas ni pantallas. |
| 11 | Seguimiento comercial | **No implementado** | Sin tablas ni pantallas. |
| 12 | Reportes | **No implementado** | Solo existen el dashboard y `/cobranzas`. La exportación CSV existe **únicamente** para el informe del importador (`/importar/{id}/informe.csv`). |
| §4 | Backup | **Parcial** | Motor completo y probado; **sin pantalla web**; restauración solo por CLI; **«exportación de información» no implementada**. |
| §7 | Importación del Excel | Implementado | Detalle en `docs/importacion.md`. |
| §8 | Diseño visual | Implementado, **sin verificar visualmente por el agente** | Ver §3.8. |
| §9 | Usuarios y seguridad | **Parcial** | Login, Argon2id, sesiones, roles, registro de actividad: sí. **Sin pantalla de usuarios ni de consulta del registro.** |
| §10 | 14 reglas de negocio | Implementado | **[A]** |
| §12 | Pruebas con pytest | Implementado | 786 aprobadas y 1 omitida (787 pruebas; 23/12/2026, `main` = `certificados-precintado`). *Antecedente:* 753 y 1 en `0.6.0`. |
| — | Docker Compose (opcional) | No implementado | Era opcional. |
| — | Tarifadas y certificados (agregado) | **Retirado en la `0.8.0`** (datos conservados) | Era de la `0.5.0` |
| — | Certificados de precintado (agregado) | **Retirado en la `0.8.0`** (datos conservados) | Era de la `0.7.0` |
| — | Certificado rápido desde la orden (agregado) | Implementado | `0.8.0`. Probado a mano por el usuario en la copia de desarrollo |
| — | Recepción digital por QR (agregado) | Implementado | `0.6.0`. Ver §3.10. |

### 3.3 Funcionalidades implementadas y su verificación

| Funcionalidad | Verificación |
|---|---|
| Instalación en Windows con `install.bat`, ejecución con `run.bat` | **[U]** (antecedente: el usuario lo corría desde `H:\SERMAR`, hoy eliminada; actualmente `run.bat` funciona en `H:\SERMAR-LIMPIO`) |
| Crear administrador por CLI | **[U]** («pude crear el admin»; la causa del cierre inicial de la ventana **no se confirmó**) |
| Login/logout, bloqueo por intentos, CSRF, roles | **[A]**; login **[U]** |
| Clientes, licencias, vehículos, taxímetros: alta, edición, búsqueda, fichas | **[A]**; uso general **[U]** (el usuario operó con titulares, licencias y relojes) |
| Búsqueda global (nombre, licencia, patente, ID_RELOJ, precinto) | **[A]**; el desplegable en vivo (HTMX) **[?]** en navegador |
| «Para revisar» (alertas) | **[A]** |
| Importador de Excel completo | **[A]**; **[R]** con el Excel real (185 filas importadas, 4 retenidas, 3 vacías, 32 avisos, sobre copia). **[U] implícito:** el usuario después operó con datos vinculados; **no hay confirmación explícita del informe final** en su instalación |
| Operaciones sobre equipos (unidades, precintos, propiedad, compraventa) | **[A]**; **[R]** (agregar 2.ª unidad a una licencia real) |
| Órdenes: creación, renglones, estados, entrega con reglas, bloqueo, vista imprimible | **[A]**; **[U]** parcial: creó órdenes, avanzó estados, cargó pagos |
| Orden por número de licencia con carga automática | **[A]**, **[R]**; **[?]** la interacción HTMX en navegador y **el usuario aún no la probó** |
| Edición de vínculos de una orden | **[A]**, **[R]**; el usuario **no lo probó todavía** |
| Presupuestos (3 modos de precio), cargar en orden, señas, saldos | **[A]**; **[U]** creó un presupuesto sin IVA, de 40.000 |
| Pagos, anulación, cobranzas | **[A]**; **[U]** registró un pago |
| Inventario con libro de movimientos | **[A]** |
| Servicios/tarifario | **[A]** |
| Adjuntos (subir, ver, eliminar) | **[A]**; **[?]** subir desde un celular |
| Eliminar órdenes/presupuestos | **[A]**, **[R]**; **[?]** **el usuario aún no lo probó** (recién entregado) |
| Backup/restauración (motor y CLI) | **[A]** (Linux y, desde el 11/11/2026, Windows). Los backups automáticos se generan en la copia de desarrollo (`data\backups\`). **[?] Restauración real, scripts `.bat` y pendrive no probados en Windows** |
| Migraciones `0001`–`0004` sobre base real | **[R]** (sobre copias en Linux). *Antecedente:* el 11/11/2026 la base de la copia de desarrollo estaba en `0004` |
| Migraciones `0005` y `0006` | **[A]** (`tests/test_migracion_0005.py`, `tests/test_migracion_0006.py`: cortes, reintentos, vuelta atrás, `integrity_check`). **[U]** la notebook del taller ya aplicó la `0006` (informado por el usuario, 19/11/2026) |
| Migración `0007` | **[A]** (`tests/test_certificados_precinto.py`: sobre base con datos, estructura, reintento y vuelta atrás negada con certificados emitidos; `tests/test_migraciones.py`: esquema y triggers presentes). *Antecedente (23/12/2026):* la base de la copia de desarrollo estaba en `0007` con `PRAGMA integrity_check = ok` (consulta de solo lectura, 23/12/2026): 34 tablas de negocio + `alembic_version`, 90 claves foráneas, 67 índices (11 parciales, 9 únicos) y 15 triggers de conservación (8 de la `0005`, 4 de la `0006`, 3 de la `0007`). **[?]** En la notebook del taller se espera aplicada (tiene la `0.7.0`, según el usuario); se comprueba al actualizar |
| Suite completa | **[A]** 787 pruebas: 786 aprobadas y 1 omitida (23/12/2026, sobre `085bb9c` = `main`) |
| Tarifadas y Certificados de precintado | **Retirados en la `0.8.0`.** **[A]** datos conservados y rutas inexistentes (`tests/test_modulos_retirados.py`) |
| Certificado rápido desde la orden (`0.8.0`) | **[A]** (`tests/test_certificado_orden.py`, `tests/test_datos_taller.py`). **[U]** probado por el usuario en la copia de desarrollo (24/12/2026: «funciona todo», sin detalle punto por punto) |
| Actualizador desde GitHub | **[A]** (`tests/test_actualizador.py`) y simulación con los `.bat` reales, un `.venv` propio y SERMAR abierto (24/12/2026). **[?]** en la notebook del taller |
| Migración `0008` | **[A]** (`tests/test_modulos_retirados.py`: ida y vuelta, corte, reintento). Probada además sobre una copia temporal de la base de desarrollo (24/12/2026): datos idénticos, `integrity_check` y `foreign_key_check` limpios. Aplicada en `data\` el 24/12/2026 con autorización del usuario (backup `sermar_premigracion_20261224_183629.zip`). **No aplicada** en la notebook |
| Recepción digital y Tailscale Funnel | **[A]** con Tailscale **simulado** (8 archivos de pruebas, Apéndice A). **[U]** probada en desarrollo y en la notebook del taller: acceso externo, envío de recepciones, cierre y reinicio del servicio (informado por el usuario, 19/11/2026) |

### 3.4 Funcionalidades parcialmente implementadas

1. **Backups:** hay motor y CLI, falta la pantalla web, la restauración web con modo mantenimiento y la «exportación de información».
2. **Usuarios:** solo por CLI (`crear-admin`, `reset-password`); sin pantalla; sin cambio de contraseña por el propio usuario.
3. **Configuración fiscal:** los valores por defecto de IVA están en `data/config/settings.json`, **sin pantalla ni comando** para editarlos.
4. **Fichas de licencia, vehículo y cliente:** faltan listados que la especificación pedía (ver §3.2).
5. **Dashboard:** faltan indicadores que dependen del seguimiento comercial.
6. **Costos vs ingresos:** datos guardados, sin reportes.
7. **Registro de actividad:** se escribe en cada operación relevante; no se puede consultar desde la aplicación.

### 3.5 Funcionalidades pendientes

Ver el plan ordenado en §5. Lista corta: Agenda; Seguimiento comercial (oportunidades, estados, segmentación para renovación); Reportes con exportación CSV; pantalla de usuarios; pantalla de backups y restauración; pantalla de configuración; exportaciones; vista del registro de actividad; fusión de clientes duplicados (no pedida explícitamente; surgió del importador); cierre del proyecto (Bloque 3).

### 3.6 Usuarios y permisos

**Usuarios creados:** el agente anterior **no creó ningún usuario real**. El usuario creó **al menos un administrador** en su instalación mediante el CLI. La copia de desarrollo tiene 2 usuarios (conteo del 11/11/2026; no se revisaron nombres ni roles); **en la notebook del taller se desconoce cuántos usuarios existen y cómo se llaman**. La especificación pide dos administradores iniciales. Las pruebas usan los usuarios ficticios `admin` y `operador` con una contraseña ficticia definida en la constante `PASSWORD` de `tests/conftest.py` (**no copiarla a ningún entorno real**).

**Roles** (`app/models/constantes.py: Rol`): `administrador` (todo) y `operador` (operación diaria; preparado para futuro personal).

| Acción | Administrador | Operador | Dónde se exige |
|---|---|---|---|
| Clientes, licencias, vehículos, taxímetros, órdenes, presupuestos, inventario, compraventas, cobranzas, adjuntos, buscar, revisar avisos | Sí | Sí | — |
| Ver servicios y tarifas | Sí | Sí (solo lectura) | — |
| Crear/editar servicios y **cambiar precios** | Sí | **No (403)** | `app/api/servicios.py` |
| **Importar Excel** | Sí | **No (403)** | `app/api/importar.py` |
| **Backups** (API JSON) | Sí | **No (403)** | `app/api/backups.py` |
| **Anular pagos** | Sí | No | ruta `cobranzas.py` + servicio `pagos.anular` |
| **Eliminar** órdenes y presupuestos | Sí | No | rutas + servicios `ordenes.eliminar`, `presupuestos.eliminar` |
| **Reabrir** orden entregada/cancelada o presupuesto aprobado/rechazado | Sí | No | servicios `ordenes.cambiar_estado`, `presupuestos.cambiar_estado` |
| **Autorizar excepción de vehículo** en dos licencias | Sí | No | servicio `asignaciones.cambiar` |
| Ver «Cobrado este mes» y tarjeta de backups en el inicio | Sí | No | `inicio.html` |

**Decisión abierta (P7):** el operador **sí ve** Cobranzas, «Saldo a cobrar» y los pagos de cada orden. La especificación dice que el operador no tiene «reportes financieros ni configuración», pero no define si eso incluye Cobranzas.

### 3.7 Estado actual de la aplicación

- **Código (24/12/2026):** versión `0.8.0` en la rama `simplificacion-precintos-certificados-ordenes`; se integra en `main` por pull request (comprobar con `git log main`); 717 pruebas: 715 aprobadas y 2 omitidas. La base `data\` de esta copia está en `0008`. *En `main`:* versión `0.7.0` en `main` = `origin/main` (código de `085bb9c` = `certificados-precintado`, integrada por *fast-forward* el 19/11/2026; después, solo merges de documentación); **786 pruebas aprobadas y 1 omitida [A]** (787 pruebas; 23/12/2026, sobre `085bb9c`); sin errores conocidos de integridad de datos. **P2 sigue pendiente** (§4.2). *Antecedentes:* 19/11/2026: `0.6.0` en `main` (`f23d8cc`/`0371b6b`), 753 aprobadas y 1 omitida; 17/11/2026: `0.4.5` en `main`, `0.5.0` en `tarifadas-certificados`, 392 aprobadas y 1 omitida.
- **Copia de desarrollo (esta):** Windows 11, `H:\SERMAR-LIMPIO`, Python 3.11.9 en `.venv`, base en `H:\SERMAR-LIMPIO\data`, en la migración **`0008`** con `integrity_check = ok` (24/12/2026). *Antecedente:* el 11/11/2026 estaba en la migración `0004`. Detalle y reglas de uso en §3.9.
- **Base operativa (notebook del taller):** es otra máquina, la usa el padre del usuario. Según el usuario (19/11/2026) ya corre la Recepción digital y tiene Tailscale instalado con la identidad de esa PC verificada. **Tiene la `0.7.0`** (confirmado el 24/12/2026; se espera la base en `0007`, a comprobar con `primera_vez.bat`). **Se desconoce:** versión de Python, carpeta y tipo de unidad (ver P13), si hay backups externos configurados y la cantidad de usuarios. Se actualiza desde GitHub con `actualizar.bat` (§3.11). *Antecedente:* el informe original suponía que la producción corría en `H:\SERMAR` (deducido de un traceback que el usuario pegó); esa carpeta estaba en esta misma máquina y ya fue eliminada.
- **Datos:** el usuario importó su Excel real. Resultado de la prueba del agente sobre una copia **[R]**: 185 licencias, titulares, vehículos y taxímetros creados; 101 precintos «último conocido»; 185 propietarios asignados por la regla del titular; 4 filas retenidas (3 licencias: la (número omitido), duplicada en el Excel y citada en la especificación original, y dos que comparten una misma patente); 32 avisos en «Para revisar». La copia de desarrollo tiene 185 licencias (conteo del 11/11/2026). **Qué hay en la notebook del taller y si se resolvieron las filas retenidas: se desconoce.**
- **Control de versiones:** Git, publicado en GitHub (§3.9). No hay integración continua ni despliegue automatizado.
- **Hardware de taxímetros:** no existe ninguna integración ni experimento de comunicación con taxímetros (Ful-Mar Tango XP, puerto serie/COM, USB-serie, 2G/3G, Tangonet, no-TX), ni en el código ni en el historial de Git (revisado el 23/12/2026). `FUL-MAR` y `DIGITAC` son solo marcas en las fichas; «USB» solo aparece como pendrive para backups. El sistema es administrativo.

### 3.8 Lo que NO está verificado (lista consolidada)

*Nota (19/11/2026):* T1 (recorrer esta lista en navegador y en Windows con el usuario) figura **completada según lo informado por el usuario**. El resultado punto por punto **no quedó documentado**, por eso los puntos conservan su redacción. No es una tarea pendiente ni constan pruebas de cada punto. P2 (punto 3) sigue pendiente.

1. **Aspecto visual, diseño responsive, impresión** (vistas `ordenes/imprimir.html`, `presupuestos/imprimir.html`): el agente nunca usó un navegador. Solo el usuario las vio.
2. **Interacciones HTMX en navegador:** filtros en vivo de los listados, desplegable de búsqueda global, recarga de unidades al cambiar de cliente, **búsqueda por número de licencia al crear una orden**. Se probó el servidor, no el navegador.
3. **Los 5 filtros con `onchange` inline** (P2): **pendiente de resolución y verificación**; los atributos siguen en el código.
4. **Todo en Windows**, excepto la suite de `pytest` (pasa en Windows 11 desde el 11/11/2026) y lo que el usuario usó: `install.bat`, `run.bat`, `sermar.bat crear-admin`, importación, órdenes, presupuestos, pagos. **No verificados en Windows:** `backup.bat`, `sermar.bat backup/restaurar/verificar-backup/config-backup/reset-password/listar-backups/estado`, `crear_admin.bat`, `actualizar_dependencias.bat`, backup en pendrive/unidad externa, copia automática programada, restauración, `docs/migracion_a_otra_pc.md`.
5. **Python 3.11** (mínimo declarado): la suite pasa con 3.11.9 y SQLite 3.45.1 en la copia de desarrollo; falta verificar la versión de la notebook del taller.
6. **Acceso desde otros dispositivos** de la red local (firewall, IP fija).
7. **Carga de fotos desde un celular** (ver P3: HEIC).
8. **Uso concurrente real** por dos personas (solo hay pruebas con hilos para numeración y stock).
9. **Rendimiento con mucho volumen** (se probó con ~190 licencias).
10. **Revisión de la base de la notebook del taller:** según el usuario tiene la `0.7.0`, así que se espera la `0007` (`primera_vez.bat` la muestra). Desde esta copia no se verificó su revisión (`alembic current`) ni su integridad (`PRAGMA integrity_check`). *Antecedente:* este punto pedía confirmar las migraciones `0003` y `0004`; el 11/11/2026 la copia de desarrollo estaba en `0004` y no se volvió a consultar.
11. **Funciones recién entregadas que el usuario no probó** (según el informe del 10/11/2026; confirmar si cambió): orden por licencia, edición de vínculos, eliminación.
12. **Tailscale real:** las pruebas usan un Tailscale simulado. El funcionamiento real (instalación, firma, identidad, Funnel, cambios de versión de Tailscale) solo lo verificó el usuario en la notebook del taller. Cada actualización de Tailscale o de Windows puede cambiar su comportamiento: repetir la prueba manual.
13. **El QR impreso** escaneado desde un celular **con datos móviles** (sin el Wi-Fi del taller), y el formulario en distintos celulares y navegadores.
14. **Reinicio de Windows o corte de luz con la recepción abierta:** el diseño (Job Object) cierra todo; volver a abrirla es manual (`run_recepcion.bat`). No hay arranque automático.
15. **Aviso de privacidad:** es un texto inicial que **debe revisarse legalmente** antes de usarlo con clientes (`app/services/recepciones.py: AVISO_VERSION`).

### 3.9 Repositorio y entorno de desarrollo (vigente desde el 11/11/2026)

**Repositorio — estado al 23/12/2026** (verificado con `git` local; referencias de `origin` según la última sincronización, sin consultar el remoto):

| Rama | Commit | Contenido | Estado |
|---|---|---|---|
| `main` = `origin/main` | `50d963c` o posterior | Merge del PR #1 (`docs/actualizar-estado-070`, solo documentación) sobre `085bb9c`; luego, merges de documentación | Mismo código que `085bb9c`. `0.7.0` **está integrada en `main` y publicada en `origin/main`**. Commit actual: `git log -1 main` |
| `simplificacion-precintos-certificados-ordenes` | sale de `19dba2f` | `0.8.0`: precintos, órdenes y certificado simplificados; migración `0008` (agregada el 24/12/2026) | Se integra en `main` por pull request (comprobar con `git log main`) |
| `certificados-precintado` | `085bb9c42dce582a40c16d9a1790df78aaa73d33` | Certificados de precintado (`0.7.0`, migración `0007`) sobre `0371b6b` | Ya integrada en `main`. No tiene rama remota propia y no aporta nada pendiente |
| `recepcion-digital` = `origin/recepcion-digital` | `0371b6b` | Recepción digital con Tailscale Funnel (`0.6.0`) y documentación (`0371b6b` = `f23d8cc` + registro de la integración en este informe) | Ya integrada en `main`, no aporta nada pendiente |
| `tarifadas-certificados` | `5789d73` | Desarrollo original de Tarifadas | Su contenido es **idéntico** a `a43c1c2` (se integró en un solo commit). No aporta nada pendiente |
| `origin/limpieza-carpetas-duplicadas` | `61c3092` | Limpieza de carpetas duplicadas | Ya incluida en `main` |

- **Integración de `0.7.0`:** según el *reflog* local, `main` avanzó de `0371b6b` a `085bb9c` por ***fast-forward*** el 19/11/2026 (sin commit de merge; `085bb9c` sigue directamente a `0371b6b`) y `origin/main` quedó en `085bb9c` (según las referencias locales). Las ramas `recepcion-digital` y `tarifadas-certificados` ya estaban integradas.
- **Pruebas de `0.7.0`:** **786 aprobadas y 1 omitida** (787 pruebas) en la rama `certificados-precintado` (19/11/2026) y de nuevo sobre `085bb9c` = `main` el 23/12/2026 (≈ 9 min).
- **Alineación documental (23/12/2026):** esta actualización de la documentación se hizo en la rama `docs/actualizar-estado-070`, creada desde `085bb9c` (solo archivos `.md`). Con autorización del usuario se integró en `main` el 23/12/2026 por el **pull request #1** (commit de merge `50d963c`). Los cambios de documentación siguientes se integran igual: rama propia y pull request, con autorización del usuario.

*Antecedente — integración de la Recepción digital (19/11/2026):*

- **Integración:** `recepcion-digital` se integró en `main` con `git merge --ff-only recepcion-digital`: ***fast-forward***, sin conflictos y **sin commit de merge**. `main` pasó de `a43c1c2` a `f23d8cc`. Después se hizo `push` normal (sin forzar) de `main` a `origin/main`: `a43c1c2..f23d8cc`. Ambas ramas quedaron sincronizadas en `f23d8cc`.
- **Pruebas:** la suite completa se ejecutó sobre `f23d8cc` **antes** de la integración, en la rama `recepcion-digital`: **753 aprobadas y 1 omitida** (8 min 54 s). **No se repitió después del merge.** Como fue un *fast-forward*, el contenido de `main` es idéntico al commit probado.
- Commits integrados, en orden: `695817a` (Recepción digital: **implementación inicial, publicada con Cloudflare Tunnel**), `b295783` (**sustitución de Cloudflare por Tailscale Funnel**, que es la publicación vigente), `3d0f323` (documentos del 17/11/2026 preservados tal cual) y `f23d8cc` (actualización de la documentación). Otros commits relevantes: `3316403` (T0, saneamiento) y `a43c1c2` (Tarifadas).
- Después de la integración, este informe se actualizó en un commit de documentación posterior (sin cambios de código), integrado en `main` también por *fast-forward*. Por eso `main` puede estar más adelante que `f23d8cc`: verificar el estado real con `git log` y `git status`.

*Antecedente — estado inmediatamente anterior a la integración (19/11/2026):*

| Rama | Commit | Contenido | Estado |
|---|---|---|---|
| `main` = `origin/main` | `a43c1c2` | *feat: integrar tarifadas y certificados* (`0.5.0`) | Sincronizada |
| `recepcion-digital` = `origin/recepcion-digital` | `f23d8cc` (sobre `a43c1c2`: `695817a` → `b295783` → `3d0f323` → `f23d8cc`) | `695817a`: Recepción digital con Cloudflare Tunnel; `b295783`: reemplazo por Tailscale Funnel; `3d0f323` y `f23d8cc`: documentación | Sincronizada: `b295783` se había publicado antes, y `3d0f323` y `f23d8cc` se publicaron el mismo día (`b295783..f23d8cc`), después de la suite completa |

- `main` no tenía commits que faltaran en `recepcion-digital` (base común `a43c1c2`), así que la integración podía ser un *fast-forward* sin conflictos. Plan propuesto entonces: commit de documentación, suite completa, `git merge --ff-only recepcion-digital` en `main`, suite completa y `push` (cada paso con autorización). Finalmente la suite se ejecutó solo antes de la integración.

*Antecedente — estado verificado el 11/11/2026:*

- Carpeta: `H:\SERMAR-LIMPIO`. La carpeta anterior `H:\SERMAR` fue eliminada (*antecedente*: allí trabajaba el usuario hasta el 10/11/2026).
- Remoto `origin`: repositorio en GitHub. Rama de trabajo `main`, sincronizada con `origin/main` en el commit `3316403` (*chore: sanitize personal data and add hygiene tests*). Árbol limpio.
- Existía además la rama remota `origin/limpieza-carpetas-duplicadas` (commit `61c3092`), **ya integrada en `main`**. No había ramas locales aparte de `main` ni etiquetas.
- Historial: 10 commits, del 09/11/2026 al 11/11/2026. Según el usuario, el historial **fue saneado** de datos reales antes de publicarse. Evidencia local: `tests/test_web.py`, `tests/test_importacion.py` y `tests/test_orden_vinculos.py` no cambiaron desde su primer commit, así que el historial tiene la misma versión saneada que hoy; `tests/test_servicios_modulos.py` y `tests/test_web_taller.py` tuvieron un cambio posterior (el de `test_web_taller.py` llevó un reloj de prueba al rango `9xxxx`). `tests/test_higiene_datos.py` pasa sobre el estado actual. **No se contrastó el historial completo contra la lista de datos reales** (la prueba con `SERMAR_HIGIENE_LISTA` se omite).
- `.gitignore` excluye `data/` (incluye `settings.json`, `taller.json` y `secret.key`), `Clientes*.xlsx`, `*.db`, `*.db-wal`, `*.db-shm`, `.env`, `.venv/` y `docs/CERTIFICADO_MODELO.doc` (desde el 17/11/2026).

**Entorno de desarrollo — decisiones del usuario:**

| Tema | Decisión |
|---|---|
| Carpeta de trabajo | `H:\SERMAR-LIMPIO` |
| Base de datos | **Una sola**, en `H:\SERMAR-LIMPIO\data` (carpeta por defecto; no se define `SERMAR_DATA_DIR`) |
| Bases separadas | **No** se crea `data_dev`/`data-dev` ni se mantienen bases separadas |
| Datos de esta copia | Son de **desarrollo**: se pueden modificar, recrear o usar para pruebas; no contienen información operativa que haya que conservar. Igual pueden tener datos personales importados del Excel: no se versionan ni se comparten |
| Base operativa | Está en la **notebook del taller** (la usa el padre del usuario). Es otra máquina: no confundirla con esta copia. **Nunca copiarle datos de desarrollo** (`data\`, backups, `settings.json`) |
| Puerto | 8000 (`run.bat`); la recepción digital usa `127.0.0.1:8001` |
| Servidor | **Apagado mientras se desarrolla.** Se inicia a mano solo para probar una funcionalidad y se cierra al terminar. Lo mismo para `run_recepcion.bat` |
| Identidad Tailscale | Propia de cada PC, en `data/config/settings.json` (`recepcion_hostname`), no versionada. El QR de producción sale de la notebook del taller |
| Pruebas automáticas | No usan `data\`: el fixture `sistema` (`tests/conftest.py`) crea una carpeta temporal por prueba |

**Estado verificado de la copia de desarrollo (11/11/2026, solo lectura):** unidad `H:` = disco local fijo NTFS; base `data\database\sermar.db` en migración `0004`; backups automáticos en `data\backups\`; `.venv` con Python 3.11.9. *(Actualización 23/12/2026: la base está en `0007`; ver §3.3 y §3.7.)*

### 3.10 Recepción digital y Tailscale Funnel (`0.6.0`, 18-19/11/2026)

Reglas completas en `docs/reglas_de_negocio.md` y decisiones en `docs/decisiones.md`; instalación y uso en `README.md` («Recepción digital con QR»).

**Qué hace.** Quien deja un taxímetro escanea el QR del cartel y completa desde el celular licencia, patente, nombre, WhatsApp y su relación con el vehículo; revisa, acepta el aviso de privacidad y confirma. **No crea órdenes ni toca fichas**: queda una recepción. En el CRM, menú **Recepciones**: se revisan los datos originales y las coincidencias (licencia, titular, patente, teléfono, duplicados), se vincula la licencia, se pasa a «Lista para generar OT» y se genera la orden **una sola vez**. Si esa orden respalda una tarifada, el certificado va al WhatsApp de la recepción sin cambiar la ficha del titular.

**Arquitectura (dos procesos independientes):**

| | CRM | Recepción digital |
|---|---|---|
| Inicio | `run.bat` | `run_recepcion.bat` → supervisor `scripts/recepcion.py` |
| Aplicación | `app.main:crear_app` | `app.main:crear_app_publica` (solo `/recepcion`: formulario, revisar, corregir, confirmar, listo, salud) |
| Escucha | `0.0.0.0:8000` (red local) | `127.0.0.1:8001` (`recepcion_puerto`) |
| Exposición | Ninguna a Internet | Solo el formulario, por **Tailscale Funnel** (HTTPS) |
| Cierre | Cerrar la ventana | Ctrl+C o `stop_recepcion.bat` |

**Dos controles** para recibir envíos: (1) **habilitación** en SERMAR (*Recepciones → Recepción digital*; solo administradores la cambian; se guarda en `recepcion_habilitacion` en la misma transacción que su registro de actividad; viene **deshabilitada**; deshabilitada, el formulario rechaza todo al instante); (2) **servicio abierto** con `run_recepcion.bat`.

**Supervisor y cierre seguro** (`app/services/servicio_recepcion.py`, `app/core/procesos.py`): antes de abrir verifica base actualizada, instancia única (mutex con nombre de Windows), puerto válido y libre (nunca el 8000), Tailscale oficial con firma válida de «Tailscale Inc.», conectado, con HTTPS y Funnel permitidos, identidad de la PC igual a la verificada en SERMAR y **ninguna otra publicación** de Serve/Funnel. Recién entonces abre el servidor y `tailscale funnel http://127.0.0.1:<puerto>` **en primer plano**, como hijo; lo verifica al abrir, cada 2 s y al cerrar. Si aparece otro destino, otra regla, el puerto 8000 u otra publicación, se cierra todo. Los procesos van en un **Job Object**: si se cierra la ventana o se corta el programa, Windows cierra servidor y Funnel. `stop_recepcion.bat` pide el cierre por un evento con nombre (nunca por PID) y hay arbitraje entre iniciar y detener (un pedido durante el arranque no se pierde).

**Identidad y QR permanente:** un administrador pulsa «Verificar con Tailscale» (consulta de solo lectura) y se guarda **solo** el nombre `NOMBRE.RED.ts.net` en `recepcion_hostname` (`data/config/settings.json`, local, no versionado, no se copia entre PCs). El QR apunta a `https://NOMBRE.RED.ts.net/recepcion`, se genera localmente (`segno`) y se puede descargar o imprimir aunque el túnel esté cerrado. Un cambio de identidad (otra cuenta, PC reinstalada, nombre cambiado) **no se reemplaza solo**: la recepción no abre hasta que un administrador lo confirme, y el QR impreso anterior deja de servir. El QR de producción se genera y verifica **en la notebook del taller**.

**Seguridad del formulario:** clave de sesión derivada distinta de la del CRM; cookie `Secure` decidida solo por el supervisor (`SERMAR_RECEPCION_HTTPS`); CSRF; comprobante de un solo uso atado a la sesión; cabeceras de seguridad; límites por IP y globales; 32 KB máximo. La IP del visitante sale **solo** de `X-Forwarded-For` cuando la conexión es local y trae exactamente una `Tailscale-Funnel-Request: ?1`; si no, se aplica solo el límite global.

**Cloudflare eliminado (18/11/2026):** la primera versión (`695817a`) publicaba con Cloudflare Tunnel. Por decisión del usuario se reemplazó por Tailscale Funnel (sin dominio ni suscripción). Se eliminaron el código de `cloudflared`, sus ajustes (`recepcion_url_publica`, `recepcion_tunel_id`, `recepcion_puerto_metricas`, `recepcion_tunel_exe`, `recepcion_tunel_config`, `recepcion_cabecera_ip`) y sus pruebas; ya no se confía en `CF-Connecting-IP`. Solo quedan menciones históricas en `docs/` y una prueba que confirma que un ajuste viejo se ignora.

**Prohibido:** publicar el puerto 8000; usar `tailscale funnel reset` o `--bg`; tocar publicaciones de Tailscale que no abrió SERMAR; cerrar procesos por PID; escribir a mano la dirección o copiar `recepcion_hostname` de otra PC; agregar ajustes para ejecutar otro `tailscale.exe`; reintroducir Cloudflare.

**Pruebas:** todas con Tailscale **simulado** (`tests/ayudantes/tailscale_falso.py`; `conftest.sin_tailscale_real` impide usar el real) y el supervisor real sobre carpetas temporales y puertos libres (nunca `data\` ni 8000/8001). Ver Apéndice A.

**Verificación real [U]:** el usuario la probó en desarrollo y en la notebook del taller (acceso externo, envío de recepciones, cierre y reinicio del servicio), 19/11/2026.

### 3.11 Notebook del taller: situación y procedimiento de actualización

**Situación (24/12/2026, según el usuario; no verificable desde esta copia):**

- Es la instalación **operativa**, en otra máquina; la usa el padre del usuario. Esta copia de desarrollo nunca la toca.
- Tiene la **`0.7.0`** (confirmado por el usuario el 24/12/2026). Se espera que su base esté en la **`0007`**; `primera_vez.bat` lo muestra antes de cambiar nada. *Corrección:* hasta el 24/12/2026 este informe decía `0.6.0` con la `0006`.
- Corre la Recepción digital con Tailscale Funnel; la identidad de **esa** PC está verificada en su propio `settings.json`.
- **Se desconoce:** versión de Python, carpeta y tipo de unidad de `data\` (P13), backups externos, cantidad de usuarios, y si hay archivos obsoletos o modificados (P24; `primera_vez.bat` los detecta).

**Procedimiento vigente (aprobado por el usuario el 24/12/2026): actualización desde GitHub con `actualizar.bat`.** Reemplaza a la copia selectiva de carpetas. **Los pasos para la persona están en `docs/actualizar_notebook.md`** (primera vez, próximas veces y vuelta atrás).

| Archivo | Qué hace |
|---|---|
| `actualizar.bat` | Trae `main`: exige programas cerrados y archivos sin modificar, muestra versiones, pide confirmación, hace un backup, instala dependencias, cambia el programa (`git merge --ff-only`) y comprueba que cargue. Si algo falla, deja la versión anterior |
| `scripts\volver_atras.bat` | Deshace la última actualización. Restaura el backup hecho antes de actualizar **solo si** la base ya se migró |
| `scripts\primera_vez.bat` | Una sola vez, desde un clon aparte: conecta con GitHub la carpeta copiada a mano y la actualiza |
| `scripts\actualizar.py` | La lógica de los tres. Solo biblioteca estándar; no importa la aplicación (corre su código en otro proceso) |

Cómo funciona, para quien lo mantenga:

- **Nunca toca** `data\` (salvo crear backups y, al volver atrás, restaurar uno), `.env` ni `.venv\` (salvo `pip install`). Se niega a traer una versión con archivos en esas rutas. No usa `git clean` ni cierra programas. La identidad Tailscale (`settings.json`) no se restaura ni se cambia.
- **Se reemplaza a sí mismo sin problema:** cada `.bat` es un solo bloque entre paréntesis, que `cmd` lee entero antes de empezar; Python ya tiene cargado el `.py`. **Mantener esa forma.**
- **Solo avanza sobre `main`** y solo si la versión instalada es anterior: en una copia de desarrollo en otra rama se niega.
- **La primera vez:** busca en `main` el commit con la misma `APP_VERSION` y los archivos más parecidos, y lo anota con `git reset --mixed` (no toca archivos). Completa los que falten, aparta en `actualizaciones\` los de versiones viejas y guarda una copia del programa. Lo que la `0.8.0` eliminó lo quita Git al actualizar.
- **`actualizaciones\`** (ignorada por Git): `registro.txt` (versión, commit y backup de cada paso), `ultima.json` (lo que usa la vuelta atrás) y las copias.
- La base se migra al abrir `run.bat`, como siempre, con su backup `sermar_premigracion_*`.
- **Publicar en `main` es publicar para el taller:** la próxima vez que abran `actualizar.bat` reciben lo que haya ahí. Integrar solo versiones probadas (suite completa).

**Vuelta atrás, lo importante:** el código `0.7.0` no arranca con la base en `0008`. Si se lo intenta abrir igual, crea **otro** `sermar_premigracion_*` que ya contiene la `0008` y no sirve para volver. El backup correcto es el anotado en `registro.txt`.

*Antecedente (19/11/2026 al 24/12/2026):* las versiones se llevaban por copia selectiva de carpetas, sin `.venv\` ni `data\`, y sin `git pull`.

---

## 4. Problemas y errores

### 4.1 Errores encontrados y soluciones aplicadas

| ID | Origen | Problema | Solución aplicada | Archivos | Protección |
|---|---|---|---|---|---|
| E1 | Agente | `EstadoOrden.ABIERTOS` usaba una expresión generadora en el cuerpo de la clase (`NameError`) | Tupla explícita | `app/models/constantes.py` | Cualquier prueba (se importa en todas) |
| E2 | **Usuario** | «Al correr el script para crear admin se cierra sin hacer nada» | `.bat` con verificaciones y pausa final; nuevos `crear_admin.bat` y `backup.bat`. **La causa exacta no se confirmó** (hipótesis: doble clic sin argumentos, falta de `.venv` o que la contraseña no se ve al tipear). El usuario después logró crear el admin | `scripts/sermar.bat`, `scripts/crear_admin.bat`, `scripts/backup.bat` | Ninguna (**[?]** en Windows) |
| E3 | **Usuario** | `ModuleNotFoundError: No module named 'openpyxl'` (HTTP 500 en `GET /importar/{id}`) | Agregado `openpyxl~=3.1.5` a `requirements.txt`; creado `scripts/actualizar_dependencias.bat`. Verificado en un entorno limpio | `requirements.txt` | Revisión manual en entorno limpio. **No hay prueba automática** |
| E4 | Agente (detectado por prueba) | La ruta `POST /adjuntos/{tipo}/{id_}` capturaba `/adjuntos/5/eliminar`: **el botón Eliminar de adjuntos nunca habría funcionado** | Ruta de subida movida a `/adjuntos/nuevo/{tipo}/{id_}` | `app/api/cobranzas.py`, `app/templates/macros.html` | `tests/test_web_taller.py::test_adjuntos_por_web` |
| E5 | Agente (detectado por prueba) | Un segundo aviso de la misma acción (`flash`) **se perdía**: la sesión no persiste modificaciones «por dentro» de listas ya guardadas (se observó respuesta sin `Set-Cookie`) | `flash()` **reasigna** la lista completa en `request.session["flash"]` | `app/api/comun.py` | `tests/test_web_taller.py::test_varios_avisos_en_una_misma_accion_se_muestran_todos` |
| E6 | Agente | Un renglón sin campo `cantidad` se leía como el texto «None» | Manejo de `None` | `app/services/items.py` | `tests/test_taller.py` |
| E7 | Agente | No se podía fijar un descuento antes de cargar renglones (el total quedaba negativo y fallaba) | `calcular_totales(..., estricto=False)` en `recalcular`; la validación se hace al enviar/aprobar | `app/services/presupuestos.py` | `tests/test_taller.py` |
| E8 | **Usuario** | Presupuesto de $40.000 vinculado a una orden: el total de la orden seguía en $0 y un pago de $40.000 figuraba «a favor» | (a) El botón «Cargar un presupuesto aprobado» ahora aparece también para presupuestos **ya vinculados** a esa orden; (b) cartel explicativo y campo «Presupuestado»; (c) «Anticipo recibido» en lugar de «a favor»; (d) no se entrega una orden vacía con presupuesto aprobado vinculado; (e) carga solo en orden vacía. **El usuario decidió mantener la carga manual con botón** | `app/services/ordenes.py`, `app/api/ordenes.py`, `app/templates/ordenes/detalle.html`, `app/templates/presupuestos/detalle.html` | `tests/test_orden_presupuesto.py` (7) |
| E9 | **Usuario** | Una orden creada desde la ficha del cliente nacía sin licencia, vehículo ni taxímetro; la licencia **no se podía asociar después** | Resolución automática de vínculos (`_resolver_vinculos`), selector de unidades del cliente, y `ordenes.vincular` para editar cliente/licencia/vehículo/taxímetro de una orden abierta | `app/services/ordenes.py`, `app/api/ordenes.py`, `app/templates/ordenes/{_unidades,form,detalle}.html` | `tests/test_orden_vinculos.py` (16) |
| E10 | Usuario (pedido) | El padre conoce a los clientes por la licencia | Formulario por número de licencia (`ordenes/_por_licencia.html`, endpoint `GET /ordenes/por-licencia`, campo `licencia_numero`) | idem | `tests/test_orden_por_licencia.py` (15) |
| E11 | Agente | Pruebas que contradecían reglas nuevas (una asignación por licencia; equipos importados sin dueño) | Se actualizaron las pruebas a la regla vigente. **No eran defectos del producto** | `tests/test_modelos_integridad.py`, `tests/test_importacion.py` | — |
| E12 | **Agente** | **Datos personales reales en las pruebas** (ver P1). El agente afirmó que las pruebas usaban datos ficticios, y era inexacto | **Corregido (T0, 11/11/2026):** valores reemplazados por ficticios sin cambiar el comportamiento de las pruebas | 5 archivos de `tests/` | `tests/test_higiene_datos.py` |

### 4.2 Errores y riesgos pendientes

| ID | Prioridad | Descripción |
|---|---|---|
| ~~P1~~ | **Resuelto (T0)** | *Antecedente:* había datos reales del Excel dentro de `tests/` (nombres de titulares, una patente, números de ID_RELOJ y de precinto) en `tests/test_importacion.py`, `tests/test_servicios_modulos.py`, `tests/test_web.py`, `tests/test_web_taller.py` y `tests/test_orden_vinculos.py` (los números de línea originales ya no corresponden). Se reemplazaron por valores ficticios y `tests/test_higiene_datos.py` impide que vuelvan. **Sigue vigente:** los paquetes `.zip` entregados antes de T0 sí contienen esos datos; no compartirlos. |
| **P2** | **Media-alta (**confirmado en Edge el 25/12/2026**, sin corregir)** | **5 manejadores `onchange="this.form.submit()"` en línea** bloqueados por la política de seguridad (`default-src 'self'` sin `'unsafe-inline'` para scripts): `app/templates/revision/lista.html:8`, `app/templates/importar/mapeo.html:7` (**selector de hoja**), `app/templates/importar/revision.html:23`, `app/templates/compraventas/lista.html:7` y `:8`. Efecto esperado: cambiar el filtro o la hoja **no recarga** la página (el botón de respaldo está dentro de `<noscript>`, solo visible sin JavaScript). **Confirmar abriendo la consola del navegador.** Las pruebas no lo detectan porque no ejecutan JavaScript. **Estado al 23/12/2026: PENDIENTE de resolución y verificación.** Comprobado de nuevo en el código de `085bb9c` (`main` = `certificados-precintado`, `0.7.0`): las 5 líneas citadas **siguen teniendo** `onchange="this.form.submit()"`, la CSP (`app/main.py:26`) no cambió y `app/static/js/app.js` no tiene un reemplazo. *Antecedente:* el 19/11/2026 se comprobó lo mismo en `main`, `recepcion-digital` y `tarifadas-certificados`. El usuario no recuerda si se corrigió antes y decidió dejarlo pendiente (Q12). T1 y T2 figuran completadas según el usuario, pero **no se consideran una corrección técnica de P2**. Para cerrarlo: confirmar el defecto en la consola del navegador, corregirlo sin JavaScript en línea y agregar la prueba descrita en el criterio de terminado original de T2 (§5.2). |
| P3 | Media | `app/services/adjuntos.py` no admite `.heic`/`.heif` (formato por defecto de las fotos de iPhone). Decidir: aceptar HEIC, convertir, o indicarlo en pantalla |
| P4 | Media | Los valores por defecto de IVA (`iva_modo_defecto`, `iva_alicuota_bp_defecto`) solo se editan a mano en `data/config/settings.json`; `scripts/sermar.py config-backup` solo cubre claves de backup |
| P5 | Media | Sin pantalla de usuarios ni de consulta de `registro_actividad`; cambio de contraseña solo por CLI (`reset-password`) |
| P6 | Media | Sin pantalla de backups ni de restauración. `restaurar_backup` **no es seguro ejecutarlo con el servidor corriendo** (`reset_engine()` no cierra conexiones ya prestadas). Solo por CLI con el sistema detenido |
| P7 | Baja (decisión) | Operador ve Cobranzas y saldos (ver §3.6) |
| P8 | Baja | Limitaciones de edición: no se edita el número de licencia; no se editan tipo/fechas de una orden; no se editan renglones (se quitan y se agregan) ni pagos (se anulan y se registran); cantidades solo enteras; no hay fusión de clientes duplicados |
| P9 | Baja | Fichas incompletas respecto de la especificación (ver §3.2) |
| P10 | Info | Filas retenidas del importador: licencia (número omitido) (duplicada en el Excel) y otras dos que comparten patente. Si el usuario no las cargó a mano, no existen en el sistema. La patente repetida debe aclararse con los titulares |
| P11 | Baja | Advertencia de `httpx`/Starlette en las pruebas |
| P12 | Media | El desarrollo original se verificó en Linux/Python 3.12. Desde el 11/11/2026 la suite de `pytest` pasa en Windows 11 con Python 3.11.9. Siguen **[?]**: los `.bat` no usados por el usuario, el navegador y la notebook del taller (§3.8) |
| P13 | Media (verificar en la notebook del taller) | **Si la carpeta `data/` está en una unidad extraíble o de red**, SQLite en modo WAL puede dañarse o bloquearse. En la copia de desarrollo está verificado: `H:` es un disco local fijo NTFS (11/11/2026). **Falta verificarlo en la notebook del taller.** *(Antecedente: el riesgo se planteó para `H:\SERMAR`)* |
| ~~P14~~ | **Resuelto (T0)** | *Antecedente:* no había control de versiones. Hoy el código está en Git y publicado en GitHub (§3.9) |
| P15 | Baja | `docs/migracion_a_otra_pc.md` nunca se ejecutó en una migración real |
| P16 | Baja | Fechas y horas «ingenuas» (hora local de la notebook: `datetime.now()`, `date.today()`). Si el reloj o la zona horaria de la notebook están mal, los registros quedan mal |
| P17 | Media (riesgo de diseño) | Seguimiento comercial/campañas de renovación: **la fecha de instalación de los equipos importados es desconocida (`NULL`)**, por lo que segmentar por antigüedad no es posible con los datos actuales. Definir otros criterios (marca, última orden, etc.) |
| P18 | Baja | El rendimiento con miles de registros es **[?]** |
| P19 | Baja | La concurrencia de dos usuarios en flujos distintos de numeración y stock se apoya en el bloqueo de SQLite y `busy_timeout=10000`; no se probó bajo carga real |
| P20 | Media (legal) | El aviso de privacidad de la recepción digital es un texto inicial; **revisarlo legalmente** antes de usarlo con clientes (§3.8 punto 15) |
| P21 | Media | La recepción depende de un servicio externo gratuito (Tailscale): cambios de su versión, de sus condiciones o de la cuenta pueden dejarla sin publicar o cambiar la identidad (y con ella el QR impreso). El CRM no se ve afectado |
| P22 | Baja | La suite completa tarda unos 9 minutos (antes 60-90 s), sobre todo por las pruebas de procesos reales de la recepción. Para trabajo diario se pueden correr los archivos del módulo tocado, pero **antes de entregar, siempre la suite completa** |
| ~~P23~~ | **Resuelto (19/11/2026)** | *Antecedente:* `docs/decisiones.md`, fila «Correcciones de auditoría (18/11/2026)», presentaba A1, A2 (firma de Cloudflare) y M3 (`CF-Connecting-IP`) como vigentes. Se marcaron como reemplazadas por «Tailscale Funnel», conservando el texto original |
| ~~P24~~ | **Resuelto (24/12/2026)** | *Antecedente:* la copia selectiva no borraba los archivos eliminados ni instalaba dependencias. `actualizar.bat` hace las dos cosas (§3.11) |
| ~~P25~~ | **Resuelto (25/12/2026, `0.9.0`)** | *Antecedente:* `app.js` leía `data-confirmar` solo del formulario; puesto en el botón (compraventas, licencias, servicios, anular un pago) no preguntaba nada. Ahora lee los dos (`e.submitter`). Comprobado en Edge en los 8 botones |

### 4.3 Decisiones técnicas tomadas

| ID | Decisión | Motivo |
|---|---|---|
| D1 | Lógica en `app/services/`, rutas finas | Probar reglas sin HTTP; un único lugar por regla |
| D2 | SQLite con WAL, `synchronous=FULL`, `foreign_keys=ON` | Dos usuarios, notebook con posibles cortes de luz |
| D3 | Dinero en centavos enteros; IVA en puntos básicos; redondeo mitad hacia arriba | Evitar errores de coma flotante (aprobado por el usuario) |
| D4 | «Vigente» = `fecha_fin IS NULL`, con índices únicos parciales | Garantizar en la base un solo titular/propietario/precinto vigente |
| D5 | `fecha NULL` = desconocida; columna `origen` | «No inventar datos» |
| D6 | `entidades` unifica personas y organizaciones; SERMAR con `es_propia` | Decisión aprobada por el usuario |
| D7 | ID_RELOJ sin restricción de unicidad + alertas | Decisión aprobada |
| D8 | **`vehiculos.patente_normalizada` es única** | **Decisión del agente, no pedida explícitamente**; detectó un conflicto real en el Excel. Revisar si debe mantenerse |
| D9 | `secret.key` fuera de los backups | Un backup perdido no permite falsificar sesiones |
| D10 | Backup con la API de respaldo de SQLite + ZIP con manifiesto SHA-256 | Consistencia con la base en uso |
| D11 | Restauración solo por CLI | **Decisión del agente** (riesgo de reemplazar archivos con el servidor corriendo) |
| D12 | Backup automático antes de migrar (`premigracion`) e importar (`preimportacion`) | DDL de SQLite no transaccional; importación todo o nada |
| D13 | Alembic en modo *batch* con `PRAGMA foreign_keys=OFF` durante la migración y verificación posterior con `foreign_key_check` (`migrations/env.py`) | Limitación de SQLite para alterar tablas |
| D14 | `flash()` reasigna la lista de la sesión | Ver E5 |
| D15 | `form_datos` toma, ante nombres repetidos, **el primer valor no vacío** | Hay pantallas con dos selectores `unidad`; vale el elegido |
| D16 | El número de licencia tipeado se resuelve en el servidor y manda sobre datos viejos de la pantalla; un cliente elegido a mano manda sobre el titular | Robustez ante HTMX lento o desactualizado |
| D17 | Eliminar órdenes/presupuestos: bloquear con pagos vigentes; conservar historial técnico y stock | Excepción pedida por el usuario sin perder integridad ni plata cobrada |
| D18 | CSP estricta y **sin JavaScript en línea**; las acciones usan `data-confirmar`/`data-imprimir` manejados por `app/static/js/app.js` | Seguridad (pero ver P2) |
| D19 | HTMX incluido localmente | Sin dependencia de Internet |
| D20 | Cantidades enteras | Simplicidad; ampliar si se vende por metro |
| D21 | Numeración OT-/PR- con `INSERT OR IGNORE` + `UPDATE` + `SELECT` en la misma transacción (la primera sentencia es una escritura) | Dos usuarios no obtienen el mismo número |
| D22 | Entregar una orden con saldo pendiente está permitido | Queda en Cobranzas (decisión del agente) |
| D23 | El dueño de un taxímetro es el titular de la licencia (migración `0003` rellena la propiedad; el importador la crea) | **Decisión del usuario** |
| D24 | El importador guarda el nombre completo del titular en `entidades.nombre` (con mayúscula inicial) y no separa apellido | Separar sería adivinar; el original queda en `import_filas.datos` |
| D25 | La carga de un presupuesto en la orden es manual (botón) | **Decisión del usuario**. La alternativa (carga automática al aprobar) se descartó por el consumo de stock |
| D26 | *(Módulo retirado en la `0.8.0`.)* Tarifada respaldada por la orden de cambio de tarifa (el precinto sale de la orden); certificado PDF guardado al emitirlo, nunca regenerado; correcciones como versiones nuevas | Conservar constancias (`0.5.0`; detalle en `docs/decisiones.md`) |
| D27 | Datos del taller del certificado en `data/config/taller.json` local, no en el código | Privacidad: no publicar datos del taller en Git |
| D28 | Recepción digital como **aplicación y proceso aparte** del CRM, solo en `127.0.0.1`, con habilitación administrativa en la base | El CRM sigue sin exponerse a Internet (`0.6.0`) |
| D29 | **Tailscale Funnel** como único mecanismo de publicación, en primer plano como hijo supervisado; nunca `--bg` ni `reset`; identidad de la PC verificada y guardada solo como nombre | **Decisión del usuario** (18/11/2026), reemplaza a Cloudflare Tunnel |
| D30 | Supervisor con mutex, evento y Job Object de Windows; sin cierres por PID | Cierre seguro ante ventanas cerradas o cortes; resultado de auditorías independientes |
| D31 | Certificados de precintado en tabla propia (`certificados_precinto`), sin modificar `certificados`; reutiliza el generador PDF y la validación de tarifadas sin extraerlas; anular nunca revive el precinto anterior | **Decisión del usuario** (19/11/2026); detalle en `docs/decisiones.md` |
| D32 | Actualizador desde GitHub (`actualizar.bat`) en Python con biblioteca estándar; dependencias antes de cambiar el código; vuelta atrás con el backup anotado | Actualizar sin pendrive y sin poder dejar la notebook a medias (24/12/2026) |
| D33 | Cuatro estados de orden: «Terminado» reutiliza el valor `entregado` y los viejos se agrupan al mostrar (`EstadoOrden.GRUPO`), sin migración | Pedido del usuario (25/12/2026) sin reescribir datos ni recrear `ordenes_trabajo` |

---

## 5. Plan de desarrollo

### 5.1 Decisiones pendientes del usuario (bloquean o condicionan tareas)

| # | Decisión | Afecta a |
|---|---|---|
| Q1 | ¿Se arranca el Bloque 2 y en qué orden? (el usuario no respondió) | Todo el plan |
| Q2 | ¿Qué debe ver el operador de lo financiero (Cobranzas, saldos, pagos)? (P7) | Permisos, reportes |
| Q3 | ¿Qué significa «facturación mensual»: lo **cobrado** (pagos) o lo **entregado** (órdenes entregadas)? | Reportes |
| Q4 | ¿Criterios para segmentar campañas de renovación, dado que no hay fecha de instalación? (P17) | Seguimiento comercial |
| Q5 | ¿Aceptar fotos HEIC de iPhone? (P3) | Adjuntos |
| Q6 | ¿Se mantiene la patente única por vehículo? (D8) | Modelo |
| Q7 | Criterio fiscal del IVA con el contador del usuario | Presupuestos |
| Q8 | En la **notebook del taller**: ¿en qué carpeta y unidad está `data/`, y es un disco fijo? (P13). En la copia de desarrollo ya está resuelto: `H:\SERMAR-LIMPIO\data`, disco fijo | Instalación |
| Q9 | ¿Cuántos usuarios hay y quiénes son operadores/administradores? | Usuarios |
| ~~Q10~~ | **Resuelta (24/12/2026):** las versiones se llevan a la notebook **desde GitHub con `actualizar.bat`** (§3.11). *Antecedente (19/11/2026):* copia selectiva de carpetas, sin `git pull` | Entregas, recepción digital |
| Q11 | ¿Cuál es la **próxima prioridad** del proyecto? (pendiente de definir con el usuario; no hay tarea elegida) | Todo el plan |
| ~~Q12~~ | **Resuelta documentalmente (19/11/2026):** el usuario no recuerda si P2 se corrigió antes y decidió dejarlo **pendiente**. T0, T1 y T2 figuran completadas según el usuario; **P2 permanece pendiente de resolución y verificación** (§4.2) | Pantallas de filtros |

### 5.2 Tareas ordenadas por prioridad

Esfuerzo: S = horas, M = 1 a 2 jornadas, L = varias jornadas.

| ID | Prioridad | Tarea | Depende de | Esfuerzo | Criterio de terminado |
|---|---|---|---|---|---|
| ~~T0~~ | **Completada** | *Higiene previa*: datos reales de `tests/` reemplazados (P1); repositorio Git con historial saneado y publicado; suite ejecutada en el entorno nuevo | — | — | Cumplido: `tests/test_higiene_datos.py` pasa; 269 aprobadas y 1 omitida (11/11/2026); repositorio en `origin` (§3.9) |
| ~~T1~~ | **Completada** (según el usuario, 19/11/2026) | *Verificación manual en navegador y en Windows de lo no verificado (§3.8), con el usuario* | T0 | — | El detalle punto por punto de §3.8 no quedó registrado en este informe |
| ~~T2~~ | **Completada** (según el usuario, 19/11/2026) | *Confirmar y corregir P2 (filtros `onchange` bloqueados por la CSP)* | T1 | — | No se registra como corrección técnica de P2: **P2 sigue pendiente** (§4.2). El criterio original era: los 5 filtros funcionan con la CSP vigente; prueba que verifique que ninguna plantilla usa atributos de evento en línea |
| T3 | P1 | Verificar backup/restauración en Windows con carpeta externa; probar `docs/migracion_a_otra_pc.md` | T1 | M | Backup a pendrive verificado y restauración en una carpeta de datos nueva, con el sistema detenido |
| T4 | P1 | **Bloque 2.1 — Usuarios**: alta, edición, baja/alta lógica, cambio de rol, restablecer contraseña (admin), **cambio de contraseña propio**, **vista de solo lectura del registro de actividad**; no permitir dejar el sistema sin un administrador activo | Q9 | M | Ver §7 |
| T5 | P1 | **Bloque 2.2 — Configuración**: pantalla de administrador para ajustes de backup y de IVA por defecto (usa `guardar_settings`) | — | S | Cambios persisten en `settings.json`; validación de rangos; permisos |
| T6 | P1 | **Bloque 2.3 — Backups en la web**: listar, crear, verificar (la API JSON ya existe), configurar destino, aviso de «solo en la notebook»; **restauración web con modo mantenimiento** | T5 | L | Restauración web completa con respaldo previo, confirmación y reversión ante error; **riesgo alto** (P6) |
| T7 | P2 | **Bloque 2.4 — Reportes + CSV** (solo administrador para lo financiero) | Q2, Q3 | L | Cada reporte de la especificación con prueba contra datos sintéticos y exportación CSV |
| T8 | P2 | **Bloque 2.5 — Agenda** (turnos, instalaciones, recordatorios) | — | M | Migración nueva; CRUD; vista del día/semana; enlace a cliente/orden |
| T9 | P2 | **Bloque 2.6 — Seguimiento comercial** y segmentación | T8 (opcional), Q4 | M-L | Estados de la especificación; indicador del dashboard |
| T10 | P3 | **Bloque 2.7 — Exportaciones** de datos a `data/exports/` | T7 | S-M | CSV/Excel de clientes, licencias, equipos, órdenes |
| T11 | P3 | Completar fichas (P9) y limitaciones de edición (P8) según prioridad del usuario | — | S-M | Listados agregados; pruebas |
| T12 | P3 | HEIC (P3) | Q5 | S | Según la decisión |
| T13 | P3 | Fusión de clientes duplicados (opcional) | Q1 | M | Solo si el usuario la pide |
| **T14** | P2 | **Bloque 3 — Cierre**: pruebas integrales, revisión de seguridad, pruebas de volumen con datos sintéticos, manual de usuario, guía de instalación definitiva (IP fija, firewall solo en red privada, arranque automático, UPS), prueba de restauración en otra PC, aceptación del usuario | T1-T10 | L | Checklist del Bloque 3 completo |
| T15 | P4 | Docker Compose (era opcional) | — | S | Solo si el usuario lo pide |

### 5.3 Dependencias entre funcionalidades

- Todos los reportes (T7) dependen de que `pagos`, `ordenes_trabajo`, `orden_items` (con `costo_unitario_centavos`), `transacciones_equipo` y `movimientos_inventario` mantengan su semántica actual.
- Seguimiento comercial (T9) alimenta el indicador del dashboard y la agenda (T8).
- La restauración web (T6) depende de poder **detener o aislar el acceso a la base** durante el reemplazo (`app/services/backup.py: restaurar_backup`).
- Cualquier tabla nueva exige una **migración nueva** (`0009` en adelante; *antecedente:* antes de `0.5.0` era `0005` y antes de `0.7.0`, `0007`) y actualizar `tests/test_migraciones.py` si cambian los índices parciales o los triggers de conservación.
- La recepción digital genera órdenes con el circuito normal (`ordenes.py`): los cambios en órdenes deben correr también `tests/test_recepciones.py`.
- Cambiar valores de `app/models/constantes.py` exige migración (CHECK) y revisar plantillas y pruebas.

### 5.4 Riesgos técnicos

1. **Restauración con el servidor en marcha (P6):** puede corromper o dejar conexiones abiertas. Requiere diseño (modo mantenimiento) antes de exponerla.
2. **Migraciones de SQLite:** DDL no transaccional y recreación de tablas. Siempre probar sobre una **copia de una base poblada**, no solo sobre una vacía.
3. **SQLite en una unidad no local (P13)**: pendiente de verificar en la notebook del taller.
4. **Pruebas automáticas en Windows desde el 11/11/2026**; lo demás de Windows (scripts `.bat`, navegador) solo por uso del usuario.
5. **JavaScript no probado:** las pruebas no ejecutan JavaScript. Considerar pruebas con navegador automatizado (Playwright) en el nuevo entorno si hay acceso a internet para instalarlo. El entorno anterior no pudo instalar navegadores.
6. **Dependencias muy nuevas** (FastAPI 0.162, Starlette 1.10, SQLAlchemy 2.1) fijadas con `~=`; revisar compatibilidad si se actualizan.
7. **Datos reales del cliente:** manejarlos solo en su máquina; nunca en pruebas ni en repositorios.
8. **Alcance:** el taller son dos personas; priorizar siempre lo que se usa a diario antes que lo accesorio.
9. **Segmentación comercial** con datos incompletos (P17).
10. **Decisiones fiscales** pendientes con el contador (Q7).

---

## 6. Instrucciones para otro agente

### 6.1 Qué revisar antes de modificar código

1. Leer, en este orden: este informe → `README.md` → `docs/reglas_de_negocio.md` → `docs/decisiones.md` → `docs/importacion.md`.
2. Ejecutar la suite completa (≈ 9 min) y compararla con la referencia: **762 pruebas, todas aprobadas** (`0.11.0`; *antecedentes:* `0.8.0`, 717: 715 aprobadas y 2 omitidas; en `main`, `0.7.0`: 786 aprobadas y 1 omitida). Si el número cambió, averiguar por qué antes de tocar nada. *Antecedentes:* 753 y 1 (19/11/2026, `recepcion-digital`, `0.6.0`); 392 y 1 (17/11/2026, `tarifadas-certificados`); 269 y 1 (11/11/2026, `main`).
3. Leer `app/models/constantes.py`, `app/models/taller.py` y los modelos de `app/models/` relacionados con lo que se vaya a cambiar, y el servicio correspondiente en `app/services/`.
4. Revisar la lista de «No romper» (§6.2) y las decisiones pendientes (§5.1). **Si falta una decisión del usuario, preguntar; no suponer.**
5. Respetar las reglas del entorno de desarrollo (§3.9): una sola base en `H:\SERMAR-LIMPIO\data` (sin `data_dev`), servidor apagado salvo para probar, puerto 8000. Los datos de esta copia se pueden usar para pruebas, pero no borrarlos ni recrearlos por iniciativa propia. **La base de la notebook del taller nunca se toca desde el entorno de desarrollo.**
6. Verificar que el repositorio esté limpio (`git status`), que `main` coincida con `origin/main`, y trabajar en una rama. No hacer `push` ni otras operaciones remotas sin que el usuario lo pida.

### 6.2 Qué funcionalidades no debe romper

Cada punto indica la prueba que lo protege.

| # | Comportamiento | Prueba |
|---|---|---|
| 1 | Una sola titularidad, propiedad y precinto vigentes; historiales sin sobrescribir | `tests/test_modelos_integridad.py` |
| 2 | Varias unidades por licencia; un taxímetro en un solo lugar; excepción de vehículo solo de administrador | `tests/test_unidades.py`, `tests/test_operaciones_equipos.py` |
| 3 | Precintos: solo el último de cada reloj, números repetidos permitidos, filas históricas conservadas (`0.8.0`) | `tests/test_operaciones_equipos.py`, `tests/test_taller.py` |
| 4 | Regla del titular como dueño del taxímetro | `tests/test_operaciones_equipos.py`, `tests/test_unidades.py` |
| 5 | Compraventa cambia solo la propiedad | `tests/test_operaciones_equipos.py` |
| 6 | Precios congelados; órdenes cerradas bloqueadas; entrega sin exigencias (`0.8.0`) | `tests/test_taller.py` |
| 7 | Stock nunca negativo y libro consistente (también concurrente) | `tests/test_taller.py` |
| 8 | Totales de presupuesto en los tres modos; IVA y descuentos | `tests/test_core.py`, `tests/test_taller.py` |
| 9 | Pagos: no superar saldo, anular con motivo, señas hacia la orden | `tests/test_taller.py`, `tests/test_orden_presupuesto.py` |
| 10 | Orden por licencia, vínculos automáticos y edición | `tests/test_orden_por_licencia.py`, `tests/test_orden_vinculos.py` |
| 11 | Eliminación: bloqueo por pagos, historial conservado, sin referencias rotas | `tests/test_eliminar.py` |
| 12 | Importador: retiene duplicados, no fusiona nombres, transaccional | `tests/test_importacion.py` |
| 13 | Backup/restauración y verificación de integridad | `tests/test_backup.py` |
| 14 | Autenticación, bloqueo, CSRF, permisos de administrador | `tests/test_auth.py`, `tests/test_web.py`, `tests/test_web_taller.py` |
| 15 | Esquema = migraciones; índices parciales | `tests/test_migraciones.py` |
| 16 | Numeración OT-/PR- sin duplicados con concurrencia | `tests/test_secuencias.py` |
| 17 | Datos de los módulos retirados (Tarifadas y Certificados de precintado): tablas, filas y triggers de conservación | `tests/test_modulos_retirados.py`, `tests/test_migraciones.py` |
| 18 | Migraciones `0005` y `0006` atómicas, con reintento y vuelta atrás segura | `tests/test_migracion_0005.py`, `tests/test_migracion_0006.py` |
| 19 | Recepciones: reglas, coincidencias, una sola orden por recepción, constancias que no cambian | `tests/test_recepciones.py`, `tests/test_recepcion_publica.py` |
| 20 | Supervisor y Tailscale Funnel: verificaciones previas, nunca el puerto 8000, cierre seguro, carreras entre iniciar y detener, identidad | `tests/test_servicio_recepcion.py`, `tests/test_tailscale_funnel.py`, `tests/test_recepcion_config_y_carreras.py`, `tests/test_auditoria_recepcion.py` |
| 21 | Certificado rápido de la orden: siempre se genera, no modifica fichas, copia opcional | `tests/test_certificado_orden.py`, `tests/test_datos_taller.py` |

### 6.3 Convenciones que debe respetar

**Arquitectura**
- La lógica va en `app/services/`; las rutas en `app/api/` solo reciben, llaman a un servicio y responden. No poner reglas de negocio en rutas ni plantillas.
- Errores de negocio: `raise ErrorValidacion("mensaje en español para el usuario")`. Las rutas usan `intentar()` / `ejecutar()` de `app/api/comun.py`.
- Los servicios **no hacen `commit`** (excepto los dos documentados). Toda operación que modifique datos llama a `auditoria.registrar(...)`.
- Rutas protegidas con `Depends(usuario_actual)`; las de administrador con `requiere_admin`; **toda ruta POST** lleva `dependencies=[Depends(verificar_csrf)]`. Los permisos sensibles se **repiten en el servicio** (`actor.es_admin`), no solo en la ruta.

**Datos**
- **Dinero: centavos enteros.** Entrada en pesos con formato argentino mediante `pesos_a_centavos`; salida con `formatear_pesos`. **Nunca `float`.**
- **No borrar físicamente** (única excepción: eliminar órdenes/presupuestos, §1.4.9). Cerrar períodos con `fecha_fin`, anular con motivo.
- Respetar «vigente = `fecha_fin IS NULL`» y «fecha `NULL` = desconocida». Registrar `origen`.
- Columnas normalizadas (`*_normalizado`) se calculan solas (`app/models/normalizacion.py`); usar `normalizar_texto` / `normalizar_codigo` de `app/core/texto.py` para buscar.
- Valores enumerados: usar las constantes de `app/models/constantes.py` (se guardan como texto y tienen `CHECK`).
- Una tabla nueva: modelo en `app/models/`, importarlo en `app/models/__init__.py`, migración nueva.

**Interfaz**
- Español, tono simple, frase con mayúscula inicial, sin emojis. Mensajes para alguien **sin conocimientos informáticos**.
- Plantillas: `{% extends "layout.html" %}` + `{% import "macros.html" as m with context %}`. Reutilizar macros (`m.chapa`, `m.estado`, `m.campo`, `m.csrf`, `m.paginacion`, `m.adjuntos_panel`, etc.).
- Listados con filtros en vivo: el listado completo (`lista.html`) incluye la tabla (`_tabla.html`); las rutas devuelven solo `_tabla.html` si `es_htmx(request)`.
- Las rutas usan `render(request, plantilla, usuario, ...)`. Los mensajes al usuario con `flash(request, texto, nivel)` (**no mutar la sesión «por dentro»**: reasignar, ver E5).
- **Sin JavaScript en línea ni atributos `onclick`/`onchange`** (la CSP los bloquea). Para acciones usar atributos `data-*` manejados en `app/static/js/app.js` o HTMX.
- Estilos en `app/static/css/app.css`. Las «chapas» (`.chapa`, `.chapa.reloj`) son el elemento visual propio del proyecto.

**Pruebas**
- Cada funcionalidad nueva: pruebas de **servicio** (reglas) y de **pantalla** (guarda realmente en la base). **No se considera terminada una función solo porque tenga interfaz.**
- Fixtures en `tests/conftest.py`: `sistema` (datos temporales + migraciones), `db`, `admin`, `operador`, `client`, `hacer_login()`, `token_csrf()`.
- **Datos de prueba claramente ficticios.** No copiar nada del Excel real.
- Si se cambia una regla de negocio, **actualizar la prueba y documentarlo** en `docs/reglas_de_negocio.md`; no debilitar pruebas para que pasen.

**Versionado y documentación**
- Subir `APP_VERSION` (`app/core/config.py`) en cada entrega.
- Mantener actualizados `README.md`, `docs/reglas_de_negocio.md` y `docs/decisiones.md`.

### 6.4 Procedimiento para migraciones (comandos exactos)

```bash
export SERMAR_DATA_DIR=/tmp/sermar_gen && rm -rf "$SERMAR_DATA_DIR"
python - <<'EOF'
from app.core.migraciones import _config
from alembic import command
command.upgrade(_config(), "head")          # deja la base temporal en la última revisión
EOF
alembic revision --autogenerate -m "descripcion" --rev-id 0009   # la siguiente libre (0001-0007 en main, 0008 en la 0.8.0; la notebook del taller, en 0007 según el usuario)
# Revisar el archivo generado: modo batch, nombres de constraints, sqlite_where en índices parciales.
python -m pytest tests/test_migraciones.py   # el esquema de los modelos debe coincidir con las migraciones
```
(Los comandos de arriba usan una base **temporal** solo para generar la migración, fuera del proyecto; en Windows usar una carpeta de `%TEMP%` en lugar de `/tmp`. No es una base de desarrollo paralela: se descarta después.)

Después **probar la migración sobre una base poblada** (no solo vacía): sobre una copia temporal de `H:\SERMAR-LIMPIO\data` fuera del proyecto, o directamente sobre la base de desarrollo después de hacer un backup (`scripts\sermar.bat backup`). Abrir la app (`with TestClient(crear_app(False))` ejecuta el arranque con backup previo y migración) y verificar con `PRAGMA integrity_check` y `PRAGMA foreign_key_check`.

Las migraciones `0005` y `0006` son el modelo a seguir (la `0007` sigue el mismo esquema, con una verificación final más simple): corren dentro de un `SAVEPOINT`, verifican al terminar tablas, índices y triggers, se detienen sin tocar nada ante restos o datos inesperados, y tienen su propio archivo de pruebas de cortes y reintentos (`tests/test_migracion_000N.py`).

### 6.5 Pruebas que debe ejecutar

| Cuándo | Qué |
|---|---|
| Siempre, antes y después de cada cambio | `.venv\Scripts\python.exe -m pytest` (suite completa, ≈ 9 min desde `0.6.0`; no usa `data\` ni el Tailscale real) |
| Si se toca la recepción digital | Los 8 archivos de la recepción (§6.2 filas 19 y 20) y, después, **prueba manual** en la notebook del taller con un celular con datos móviles |
| Al terminar un módulo | Las pruebas del módulo y las de la tabla §6.2 que toquen lo modificado |
| Si cambia el modelo | `tests/test_migraciones.py` y la verificación sobre una copia poblada (§6.4) |
| Si cambian dependencias | Crear un entorno **limpio** solo desde `requirements.txt` y correr la suite (lección de E3) |
| Si cambia algo visual o de HTMX | **Verificación manual en un navegador** (las pruebas automáticas no la cubren) |
| Entrega al usuario | Pruebas pasando + lista de archivos creados/modificados + qué se verificó y qué no |

### 6.6 Archivos y carpetas que NO debe modificar sin autorización

| Ruta | Motivo |
|---|---|
| `migrations/versions/0001`–`0008` | **Ya aplicadas** en bases reales (hasta la `0007`, en la notebook del taller; la `0008`, en esta copia). Corregir siempre con una migración nueva |
| `data/` | En esta copia son datos de desarrollo: se pueden usar para pruebas, pero no se borran ni se recrean por iniciativa propia y **nunca se versionan** (pueden tener datos personales). La base de la notebook del taller no se toca desde acá |
| `data/config/secret.key`, `.env` | Secretos |
| `data/config/settings.json` (`recepcion_hostname`) y `data/config/taller.json` | Configuración **propia de cada PC** (identidad Tailscale, datos del taller). No se versionan ni se copian de esta copia a la notebook |
| `app/core/procesos.py`, `app/services/servicio_recepcion.py`, `app/services/tailscale.py` | Cierre seguro y publicación: un cambio puede exponer el CRM o dejar procesos sueltos. Requieren las pruebas de §6.2 fila 20 y prueba manual |
| `docs/CERTIFICADO_MODELO.doc` | Tiene datos del taller y metadatos personales; solo en la PC (ignorado por git) |
| `Clientes.xlsx` (original del usuario; no está en `H:\SERMAR-LIMPIO`) | No se modifica nunca ni entra al repositorio; el importador trabaja sobre una copia |
| `app/models/constantes.py` (valores existentes) | Se guardan en la base con `CHECK`; renombrar rompe datos |
| `app/core/dinero.py` | Semántica fiscal y de redondeo pendiente de revisar con el contador |
| `app/services/backup.py` y `migrations/env.py` | Protegen los datos; cambios requieren pruebas de restauración y de migración |
| `requirements.txt` (versiones fijadas) | Cambios deben verificarse en un entorno limpio |
| Pruebas que codifican reglas de negocio | No relajarlas; si una regla cambia, el usuario debe aprobarlo |
| `docs/decisiones.md` | Registra decisiones del usuario |
| `.gitignore` (líneas de `data/`, `Clientes*.xlsx`, `*.db`) | Evitan filtrar datos reales |

### 6.7 Reglas de trabajo impuestas por el usuario

El usuario pidió explícitamente, y debe seguir respetándose:

1. Antes de implementar un bloque, revisar dependencias y modelos existentes.
2. No duplicar funcionalidades ni modificar innecesariamente código que funciona.
3. Ejecutar las pruebas al terminar cada módulo o grupo de funcionalidades.
4. Corregir errores antes de continuar cuando afecten la integridad o funcionalidades existentes.
5. **No eliminar ni simplificar reglas de negocio para acelerar.**
6. Conservar todos los historiales y relaciones del diseño original.
7. Actualizar README y documentación técnica.
8. Informar archivos creados/modificados, pruebas ejecutadas y resultados.
9. No usar datos ficticios en producción **ni datos reales en pruebas**.
10. No considerar terminada una funcionalidad por tener interfaz: debe guardar realmente los datos.
11. Si una decisión de arquitectura impide avanzar, **explicarla y proponer una solución antes de cambios destructivos**.
12. Quiere avanzar de forma continua sin pedir aprobación entre subetapas **cuando las decisiones ya están definidas**.

---

## 7. Primera tarea recomendada

### 7.1 Dónde quedó exactamente el desarrollo

- **Último trabajo funcional (25/12/2026):** versión `0.11.0`, logo y colores de SERMAR en pantallas, hojas imprimibles, presupuestos y certificado (rama `cobranzas-detalle`, sin migración). Auditada (25/12/2026, por otra sesión: sin fallas críticas, altas ni medias; 5 bajas, corregidas). **Falta** que la pruebe el usuario y una impresión en papel.
- *En la misma rama* (25/12/2026): versión `0.10.0`, Cobranzas con el trabajo y los días de deuda (rama `cobranzas-detalle`, sin migración). 762 pruebas: todas aprobadas, ninguna omitida. **Falta** que la pruebe el usuario.
- *Antecedente* (25/12/2026): versión `0.9.0`, orden de trabajo más simple (rama `orden-mas-simple`): cuatro estados, pantalla por bloques, aviso si hay texto sin guardar y observaciones del certificado tomadas de «Trabajo realizado». 733 pruebas: 731 aprobadas y 2 omitidas. Revisada en Edge con datos ficticios y **auditada** (25/12/2026, por otra sesión: sin fallas críticas ni altas; 1 media y 6 bajas, corregidas salvo una que se dejó a propósito: sin licencia, el bloque para cargarla queda cerrado con una etiqueta). Probada por el usuario e integrada en `main` (PR #5).
- *Antecedente* (24/12/2026): versión `0.8.0`, simplificación de precintos, certificados y órdenes, en la rama `simplificacion-precintos-certificados-ordenes` (sale de `19dba2f`). 717 pruebas: 715 aprobadas y 2 omitidas. Probada a mano por el usuario en esta copia y **auditada** (24/12/2026: sin fallas críticas ni altas; hallazgos corregidos salvo los que son decisión del usuario, ver `docs/decisiones.md`). **Falta:** integrar en `main` y llevarla a la notebook del taller (§3.11). **P2 sigue pendiente.**
- *Antecedente (19/11/2026):* versión `0.7.0`, **Certificados de precintado** (migración `0007`), **ya integrada en `main`** y publicada en `origin/main` (`085bb9c`, §3.9). Se desarrolló en la rama `certificados-precintado`, que hoy coincide con `main`. Última verificación: **786 pruebas aprobadas y 1 omitida** (23/12/2026). **Falta:** verificación manual en navegador y del PDF impreso, y llevarla a la notebook del taller (allí la `0007` no está aplicada; §3.11).
- *Antecedente (19/11/2026):* `0.6.0`, **Recepción digital por QR con Tailscale Funnel** (§3.10), desarrollada en la rama `recepcion-digital` sobre **Tarifadas y certificados** `0.5.0`: primero se publicó con Cloudflare Tunnel (`695817a`) y luego se reemplazó por Tailscale Funnel (`b295783`). Probada por el usuario en la notebook del taller. Integrada en `main` por *fast-forward* (`f23d8cc`) con 753 pruebas aprobadas y 1 omitida.
- **No hay trabajo a medio hacer en el código.** Cada entrega pasó la suite completa.
- *Antecedente (10-11/11/2026):* el último trabajo entregado era `0.4.5` (`SERMAR_eliminar.zip`: eliminación de órdenes y presupuestos), seguido de T0; 269 aprobadas y 1 omitida.
- **El Bloque 1 (etapas 4 y 5) está completo.** El Bloque 2 **no se inició**: no hay tablas, rutas ni plantillas de agenda, seguimiento comercial ni reportes.
- **Conversación pendiente con el usuario:** el agente anterior le preguntó «¿Arranco el Bloque 2?» y el usuario respondió pidiendo este informe de transferencia. También quedó sin respuesta una consulta menor (cómo identificar mejor una unidad en las listas de órdenes: hoy se muestra «Licencia · patente · reloj»).
- Según el informe del 10/11/2026, **el usuario aún no había probado** las tres últimas entregas (orden por licencia, edición de vínculos, eliminación). Confirmar con el usuario si eso cambió.

### 7.2 Próximo trabajo, en orden

**Paso 1 — Tarea T0: COMPLETADA.** *Antecedente* de lo que se pidió: entorno limpio y suite pasando; datos reales de las pruebas (P1) reemplazados por valores claramente ficticios (patentes `ZZ…`, relojes `90001…`, precintos `800001…`) sin cambiar el comportamiento; `.gitignore` excluyendo `data/`, `Clientes*.xlsx`, `*.db` y `.env`; repositorio Git con commit base. Estado actual en §3.9.

**Paso 1 bis — Tarifadas y Recepción digital: COMPLETADAS** (`0.5.0` y `0.6.0`), pedidas por el usuario. Integradas en `main` el 19/11/2026 (`f23d8cc`, §3.9).

**Paso 1 ter — Certificados de precintado (`0.7.0`): IMPLEMENTADO e integrado en `main`** (`085bb9c`, 19/11/2026), pedido por el usuario. Queda pendiente su verificación manual (navegador y PDF impreso) y su instalación en la notebook del taller con el procedimiento de §3.11; hacerlo solo cuando el usuario lo pida.

**Propuestas del 25/12/2026** (a partir de lo que contó el usuario: 2 o 3 trabajos por día, todo desde la notebook, tarifas cargadas como Reparación, no usa Compraventas ni copias externas, la recepción por QR queda para después). **Hechas en la `0.9.0`:** ordenar la orden, cuatro estados, texto del certificado. **Hecha en la `0.10.0`:** Cobranzas. **Descartada por ahora por el usuario:** botón de aviso por WhatsApp. **Esperan decisión:** corregir P2; menú más corto; cargar un trabajo terminado en una sola pantalla; botón «Hacer copia ahora».

**Próxima prioridad: pendiente de definir con el usuario (Q11).** No hay una tarea elegida. No empezar ninguna (tampoco el Bloque 2) hasta que el usuario la defina. Los pasos siguientes quedan como **antecedente** del plan original.

**Paso 2 — T1 y T2: COMPLETADAS** (según el usuario, 19/11/2026). **P2 sigue pendiente de resolución y verificación** (§4.2). *Antecedente* de lo que se pidió: Iniciar el servidor a mano (`run.bat`, puerto 8000) sobre la copia de desarrollo, abrir el sistema en un navegador, recorrer §3.8 y confirmar o descartar P2 (consola del navegador con las herramientas de desarrollo). Corregirlo si se confirma. Cerrar el servidor al terminar.

**Paso 3 — *Antecedente:* recomendación del informe original (10/11/2026), nunca confirmada por el usuario: Bloque 2.1 (T4), gestión de usuarios y seguridad.** No es la próxima tarea: la prioridad la define el usuario (Q11). Se recomendaba porque:
- Hoy el alta de usuarios y el restablecimiento de contraseñas solo se hacen por línea de comandos, y el usuario no tiene cómo cambiar su propia contraseña.
- Es una pieza pequeña, no requiere migración (el modelo `Usuario` ya tiene `activo`, `rol` y `sesion_version`) y reutiliza `app/services/usuarios.py`.
- Es prerrequisito de los permisos que usarán reportes y backups.

*(Recomendación del informe original, **no vigente**: la próxima prioridad la define el usuario (Q11). Los criterios de T4 se conservan como referencia por si el usuario la elige.)*

**Criterios de aceptación de T4:**
- Un administrador puede crear usuarios (usuario, nombre, rol, contraseña inicial), editar nombre y rol, desactivar y reactivar, y restablecer la contraseña de otro.
- Cualquier usuario puede cambiar su propia contraseña pidiendo la actual; al cambiarla se invalidan sus otras sesiones (`sesion_version`).
- **No se puede desactivar ni quitar el rol de administrador al último administrador activo.**
- Un operador recibe 403 en todas esas pantallas y no ve el enlace.
- Existe una vista de solo lectura del registro de actividad (`registro_actividad`) para administradores, con filtros básicos y paginación.
- Rutas con CSRF; reglas de contraseña existentes (`validar_password`); registro en auditoría de cada operación.
- Pruebas de servicio y de pantalla; `README.md` y `docs/reglas_de_negocio.md` actualizados; versión subida (la siguiente libre: `0.8.0`; *antecedente:* este criterio decía `0.5.0`, que terminó usándose para Tarifadas, y después `0.7.0`, usada para Certificados de precintado).

**Paso 4 en adelante** (*antecedente*): T5, T6, T7, T8, T9, T10 y T14 según §5.2, siempre que el usuario los elija.

---

## Apéndice A — Inventario de pruebas (762 pruebas: todas aprobadas, ninguna omitida; 25/12/2026)

*Antecedentes:* el 24/12/2026, en `0.8.0`, 717 (715 aprobadas, 2 omitidas); el 23/12/2026, en `0.7.0`, 787 (786 aprobadas, 1 omitida); el 17/11/2026 eran 393 (392 aprobadas, 1 omitida); el 19/11/2026, en `0.6.0`, 754 (753 aprobadas, 1 omitida). Los números por archivo salen de la corrida del 25/12/2026 (34 archivos).

| Archivo | N.º | Qué protege |
|---|---|---|
| `tests/test_core.py` | 17 | Normalización de texto, dinero (centavos, formato argentino), IVA |
| `tests/test_modelos_integridad.py` | 17 | Restricciones de la base: vigentes, claves foráneas, precintos, estados |
| `tests/test_secuencias.py` | 3 | Numeración OT-AAAA-0001 y concurrencia |
| `tests/test_auth.py` | 16 | Argon2id, bloqueo, login/logout, CSRF, permisos, cabeceras |
| `tests/test_backup.py` | 15 | Backup, verificación, restauración, destino externo, retención |
| `tests/test_migraciones.py` | 4 | Esquema = migraciones; índices parciales; triggers de conservación presentes (detecta si una migración futura los pierde) |
| `tests/test_migracion_0005.py` | 12 | Migración `0005` ante cortes: vuelta atrás completa ante un error, limpieza segura de restos vacíos de un intento anterior, detención sin tocar nada si hay datos o estructura distinta, reintentos, `integrity_check` y `foreign_key_check` (bases temporales) |
| `tests/test_servicios_modulos.py` | 18 | Clientes, licencias, vehículos, equipos, búsqueda global, paginación |
| `tests/test_importacion.py` | 18 | Importador de Excel |
| `tests/test_web.py` | 13 | Pantallas de la Etapa 3 y formularios |
| `tests/test_operaciones_equipos.py` | 24 | Precintos, asignaciones, propiedad, compraventa |
| `tests/test_taller.py` | 33 | Servicios, inventario, órdenes, presupuestos, pagos, adjuntos |
| `tests/test_web_taller.py` | 18 | Flujos del Bloque 1 por HTTP |
| `tests/test_unidades.py` | 17 | Varias unidades por licencia |
| `tests/test_orden_presupuesto.py` | 7 | Presupuesto vinculado a orden, pagos |
| `tests/test_orden_vinculos.py` | 18 | Vínculos automáticos y edición de la orden |
| `tests/test_orden_por_licencia.py` | 15 | Orden por número de licencia |
| `tests/test_eliminar.py` | 22 | Eliminación de órdenes y presupuestos |
| `tests/test_higiene_datos.py` | 14 | Higiene de privacidad: los archivos versionados de `tests/`, `docs/` y los `.md` de la raíz no deben tener datos reales. Exige patentes de ejemplo claramente ficticias (empiezan con «ZZ», o con números repetidos, 000 o 123) y números de 5 a 7 cifras (relojes, precintos) que empiecen con 8 o 9, los rangos reservados para pruebas. Desde el 17/11/2026 también: ningún CUIT/CUIL válido; teléfonos de ejemplo con «499» después del código de área; documentos `.doc`/`.docx` publicables revisados por dentro (texto y metadatos de autor/empresa); no se publican planillas. No guarda datos reales. La revisión con lista corre siempre con valores inventados; si `SERMAR_HIGIENE_LISTA` apunta a un archivo de valores reales **fuera** del repositorio, la revisa además |
| `tests/test_datos_taller.py` | 21 | Datos del taller del certificado: solo desde `data/config/taller.json` local, nunca del código versionado |
| `tests/test_migracion_0006.py` | 20 | Migración `0006`: estructura, coherencia con los modelos, cortes, reintento y vuelta atrás (bases temporales) |
| `tests/test_recepciones.py` | 43 | Reglas del servicio de recepciones: validación, coincidencias, estados, orden de trabajo, certificado |
| `tests/test_recepcion_publica.py` | 22 | Formulario público por HTTP (sin login), aplicación pública separada y panel interno |
| `tests/test_servicio_recepcion.py` | 49 | Habilitación, supervisor real con Tailscale simulado, correcciones de auditoría A2-A3 y M1-M3 |
| `tests/test_tailscale_funnel.py` | 165 | Tailscale Funnel: firma del ejecutable, identidad, estado de Serve/Funnel, verificación periódica, cookie `Secure`, IP del visitante, ajustes viejos de Cloudflare ignorados |
| `tests/test_recepcion_config_y_carreras.py` | 11 | Carreras entre iniciar y detener, con pausas reproducibles en el arranque |
| `tests/test_auditoria_recepcion.py` | 24 | Regresiones de la auditoría independiente de la recepción (M4, B1-B4, O1, O3, O5, O6) |
| `tests/test_certificado_orden.py` | 28 | Certificado rápido de la orden: datos prellenados, edición sin tocar fichas, textos raros o larguísimos, copia como adjunto, pantallas y permisos |
| `tests/test_modulos_retirados.py` | 9 | Tarifadas y Certificados de precintado retirados: migración `0008` (ida, vuelta, corte, reintento), datos y triggers conservados, rutas inexistentes |
| `tests/test_telefonos.py` | 14 | Normalización de teléfonos (WhatsApp) |
| `tests/test_actualizador.py` | 11 | Actualizador: notebook simulada (código `0.7.0` real, datos ficticios, repositorio local como GitHub): primera vez, sin novedades, programa abierto, sin conexión, archivos modificados, fallas, vuelta atrás |
| `tests/test_orden_simple.py` | 15 | Orden más simple: cuatro estados, estados viejos agrupados sin reescribirse, pantalla por bloques, permisos, confirmaciones, texto del certificado |
| `tests/test_cobranzas.py` | 8 | Cobranzas: días desde que se terminó, orden de la lista, trabajo mostrado, total por cliente, pantalla |
| `tests/test_identidad.py` | 19 | Logo en pantallas, formulario del QR, cartel, hojas y certificado; observaciones iguales que sin logo; imagen ausente, cortada o dañada; botones que borran; contraste |
| `tests/test_js_navegador.py` | 2 | Cobranzas entra completa a 1024 px; `app.js` real en Edge sin ventana, con la CSP de SERMAR: confirmaciones en formulario y botón, y aviso de cambios sin guardar. Se omite si no hay Edge |

Las pruebas de la recepción **nunca** usan `data\`, los puertos 8000/8001 ni el Tailscale real (`tests/ayudantes/tailscale_falso.py`, `tests/ayudantes/supervisor_prueba.py`, `conftest.sin_tailscale_real`).

**Lo que estas pruebas NO cubren:** JavaScript/HTMX en navegador, apariencia, impresión, scripts `.bat`, la instalación de la notebook del taller, carga desde celular, restauración con el servidor en marcha, rendimiento con grandes volúmenes, **Tailscale real**, el QR impreso escaneado con datos móviles. (Desde el 11/11/2026 la suite sí corre en Windows con Python 3.11.9.)

## Apéndice B — Rutas HTTP (120 del CRM + 6 de la aplicación pública = 126)

*Antecedentes:* hasta `0.4.5` eran 103; en `0.6.0`, 134 + 6; en `0.7.0`, 140 + 6. Conteo del 24/12/2026 por decoradores `@router.*` de `app/api/`.

Todas exigen sesión salvo `GET /salud`, `GET /login`, `POST /login` y `/static/*`. Los `POST` exigen CSRF.

| Módulo (`app/api/`) | Rutas |
|---|---|
| `auth.py` (5) | `GET /salud`, `GET/POST /login`, `POST /logout`, `GET /` |
| `clientes.py` (6) | `/clientes`, `/clientes/nuevo`, `/clientes/{id}`, `/clientes/{id}/editar` |
| `licencias.py` (8) | `/licencias`, `/licencias/nueva`, `/licencias/{id}`, `POST …/editar`, `POST …/asignacion`, `POST …/retirar-unidad`, `POST …/cambiar-titular` |
| `vehiculos.py` (6) | `/vehiculos`, `…/nuevo`, `…/{id}`, `…/{id}/editar` |
| `equipos.py` (7) | `/equipos`, `…/nuevo`, `…/{id}`, `…/{id}/editar`, `POST …/{id}/precinto` |
| `revision.py` (2) | `GET /revision`, `POST /revision/{id}` |
| `buscar.py` (2) | `GET /buscar`, `GET /buscar/rapida` |
| `importar.py` (9) | `/importar`, `POST /importar/subir`, `/importar/{id}`, `POST …/analizar`, `…/revision`, `POST …/rehacer`, `POST …/confirmar`, `…/informe`, `…/informe.csv` (**admin**) |
| `ordenes.py` (19) | `/ordenes`, `…/por-licencia`, `…/unidades`, `…/nueva`, `…/{id}`, `…/{id}/imprimir`, `POST …/editar`, `POST …/vinculos`, `POST …/estado`, `POST …/items`, `POST …/items/{item}/quitar`, `POST …/precinto`, `POST …/asignacion`, `POST …/copiar-presupuesto`, `GET/POST …/{id}/certificado`, `GET/POST …/{id}/eliminar` (**admin**) |
| `presupuestos.py` (12) | `/presupuestos`, `…/nuevo`, `…/{id}`, `…/{id}/imprimir`, `POST …/editar`, `…/estado`, `…/items`, `…/items/{item}/quitar`, `…/vincular`, `GET/POST …/{id}/eliminar` (**admin**) |
| `inventario.py` (7) | `/inventario`, `…/nuevo`, `…/{id}`, `…/{id}/editar`, `POST …/{id}/movimiento` |
| `servicios.py` (6) | `/servicios`, `…/nuevo` (**admin**), `…/{id}`, `POST …/editar` y `POST …/precio` (**admin**) |
| `compraventas.py` (6) | `/compraventas`, `…/nueva`, `…/{id}`, `POST …/concretar`, `POST …/anular` |
| `cobranzas.py` (6) | `GET /cobranzas`, `POST /pagos`, `POST /pagos/{id}/anular` (**admin**), `POST /adjuntos/nuevo/{tipo}/{id}`, `GET /adjuntos/{id}/archivo`, `POST /adjuntos/{id}/eliminar` |
| `backups.py` (4) | `GET/POST /api/backups`, `POST /api/backups/{nombre}/verificar`, `PUT /api/backups/configuracion` (**admin**, JSON, requieren `X-CSRF-Token`) |
| `recepciones.py` (15) | `/recepciones`, `…/servicio` (GET/POST), `POST …/direccion`, `…/qr`, `…/qr.svg`, `…/qr.png`, `…/cartel`, `…/{id}`, `POST …/{id}/estado`, `…/vincular`, `…/contacto`, `…/observaciones`, `…/telefono-ficha`, `…/generar-ot` |
| **Aplicación pública** `recepcion_publica.py` (6) | `GET /recepcion/salud`, `GET /recepcion`, `POST /recepcion/revisar`, `POST /recepcion/corregir`, `POST /recepcion/confirmar`, `GET /recepcion/listo`. **Sin login**, con CSRF; solo las sirve `crear_app_publica` en `127.0.0.1:8001` |

## Apéndice C — Comandos de referencia

```bash
# CLI de administración (en Windows: scripts\sermar.bat <comando>)
python scripts/sermar.py crear-admin [--usuario U] [--nombre N] [--rol administrador|operador]
python scripts/sermar.py reset-password --usuario U
python scripts/sermar.py estado
python scripts/sermar.py backup
python scripts/sermar.py listar-backups
python scripts/sermar.py verificar-backup RUTA.zip
python scripts/sermar.py restaurar RUTA.zip [--con-configuracion]     # con el servidor DETENIDO; pide escribir RESTAURAR
python scripts/sermar.py config-backup [--externo RUTA | --sin-externo] [--auto si|no] [--cada-horas N] [--retencion N]

# Migraciones
alembic current                      # (con SERMAR_DATA_DIR apuntando a la base que se quiere inspeccionar)
alembic revision --autogenerate -m "texto" --rev-id 0008   # la siguiente libre

# Recepción digital (Windows)
run_recepcion.bat --sin-tunel        # probar el formulario en 127.0.0.1:8001 sin publicar
run_recepcion.bat                    # publicar con Tailscale Funnel (solo en la PC con la identidad verificada)
stop_recepcion.bat                   # pedir el cierre
# Nunca: tailscale funnel reset · tailscale funnel --bg · publicar el puerto 8000

# Pruebas
python -m pytest                     # suite completa (~9 min)
python -m pytest tests/test_eliminar.py -k "pagos"   # un subconjunto
```

## Apéndice D — Glosario

| Término | Significado |
|---|---|
| **Licencia** | Número de licencia municipal de taxi |
| **Titular** | Persona que figura como titular de una licencia (una `entidad`) |
| **ID_RELOJ** | Número de chapa identificatoria del taxímetro (no único) |
| **Precinto** | Sello colocado en el taxímetro; se guarda solo el último número, que puede repetirse |
| **Unidad** | Una fila vigente de `asignaciones`: un vehículo y/o un taxímetro en servicio en una licencia |
| **Vigente** | Período abierto (`fecha_fin` vacía) |
| **Chapa** | Elemento visual: licencias, patentes e ID_RELOJ se muestran como placas |
| **OT / PR** | Prefijos de numeración de órdenes de trabajo y presupuestos |
| **Retenida** | Fila del importador que no se importó por duplicado o conflicto |
| **FUL-MAR / DIGITAC** | Marcas de taxímetros |
| **ARCA** | Organismo fiscal argentino (no hay integración) |
| **Campaña / tarifada** (módulo retirado en la `0.8.0`) | Actualización de tarifas de un período; cada taxímetro incorporado tiene un renglón y un certificado |
| **Certificado de precintado** (módulo retirado en la `0.8.0`) | Constancia `CP-AAAA-0001` que se emite cuando se coloca un precinto nuevo (rotura de precinto o nueva instalación); se anula, no se borra |
| **Recepción** | Datos que deja un cliente desde el formulario público del QR; no es una orden hasta que el taller la genera |
| **Tailscale Funnel** | Servicio de Tailscale que publica por HTTPS, con el nombre `NOMBRE.RED.ts.net` de la PC, un puerto local |
| **Supervisor** | Proceso de `run_recepcion.bat` que abre, vigila y cierra el formulario público y Funnel |

## Apéndice E — Estructura del Excel de origen (sin datos)

Archivo `Clientes.xlsx`, hoja `verdaderos`, columnas: `LICENCIA`, `ID_RELOJ`, `MARCA_RELOJ`, `TITULAR`, `PRECINTO`, `AUTO_MARCA`, `PATENTE`. Hay además columnas al final con encabezado vacío (el importador las recorta). El archivo **no está en el proyecto ni debe estarlo**.

## Apéndice F — Lista de verificación de la transferencia

Estado al 11/11/2026, en `H:\SERMAR-LIMPIO`:

- [x] Entorno con `.venv` (Python 3.11.9); **269 pruebas aprobadas y 1 omitida** (11/11/2026). *Actualización 17/11/2026: 392 aprobadas y 1 omitida en la rama `tarifadas-certificados`.* *No se recreó el `.venv` desde cero en esta verificación.*
- [x] **T0 completada**: sin datos reales en `tests/` (controlado por `tests/test_higiene_datos.py`), repositorio Git con historial saneado y publicado en `origin` (§3.9).
- [x] `data/`, `Clientes*.xlsx`, `.env` y `secret.key` **no** están en el repositorio (`.gitignore`). `Clientes.xlsx` no está en la carpeta de trabajo.
- [x] Entorno de desarrollo definido por el usuario (§3.9): una sola base en `H:\SERMAR-LIMPIO\data`, puerto 8000, servidor apagado salvo para probar.
- [ ] Cada agente nuevo lee `README.md`, `docs/reglas_de_negocio.md`, `docs/decisiones.md` y este informe antes de empezar.
- [ ] Se confirman con el usuario las decisiones abiertas de §5.1 (Q1–Q9 y Q11) que correspondan antes de empezar cada tarea.

Actualización al 19/11/2026:

- [x] Acordar cómo se llevarán las próximas versiones a la **notebook del taller**: **desde GitHub con `actualizar.bat`** (§3.11; aprobado el 24/12/2026). *Antecedentes:* copia selectiva de carpetas (19/11/2026); hasta `0.4.5` se entregaba un `.zip` que reemplazaba el código **sin pisar `data/` ni `.venv`**; al arrancar, el sistema migra solo y hace backup previo.
- [x] Suite: **753 aprobadas y 1 omitida** en `recepcion-digital` (≈ 9 min). *Antecedente: valía para `0.6.0`; la referencia vigente está en la actualización al 23/12/2026, más abajo.*
- [x] Tarifadas (`0.5.0`) y Recepción digital con Tailscale Funnel (`0.6.0`) **integradas en `main`** (la Recepción digital se desarrolló en `recepcion-digital`). Probada por el usuario en la notebook del taller; migración `0006` aplicada allí.
- [x] Cloudflare eliminado del código, los ajustes y las pruebas.
- [x] `settings.json` (identidad Tailscale), `taller.json` y `CERTIFICADO_MODELO.doc` fuera del repositorio.
- [x] `recepcion-digital` integrada en `main` (*fast-forward*, sin commit de merge) y publicada: `origin/main` = `f23d8cc` (§3.9). La suite se ejecutó antes de la integración, no después.
- [x] T0, T1 y T2 completadas (T1 y T2 según lo informado por el usuario).
- [ ] P2 (5 `onchange` en línea bloqueados por la CSP): pendiente de resolución y verificación (§4.2).
- [x] Fila de Cloudflare de `docs/decisiones.md` marcada como reemplazada (P23).
- [ ] Revisar legalmente el aviso de privacidad (P20).
- [ ] Definir con el usuario la próxima prioridad (Q11).

Actualización al 23/12/2026:

- [x] Certificados de precintado (`0.7.0`, migración `0007`) **integrados en `main`** por *fast-forward*: `main` = `origin/main` = `certificados-precintado` = `085bb9c` (§3.9).
- [x] Suite: 787 pruebas, **786 aprobadas y 1 omitida** sobre `085bb9c` (≈ 9 min).
- [x] Documentación integrada en `main` por el pull request #1 (merge `50d963c`, 23/12/2026; solo archivos `.md`).
- [x] Base de la copia de desarrollo en `0007`, `integrity_check = ok` (solo lectura).
- [x] Documentación alineada con el repositorio (rama `docs/actualizar-estado-070`, solo `.md`).
- [ ] Verificación manual de los certificados de precintado en navegador y del PDF impreso.
- [x] `0.7.0` en la notebook del taller (confirmado por el usuario el 24/12/2026).
- [ ] Llevar la `0.8.0` a la notebook del taller con `primera_vez.bat` (`docs/actualizar_notebook.md`).
- [ ] P2 sigue pendiente de resolución y verificación (§4.2).
- [ ] Definir con el usuario la próxima prioridad (Q11). El Bloque 2 no se inició.
