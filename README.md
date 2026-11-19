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
- Un taxímetro lleva **un solo precinto vigente**; cada cambio de tarifa o instalación nueva lo retira y registra otro.
- Dinero siempre en centavos enteros; los importes se escriben en pesos con formato argentino (`1.234,56`).

## Operaciones del taller (Bloque 1)

- **Órdenes de trabajo** `OT-AAAA-0001`: renglones (servicio, repuesto, mano de obra), diagnóstico, trabajo realizado,
  fotos, pagos y vista imprimible. Los repuestos descuentan stock al cargarse (y lo devuelven si se quitan).
  Una orden **entregada o cancelada queda bloqueada** y conserva sus importes; solo un administrador la reabre.
- **La orden se crea por la licencia:** se escribe el número y se traen solos el titular, el vehículo y el taxímetro (el campo sugiere
  los números existentes). Si la licencia tiene una única unidad se completa sola; si tiene varias, se elige cuál. Si el número no
  existe avisa y sugiere parecidos. Alternativa: «Sin licencia, o buscar por el nombre del cliente». Desde la ficha del cliente o de
  la licencia hay un botón «Nueva orden» por cada unidad. Mientras la orden está abierta se pueden corregir licencia, vehículo,
  taxímetro y cliente (elegir otra licencia trae su titular).
- **Al entregar** se exigen los registros técnicos del tipo de trabajo: cambio de tarifa e instalación → precinto nuevo;
  instalación, cambio de taxímetro o de vehículo → cambio registrado en la licencia; desinstalación → retiro registrado.
  Se cargan desde la propia orden, que queda vinculada.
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

## Tarifadas y certificados (versión 0.5.0)

Menú **Tarifadas y certificados**. Sirve para cada actualización de tarifas (por ejemplo «Tarifada diciembre 2026»).

1. **Nueva campaña** → **Incorporar taxímetros** (todos los que están en servicio, o uno por uno). Hay un renglón y un
   certificado por cada taxímetro. No se copian clientes ni vehículos: se usan las fichas existentes.
2. El trabajo se hace con una **orden de trabajo de cambio de tarifa**, donde se registra el precinto colocado. Con la
   orden «lista para entregar» o «entregada», en el renglón del cliente: **Registrar la tarifada con esta orden** (si hay
   una sola se sugiere; si no hay ninguna, el botón «Crear orden de cambio de tarifa» la abre con la licencia y el
   taxímetro cargados). Acá **no se carga otro precinto**: se usa el de la orden. Esa orden ya no se puede cancelar ni eliminar.
3. **Generar certificado PDF**: los datos vienen solos (titular, licencia, vehículo, dominio, reloj, marca y el precinto de
   la orden) y se pueden completar o corregir, salvo el precinto (si está mal, se corrige en la orden y se genera una versión nueva). Las observaciones vienen con «CAMBIO DE TARIFA» y se pueden reemplazar a mano.
   Número `AAAA-0001` correlativo por año.
4. **Teléfono:** si falta, se carga desde la misma pantalla y queda en la ficha del cliente (campo WhatsApp) para las
   próximas campañas. Sin teléfono el certificado se genera igual y queda «pendiente de contacto».
5. **Abrir WhatsApp con el mensaje** abre la conversación con el texto preparado. **No marca nada como enviado**: se
   adjunta el PDF a mano, se envía y después se confirma con «Confirmo que lo envié por WhatsApp».
6. Cuando el cliente trae el impreso: «El cliente trajo el certificado impreso» → «Firmado y sellado» → «Entregado al cliente».
   Los pasos van en orden y cada uno queda en el historial con fecha y usuario.
7. **Corregir** un certificado genera una **versión nueva** con el mismo número («2026-0001 v2») y un motivo. La versión
   anterior y su PDF se conservan tal cual. Firmado o entregado: solo un administrador corrige.

El PDF se guarda en la base al emitirlo y **nunca se regenera**: si después cambia el titular, el dominio, el reloj o el
precinto, los certificados anteriores siguen igual. Se ven también en la ficha del cliente («Certificados de tarifa»).
El sistema **no imprime** ni se conecta a WhatsApp Business: el cliente imprime el PDF por su cuenta.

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
| `direccion` | Domicilio del taller | Encabezado (y en el mensaje de WhatsApp) |
| `telefono` | Teléfono del taller | `TEL. …` |
| `ingresos_brutos` | Solo el número | `I.B. …` |
| `cuit` | CUIT con guiones | `CUIT …` |

Todos son obligatorios. Si falta el archivo o algún dato, el certificado **no se genera** y la pantalla dice qué falta.
Los certificados ya emitidos no cambian (el PDF quedó guardado). El backup **no** incluye este archivo: al pasar a otra PC
hay que copiarlo a mano (ver `docs/migracion_a_otra_pc.md`).

## Certificados de precintado (versión 0.7.0)

Menú **Certificados de precintado** (o el botón *Emitir certificado de precintado* en la ficha del taxímetro). Se emite
un certificado **solo cuando se coloca un precinto nuevo**, por uno de dos motivos:

- **Rotura de precinto:** se escribe el número del precinto nuevo. El precinto vigente se retira (queda en el
  historial) y el nuevo pasa a ser el vigente. Observación precargada: «ROTURA DE PRECINTO».
- **Nueva instalación:** se certifica el precinto que ya se cargó al instalar el taxímetro en la unidad (desde la
  licencia o la orden de trabajo); no se pide otro número. Observación precargada: «NUEVA INSTALACIÓN».

Pasos: número de licencia → unidad → motivo → revisar los datos (salen de las fichas) → *Emitir certificado*. Las
observaciones se pueden editar. El taxímetro tiene que estar instalado en una unidad vigente de una licencia con titular.
Si el taxímetro tiene una tarifada registrada sin certificado, la pantalla avisa antes de colocar el precinto (no lo impide).

El PDF es el **mismo modelo** que el de las tarifadas (mismo encabezado y datos del taller de `taller.json`), con número
propio **CP-AAAA-0001**. Se guarda al emitirlo y no cambia nunca. No se vincula con órdenes de trabajo en esta versión.

**Anular** (solo administradores, con motivo): el certificado queda en el historial marcado como anulado. Al anular se
indica qué pasó con el precinto: *quedó bien colocado* (no se toca) o *el número se cargó mal* (se registra el número
correcto con la misma fecha; el equivocado queda retirado en el historial). Después se puede emitir **un** certificado
de reemplazo, que el PDF y la pantalla indican («Esta versión reemplaza a la emitida el …»). El precinto anterior
nunca vuelve a quedar vigente.

## Recepción digital con QR (versión 0.6.0)

Quien deja un taxímetro para tarifar escanea el QR del cartel y completa, desde el celular, licencia, patente,
nombre y apellido, WhatsApp y su relación con el vehículo. Revisa los datos, acepta el aviso de privacidad y
confirma. **No crea órdenes ni toca fichas**: queda una recepción para que el taller la revise.

Menú **Recepciones**:
1. Abrir la recepción: se ven los datos originales y las coincidencias con SERMAR (licencia, titular, patente,
   teléfono, posibles duplicados). Si la licencia no existe, cargarla desde Licencias y después **Vincular licencia**.
2. **Pasar a «Lista para generar OT»** y luego **Generar Orden de Trabajo** (una sola vez). La orden sigue el
   circuito normal: el precinto se registra desde la orden.
3. Si esa orden respalda una tarifada, el certificado se envía al **WhatsApp de la recepción** (la ficha del
   titular no se cambia). Se puede corregir el contacto desde la recepción, con motivo.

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
con historial) + `asignacion_excepciones` · `precintos` (historial) · `adjuntos` · `alertas_revision` ·
`secuencias` · `usuarios` · `registro_actividad` · `transacciones_equipo` · `servicios` + `servicio_precios` ·
`productos` + `movimientos_inventario` · `ordenes_trabajo` + `orden_items` · `presupuestos` + `presupuesto_items` · `pagos` ·
`campanas_tarifa` + `campana_items` · `certificados` (versiones, PDF guardado) · `tarifada_eventos` (historial) ·
`recepciones` + `recepcion_eventos` · `certificados_precinto` (CP-AAAA-0001, PDF guardado, anulación con motivo).
Vigente = `fecha_fin` vacía; fecha vacía = desconocida (no se inventa). Propiedad, instalación y ubicación
física de un equipo son conceptos separados. 
