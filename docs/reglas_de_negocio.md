# Reglas de negocio implementadas (Bloque 1)

Cada regla indica dónde se garantiza: **BD** = restricción de la base de datos, **Servicio** = capa de servicios (con pruebas).

## Titularidad, propiedad e instalación (tres conceptos separados)
| Regla | Dónde |
|---|---|
| Una licencia tiene un solo titular vigente; el historial se conserva | BD + `licencias.cambiar_titular` |
| SERMAR no puede ser titular de una licencia | Servicio |
| Un taxímetro tiene un solo propietario vigente; el historial se conserva | BD (`uq_propiedad_equipo_vigente`) |
| El dueño de un taxímetro instalado es el titular de la licencia; al instalarlo sin dueño se le asigna; al cambiar el titular lo acompaña | `propiedad`, `asignaciones`, `licencias` |
| Dueño distinto al titular → se respeta y se crea el aviso `propietario_distinto` | Servicio |
| Una licencia puede tener **varias unidades** vigentes a la vez (cada una: vehículo y/o taxímetro). Se agregan, modifican o retiran una por una; sin indicar cuál y con varias, el sistema pide elegir | Servicio (`asignaciones.cambiar`) |
| El mismo vehículo o taxímetro no puede repetirse en dos unidades de la misma licencia (ni con excepción) | BD (taxímetro) + Servicio |
| Un taxímetro no puede estar en dos licencias a la vez | BD + Servicio (mensaje claro) |
| Un vehículo no puede estar en dos licencias, salvo excepción de un administrador con motivo (se registra quién, cuándo y a qué asignación) | Servicio + `asignacion_excepciones` |
| Los períodos no se superponen (fechas validadas contra asignaciones anteriores); no hay fechas futuras | Servicio |
| La ubicación física del equipo (taller / en vehículo…) es independiente | `equipos.ubicacion` |

## Precintos (0.8.0)
- De cada taxímetro importa **solo el último número**. Hay una sola fila en uso por taxímetro (BD: `uq_precintos_vigente`) y al cargar otro número se sobrescribe (Servicio: `precintos.cambiar_precinto`). El número anterior queda únicamente en `registro_actividad`.
- Los números **se pueden repetir**, en el mismo taxímetro o en otro (el proveedor los repite). No hay controles de unicidad ni avisos.
- Solo hace falta el número; sin fecha se toma la de hoy. La fecha no se controla (se acepta una futura) ni el formato del número. Ningún trabajo exige precinto, tampoco la instalación.
- Retirar un taxímetro de una licencia no toca su precinto.
- Las filas retiradas por versiones anteriores se conservan en la base: no se muestran, no se buscan ni se modifican. Si un reloj solo tiene filas retiradas, vale la última.
- Los precintos importados del Excel tienen fecha desconocida.
- *Antecedente (hasta 0.7.0):* cada número se usaba una sola vez; cambio de tarifa e instalación exigían precinto nuevo; el anterior se retiraba con `fecha_retiro`.

## Compraventa
- Tipos: `venta_sermar`, `compra_sermar`, `entre_taxistas`, `intermediacion` (única con comisión de SERMAR).
- Solo el propietario actual puede vender. Concretar cambia la propiedad y nada más. Estados: pendiente → concretada / anulada (solo pendientes).

## Órdenes de trabajo
- Numeración `OT-AAAA-0001` por año, transaccional (probada con concurrencia).
- Renglones con **precio y costo congelados** al cargarse. Orden terminada/cancelada = bloqueada; solo un administrador reabre.
- Tres tipos de trabajo: `reparacion` (por defecto), `diagnostico` e `instalacion` («Nueva instalación»). Las órdenes creadas antes de la 0.8.0 conservan su tipo (la base los sigue aceptando: `TipoOrden.HISTORICOS`), pero no se pueden crear nuevas con ellos.
- Una orden necesita **cliente** (directo o por la licencia) y tipo. Licencia, vehículo, taxímetro y precinto son opcionales.
- Estados (`0.9.0`): se eligen `ingresado`, `en_reparacion`, `listo_para_entregar` (sigue abierta) y «Terminado» (se guarda como `entregado` y cierra la orden); `cancelado` va aparte. Los otros cinco quedan solo en órdenes viejas: no se reescriben, y se muestran y filtran dentro de su grupo (`EstadoOrden.GRUPO`): en diagnóstico, presupuestado, esperando aprobación y aprobado → Ingresado; esperando repuestos → En reparación (siguen abiertas).
- Terminar (`entregado`) **no exige nada más**. Un presupuesto aprobado sin cargar en una orden sin renglones es un aviso, no un bloqueo (`ordenes.avisos_para_entregar`). Cancelar exige que no haya pagos vigentes. *Antecedente (hasta 0.7.0):* se exigían los registros técnicos de cada tipo y cargar el presupuesto aprobado.
- Vínculos de la orden: se crea por el **número de licencia** (trae el titular y las unidades; con una sola unidad se completa; con varias se elige). El número tipeado se resuelve en el servidor, así que vale aunque la pantalla no alcance a actualizarse. Alternativa por cliente: con una única licencia se infiere. Un cliente elegido a mano tiene prioridad sobre el titular. Se pueden editar mientras está abierta (cambiar a otra licencia cambia al titular, salvo que haya pagos o presupuestos); no se puede cambiar el cliente si hay pagos o presupuestos, ni cambiar la licencia/taxímetro si ya se registraron precintos o cambios desde la orden (completar una licencia que estaba vacía sí se puede). El bloqueo sigue aunque otra orden cargue después otro precinto en el mismo reloj (`ordenes._registro_precinto`).
- Presupuesto vinculado: no carga la orden solo; se aprueba y se carga con el botón (solo en una orden sin renglones, para no duplicar importes).
- Repuestos: descuentan stock al cargarse; se devuelven al quitarse. El presupuesto no consume stock.

## Eliminación definitiva (excepción a «nunca se borra»; solo administradores)
- Aplica **solo** a órdenes de trabajo y presupuestos, con pantalla de confirmación. Ninguna otra entidad se elimina.
- **Bloqueo:** pagos vigentes (el dinero cobrado no puede desaparecer; se anulan primero con motivo).
- **Se borra:** renglones, pagos ya anulados, adjuntos (base y disco; el disco recién después de confirmar la transacción).
- **Se conserva sin orden asociada:** precintos, cambios de vehículo/taxímetro, movimientos de stock, compraventas y presupuestos vinculados.
- **Stock:** en órdenes, opción de devolver los repuestos (si no se devuelven, el libro de movimientos sigue cerrando con el stock).
- **Constancia:** `registro_actividad` guarda quién, cuándo y una copia del contenido. Los números (OT-/PR-) no se reutilizan.
- Cubre las 10 referencias a órdenes/presupuestos de la base; hay pruebas de integridad (`PRAGMA foreign_key_check`).

## Dinero
- Centavos enteros en toda la aplicación (`app/core/dinero.py`). IVA en puntos básicos (21 % = 2100), redondeo mitad hacia arriba.
- Presupuesto: `final` | `final_discriminado` | `neto_mas_iva`. Descuento y bonificación antes del IVA; se validan al enviar/aprobar.
- **Revisar el criterio fiscal con el contador.** No hay facturación electrónica.
- Pagos: monto > 0, no supera el saldo, «saldo» debe cancelarlo exacto, anulación con motivo (solo administrador).
- Los logos usados están en `app/static/img/` (`logo.png`, `logo-completo.jpg` para imprimir y para el certificado, `icono.png`). El certificado siempre sale, aunque falte la imagen.
- Cobranzas (`0.10.0`): los días de deuda se cuentan desde que se terminó la orden (`fecha_fin`); si está abierta, figura «orden abierta» y no cuenta días; una terminada sin fecha dice «sin fecha» (no se inventa). Al reabrir una orden terminada se conserva la primera fecha, y vuelve a valer cuando se termina de nuevo; si estaba cancelada, la fecha se borra. Orden: terminadas de la más vieja a la más nueva, después las abiertas. El trabajo es lo escrito en «Trabajo realizado»; si no, los renglones; si no, el tipo. Las canceladas no se deben (`pagos.pendientes`).

## Inventario
- `stock = suma de movimientos` (hay control visible). UPDATE condicional: el stock no queda negativo ni con consumo simultáneo (prueba con hilos).

## Permisos
- **Administrador:** todo. **Operador:** operación diaria; no cambia tarifas, no anula pagos, no autoriza excepciones, no reabre órdenes, no importa ni hace backups.

## Certificado de la orden (0.8.0)
| Regla | Dónde |
|---|---|
| Se genera desde la orden, en cualquier estado y las veces que haga falta. Formulario prellenado con las fichas (titular de la licencia o cliente, licencia, vehículo, taxímetro, último precinto) y editable. Observaciones: lo escrito en «Trabajo realizado» o, si está vacío, el tipo de trabajo (`0.9.0`) | Servicio (`certificado_orden.datos_iniciales`) |
| Nada es obligatorio ni se valida: vacío = «—»; dato del taller faltante = en blanco; carácter no imprimible = «?»; texto largo = letra más chica y, si no entra, corte con «…» | Servicio (`certificado_pdf.generar`) |
| Si el titular de la licencia no es el cliente de la orden, o la orden no tiene licencia o titular, la pantalla lo avisa (no bloquea) | Servicio (`certificado_orden.aviso_titular`) |
| Lleva el número de la orden; sin numeración propia, estados, versiones ni aprobaciones | Servicio |
| Lo editado vale solo para ese PDF: no modifica fichas ni la orden | Servicio |
| Copia opcional (tildada por defecto) como adjunto de la orden, categoría `certificado`; una copia idéntica no se repite, ni con dos pedidos a la vez. Si la transacción no se confirma, el archivo se borra del disco | Servicio (`certificado_orden.generar`) |
| Exige sesión; POST con CSRF; sin JavaScript en línea | Rutas (`/ordenes/{id}/certificado`) |

## Tarifadas y certificados (0.5.0) — RETIRADO en la 0.8.0
> **Antecedente.** El módulo ya no existe (sin pantallas ni servicios); sus tablas y filas se conservan, con los triggers `trg_certificados_*` y `trg_tarifada_eventos_*`. La `0008` quitó los triggers `trg_ordenes_tarifada_*`: esas órdenes vuelven a ser comunes. Al eliminar una, el renglón de la campaña se conserva sin orden asociada.

| Regla | Dónde |
|---|---|
| Un renglón por taxímetro y campaña (no se repite) | BD (`uq_campana_items_campana_equipo`) + Servicio |
| La tarifada se registra eligiendo una **orden de trabajo de cambio de tarifa** del mismo taxímetro y la misma licencia, «listo para entregar» o «entregado», con el precinto registrado en la orden desde el inicio de la campaña. La orden es la única fuente del precinto: la tarifada no registra otro. La fecha de la tarifada es la de colocación del precinto | Servicio (`tarifadas.registrar_tarifada`, `problema_de_orden`) |
| Una orden respalda un solo renglón de campaña | BD (`uq_campana_items_orden_id`) + Servicio |
| Al vincularla, la orden tiene que estar a nombre del titular vigente de la licencia; una orden vinculada ya no cambia de cliente. Si la licencia cambia de titular después, el certificado se emite al titular vigente | Servicio (`problema_de_orden`, `ordenes.vincular`) |
| La campaña no puede empezar en una fecha futura (ninguna orden podría respaldarla: el precinto se coloca desde el inicio y no se registran precintos futuros) | Servicio (`crear_campana`) |
| Cada indicador del panel cuenta exactamente lo que lista su enlace (misma condición) | Servicio (`tarifadas.INDICADORES`) |
| El PDF imprime todo lo registrado: no corta las observaciones (achica la letra y, si no entran, avisa) ni reemplaza caracteres (los que la fuente no puede imprimir se rechazan al validar). Los datos se imprimen en mayúsculas | Servicio (`certificado_pdf`, `tarifadas._limpiar_datos`) |
| Una orden vinculada a una tarifada no se cancela ni se elimina | BD (FK + triggers `trg_ordenes_tarifada_*`) + Servicio (`ordenes.cambiar_estado`, `resumen_eliminacion`) |
| Una orden vinculada solo pasa entre «listo para entregar» y «entregado» (no retrocede). Para corregir el precinto, un administrador la reabre como «listo para entregar», registra el precinto correcto y se genera una versión nueva del certificado. Emitir o generar una versión exige la orden en uno de esos dos estados; la versión anterior conserva su copia, PDF y huella | BD (trigger `trg_ordenes_tarifada_estado`) + Servicio (`ordenes.cambiar_estado`, `tarifadas._orden_habilitada`) |
| El precinto del certificado sale de la orden (no se edita en el formulario). La copia guarda número de orden, precinto y fecha de colocación (el número de orden no se imprime). Si la orden corrige el precinto, el certificado emitido no cambia: se genera una versión nueva con motivo, que toma el precinto corregido (la orden tiene que estar lista para entregar o entregada) | Servicio |
| El taxímetro tiene que seguir instalado en la licencia del renglón para registrar la tarifada o emitir (no se certifica el equipo de otro cliente) | Servicio |
| Para emitir, el precinto registrado en la orden tiene que seguir siendo el vigente del taxímetro. Si una reparación o reinstalación posterior lo reemplazó, la emisión se bloquea con un mensaje que indica el precinto de la orden, el instalado y su procedencia; el sistema no reemplaza solo el precinto de la orden ni toca la orden o los certificados. La ficha de la tarifada muestra la diferencia | Servicio (`tarifadas._precinto_instalado`, `precinto_distinto`) |
| El precinto de una orden vinculada se corrige desde la orden. Si sigue vigente, se registra el correcto como siempre (retira el anterior). Si ya lo retiró un trabajo posterior, la corrección es **histórica**: se registra el número correcto en el mismo período, el registro equivocado queda en el historial y el precinto vigente no se toca (actividad `precinto.corregir`: anterior, nuevo, motivo, usuario y fecha). Solo se corrige el último precinto de la orden | Servicio (`ordenes.registrar_cambio_precinto`, `precintos.corregir_historico`) |
| Versión nueva del certificado: si la orden no cambió el precinto, se permite aunque haya habido una reparación. Si lo cambió, se permite cuando el nuevo sigue vigente o es una corrección histórica; se rechaza si la orden colocó un precinto nuevo y ese precinto ya fue retirado | Servicio (`tarifadas.corregir`) |
| El certificado se emite a nombre del titular **actual** de la licencia; la orden conserva su titular y la tarifada su orden | Servicio |
| La fecha de inicio de una campaña no se modifica (no hay corrección administrativa de fechas) | — |
| El certificado se emite después de la tarifada; uno vigente por renglón | BD (`uq_certificados_item_vigente`) + Servicio |
| Numeración `AAAA-0001` por año, transaccional (`secuencias`, clave `certificado`); un número vigente | BD (`uq_certificados_numero_vigente`, `uq_certificados_numero_version`) |
| El certificado guarda la copia de los datos y el PDF; no se modifica ni se borra | BD (triggers `trg_certificados_*`, migración 0005) |
| Corregir = versión nueva con motivo; la anterior queda «reemplazada» y congelada. Firmado o entregado: solo administrador | Servicio + BD |
| Estados en orden: generado → enviado → presentado → firmado → entregado. «Presentado» se acepta sin envío registrado (queda anotado). Reenviar no cambia el estado | Servicio (`tarifadas.avanzar`, UPDATE condicional) |
| Abrir WhatsApp no registra nada; el envío lo confirma el operador. Sin teléfono válido no se registra un envío | Servicio + ruta GET sin escritura |
| El teléfono se guarda en `entidades.whatsapp` (10 cifras: área + número, sin 0 ni 15) | Servicio (`tarifadas.normalizar_telefono`) |
| Datos corregidos a mano quedan solo en el certificado (marcados); la marca del vehículo o del taxímetro se guarda en la ficha solo si estaba vacía | Servicio |
| Historial de eventos con fecha y usuario; no se modifica ni se borra | BD (triggers `trg_tarifada_eventos_*`) |
| Renglón quitado de la campaña con motivo (no se borra); no si ya tiene certificado | Servicio |
| PDF y pantallas exigen sesión; POST con CSRF | Rutas |

## Recepción digital (0.6.0)
| Regla | Dónde |
|---|---|
| Una recepción no es una orden de trabajo: no crea órdenes, ni toca precintos, fichas de clientes, licencias, vehículos ni taxímetros | Servicio (`recepciones`) |
| Formulario público en dos pasos (cargar → revisar → confirmar). Hasta confirmar no se guarda nada; los datos viajan en un comprobante firmado que vence a los 30 min y se acepta una sola vez | Ruta (`recepcion_publica`) |
| Obligatorios: licencia, patente, nombre y apellido (dos palabras, solo letras), WhatsApp (se normaliza a 10 cifras, `telefonos.normalizar_telefono`), relación con el vehículo (lista fija; «Otro» exige detalle). Todo se valida en el servidor | Servicio + BD (`CHECK`) |
| Confirmar exige aceptar el aviso de privacidad; se guarda versión, texto exacto, huella y fecha. Sin datos del taller configurados el formulario no se ofrece | Servicio |
| Los datos informados no cambian nunca y la recepción no se borra; el historial no se modifica ni se borra | BD (triggers `trg_recepciones_*`, `trg_recepcion_eventos_*`) |
| La respuesta pública es la misma exista o no la licencia; el formulario no consulta ni lista recepciones | Ruta |
| Protección: CSRF, límites por IP (solo la que informa Tailscale Funnel, ver «IP del visitante») y globales, tamaño máximo (32 KB) en la aplicación pública. El campo trampa y el tiempo mínimo de llenado (3 s) **no son controles de seguridad**: solo frenan robots muy simples (cualquiera que lea la página los evita) | Ruta + `limite.py` |
| El comprobante del paso de revisión está firmado con una clave propia del formulario, vence a los 30 min y solo vale en la sesión que hizo la revisión. Se consume recién cuando la recepción se guarda (índice único `uq_recepciones_comprobante_sha256`, en la misma transacción): un error no lo consume (se puede reintentar) y dos envíos simultáneos guardan una sola recepción | Ruta + BD |
| La sesión del formulario público usa una clave derivada distinta de la del sistema interno. `Secure` lo decide **solo** el supervisor con `SERMAR_RECEPCION_HTTPS`: `1` con Tailscale Funnel (HTTPS), `0` con `--sin-tunel` (HTTP en esta PC). Ningún ajuste de `settings.json` lo cambia: un `recepcion_cookie_https` viejo (de la época de Cloudflare) se ignora y se borra al guardar ajustes. Sin la variable (servidor público lanzado a mano, fuera del supervisor) la cookie no lleva `Secure` | `app/main.py` |
| Todas las respuestas del formulario público llevan las cabeceras de seguridad, también el 413 por tamaño y un error inesperado (500 genérico, sin detalles) | `app/main.py` |
| Al recibirla se detecta: licencia existente o no, titular, teléfono igual/vacío/distinto al de la ficha, patente en la licencia o en otra, posible duplicado (12 h). Si hay algo para verificar, nace «Para revisar»; si no, «Pendiente». La licencia se vincula como referencia | Servicio (`analizar`) |
| Estados: pendiente → para revisar / lista para generar OT / cancelada; para revisar → lista / cancelada; lista → para revisar / cancelada; «OT generada» solo con el botón; cancelada → para revisar solo administrador con motivo. Cancelar exige motivo. «Lista» exige licencia vinculada con titular. UPDATE condicional (no se pisan cambios simultáneos) | Servicio |
| Generar la orden usa `ordenes.crear` (tipo reparación por defecto desde la 0.8.0; se puede elegir diagnóstico o nueva instalación) y vincula `orden_id` (único): una recepción genera una sola orden, también con dos personas a la vez | Servicio + BD (`uq_recepciones_orden_id`) |
| Eliminar la orden (administrador) devuelve la recepción a «Lista para generar OT» y lo anota en el historial | Servicio (`ordenes.eliminar`) |
| El teléfono de la recepción es el contacto de la operación: se ve también en la orden. Se corrige solo con motivo. Se incorpora a la ficha del titular solo si la ficha no tiene teléfono y una persona lo decide | Servicio |
| La dirección del QR es configurable (administrador); se rechazan direcciones de esta PC o de desarrollo y se advierte si es de la red local o http | Servicio (`qr`) |
| El formulario se sirve SOLO en el proceso público (`crear_app_publica`, `run_recepcion.bat`); SERMAR (`run.bat`) no lo sirve | `app/main.py` |
| Habilitación administrativa: tabla `recepcion_habilitacion` (una fila, empieza deshabilitada), fuente única. Solo un administrador la cambia, en la MISMA transacción que su registro de actividad: si falla el registro o el commit, no cambia nada. Se lee en cada solicitud; si no se puede leer, se considera deshabilitada. No modifica recepciones | Servicio (`servicio_recepcion`) + BD |
| Carrera deshabilitar / confirmar: cada confirmación toma primero el bloqueo de escritura de la fila de habilitación y recién entonces vuelve a mirarla y guarda. Si la deshabilitación se confirmó antes, la recepción se rechaza; si la confirmación empezó antes, termina y la deshabilitación espera. No hay ventana entre la verificación y el commit | Servicio (`recepciones.registrar_publica`) |
| Estado del túnel que muestra SERMAR: «Túnel activo» solo si hay una instancia abierta (mutex), su proceso de Funnel es el que registró (PID + hora de creación + ruta), el supervisor lo verificó hace menos de 15 s y publica el nombre guardado. Si no: «Abriendo», «Sin conexión» (Tailscale desconectado), «Sin verificar» o «Detenido». La pantalla no ejecuta Tailscale. La dirección guardada **no** significa que el formulario esté disponible | Servicio (`estado_tunel`) |
| Dirección pública: el nombre de la PC en Tailscale (`NOMBRE.RED.ts.net`), que verifica un administrador desde SERMAR (consulta de solo lectura). Se guarda **solo** ese nombre (`recepcion_hostname`); el QR es `https://NOMBRE/recepcion`. No se acepta una dirección escrita a mano. Validación: Tailscale conectado y en línea, MagicDNS habilitado, dominio `*.ts.net` igual al de la red, un solo nivel de nombre, certificado HTTPS para ese nombre y Funnel permitido en el puerto 443; JSON estricto (sin claves repetidas). Si la identidad cambia, no se reemplaza sola: se muestra el cambio y el administrador lo confirma; mientras tanto la recepción no abre. No se guarda ni se muestra ningún dato de la cuenta (correo, otros equipos) | Servicio (`verificar_direccion`) + `tailscale.identidad` |
| Dirección pública y su registro: `settings.json` y la base son dos almacenamientos; no hay una transacción que abarque a los dos. Se usa **compensación**: se escribe el nombre nuevo (reemplazo atómico del archivo), se registra la actividad y se hace commit; si el registro o el commit fallan, se revierte la base y se vuelve a escribir el nombre anterior. Nunca se informa éxito sin el registro confirmado. Límites: un corte del programa entre la escritura y el commit, o una falla también al compensar, dejan el nombre nuevo sin registro; en el segundo caso se avisa en pantalla y en el log y hay que volver a verificar | Servicio (`verificar_direccion`) |
| `tailscale funnel status --json` tiene que ser un objeto JSON. «Sin configuración» es solo un objeto sin nada configurado; una respuesta `null` (o una lista, un texto) no se puede verificar: antes de abrir, no se abre; al abrir o con la publicación abierta, se cierra todo. Al cerrar, el cierre se confirma solo con una respuesta verificable en la que la sesión de SERMAR ya no figura (`cerrada`); si figura (`presente`) se avisa que sigue publicada; si no se puede verificar (`no_verificable`) se sigue consultando hasta el límite y se avisa «No se pudo confirmar que la publicación de SERMAR esté cerrada», sin afirmar ni que se cerró ni que sigue | `tailscale.sin_configuracion` / `respuesta_verificable` / `estado_sesion` |
| El supervisor no inicia nada si: la base no está actualizada, ya hay otra instancia (mutex con nombre de Windows), el puerto es inválido (el 8000 de SERMAR o fuera de rango; también si viene así de un backup) u ocupado, Tailscale no es el instalado en Archivos de programa con firma válida de «Tailscale Inc.», no está conectado o no permite Funnel, la identidad de la PC no coincide con la dirección verificada, o **hay cualquier configuración de Serve/Funnel** en la PC (no se modifica ni se cierra: no es de SERMAR). El programa no es configurable | Servicio (`servicio_recepcion`) |
| Publicación: `tailscale funnel http://127.0.0.1:<puerto>` en **primer plano**, como hijo del supervisor (dura lo que dura ese proceso; nunca `--bg` ni `reset`; sin variables `TS_*`/`TAILSCALE*`). Se vuelve a comprobar que no haya otra configuración justo antes de lanzarlo. Después, `tailscale funnel status --json` tiene que mostrar exactamente **una** sesión de primer plano, siempre la misma, con exactamente la configuración esperada (lista cerrada: puerto 443 HTTPS, el nombre de la PC → `http://127.0.0.1:<puerto>`, Funnel permitido para ese nombre). Se verifica al abrir y cada 2 s (y la identidad cada 10 s): otro destino, el puerto 8000, otra ruta, otra sesión, configuración de segundo plano o tres consultas seguidas sin respuesta → se cierra todo. Al cerrar, se comprueba que Tailscale dejó de mostrar la sesión; si no, se avisa (no se toca) | Servicio (`servicio_recepcion`) + `tailscale.sesion_sermar` |
| Cierre: `stop_recepcion.bat` activa el evento con nombre de la instancia; el supervisor propietario cierra a sus hijos (Funnel y servidor) y libera el mutex. Si no responde, se termina su grupo de procesos (Job Object con nombre: solo los suyos). Nunca se cierra un proceso por PID ni según el archivo de estado (que es solo informativo y solo lo escribe y borra su dueño) | `app/core/procesos.py` |
| Arranque y cierre simultáneos: `stop_recepcion.bat` siempre deja un pedido de cierre con su hora (`data/tmp/recepcion_detener.json`). El supervisor lo obedece si es posterior al momento en que se lanzó (creación del proceso según Windows); uno anterior no impide arrancar. Lo revisa al crear la instancia, antes de lanzar el servidor, antes de lanzar Funnel, mientras espera que Funnel confirme y en cada vuelta. Crear la instancia + escribir su estado, y mirar si hay instancia + dejar el pedido + borrar un estado viejo, van con un mutex de arbitraje: nunca se intercalan | `servicio_recepcion` + `procesos.Arbitraje` |
| IP del visitante: solo `X-Forwarded-For`, y solo si la conexión viene de esta PC, trae exactamente una `Tailscale-Funnel-Request: ?1` y exactamente una `X-Forwarded-For` con UNA IP válida. Tailscale borra la marca que mande el visitante y reemplaza `X-Forwarded-For` por la IP de origen. `CF-Connecting-IP`, `X-Real-IP`, listas o valores repetidos no se usan; Uvicorn corre con `--no-proxy-headers`. Sin IP confiable se aplica solo el límite global | Ruta (`recepcion_publica._ip`) + `limite.py` |

## Certificados de precintado (0.7.0) — RETIRADO en la 0.8.0
> **Antecedente.** El módulo ya no existe; la tabla `certificados_precinto`, sus filas y sus triggers se conservan.

| Regla | Dónde |
|---|---|
| Sin precinto nuevo no hay certificado. Rotura: se coloca un precinto nuevo con `precintos.cambiar_precinto` (retira el vigente, número usado una sola vez, fecha no futura). Nueva instalación: se certifica el precinto que registró la instalación (vigente, motivo «Instalación», misma fecha que el inicio de la unidad actual, sin certificado); no se pide otro | Servicio (`certificados_precinto`) |
| Un precinto tiene a lo sumo un certificado activo (no anulado) | BD (`uq_certificados_precinto_activo`) |
| El taxímetro tiene que estar en una unidad vigente de una licencia con titular | Servicio |
| El precinto anterior sale del vigente al emitir (por rotura) o del que retiró la instalación; si no había, queda vacío (no se inventa) | Servicio |
| Copia de los datos impresos y PDF guardados al emitir; un cambio posterior en las fichas no los modifica. Del formulario solo se toman fecha y observaciones, y en la rotura también el número del precinto nuevo; en la nueva instalación se usa el precinto ya registrado durante la instalación (no se carga otro) | Servicio |
| Mismo PDF que las tarifadas (`certificado_pdf.generar`, textos fijos sin cambios); numeración propia `CP-AAAA-0001`, correlativa por año (`secuencias`, clave `certificado_precinto`) | Servicio |
| Un certificado emitido no se modifica ni se borra; la anulación se registra una sola vez y exige motivo | BD (triggers `trg_certificados_precinto_*`, `CHECK`) |
| Anular: solo administradores, con motivo y diciendo qué pasó con el precinto. «Quedó bien colocado»: no se toca. «Número mal cargado» (solo si sigue vigente): se registra el número correcto con la misma fecha; el equivocado queda retirado en el historial. Nunca se revive el precinto anterior | Servicio + Ruta (`requiere_admin`) |
| Un certificado anulado se reemplaza **una sola vez**, con el precinto que quedó disponible (el mismo o el corregido), si sigue vigente. El reemplazo es un certificado nuevo; el PDF lleva la leyenda del generador «Esta versión reemplaza a la emitida el …» | Servicio + BD (`uq_certificados_precinto_reemplaza`) |
| Aviso (no bloquea): tarifada registrada del taxímetro sin certificado. Las reglas de tarifadas no cambian: su certificado no se emite mientras el precinto colocado no sea el de la orden | Servicio (`aviso_tarifadas`) |
| Sin vínculo con órdenes de trabajo (reservado para otra etapa) | — |
| Pantallas y PDF exigen sesión; POST con CSRF; sin JavaScript en línea | Rutas |

## Migraciones
- `0008` quita los tres triggers `trg_ordenes_tarifada_*` de `ordenes_trabajo`. No borra ni modifica tablas ni filas. Corre en un `SAVEPOINT` y verifica el resultado; la vuelta atrás los recrea iguales.
- `0007` agrega `certificados_precinto` con sus índices y tres triggers de conservación. No modifica tablas existentes. Corre en un `SAVEPOINT`, se detiene si encuentra la tabla de un intento anterior y verifica lo creado; la vuelta atrás se niega si hay certificados emitidos.
- `0006` agrega `recepciones`, `recepcion_eventos` y `recepcion_habilitacion` (una fila, deshabilitada) con sus triggers de conservación. No modifica tablas existentes. Corre en un `SAVEPOINT` y verifica lo creado; la vuelta atrás se niega si hay recepciones cargadas.
- `0005` agrega `campanas_tarifa`, `campana_items` (con `orden_id` único hacia `ordenes_trabajo`), `certificados`, `tarifada_eventos` y los triggers de conservación. No modifica columnas ni datos de tablas existentes; agrega tres triggers sobre `ordenes_trabajo` (una orden vinculada no se borra, no se cancela y solo puede estar «listo para entregar» o «entregado»). **Atención:** una migración futura que recree `certificados`, `tarifada_eventos` u `ordenes_trabajo` en modo *batch* debe volver a crear sus triggers (los tres de `certificados` y los dos de `tarifada_eventos`; los de `ordenes_trabajo` los retiró la `0008`); `tests/test_migraciones.py::test_triggers_de_conservacion_presentes` falla si alguno se pierde.
  La `0005` corre dentro de un `SAVEPOINT` (en SQLite, una transacción real: un error no deja nada a medias). Si encuentra restos de un intento anterior cortado, los limpia solo si tienen exactamente la estructura esperada y están vacíos; si no, se detiene sin tocar nada. Al terminar verifica tablas, columnas, claves foráneas, índices y triggers (`tests/test_migracion_0005.py`).
- `0004` reemplaza el índice único «una asignación vigente por licencia» por uno común (sin tocar datos).
- `0003` convierte los vínculos `orden_id` / `transaccion_id` en claves foráneas y completa la propiedad de los equipos instalados según la regla del titular.
  Al arrancar, si hay migraciones pendientes, se hace antes un backup `sermar_premigracion_*`.
