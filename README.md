# SERMAR · Gestión integral de taller

Aplicación web local para administrar el taller (clientes, licencias, vehículos, taxímetros,
órdenes de trabajo, inventario, presupuestos, agenda y reportes). Funciona sin Internet.

**Estado: Etapa 3 completa** — pantallas de clientes, licencias, vehículos y taxímetros, búsqueda global,
avisos para revisar e importador de Excel (sobre la base de la Etapa 2: login, backup y restauración).
Siguiente: Etapa 4 (asignaciones, propiedad, precintos y compraventa con sus pantallas).

## Instalación (Windows)

1. Instalar Python 3.11 o superior desde python.org (marcar "Add Python to PATH").
2. Doble clic en `scripts\install.bat`.
3. Crear el primer administrador: `scripts\sermar.bat crear-admin`
4. Iniciar el sistema: doble clic en `run.bat` y abrir http://localhost:8000
5. Desde otro equipo de la misma red: `http://IP-DE-LA-NOTEBOOK:8000`
   (ver la IP con `ipconfig`; conviene reservarla en el router). Si no conecta, permitir
   Python en el Firewall de Windows **solo para red privada**.

Nunca exponer el sistema a Internet.

## Dónde está la información

Todo vive en la carpeta `data\` (independiente del código):
`database\` (SQLite), `uploads\` (fotos y documentos), `backups\`, `exports\`, `imports\`,
`config\` (ajustes y clave de sesiones). Se puede mover con la variable `SERMAR_DATA_DIR` (ver `.env.example`).

## Backups

| Acción | Comando |
|---|---|
| Backup ahora | `scripts\sermar.bat backup` |
| Elegir pendrive/disco USB | `scripts\sermar.bat config-backup --externo E:\SERMAR_BACKUPS` |
| Backup automático | activo por defecto cada 24 h mientras el sistema esté abierto (`config-backup --auto si/no --cada-horas N`) |
| Ver backups | `scripts\sermar.bat listar-backups` |
| Verificar integridad | `scripts\sermar.bat verificar-backup RUTA.zip` |
| Restaurar | `scripts\sermar.bat restaurar RUTA.zip` (pide escribir RESTAURAR; hace antes un backup de seguridad) |

- Cada backup es un ZIP con fecha y hora: base (copia consistente), fotos/documentos, ajustes y un
  manifiesto con huellas SHA-256. No incluye la clave de sesiones.
- Si no hay unidad externa conectada, el sistema avisa que el backup quedó **solo en la notebook**.
- Restaurar con el sistema (`run.bat`) cerrado. También se puede restaurar un ZIP que esté en el pendrive.
- Migración a otra PC: ver `docs\migracion_a_otra_pc.md`.

## Uso diario

- **Buscador global** (arriba): nombre, número de licencia, patente, ID_RELOJ o número de precinto.
- **Chapas:** licencias y patentes se muestran como placas; los ID_RELOJ, como chapa oscura.
- **Para revisar:** datos dudosos (ID_RELOJ repetido, titular con nombre repetido, marca dudosa…). Nada se borra
  ni se corrige solo; cada aviso se cierra a mano como *Revisado* o *Descartar*.
- **Historial:** «actual» = período abierto; «fecha desconocida» = dato que no se conoce y no se inventó.
- Un taxímetro lleva **un solo precinto vigente**; cada cambio de tarifa o instalación nueva lo retira y registra otro.

## Importar el Excel (solo administradores)

`Importar Excel` → subir archivo → elegir hoja y columnas → *Revisar los datos* → *Importar ahora*.
Detalle en `docs/importacion.md`.

## Usuarios y seguridad

Contraseñas con Argon2id; sesiones firmadas (cookie HttpOnly, SameSite=Lax); bloqueo de 15 min tras
5 intentos fallidos; protección CSRF; registro de actividad (`registro_actividad`); cabeceras de seguridad.
Roles: `administrador` (todo) y `operador` (sin reportes financieros ni configuración; se aplicará con los módulos).
Olvidó una contraseña: `scripts\sermar.bat reset-password --usuario NOMBRE`.

## Desarrollo

```
python -m venv .venv && .venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
- `app/services/` concentra la lógica de negocio; `app/api/` solo recibe y responde.
- Migraciones: `alembic revision --autogenerate -m "descripcion"` (modo batch para SQLite).
  Al arrancar, si hay migraciones pendientes se hace antes un backup `sermar_premigracion_*`.
- Dinero siempre en **centavos enteros** (`app/core/dinero.py`).
- Los tests usan carpetas temporales y datos ficticios; nunca datos reales.

## Modelo de datos (resumen)

`entidades` (personas y organizaciones; SERMAR es la entidad propia) · `licencias` + `licencia_titulares`
(historial) · `vehiculos` · `equipos` + `propiedad_equipo` (historial) · `asignaciones` (licencia ↔ vehículo/equipo,
con historial) + `asignacion_excepciones` · `precintos` (historial) · `adjuntos` · `alertas_revision` ·
`secuencias` · `usuarios` · `registro_actividad`.
Vigente = `fecha_fin` vacía; fecha vacía = desconocida (no se inventa). Propiedad, instalación y ubicación
física de un equipo son conceptos separados. Las tablas de órdenes, inventario, presupuestos, etc. se
agregan en las etapas 4 a 6.
