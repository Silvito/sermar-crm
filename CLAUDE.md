# SERMAR CRM — instrucciones para agentes de código

Aplicación web local (FastAPI + Jinja2 + HTMX + SQLite) para un taller de taxímetros de Comodoro Rivadavia, Argentina.
En producción corre en la notebook del taller y se usa desde el navegador en la red local. Desde la versión `0.6.0`
tiene además una **recepción digital por QR**: un formulario público para celular, separado del CRM.

> `CLAUDE.md` y `AGENTS.md` tienen **el mismo contenido** (uno lo lee Claude Code y el otro los demás agentes).
> Si se cambia uno, cambiar el otro igual.

## Estado actual (actualizado el 25/12/2026)

- **Última versión:** `0.11.0`, en la rama `cobranzas-detalle` (sale de `main`, `73d92d7`; comprobar si ya se integró con `git log main`).
  Logo de SERMAR y colores de la marca en pantallas, hojas imprimibles, presupuestos y certificado PDF (originales en `logo\`, versiones usadas en
  `app/static/img/`). Rojo = marca y seleccionado; gris oscuro = botones; el borde rojo en un botón significa borrar o anular. No agregar botones rojos comunes.
  Incluye la `0.10.0`: Cobranzas muestra el trabajo y los días de deuda. Sin migración nueva. **Pruebas: 762 aprobadas y ninguna omitida** (25/12/2026).
  Las dos que se omitían (lista local de datos reales y Tailscale oficial) ahora corren siempre; si están la lista o Tailscale, los comprueban además.
- **Versión en `main`:** `0.9.0` (PR #5, 25/12/2026).
  Orden de trabajo más simple: cuatro estados (Ingresado, En reparación, Listo para entregar, Terminado), pantalla por bloques y observaciones del certificado
  tomadas de «Trabajo realizado». Sin migración nueva. **Pruebas: 731 aprobadas y 2 omitidas** (733; 25/12/2026, sin Tailscale).
- **Antes:** `0.8.0`, con el actualizador (PR #4, 24/12/2026). Simplifica precintos (solo el último, se pueden repetir), órdenes (Reparación,
  Diagnóstico y Nueva instalación; entrega sin exigencias) y certificados (formulario rápido desde la orden). **Retira**
  Tarifadas y Certificados de precintado, conservando sus tablas y filas.
- **Versión anterior:** `0.7.0`, integrada en `main` y publicada en `origin/main`.
  Su código es el del commit `085bb9c` (donde sigue la rama `certificados-precintado`); los commits
  siguientes en `main`, hasta `19dba2f`, son merges de pull requests **solo de documentación** (el primero, PR #1, el 23/12/2026).
  Ver el commit actual con `git log -1 main`.
- **Módulos incorporados después del Bloque 1:** Tarifadas y certificados (`0.5.0`), Recepción digital con
  Tailscale Funnel (`0.6.0`) y Certificados de precintado (`0.7.0`). Detalle en `PROJECT_HANDOFF.md` §3.1 y §3.10;
  certificados de precintado en `README.md` y `docs/reglas_de_negocio.md`.
- **Migraciones:** `0001` a `0008` (la `0008`, de la `0.8.0`, quita los triggers `trg_ordenes_tarifada_*`).
  La base de esta copia de desarrollo está en `0008` (aplicada el 24/12/2026 con autorización del usuario).
  La notebook del taller tiene la `0.7.0` (confirmado por el usuario el 24/12/2026); se espera su base en la `0007`.
- **Pruebas de referencia de la `0.8.0`:** **715 aprobadas y 2 omitidas** (717 pruebas; 24/12/2026, en esta copia, **sin Tailscale
  instalado**). Son 70 menos que en `0.7.0`: se fueron las 139 de los módulos retirados y se agregaron 69.
- **Pruebas de referencia de la `0.7.0`:** **786 aprobadas y 1 omitida** (787 pruebas), en unos **9 minutos** (último resultado
  verificado: 23/12/2026, Windows 11, Python 3.11.9, sobre `085bb9c`: vale igual para `main` y `certificados-precintado`).
  Es una referencia y cambia cuando se agregan pruebas: si da otro número, averiguar por qué antes de seguir. La
  omitida es la comparación opcional con una lista local de datos reales (`tests/test_higiene_datos.py`). En una PC
  **sin Tailscale instalado** se omite además `test_programa_oficial_instalado_se_acepta` y el resultado es 785 + 2.

## Entorno vigente (decidido por el usuario el 11/11/2026)

- **Carpeta de trabajo:** `H:\SERMAR-LIMPIO`. La carpeta anterior `H:\SERMAR` ya no existe.
- **Repositorio:** Git, rama `main`, remoto `origin` (GitHub). Ver `PROJECT_HANDOFF.md` §3.9.
- **Una sola base de datos:** `H:\SERMAR-LIMPIO\data` (la carpeta por defecto; no se define `SERMAR_DATA_DIR`).
  **No** crear `data_dev`, `data-dev` ni otras bases separadas.
- **Esta es una copia de desarrollo.** Sus datos se pueden modificar, recrear o usar para pruebas; no hay información
  operativa que conservar. Aun así, no borrar ni recrear datos por iniciativa propia: hacerlo cuando la tarea lo pida.
- **La base operativa importante está en la notebook del taller** (la usa el padre del usuario). Es otra máquina.
  No confundirla con esta copia ni dar por hecho que lo que se ve acá es lo que hay allá.
  **Nunca copiar datos de desarrollo (`data\`, backups, `settings.json`) sobre la notebook del taller.**
- **Servidor:** puerto **8000**. Permanece **apagado** mientras se desarrolla. Se inicia a mano solo para probar una
  funcionalidad y se cierra al terminar. Lo mismo vale para la recepción digital (`run_recepcion.bat`).
- Las pruebas automáticas **no usan** `data\`: el fixture `sistema` de `tests/conftest.py` crea una carpeta temporal.

## Arquitectura: CRM y recepción digital

Son **dos procesos independientes**:

| | CRM (`run.bat`) | Recepción digital (`run_recepcion.bat`) |
|---|---|---|
| Aplicación | `app.main:crear_app` | `app.main:crear_app_publica` (solo las rutas de `/recepcion`) |
| Dónde escucha | Puerto **8000**, red local del taller | **`127.0.0.1:8001`** (`recepcion_puerto`), solo esta PC |
| Exposición | **Ninguna a Internet** | Solo el formulario, publicado por **Tailscale Funnel** (HTTPS) |
| Cierre | Cerrar la ventana | Ctrl+C o `stop_recepcion.bat` |

- La recepción **no depende** del CRM para funcionar (sí de que la base esté actualizada) y el CRM funciona igual con
  la recepción cerrada. Para recibir envíos hacen falta **dos controles**: la **habilitación** administrativa en SERMAR
  (*Recepciones → Recepción digital*, solo administradores; viene deshabilitada) y el **servicio abierto** con
  `run_recepcion.bat`.
- `run_recepcion.bat` lanza un **supervisor** (`scripts/recepcion.py`, `app/services/servicio_recepcion.py`,
  `app/core/procesos.py`) que verifica todo antes de abrir, ejecuta `tailscale funnel http://127.0.0.1:<puerto>`
  **en primer plano** como proceso hijo y revisa la publicación cada 2 s. Usa mutex, evento y Job Object de Windows:
  si se cae una parte, se cierra todo. `--sin-tunel` sirve para probar sin publicar.
- **Identidad de cada PC:** el nombre de la PC en Tailscale (`NOMBRE.RED.ts.net`) lo verifica un administrador desde
  SERMAR y se guarda **solo ese nombre** en `recepcion_hostname`, dentro de `data/config/settings.json`, un archivo
  **local y no versionado**. Cada PC tiene el suyo. El QR de producción sale **de la notebook del taller**. Un cambio
  de identidad no se acepta solo: lo confirma un administrador.
- Detalle y reglas: `README.md` («Recepción digital con QR»), `docs/reglas_de_negocio.md`, `docs/decisiones.md`.

## Antes de tocar nada

1. Leer **`PROJECT_HANDOFF.md`** («Informe técnico de continuidad») completo: estado, decisiones, riesgos y plan.
   Es la fuente de verdad.
2. Leer `README.md`, `docs/reglas_de_negocio.md` y `docs/decisiones.md`.
3. Ejecutar `.venv\Scripts\python.exe -m pytest` y comparar con la referencia de «Estado actual» (según la
   versión de la rama).
4. Confirmar `git status` limpio y que `main` coincide con `origin/main`.

## Estado de las tareas

- **T0 — higiene previa: COMPLETADA.** Las pruebas usan datos ficticios, hay una prueba que lo controla
  (`tests/test_higiene_datos.py`), el repositorio está en Git con el historial saneado y publicado en `origin`.
- **T1 y T2: COMPLETADAS** según lo informado por el usuario (19/11/2026). T2 **no** se registra como una corrección
  técnica de P2.
- **P2 — PENDIENTE de resolución y verificación.** Las plantillas todavía tienen los 5 `onchange="this.form.submit()"`
  que la CSP bloquea; el usuario no recuerda si se corrigió antes. **Falla confirmada en Edge el 25/12/2026.** No afirmar que está corregido. Ver informe §4.2.
- **Tarifadas y certificados (`0.5.0`) y Recepción digital con Tailscale Funnel (`0.6.0`): COMPLETADAS**, probadas en
  desarrollo y en la notebook del taller según el usuario.
- **Certificados de precintado (`0.7.0`):** integrado en `main` y llevado a la notebook. **Retirado en la `0.8.0`**,
  igual que Tarifadas.
- **Simplificación (`0.8.0`): IMPLEMENTADA**, con pruebas, y probada a mano por el usuario en esta copia
  (24/12/2026: «funciona todo», sin detalle punto por punto). Auditada el mismo día y corregida. Falta llevarla a la notebook
  (`docs/actualizar_notebook.md`).
- **Integración con hardware de taxímetros:** no existe (ni código ni historial). No encararla sin pedido del usuario.
- **Orden más simple (`0.9.0`): COMPLETADA**, auditada, probada por el usuario e integrada en `main`. **Cobranzas con detalle (`0.10.0`) y
  logo y colores (`0.11.0`): IMPLEMENTADAS** en la rama `cobranzas-detalle`; falta que el usuario pruebe la `0.11.0`. Son parte de las 9 propuestas del 25/12/2026 (informe, §7.2); las demás esperan su decisión.
- **Próxima prioridad: pendiente de definir con el usuario.** No empezar ninguna tarea nueva (tampoco el Bloque 2) hasta
  que el usuario la defina. Detalle en el informe, §5 y §7.

## Actualizar la notebook del taller

**Desde GitHub, con `actualizar.bat`** (aprobado por el usuario el 24/12/2026; reemplaza a la copia de carpetas). Los pasos
para la persona están en `docs/actualizar_notebook.md`; cómo funciona, en el informe, §3.11.

- **Lo que se integra en `main` llega al taller** la próxima vez que abran `actualizar.bat`: integrar solo versiones probadas.
- La primera vez se usa `scripts\primera_vez.bat` desde un clon aparte; para deshacer, `scripts\volver_atras.bat`.
- El actualizador nunca toca `data\` (salvo backups y la restauración al volver atrás), `.env` ni `.venv\` (salvo instalar
  dependencias), no cierra programas y nunca usa `git clean`. No relajar esas reglas.
- Los `.bat` del actualizador van en **un solo bloque entre paréntesis** y en ASCII: se reemplazan a sí mismos mientras corren.
- **No copiar datos ni la identidad Tailscale** (`recepcion_hostname`) de una PC a otra.

## Reglas que no se negocian

- La lógica de negocio va en `app/services/`; las rutas (`app/api/`) solo reciben y responden.
- **Dinero en centavos enteros.** Nunca `float`.
- **No borrar datos**: se cierran períodos (`fecha_fin`) o se anula con motivo. Excepciones: eliminar órdenes y presupuestos (solo administradores, con confirmación) y el último precinto de cada
  reloj, que se sobrescribe (`0.8.0`; los precintos históricos se conservan). Tampoco borrar las tablas ni filas de los
  módulos retirados.
- «Vigente» = `fecha_fin IS NULL`. Fecha `NULL` = desconocida; **no se inventan datos**.
- **No editar migraciones ya aplicadas** (`migrations/versions/0001`–`0007`; tampoco la `0008` una vez aplicada): crear una nueva. Probarla sobre una
  **base poblada**: una copia temporal fuera del proyecto, o la base de esta copia de desarrollo después de un backup.
- No versionar ni compartir `data/`, `.env`, `data/config/secret.key`, `data/config/settings.json`,
  `data/config/taller.json`, `docs/CERTIFICADO_MODELO.doc` ni `Clientes*.xlsx` (`.gitignore` los excluye;
  no tocar esas líneas). `data/` puede tener datos personales copiados del Excel real.
- **No relajar reglas de negocio ni debilitar pruebas** para avanzar. Si una regla cambia, lo aprueba el usuario.
- Toda ruta POST lleva CSRF. **Sin JavaScript en línea** (la CSP lo bloquea): usar `data-*` en `app/static/js/app.js` o HTMX.
- `flash()` reasigna la lista de la sesión; no mutar la sesión «por dentro».
- Una función no está terminada porque tenga interfaz: debe **guardar realmente** y tener pruebas de servicio y de pantalla.
- Datos de prueba **ficticios** (patentes `ZZ…` o con números repetidos; relojes `9xxxx`; precintos `8xxxxx`).
  Mensajes y código en español, tono simple para personas sin conocimientos informáticos.
- Verificar dependencias en un **entorno limpio** creado solo desde `requirements.txt`.
- Git: trabajar en una rama; no hacer `push` ni otras operaciones remotas sin que el usuario lo pida.

### Recepción digital y Tailscale

- **Nunca publicar el puerto 8000** (el CRM) ni ningún otro destino que no sea el formulario en `127.0.0.1:<recepcion_puerto>`.
- **Nunca usar `tailscale funnel reset`**, `--bg` ni modificar configuraciones de Serve/Funnel que no haya abierto
  SERMAR. Si hay una publicación previa, SERMAR no abre y no la toca.
- No cerrar procesos por número (PID): el cierre va por el pedido de `stop_recepcion.bat` y el Job Object.
- No escribir a mano la dirección pública ni copiar `recepcion_hostname` de una PC a otra: se verifica en cada PC.
- Solo se ejecuta el `tailscale.exe` oficial de *Archivos de programa* con firma válida. Las pruebas usan
  `tests/ayudantes/tailscale_falso.py`, inyectado solo desde código de pruebas; no agregar ajustes para cambiar el ejecutable.
- La IP del visitante sale **solo** de `X-Forwarded-For` con `Tailscale-Funnel-Request: ?1`. Cloudflare ya no se usa
  (se eliminó el 18/11/2026); no reintroducirlo.

## Comandos (Windows, desde `H:\SERMAR-LIMPIO`)

```bat
python -m venv .venv                                    :: solo si falta .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest                      :: suite completa (~9 min), no usa data\
scripts\sermar.bat crear-admin                          :: usuario nuevo en la base de data\
run.bat                                                 :: CRM en el puerto 8000; cerrar la ventana al terminar
run_recepcion.bat --sin-tunel                           :: formulario en 127.0.0.1:8001 sin publicar (pruebas locales)
run_recepcion.bat                                       :: formulario publicado con Tailscale Funnel
stop_recepcion.bat                                      :: pide el cierre de la recepción abierta
```

## Lo que las pruebas NO cubren

JavaScript/HTMX en navegador (salvo las confirmaciones, el aviso de cambios sin guardar y el ancho de Cobranzas, que `tests/test_js_navegador.py` prueba en Edge), apariencia, impresión, fotos desde celular, restauración con el servidor corriendo, la
instalación de la notebook del taller (el actualizador se prueba sobre una simulada), **Tailscale real** (las pruebas usan un Tailscale simulado), el QR impreso
escaneado desde un celular con datos móviles y el reinicio de Windows con la recepción abierta. **Eso hay que verificarlo
a mano** (informe §3.8).

## Decisiones que requieren al usuario

Ver informe §5.1. Ante la duda, **preguntar; no suponer.**
