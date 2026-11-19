# SERMAR CRM — instrucciones para agentes de código

Aplicación web local (FastAPI + Jinja2 + HTMX + SQLite) para un taller de taxímetros de Comodoro Rivadavia, Argentina.
En producción corre en la notebook del taller y se usa desde el navegador en la red local.

> `CLAUDE.md` y `AGENTS.md` tienen **el mismo contenido** (uno lo lee Claude Code y el otro los demás agentes).
> Si se cambia uno, cambiar el otro igual.

## Entorno vigente (decidido por el usuario el 11/11/2026)

- **Carpeta de trabajo:** `H:\SERMAR-LIMPIO`. La carpeta anterior `H:\SERMAR` ya no existe.
- **Repositorio:** Git, rama `main`, remoto `origin` (GitHub). Ver `PROJECT_HANDOFF.md` §3.9.
- **Una sola base de datos:** `H:\SERMAR-LIMPIO\data` (la carpeta por defecto; no se define `SERMAR_DATA_DIR`).
  **No** crear `data_dev`, `data-dev` ni otras bases separadas.
- **Esta es una copia de desarrollo.** Sus datos se pueden modificar, recrear o usar para pruebas; no hay información
  operativa que conservar. Aun así, no borrar ni recrear datos por iniciativa propia: hacerlo cuando la tarea lo pida.
- **La base operativa importante está en la notebook del taller** (la usa el padre del usuario). Es otra máquina.
  No confundirla con esta copia ni dar por hecho que lo que se ve acá es lo que hay allá.
- **Servidor:** puerto **8000**. Permanece **apagado** mientras se desarrolla. Se inicia a mano solo para probar una
  funcionalidad y se cierra al terminar.
- Las pruebas automáticas **no usan** `data\`: el fixture `sistema` de `tests/conftest.py` crea una carpeta temporal.

## Antes de tocar nada

1. Leer **`PROJECT_HANDOFF.md`** («Informe técnico de continuidad») completo: estado, decisiones, riesgos y plan.
   Es la fuente de verdad.
2. Leer `README.md`, `docs/reglas_de_negocio.md` y `docs/decisiones.md`.
3. Ejecutar `.venv\Scripts\python.exe -m pytest` y confirmar **392 pruebas aprobadas y 1 omitida**
   (última verificación: 17/11/2026, Windows, Python 3.11.9, rama `tarifadas-certificados`; en `main` eran 269 y 1). La omitida es la comparación opcional con una lista
   local de datos reales (`tests/test_higiene_datos.py`).
4. Confirmar `git status` limpio y que `main` coincide con `origin/main`.

## Estado de las tareas

- **T0 — higiene previa: COMPLETADA.** Las pruebas usan datos ficticios, hay una prueba que lo controla
  (`tests/test_higiene_datos.py`), el repositorio está en Git con el historial saneado y publicado en `origin`.
- **Siguiente:** T1 y T2 (verificación en navegador y filtros `onchange` bloqueados por la CSP, P2), con el usuario.
  Antes de empezar el Bloque 2, confirmar el orden con el usuario (Q1). Detalle en el informe, §5 y §7.

## Reglas que no se negocian

- La lógica de negocio va en `app/services/`; las rutas (`app/api/`) solo reciben y responden.
- **Dinero en centavos enteros.** Nunca `float`.
- **No borrar datos**: se cierran períodos (`fecha_fin`) o se anula con motivo. Única excepción: eliminar órdenes y presupuestos (solo administradores, con confirmación).
- «Vigente» = `fecha_fin IS NULL`. Fecha `NULL` = desconocida; **no se inventan datos**.
- **No editar migraciones ya aplicadas** (`migrations/versions/0001`–`0004`): crear una nueva. Probarla sobre una
  **base poblada**: una copia temporal fuera del proyecto, o la base de esta copia de desarrollo después de un backup.
- No versionar ni compartir `data/`, `.env`, `data/config/secret.key` ni `Clientes*.xlsx` (`.gitignore` los excluye;
  no tocar esas líneas). `data/` puede tener datos personales copiados del Excel real.
- **No relajar reglas de negocio ni debilitar pruebas** para avanzar. Si una regla cambia, lo aprueba el usuario.
- Toda ruta POST lleva CSRF. **Sin JavaScript en línea** (la CSP lo bloquea): usar `data-*` en `app/static/js/app.js` o HTMX.
- `flash()` reasigna la lista de la sesión; no mutar la sesión «por dentro».
- Una función no está terminada porque tenga interfaz: debe **guardar realmente** y tener pruebas de servicio y de pantalla.
- Datos de prueba **ficticios** (patentes `ZZ…` o con números repetidos; relojes `9xxxx`; precintos `8xxxxx`).
  Mensajes y código en español, tono simple para personas sin conocimientos informáticos.
- Verificar dependencias en un **entorno limpio** creado solo desde `requirements.txt`.
- Git: trabajar en una rama; no hacer `push` ni otras operaciones remotas sin que el usuario lo pida.

## Comandos (Windows, desde `H:\SERMAR-LIMPIO`)

```bat
python -m venv .venv                                    :: solo si falta .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest                      :: suite completa (~60-90 s), no usa data\
scripts\sermar.bat crear-admin                          :: usuario nuevo en la base de data\
run.bat                                                 :: inicia el servidor en el puerto 8000; cerrar la ventana al terminar
```

## Lo que las pruebas NO cubren

JavaScript/HTMX en navegador, apariencia, impresión, fotos desde celular, restauración con el servidor corriendo, la
instalación de la notebook del taller. **Eso hay que verificarlo a mano** (informe §3.8).

## Decisiones que requieren al usuario

Ver informe §5.1 (Q1–Q9). Ante la duda, **preguntar; no suponer.**
