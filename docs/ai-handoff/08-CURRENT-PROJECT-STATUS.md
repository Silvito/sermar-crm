# SERMAR — Estado real del proyecto (auditoría de continuidad)

> **Nota (instantánea histórica):** este informe es una fotografía del proyecto **al 23/12/2026**, tomada antes de
> alinear la documentación. No se actualiza. Después de la alineación documental (rama `docs/actualizar-estado-070`),
> la **fuente de verdad vigente** es `PROJECT_HANDOFF.md` junto con `AGENTS.md`/`CLAUDE.md`. La incoherencia
> documental sobre `main` que se describe abajo (hallazgo 1, §5.1 y §7 paso 1) **quedó resuelta** en esa alineación;
> P2 **sigue pendiente**.

**Fecha de la auditoría:** 23/12/2026
**Alcance:** `H:\SERMAR-LIMPIO`, rama `certificados-precintado`, HEAD `085bb9c` (`feat: agregar certificados de precintado`).
**Modalidad:** **solo lectura**. No se modificaron archivos de código, documentos existentes, migraciones, configuración ni datos; no se ejecutaron migraciones ni se conectó hardware. La suite de pruebas se corrió con `PYTHONDONTWRITEBYTECODE=1` y `-p no:cacheprovider` para no dejar artefactos. `git status` quedó limpio y `data\database\sermar.db` no cambió.

> **Ubicación del informe:** se pidió `docs/ai-handoff/08-CURRENT-PROJECT-STATUS.md`. La carpeta `docs/ai-handoff/` no existía en el árbol ni en el historial de Git, por lo que **no se sobrescribió ningún documento**; se creó esa ruta nueva.

---

## 1. Resumen ejecutivo

SERMAR es hoy un **CRM administrativo local completo para la ficha y el taller**, con tres módulos agregados después del Bloque 1: **Tarifadas y certificados (`0.5.0`)**, **Recepción digital por QR con Tailscale Funnel (`0.6.0`)** y **Certificados de precintado (`0.7.0`)**. No hay trabajo a medio hacer en el código: cada módulo tiene servicios, rutas, plantillas, migración y pruebas.

**Dónde se detuvo el desarrollo:** el 19/11/2026 con `0.7.0` (certificados de precintado). El **Bloque 2 no se inició** (no existen tablas, rutas ni pantallas de agenda, seguimiento comercial ni reportes). La prioridad siguiente está **pendiente de decisión del usuario**; no se debe arrancar ninguna tarea nueva sin esa definición.

**Tres hallazgos principales de esta auditoría:**

1. **Incoherencia documental sobre `main` y la versión:** `AGENTS.md`, `CLAUDE.md` y `PROJECT_HANDOFF.md` afirman que `0.7.0` está «en la rama `certificados-precintado`, sin integrar en `main`» y que `main` tiene `753` pruebas. En el repositorio real, **`main`, `origin/main` y `certificados-precintado` apuntan al mismo commit `085bb9c`** (`APP_VERSION = "0.7.0"`), es decir, `0.7.0` **sí está integrada y publicada en `origin/main`**. Las referencias de pruebas de esos documentos (y el Apéndice A y B del informe) quedaron desactualizadas. **[Resuelto después de esta auditoría:** esos documentos ya se alinearon con el repositorio.**]**
2. **P2 sigue pendiente y comprobado en código:** los **5 atributos `onchange="this.form.submit()"`** continúan en las plantillas y la CSP (`app/main.py:26`) no permite JavaScript en línea. Los filtros/selector de hoja de esas pantallas no recargan en navegador; las pruebas automáticas no lo detectan porque no ejecutan JS.
3. **No existe ninguna integración con taxímetros** (Ful-Mar Tango XP u otro modelo): ni código, ni dependencias, ni experimentos, ni rastro en todo el historial de Git. El proyecto es estrictamente administrativo; «FUL-MAR» y «DIGITAC» son solo valores de marca.

**Verificación de pruebas (ejecutada hoy):** **787 tests recogidos → 786 aprobados y 1 omitida**, coincidiendo exactamente con la referencia de `AGENTS.md`/`CLAUDE.md` para esta rama. La omitida es la comparación optativa con una lista local de datos reales (`tests/test_higiene_datos.py:254`). Hay un aviso de deprecación de `httpx`/Starlette en `TestClient` (P11). Duración: ~9 min, sobre todo por pruebas con procesos reales del supervisor.

**Base de datos de desarrollo (`data\database\sermar.db`, solo lectura):** revisión Alembic `0007`, `PRAGMA integrity_check = ok`, `foreign_key_check` sin violaciones, **35 tablas en `sqlite_master`** (34 de negocio + `alembic_version`), **15 triggers** y **67 índices**. Población de desarrollo: 185 licencias, 185 equipos, 185 vehículos, 4 órdenes de trabajo, 2 usuarios, 2 recepciones, 3 certificados de tarifa y 1 certificado de precintado. **No se verificó la notebook del taller** (otra máquina; allí el usuario informó que aplicó `0006`, por lo que la `0007` todavía no estaría aplicada).

---

## 2. Estado de Git y entorno (hechos verificados)

| Elemento | Estado real |
|---|---|
| HEAD actual | `085bb9c` (`certificados-precintado`) |
| `main` y `origin/main` | `085bb9c` — **idénticos a HEAD** (no hay divergencia ni commits sin integrar) |
| Otras ramas locales | `recepcion-digital` en `0371b6b` y `tarifadas-certificados` en `5789d73`, ambas ya integradas en `main`; no aportan código pendiente |
| Tags / stash | Ninguno |
| `git status` | Limpio |
| `APP_VERSION` | `"0.7.0"` (`app/core/config.py:19`) |
| Entorno | Windows 11, Python 3.11.9 en `.venv`, pytest 9.2.0 |
| Dependencias | 11 de producción en `requirements.txt` (todas usadas), 2 de desarrollo en `requirements-dev.txt`; sin dependencias de hardware |
| Servidor | Apagado (no se inició durante la auditoría) |
| `AGENTS.md` vs `CLAUDE.md` | Idénticos |

---

## 3. Matriz funcional (estado real, con evidencia)

Leyenda: **Implementado** = código + pruebas; **Parcial** = funciona pero falta parte de lo pedido en la especificación; **Pendiente** = sin implementar; **Por verificar** = implementado pero sin verificación manual/documentada; **Obsoleto** = reemplazado o sin uso; **Experimental** = solo hipótesis/oferta técnica, no hay código.

| Módulo / requisito | Estado | Evidencia y observaciones |
|---|---|---|
| Login/logout, Argon2id, sesiones, roles, CSRF, bloqueo por intentos, cabeceras de seguridad | **Implementado** | `app/services/usuarios.py`, `app/core/seguridad.py`, `app/api/auth.py`, `app/api/deps.py`, `app/main.py:26-50`; 16 tests en `test_auth.py` |
| Clientes / titulares, licencias, vehículos, taxímetros (alta, edición, búsqueda, fichas) | **Parcial** | Fichas completas en lo esencial; faltan en fichas los listados pedidos por la especificación (compraventas del cliente, órdenes de la licencia, historial técnico del vehículo, historial completo de precintos en la licencia); no se edita el número de licencia (P9, P8) |
| Búsqueda global y «Para revisar» (alertas) | **Implementado** | `app/api/buscar.py`, `app/services/busqueda.py`, `app/api/revision.py`, `app/services/alertas.py` |
| Operaciones sobre equipos: unidades por licencia, precintos, propiedad, excepciones de vehículo | **Implementado** | `app/services/asignaciones.py`, `precintos.py`, `propiedad.py`, `transacciones.py` |
| Importación del Excel (lotes, mapeo, revisión, confirmación, informe CSV) | **Implementado** | `app/services/importacion.py`, `app/api/importar.py`, `docs/importacion.md`; 18 tests en `test_importacion.py` |
| Órdenes de trabajo (por licencia, renglones, estados, entrega con reglas, vínculos editables, impresión, eliminación admin) | **Implementado** | `app/services/ordenes.py`, `app/api/ordenes.py`; 6 archivos de tests dedicados; numeración concurrente `OT-AAAA-0001` |
| Presupuestos, pagos, cobranzas, anulación con motivo | **Parcial** | Implementado y probado; **no hay reporte que use el costo congelado por renglón** («separar ingresos de costos» queda sin salida) |
| Inventario y libro de movimientos; servicios y tarifario | **Implementado** | `app/services/inventario.py`, `servicios.py`; tarifario editable solo por administrador |
| Adjuntos (fotos y documentos, validación de firma y tamaño) | **Parcial** | Implementado; **no admite `.heic`/`.heif`** de iPhone (P3) |
| Dashboard | **Parcial** | Indicadores, saldos y 3 botones rápidos (`app/services/dashboard.py`); falta «clientes pendientes de seguimiento» (depende de Bloque 2) |
| Backup/restauración y programador automático | **Parcial** | Motor sólido y probado (`app/services/backup.py`, `backup_auto.py`, CLI `scripts/sermar.py`); **sin pantalla web**, restauración solo por CLI con sistema detenido (P6), sin «exportación de información» |
| Usuarios y seguridad (perfil de usuario) | **Parcial** | Alta y reseteo solo por CLI; **sin pantalla de usuarios, ni cambio de contraseña propio, ni consulta de `registro_actividad`** (P5) |
| Configuración (IVA por defecto, ajustes) | **Parcial** | Valores en `data/config/settings.json`, **sin pantalla ni comando**; solo `config-backup` para claves de backup (P4) |
| **Tarifadas y certificados (`0.5.0`)** | **Implementado** | Campañas, orden de cambio de tarifa, PDF propio guardado inmutable, versiones, WhatsApp asistido, estados, triggers de conservación; `app/services/tarifadas.py`, `certificado_pdf.py`; 106 tests |
| **Recepción digital por QR (`0.6.0`)** | **Implementado** | Aplicación y proceso aparte (`crear_app_publica`, `127.0.0.1:8001`), habilitación administrativa, formulario con CSRF/límites, panel interno, QR `segno`, supervisor con Tailscale Funnel en primer plano; ~224 tests con Tailscale simulado |
| **Certificados de precintado (`0.7.0`)** | **Implementado / Por verificar** | 33 tests de servicio, pantallas y migración `0007`; número `CP-AAAA-0001`, mismo PDF que tarifadas, anulación admin con reemplazo; **sin verificación manual en navegador ni del PDF impreso** |
| **Filtros con `onchange` inline (5 pantallas)** | **Pendiente (P2)** | Ver §5.1 |
| Agenda (turnos, instalaciones, recordatorios) | **Pendiente** | Sin tablas, rutas ni plantillas (Bloque 2.5) |
| Seguimiento comercial y campañas de renovación | **Pendiente** | Sin tablas ni pantallas (Bloque 2.6); además no hay fecha de instalación para los equipos importados (P17) |
| Reportes y exportación CSV general | **Pendiente** | Solo existe el CSV del informe del importador (Bloque 2.4) |
| Pantalla de usuarios, de backups/restauración, de configuración, vista de auditoría | **Pendiente** | Bloque 2.1–2.3 |
| Fusión de clientes duplicados | **Pendiente (opcional)** | No pedida explícitamente; surgió del importador |
| Docker Compose | **Pendiente (opcional)** | Era opcional en la especificación |
| Cloudflare Tunnel | **Obsoleto** | Reemplazado por Tailscale Funnel en `b295783`; no queda código activo, solo comentarios, pruebas de regresión y texto histórico en documentos |
| `docs/CERTIFICADO_MODELO.doc` | **Obsoleto (no usado)** | Modelo original Word con datos del taller; excluido de Git por `.gitignore`; el PDF lo genera `app/services/certificado_pdf.py` |
| Ramas `recepcion-digital` y `tarifadas-certificados` | **Obsoletas como trabajo pendiente** | Ya integradas en `main`; solo conservan valor histórico |
| Integración de hardware / protocolo de taxímetro | **No existe (ver §6)** | Ningún rastro en árbol ni historial |
| Oferta de lectura/escritura de taxímetro Tango XP | **Experimental / no ofrecida en código** | No hay implementación, diseño ni dependencia; requiere definición previa con el usuario (§6) |

---

## 4. Calidad técnica y arquitectura

**Fortalezas verificadas:**

- **Base de datos coherente:** `Base.metadata` declara 34 tablas, 90 FK, 67 índices, 13 unique y 63 CHECK. Las migraciones `0001`→`0007` forman una cadena lineal y `compare_metadata(ctx, Base.metadata) == []` (`tests/test_migraciones.py:17-20`). Coinciden 34/34 `create_table` con los CHECK de los modelos. **11 índices parciales (9 únicos)** protegen la regla «vigente = `fecha_fin IS NULL`» y **15 triggers** conservan constancias (8 en `0005`, 4 en `0006`, 3 en `0007`).
- **Dinero y reglas:** centavos enteros (`app/core/dinero.py`), IVA en puntos básicos; la lógica de negocio vive mayoritariamente en `app/services/`; «no borrar datos» salvo la excepción administrativa de órdenes/presupuestos, con desvinculación explícita antes del borrado.
- **Migraciones defensivas:** `0005`, `0006` y `0007` usan `SAVEPOINT`, verificación estructural y backup automático `premigracion` (`app/services/inicializacion.py:43-46`); `env.py` desactiva FKs para *batch* y ejecuta `foreign_key_check` al final; `0006`/`0007` niegan el *downgrade* si hay constancias emitidas.
- **Seguridad del CRM y de la recepción:** CSRF en todos los POST (`app/api/deps.py:32-41`), Argon2id, `sesion_version` para invalidar sesiones, CSP sin `unsafe-inline` para scripts, `nosniff`, `frame-ancestors 'none'`, cookie de la app pública con clave derivada y `https_only` decidido por el supervisor, `X-Forwarded-For` solo con `Tailscale-Funnel-Request: ?1`, límite de 32 KB en el formulario público, supervisor con mutex/evento/Job Object sin cierres por PID arbitrarios.
- **Suite automatizada amplia:** 787 tests, 1.533 `assert`, datos ficticios exigidos por `tests/test_higiene_datos.py`, fixture aislada en `tmp_path` (`tests/conftest.py:45-54`) que nunca toca `data\`.

**Debilidades y deuda técnica (con evidencia):**

| # | Hallazgo | Evidencia | Impacto |
|---|---|---|---|
| 1 | **P2: 5 `onchange` inline bloqueados por CSP** | `app/main.py:26`; `app/templates/revision/lista.html:8`, `importar/mapeo.html:7`, `importar/revision.html:23`, `compraventas/lista.html:7,8` | Media-alta: filtros y selector de hoja no recargan; verificado en código, **no** en consola de navegador |
| 2 | **Lógica y commits en capa HTTP** (rompe la convención D1) | `app/api/certificados_precinto.py:42-81` (consultas y validaciones de negocio en GET), `app/api/comun.py:39`, `auth.py:68`, `backups.py:43,67`, `importar.py:88`, `recepciones.py:86` | Mantenibilidad / pruebas unitarias |
| 3 | **Patrones de commit/rollback duplicados y funciones largas** | `app/api/recepcion_publica.py:265-287`, `recepciones.py:84-94`, `importar.py:99-108`; `importacion.analizar` (122 líneas), `certificado_pdf.generar` (119), `asignaciones.cambiar` (84); `servicio_recepcion.py` (727 líneas) | Mantenibilidad |
| 4 | **Errores sin traza en tres puntos** | `app/api/importar.py:105-108`, `app/api/deps.py:38`, `app/api/recepcion_publica.py:284-287` (solo `type(exc).__name__`) | Dificulta diagnosticar fallos reales |
| 5 | **Lectura de archivos sin límite previo** | `app/api/importar.py:31` y `app/api/cobranzas.py:58` hacen `await archivo.read()` antes de validar tamaño en el servicio (20 MB / 15 MB) | Riesgo de memoria (rutas internas autenticadas) |
| 6 | **Validaciones defensivas incompletas** | `app/services/importacion.py:82-83` compone ruta sin verificar contención; `app/api/revision.py:31` redirige a `referer` sin validar destino; `cargar_settings` (`config.py:148-157`) filtra claves pero no valida valores de un `settings.json` editado | Baja-media (sin exploit demostrado) |
| 7 | **Restauración `--con-configuracion` copia `recepcion_hostname`** | `app/services/backup.py:244-245,423-433`, `scripts/sermar.py:150` | **Riesgo operativo alto si se usa desde un backup de desarrollo sobre la notebook**: sobrescribe la identidad Tailscale de esa PC (prohibido por `AGENTS.md`). Por defecto va desactivado |
| 8 | **Backup en caliente de `uploads`** | `backup.py:239-243` solo captura `FileNotFoundError`; en Windows un archivo abierto puede dar `PermissionError`. `adjuntos.eliminar_todos` desvincula el archivo antes del commit | Posible fallo de backup o huérfano ante rollback |
| 9 | **Verificación estructural más débil en `0007`** | `0007:56-65` comprueba existencia de tabla/índices/triggers, pero no `sqlite_where`, columnas, FKs ni SQL de triggers (a diferencia de `0005:128-199`) | Mitigado por `test_migraciones.py` y `test_certificados_precinto.py:440-466` |
| 10 | **Índices ausentes en consultas de `certificados_precinto`** | `certificados_precinto.py:112-113` filtra por `precinto_id` sin `anulado_en IS NULL`, y por `precinto_correccion_id`/`licencia_id` sin índice | Escaneos completos; impacto mínimo al volumen actual del taller |
| 11 | **Avisos de deprecación e imports sin uso** | `StarletteDeprecationWarning` en `TestClient` (P11); ~20 imports sin uso | Baja |
| 12 | **Suite lenta (~9 min)** | ~224 tests de supervisor/funnel con subprocess, sockets y `time.sleep` (P22) | Iteración diaria lenta; existe posibilidad de fragilidad por temporización |

No se encontraron módulos huérfanos en `app/` ni `scripts/`; `app/models/normalizacion.py` está vivo por sus `event.listen`. No queda código de Cloudflare activo.

---

## 5. Problemas y pendientes priorizados

### 5.1 Bloqueantes / de mayor prioridad técnica

- **P2 (Media-alta, pendiente):** confirmar en consola del navegador y corregir los 5 `onchange` inline sin JavaScript en línea (p. ej. `data-*` manejado en `app/static/js/app.js` o HTMX), con prueba que verifique que ninguna plantilla usa atributos de evento inline.
- ~~**Incoherencia de documentación y Git (alta para la continuidad):**~~ **Resuelto por la alineación documental posterior a esta auditoría.** Lo que se pedía era actualizar `AGENTS.md`, `CLAUDE.md` y `PROJECT_HANDOFF.md` para reflejar que `0.7.0` **ya está en `main`/`origin/main`**, que la referencia de pruebas es **786 aprobadas + 1 omitida** (no 753) y que el Apéndice B lista **140 rutas del CRM + 6 de la app pública** (no 134 + 6); el informe también describe `main` en `0371b6b`/`0.6.0` y la §7.1 dice que el último trabajo funcional fue `0.6.0`.
- **Verificación de `0.7.0` en la notebook del taller:** la migración `0007` **no está aplicada allá** (el usuario informó `0006`). requiere backup, copia selectiva sin `.venv\` ni `data\` (sin copiar `recepcion_hostname` de desarrollo), revisión de `0007`, inicio, verificación de pantallas y PDF impreso, y prueba del QR con datos móviles.
- **P6 (Media):** no exponer restauración web sin resolver el modo mantenimiento; hoy solo CLI con el sistema detenido.
- **P20 (Media, legal):** revisar jurídicamente el aviso de privacidad de la recepción digital (`app/services/recepciones.py: AVISO_VERSION`) antes del uso habitual con clientes.
- **P13 (Media):** confirmar que `data\` en la notebook está en disco fijo local (WAL en unidad extraíble o de red puede dañarse); Q8 sigue sin responder.
- **P21 (Media):** dependencia de Tailscale (versión/cuenta/identidad cambia el QR).

### 5.2 Decisiones del usuario aún abiertas (de `PROJECT_HANDOFF.md` §5.1)

Q1 (arrancar o no Bloque 2 y en qué orden), Q2 (qué ve el operador de lo financiero), Q3 (facturación mensual = cobrado o entregado), Q4 (criterios de segmentación comercial sin fecha de instalación), Q5 (fotos HEIC), Q6 (mantener patente única), Q7 (criterio fiscal del IVA con el contador), Q8 (unidad de `data\` en la notebook), Q9 (cantidad y roles de usuarios reales), Q11 (**próxima prioridad**).

### 5.3 Lo que las pruebas NO cubren (verificación manual pendiente)

JavaScript/HTMX en navegador y la CSP sobre los 5 filtros (P2), apariencia responsive, impresión de órdenes/presupuestos y del PDF de certificados, scripts `.bat` no usados, pendrive y restauración real, Tailscale real (solo simulado en tests), QR impreso escaneado con datos móviles, carga de fotos desde celular, concurrencia real de dos personas, rendimiento con volumen alto, instalación y revisión de la notebook del taller, reinicio de Windows con la recepción abierta, y el aviso legal de privacidad.

---

## 6. Estado real de la integración con taxímetros (Ful-Mar Tango XP)

**Conclusión verificada: no existe ninguna integración ni experimento de comunicación con taxímetros en SERMAR.**

Búsqueda exhaustiva sobre el árbol completo, todos los commits de `git log --all` (`df774c1` → `085bb9c`, 19 commits), `git log --all -S` y `git grep` sobre todos los objetos de todos los refs, nombres de archivos, `reflog`, sin stash ni tags:

| Término | Resultado real |
|---|---|
| `FUL-MAR`, `DIGITAC` | **Solo valores de marca** de taxímetro (`app/models/equipo.py:30`, `app/services/equipos.py:13,15`, `docs/importacion.md:24`, tests). Sin modelo «Tango XP» ni «Tangonet» |
| `USB` | **Solo pendrive / unidad externa** para backups (`app/core/config.py:104`, `app/services/backup.py:8,120,130`, `README.md:34`) |
| `puerto`, `socket` | **Solo HTTP/TCP** del CRM (8000), recepción (8001) y Tailscale Funnel |
| `Tango`, `Tango XP`, `Tangonet`, `pyserial`, `COM1..COM9`, `RS232`, `2G`, `3G`, `GSM`, `modem`, `baud`, `no-TX`, `firmware`, `adaptador USB/serial`, `Bluetooth`, `hardware` | **Cero coincidencias** en código, documentos, pruebas, dependencias o historial de Git |

No se conectó ni modificó ningún hardware durante esta auditoría. Cualquier trabajo futuro en esa línea sería **desarrollo nuevo desde cero** y exigiría, antes de escribir código: (a) especificación del protocolo y modelo exacto del equipo, (b) decisión explícita sobre límites de seguridad (p. ej. no transmitir ni alterar parámetros de tarifa o de no-TX sin autorización), (c) dependencia serial y prueba sobre banco de pruebas aislado, y (d) política de respaldo/auditoría de cada lectura o escritura al taxímetro. **No se recomienda encararlo sin que el usuario lo pida y aporte la documentación técnica del equipo.**

---

## 7. Recomendación de próximos pasos (sin ejecución)

No se inició ninguna implementación. Orden recomendado para que el usuario decida:

1. **Alinear documentación con el repositorio** (corregir el estado de `main`/`0.7.0`, la referencia de pruebas y los apéndices del `PROJECT_HANDOFF.md`; **hecho después de esta auditoría**) y **cerrar P2** con su prueba de regresión (**sigue pendiente**). Es bajo riesgo, no toca el modelo de datos y elimina un defecto visible en pantalla y una contradicción que puede llevar a otro agente a trabajar sobre una rama equivocada.
2. **Verificar `0.7.0` en la notebook del taller** siguiendo `PROJECT_HANDOFF.md` §3.11 (backup → copia selectiva sin `.venv\`, `data\` ni identidad Tailscale → revisar `0007` → probar certificado de precintado, PDF impreso y QR externo). Es condición previa para dar por terminado `0.7.0` en producción.
3. **Elegir la próxima funcionalidad (Q11).** Si el objetivo es completar la administración del sistema sin migración nueva, la opción más contenida es **Bloque 2.1 — Usuarios y registro de actividad** (reutiliza `app/services/usuarios.py`; resuelve P5; habilita permisos para reportes y backups), seguida de **Bloque 2.2 — Configuración** (P4). Si el objetivo es información de gestión, corresponde **Bloque 2.4 — Reportes + CSV**, que depende de las decisiones Q2 y Q3.
4. **Dejar para más adelante la restauración web (T6)** hasta diseñar el modo mantenimiento (P6), y **no encarar integración de hardware** sin una petición explícita y documentación del taxímetro.

**Recomendación técnica:** mantener la arquitectura actual (FastAPI + Jinja2 + HTMX + SQLite WAL, lógica en `app/services/`, dos procesos separados para CRM y recepción), no relajar la CSP ni las reglas de negocio, y no introducir nuevas dependencias salvo una necesidad concreta. Antes de cualquier cambio, ejecutar la suite completa y comparar con **786 aprobadas + 1 omitida**.

---

## 8. Fuentes consultadas

`PROJECT_HANDOFF.md`, `AGENTS.md`, `CLAUDE.md`, `README.md`, `docs/reglas_de_negocio.md`, `docs/decisiones.md`, `docs/importacion.md`, `docs/migracion_a_otra_pc.md`, `docs/taller.ejemplo.json`, `app/main.py`, `app/core/*`, `app/models/*`, `app/services/*`, `app/api/*`, `app/static/js/app.js`, `app/templates/*`, `migrations/env.py`, `migrations/versions/0001`–`0007`, `tests/*`, `scripts/*`, `requirements*.txt`, `.env.example`, `.gitignore`, `pytest.ini`, `alembic.ini`, `run*.bat`, `stop_recepcion.bat`, estado Git e introspección de solo lectura de `data\database\sermar.db`.
