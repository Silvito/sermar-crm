# SERMAR · Gestión integral de taller

Aplicación web local para administrar el taller (clientes, licencias, vehículos, taxímetros,
órdenes de trabajo, inventario, presupuestos, agenda y reportes). Funciona sin Internet.

**Estado: Bloque 1 completo (Etapas 1 a 5).** Clientes, licencias, vehículos, taxímetros, importador de Excel,
operaciones sobre equipos (cambios de vehículo/taxímetro, precintos, propiedad, compraventa), órdenes de trabajo,
servicios y tarifario, inventario con movimientos, presupuestos con IVA, pagos y saldos pendientes.
Siguiente: Bloque 2 (agenda, seguimiento comercial, reportes, usuarios y backups desde la web).

## Instalación (Windows)

1. Instalar Python 3.11 o superior desde python.org (marcar "Add Python to PATH").
2. Doble clic en `scripts\install.bat`.
3. Crear el primer administrador: `scripts\sermar.bat crear-admin`
4. Iniciar el sistema: doble clic en `run.bat` y abrir http://localhost:8000
5. Desde otro equipo de la misma red: `http://IP-DE-LA-NOTEBOOK:8000`
   (ver la IP con `ipconfig`; conviene reservarla en el router). Si no conecta, permitir
   Python en el Firewall de Windows **solo para red privada**.

Nunca exponer el sistema a Internet.

## Actualizar

Cerrar SERMAR y la recepción digital, y hacer doble clic en **`actualizar.bat`**: muestra la versión instalada y la
disponible, pide confirmación, hace un backup y actualiza desde Internet. No toca los datos. Si algo falla, deja la versión
anterior. Para deshacer una actualización: `scripts\volver_atras.bat`.

La primera vez, una instalación copiada a mano necesita una preparación. Todos los pasos: **`docs/actualizar_notebook.md`**.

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
- **Qué configuración viaja en el backup** (`config/settings.json`, sin secretos): carpeta de backups externa,
  backup automático y retención, horas de sesión, `cookie_https`, IVA por defecto y, de la recepción digital, el
  nombre de Tailscale verificado (si se restaura en otra PC, la recepción no abre hasta volver a verificarlo),
  y el puerto. La
  **habilitación** de la recepción digital está en la base (también viaja). **No** viajan: la clave de sesiones
  (`secret.key`), los datos del taller del certificado (`taller.json`), nada de la cuenta de Tailscale ni ningún
  programa: restaurar un backup no puede cambiar qué se ejecuta ni qué se publica (el puerto y el nombre se vuelven
  a validar antes de usarlos).
- Migración a otra PC: ver `docs\migracion_a_otra_pc.md`.

## Uso diario

- **Buscador global** (arriba): nombre, número de licencia, patente, ID_RELOJ o número de precinto.
- **Chapas:** licencias y patentes se muestran como placas; los ID_RELOJ, como chapa oscura.
- **Para revisar:** datos dudosos (ID_RELOJ repetido, titular con nombre repetido, marca dudosa…). Nada se borra
  ni se corrige solo; cada aviso se cierra a mano como *Revisado* o *Descartar*.
- **Historial:** «actual» = período abierto; «fecha desconocida» = dato que no se conoce y no se inventó.
- De cada taxímetro se guarda **solo el último precinto**: al cargar otro número, reemplaza al anterior. Los números se pueden repetir.
- Dinero siempre en centavos enteros; los importes se escriben en pesos con formato argentino (`1.234,56`).

## Operaciones del taller (Bloque 1)

- **Órdenes de trabajo** `OT-AAAA-0001`: renglones (servicio, repuesto, mano de obra), diagnóstico, trabajo realizado,
  fotos, pagos y vista imprimible. Los repuestos descuentan stock al cargarse (y lo devuelven si se quitan).
  Una orden **terminada o cancelada queda bloqueada** y conserva sus importes; solo un administrador la reabre. Los pagos se
  pueden seguir cargando.
- **Cuatro estados, con botones:** *Ingresado*, *En reparación*, *Listo para entregar* (sigue abierta) y *Terminado* (se cierra). Cancelar está en «Más opciones». Las órdenes viejas con
  otros estados se muestran dentro de estos, sin modificarse.
- **Pantalla de la orden:** arriba, los datos y cuánto debe; después **Trabajo realizado**, **Importe** y **Pago**. Lo ocasional (licencia,
  precinto, fotos, presupuestar, cancelar, eliminar) está plegado en **«Más opciones»**.
- **La orden se crea por la licencia:** se escribe el número y se traen solos el titular, el vehículo y el taxímetro (el campo sugiere
  los números existentes). Si la licencia tiene una única unidad se completa sola; si tiene varias, se elige cuál. Si el número no
  existe avisa y sugiere parecidos. Alternativa: «Sin licencia, o buscar por el nombre del cliente». Desde la ficha del cliente o de
  la licencia hay un botón «Nueva orden» por cada unidad. Mientras la orden está abierta se pueden corregir licencia, vehículo,
  taxímetro y cliente (elegir otra licencia trae su titular).
- **Cobranzas:** muestra quién debe, por qué trabajo y hace cuántos días (desde que se terminó), con lo más viejo primero. Las órdenes
  sin terminar que ya tienen importe van al final. El número de orden lleva directo al pago.
- **Tipos de trabajo:** *Reparación* (viene elegida), *Diagnóstico* y *Nueva instalación*. Las órdenes viejas conservan el tipo que tenían.
- **Para crear y terminar una orden alcanza con el cliente (o su licencia) y el tipo.** Precinto, vehículo, taxímetro y cambios en la
  licencia son opcionales y se pueden cargar desde la orden. Si hay un presupuesto aprobado sin cargar, se avisa pero no se impide entregar.
- **Certificado:** botón *Certificado* en la ficha de la orden (ver más abajo).
- **Dueño del taxímetro = titular de la licencia** donde está instalado. Si el titular cambia, el equipo lo acompaña.
  Si el dueño es otro (p. ej. una venta pendiente de registrar) se respeta y aparece un aviso en *Para revisar*.
- **Varios vehículos y taxímetros por licencia:** cada licencia tiene «unidades» (vehículo y/o taxímetro) en servicio a la vez. Se agregan,
  modifican o retiran una por una desde la ficha de la licencia. El titular ve todo lo suyo en su ficha.
- **Vehículo en dos licencias:** solo con excepción de un administrador, con motivo. Queda registrado quién, cuándo y a qué asignaciones.
- **Compraventas** (venta de SERMAR, compra de SERMAR, entre taxistas, intermediación con comisión): al concretarse cambian
  la propiedad; no tocan precintos ni instalaciones. Una operación concretada no se anula: se corrige con una nueva.
- **Eliminar órdenes y presupuestos (solo administradores):** botón «Eliminar» en el listado y en la ficha. Abre una pantalla que
  pregunta «¿Está seguro?», avisa que es definitivo y detalla qué se borra y qué se conserva. **Un pago vigente lo bloquea** (primero se
  anula). Se borran los renglones, las fotos y los pagos ya anulados; se conservan, sin orden asociada, los precintos y cambios de
  licencia, los movimientos de stock y las compraventas. En las órdenes se elige si los repuestos vuelven al stock. El registro de
  actividad guarda una copia de lo eliminado. Los números no se reutilizan.
- **Servicios y tarifas** (solo administradores editan): cambiar un precio no altera órdenes ni presupuestos ya cargados.
- **Presupuestos** `PR-AAAA-0001`: precio final, final con IVA discriminado, o neto + IVA (alícuota configurable, por defecto 21 %).
  Los descuentos y bonificaciones se restan antes del IVA. Las señas del presupuesto pasan a la orden vinculada sin duplicarse.
- **Pagos:** parciales, señas y saldo. Un pago no puede superar el saldo. Nunca se borran: un administrador los **anula con motivo**.
- **Inventario:** el stock solo cambia con movimientos (entradas, ajustes con motivo, consumo y devolución en órdenes) y nunca es negativo.
- **Fotos y documentos** en órdenes, taxímetros, presupuestos y compraventas (se validan tipo y contenido).

Detalle técnico y todas las reglas: `docs/reglas_de_negocio.md`.

## Certificado desde la orden de trabajo (versión 0.8.0)

1. Abrir la orden → **Certificado**. Se abre un formulario ya completado con lo que hay en las fichas: titular, licencia,
   dominio, marca del vehículo, reloj, marca del taxímetro, último precinto, fecha de hoy y el tipo de trabajo como observación.
2. Cambiar a mano lo que haga falta. **Nada es obligatorio**: lo que queda vacío sale con una raya. Lo que se escribe acá vale
   solo para el certificado, **no modifica las fichas**.
3. **Ver e imprimir** abre el PDF en otra pestaña; **Descargar PDF** lo guarda en la PC.

El certificado lleva el número de la orden (`OT-AAAA-0001`). Se puede hacer las veces que se quiera, también con la orden ya
terminada; no tiene estados, versiones ni aprobaciones. Con **Guardar una copia en la orden** (viene tildado) el PDF queda en
«Fotos y documentos» de la orden, para volver a imprimirlo; dos copias idénticas no se repiten.
Los textos salen en mayúsculas. Un símbolo que no se puede imprimir (por ejemplo un emoji) sale como «?», y un texto demasiado
largo se achica y, si aun así no entra, se corta con «…».

### Datos del taller en el certificado (configuración local, una vez por PC)

El nombre, el titular, la habilitación, el domicilio, el teléfono, Ingresos Brutos y el CUIT del taller **no están en el
programa**: se leen del archivo `data\config\taller.json` de cada PC. Ese archivo está dentro de `data\`, así que no se
publica en Git. Para crearlo, copiar `docs\taller.ejemplo.json` a `data\config\taller.json` y completar los valores
(se imprimen en mayúsculas):

| Campo | Qué va | Cómo sale en el PDF |
|---|---|---|
| `nombre` | Nombre del taller | Título grande |
| `subtitulo` | Renglón debajo del nombre (titular del taller, p. ej. «DE …») | Debajo del título |
| `habilitacion` | Solo el número de habilitación municipal | `HABILITACIÓN MUNICIPAL N.º …` |
| `direccion` | Domicilio del taller | Encabezado |
| `telefono` | Teléfono del taller | `TEL. …` |
| `ingresos_brutos` | Solo el número | `I.B. …` |
| `cuit` | CUIT con guiones | `CUIT …` |

Si falta el archivo o algún dato, el certificado **sale igual** con ese dato en blanco y la pantalla avisa cuál falta. En cambio, el
aviso de privacidad de la **recepción digital** los necesita todos: si falta alguno, el formulario público no se ofrece. El backup **no** incluye este archivo: al pasar a otra PC
hay que copiarlo a mano (ver `docs/migracion_a_otra_pc.md`).

## Módulos retirados en la 0.8.0

**Tarifadas y certificados** (0.5.0) y **Certificados de precintado** (0.7.0) ya no están en el menú ni tienen pantallas: los
reemplaza el certificado de la orden. **Sus datos no se borraron**: campañas, certificados y PDF siguen en la base y viajan en los
backups, pero no se pueden consultar desde el sistema.

## Recepción digital con QR (versión 0.6.0)

Quien deja un taxímetro para tarifar escanea el QR del cartel y completa, desde el celular, licencia, patente,
nombre y apellido, WhatsApp y su relación con el vehículo. Revisa los datos, acepta el aviso de privacidad y
confirma. **No crea órdenes ni toca fichas**: queda una recepción para que el taller la revise.

Menú **Recepciones**:
1. Abrir la recepción: se ven los datos originales y las coincidencias con SERMAR (licencia, titular, patente,
   teléfono, posibles duplicados). Si la licencia no existe, cargarla desde Licencias y después **Vincular licencia**.
2. **Pasar a «Lista para generar OT»** y luego **Generar Orden de Trabajo** (una sola vez). La orden sigue el
   circuito normal; viene elegido el tipo *Reparación* (se puede cambiar por *Diagnóstico* o *Nueva instalación*).
3. El **WhatsApp de la recepción** se ve también en la orden, para avisar al cliente (la ficha del titular no se
   cambia). Se puede corregir el contacto desde la recepción, con motivo.

**Código QR:** *Recepciones → Código QR del formulario*. La dirección **no se escribe a mano**: un administrador la
verifica con Tailscale en *Recepciones → Recepción digital* («Verificar con Tailscale») y SERMAR arma
`https://NOMBRE-DE-LA-PC.RED.ts.net/recepcion`. Después se descarga en PNG o SVG o se imprime el cartel, aunque el
túnel esté cerrado (la pantalla dice si está activo o detenido). Antes de imprimirlo, probarlo con un celular **con
datos móviles** (sin el Wi-Fi del taller).

### Dos procesos independientes y dos controles

| | `run.bat` | `run_recepcion.bat` |
|---|---|---|
| Qué abre | **Solo SERMAR** (puerto 8000, red local) | **Solo** el formulario público (`127.0.0.1:8001`) **y** Tailscale Funnel, que lo publica por HTTPS |
| Depende del otro | No: SERMAR funciona igual con la recepción cerrada | Necesita que SERMAR haya actualizado la base al menos una vez |
| Cerrar | Cerrar la ventana | Ctrl+C en su ventana o `stop_recepcion.bat` (cierra Funnel y el servidor, en ese orden) |

Para que un cliente pueda enviar una recepción hacen falta **los dos controles**:

1. **Habilitación en SERMAR** (*Recepciones → Recepción digital*): un administrador la habilita o deshabilita; los
   operadores solo la consultan. Deshabilitada, el formulario muestra «no disponible» y rechaza todo envío al
   instante (aunque el servidor y el túnel sigan abiertos). Viene **deshabilitada**. No borra recepciones.
2. **Servicio abierto en Windows** (`run_recepcion.bat`): si está cerrado no hay formulario, diga lo que diga la
   habilitación. La misma pantalla muestra si el formulario y el túnel están funcionando.

`run_recepcion.bat` verifica todo antes de abrir y, si algo falla, no abre nada: base actualizada, que no esté ya
abierto (una sola instancia), puerto válido y libre, Tailscale (el oficial, firmado por Tailscale Inc.) conectado,
con HTTPS y Funnel permitidos, que la identidad de la PC coincida con la dirección verificada en SERMAR y que **no
haya ninguna otra publicación de Tailscale** (Serve o Funnel) en la PC. Recién entonces abre el servidor y
`tailscale funnel http://127.0.0.1:8001` **en primer plano**, que publica **solo** el formulario. Comprueba que
Tailscale lo confirme y lo vuelve a verificar cada 2 segundos: si aparece otro destino, otra regla, el puerto 8000 u
otra publicación, se cierra todo. Los procesos van en un grupo de Windows: si la ventana se cierra o el programa se
corta, Windows cierra también el servidor y Funnel, y Tailscale deja de publicar. `stop_recepcion.bat` le pide el
cierre a la recepción abierta; nunca cierra programas por número de proceso ni toca la configuración de Tailscale.
Si se ejecuta mientras `run_recepcion.bat` recién está arrancando, el pedido no se pierde: la recepción se detiene
sola antes de abrir el formulario. Un `stop_recepcion.bat` anterior no impide volver a abrirla. Si uno de los dos se
cae, se cierra el otro. Para probar sin publicar: `run_recepcion.bat --sin-tunel` (no usa Tailscale).

### Publicación con Tailscale Funnel (una sola vez por notebook)

Se usa **Tailscale Funnel** con la cuenta gratuita: la dirección es el nombre de la PC en Tailscale
(`NOMBRE.RED.ts.net`) y no cambia mientras se conserve la identidad de esa PC. No hace falta dominio propio. Pasos:

1. Instalar Tailscale **con el instalador oficial** (queda en *Archivos de programa\Tailscale*). SERMAR solo
   ejecuta ese `tailscale.exe` y solo si su firma digital es válida y de «Tailscale Inc.»; no hay ningún ajuste
   para usar otro programa.
2. Iniciar sesión en Tailscale y dejarlo conectado. En la consola de Tailscale: **MagicDNS** y **HTTPS
   Certificates** habilitados, y **Funnel** permitido para esa PC (Access controls, atributo `funnel`).
3. **No** dejar abierto ningún `tailscale funnel` ni `tailscale serve` propio: si hay alguno, SERMAR no lo toca y no
   abre (lo informa). SERMAR nunca usa `--bg` ni `tailscale funnel reset`.
4. En SERMAR, *Recepciones → Recepción digital* → **Verificar con Tailscale** (administrador). Guarda solo el nombre
   de la PC. **Hacerlo en la notebook del taller**: cada PC tiene su propio nombre, y el QR del taller tiene que salir
   de la notebook del taller. Si más adelante la identidad cambia (otra cuenta, PC reinstalada, nombre cambiado),
   SERMAR no la reemplaza sola: la recepción no abre hasta que un administrador confirme el cambio (y el QR impreso
   anterior deja de servir).
5. Puerto: `recepcion_puerto` (8001) en `data/config/settings.json`, nunca el 8000. La cookie del formulario va con
   `Secure` sola cuando se publica con Funnel (lo decide `run_recepcion.bat`); no hay ningún ajuste para eso.
6. Abrir `run_recepcion.bat`, habilitar la recepción y probar desde un celular **con datos móviles**. Recién entonces
   imprimir el cartel.

La IP de cada visitante (para limitar abusos) sale únicamente de `X-Forwarded-For` **cuando** la solicitud trae la
marca `Tailscale-Funnel-Request: ?1` (Tailscale borra la que mande el visitante y reemplaza `X-Forwarded-For` por la
IP de origen). Cualquier otra cabecera se ignora; si falta, se aplica solo el límite general y la ventana avisa.

El aviso de privacidad usa los datos de `data/config/taller.json`; **es un texto inicial que debe revisarse
legalmente antes de usarlo con clientes** (versión en `app/services/recepciones.py: AVISO_VERSION`).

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
con historial) + `asignacion_excepciones` · `precintos` (el último de cada reloj; los viejos se conservan) · `adjuntos` · `alertas_revision` ·
`secuencias` · `usuarios` · `registro_actividad` · `transacciones_equipo` · `servicios` + `servicio_precios` ·
`productos` + `movimientos_inventario` · `ordenes_trabajo` + `orden_items` · `presupuestos` + `presupuesto_items` · `pagos` ·
`campanas_tarifa` + `campana_items` · `certificados` (versiones, PDF guardado) · `tarifada_eventos` (historial) ·
`recepciones` + `recepcion_eventos` · `certificados_precinto` (CP-AAAA-0001, PDF guardado, anulación con motivo).
Las tablas de campañas y certificados son de los módulos retirados en la 0.8.0: se conservan sin uso.
Vigente = `fecha_fin` vacía; fecha vacía = desconocida (no se inventa). Propiedad, instalación y ubicación
física de un equipo son conceptos separados. 
