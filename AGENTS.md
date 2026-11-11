# SERMAR CRM — instrucciones para agentes de código

Aplicación web local (FastAPI + Jinja2 + HTMX + SQLite) para un taller de taxímetros de Comodoro Rivadavia, Argentina.
Corre en una notebook Windows y se usa desde el navegador en la red local. **Está en uso real**: hay un usuario probándola a diario.

## Antes de tocar nada

1. Leer **`docs/INFORME_CONTINUIDAD.md`** completo (estado, decisiones, riesgos, plan). Es la fuente de verdad.
2. Leer `README.md`, `docs/reglas_de_negocio.md` y `docs/decisiones.md`.
3. Ejecutar `python -m pytest` y confirmar que pasan **265 pruebas**.
4. Trabajar **siempre** con `SERMAR_DATA_DIR` apuntando a una carpeta temporal/de desarrollo. Nunca usar los datos reales.

## Primera tarea (obligatoria): T0 — higiene previa

Las pruebas de `tests/` contienen **datos reales** copiados de un Excel de clientes (nombres, una patente, números de reloj y de precinto). Reemplazarlos por valores claramente ficticios **sin cambiar el comportamiento**, y luego `git init` (el proyecto no está versionado). Detalle y archivos/líneas en el informe, §4.2 (P1) y §7.2.

## Reglas que no se negocian

- La lógica de negocio va en `app/services/`; las rutas (`app/api/`) solo reciben y responden.
- **Dinero en centavos enteros.** Nunca `float`.
- **No borrar datos**: se cierran períodos (`fecha_fin`) o se anula con motivo. Única excepción: eliminar órdenes y presupuestos (solo administradores, con confirmación).
- «Vigente» = `fecha_fin IS NULL`. Fecha `NULL` = desconocida; **no se inventan datos**.
- **No editar migraciones ya aplicadas** (`migrations/versions/0001`–`0004`): crear una nueva. Probarla sobre una **copia de una base poblada**.
- No tocar `data/`, `.env`, `data/config/secret.key` ni `Clientes.xlsx`.
- **No relajar reglas de negocio ni debilitar pruebas** para avanzar. Si una regla cambia, lo aprueba el usuario.
- Toda ruta POST lleva CSRF. **Sin JavaScript en línea** (la CSP lo bloquea): usar `data-*` en `app/static/js/app.js` o HTMX.
- `flash()` reasigna la lista de la sesión; no mutar la sesión «por dentro».
- Una función no está terminada porque tenga interfaz: debe **guardar realmente** y tener pruebas de servicio y de pantalla.
- Datos de prueba **ficticios**. Mensajes y código en español, tono simple para personas sin conocimientos informáticos.
- Verificar dependencias en un **entorno limpio** creado solo desde `requirements.txt`.

## Comandos

```bash
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export SERMAR_DATA_DIR=./data_dev                      # Windows: set SERMAR_DATA_DIR=data_dev
python scripts/sermar.py crear-admin                   # usuario de desarrollo
python -m uvicorn app.main:crear_app --factory --port 8000
python -m pytest                                       # suite completa (~80 s)
```

## Lo que las pruebas NO cubren

JavaScript/HTMX en navegador, apariencia, impresión, Windows, Python 3.11, fotos desde celular, restauración con el servidor corriendo. **Eso hay que verificarlo a mano** (informe §3.8).

## Decisiones que requieren al usuario

Ver informe §5.1 (Q1–Q9). Ante la duda, **preguntar; no suponer.**
