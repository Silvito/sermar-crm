# Decisiones aprobadas (Etapa 1) y su implementación

| # | Decisión | Implementación |
|---|---|---|
| 1 | SERMAR como entidad comercial, no titular de licencias | `entidades.es_propia` (única); se crea al iniciar; ninguna licencia se le asigna |
| 2 | ID_RELOJ no único | Índice no único; alertas de revisión (`alertas_revision`) desde la Etapa 3 |
| 3 | Precinto importado: último número, fecha desconocida | `fecha_colocacion` NULL + `origen='importado'` |
| 4 | Backup en Etapa 2; importador tras módulos base | Hecho / Etapa 3 |
| 5 | Argon2id | `app/core/seguridad.py` |
| 6 | Dinero en centavos | `app/core/dinero.py` (conversión ARS↔centavos, IVA en puntos básicos) |
| 7 | OT-AAAA-0001 transaccional | `app/services/secuencias.py` + prueba de concurrencia |
| 8 | Roles administrador / operador | `usuarios.rol`; restricciones por módulo al construirlos |
| 9 | Precio final o neto + IVA configurable | Funciones de cálculo listas; campos en presupuestos (Etapa 5) |
| 10 | Vehículo en dos licencias solo con autorización | `asignacion_excepciones` (motivo, autorizó, cuándo); regla en el servicio (Etapa 4) |
| 11 | Backup local + externo configurable | `app/services/backup.py` |
| 12 | Excel: original intacto, copia de trabajo | Etapa 3 |

## Logo y colores (25/12/2026, versión 0.11.0)
| Tema | Decisión | Estado |
|---|---|---|
| Dónde va el logo | Pantallas, certificado PDF, hojas imprimibles y presupuestos | **Usuario** |
| Cuál | El de color (logo 1): tiene más resolución y da la paleta. El negro (logo 2) queda guardado sin usar | Agente (el usuario dejó elegir) |
| Colores | Rojo, gris y dorado del logo. Botones en gris oscuro: el rojo en un botón queda para borrar, quitar o anular. En la orden solo va relleno el estado actual, con «✓» | Agente |
| Certificado | El logo reemplaza al nombre escrito si el taller se llama «SERMAR»; con otro nombre salen los dos. Si las observaciones necesitan lugar, se achica el logo y no la letra; si la imagen falta o está dañada, sale el nombre como antes. Los textos fijos no cambian | Agente |

## Cobranzas con más detalle (25/12/2026, versión 0.10.0)
| Tema | Decisión | Estado |
|---|---|---|
| Qué se agrega | El trabajo y los días de deuda, para no tener que abrir la orden | **Usuario** |
| Desde cuándo se cuenta | Desde que se terminó el trabajo, no desde que ingresó | Agente |
| Reabrir y volver a terminar | Vale la primera fecha de terminado, aunque se reabra por otra falla: no perder de vista una deuda vieja | **Usuario** |
| Aviso por WhatsApp | No se hace por ahora | **Usuario** |

## Orden de trabajo más simple (25/12/2026, versión 0.9.0)
| Tema | Decisión | Estado |
|---|---|---|
| Estados | Solo Ingresado, En reparación, Listo para entregar y Terminado | **Usuario** |
| «Terminado» | Es el valor `entregado`: cierra la orden; si debe, sigue en Cobranzas. «Listo para entregar» no la cierra | **Usuario** |
| Cancelar | Se conserva, aparte, en «Más opciones» | Propuesta del agente, sin objeción |
| Órdenes con estados viejos | No se reescriben: se muestran agrupadas. Sin migración (la base sigue aceptando los 10) | Agente |
| Reabrir una orden terminada | Sigue siendo solo del administrador; el padre del usuario entra siempre como administrador | **Usuario** |
| Pantalla | Trabajo, Importe y Pago a la vista; lo ocasional en «Más opciones» | **Usuario** |
| Observaciones del certificado | Se prellenan con «Trabajo realizado» | **Usuario** |

## Actualización desde GitHub (24/12/2026)
| Tema | Decisión | Estado |
|---|---|---|
| Cómo se actualiza la notebook | Desde GitHub con `actualizar.bat` y Git para Windows. Reemplaza a la copia selectiva de carpetas y a la regla «no se usa `git pull`» | **Usuario** |
| Qué se instala | Lo que haya en `main` | **Usuario** |
| Vuelta atrás | `scripts\volver_atras.bat`: programa anterior y, si la base ya se migró, el backup hecho antes de actualizar | Agente |
| Archivos modificados en la notebook | El actualizador se detiene; no los pisa ni los guarda aparte | **Usuario** |

## Simplificación de precintos, certificados y órdenes (24/12/2026, versión 0.8.0)
Reemplaza las decisiones anteriores que la contradigan; esas quedan más abajo como antecedente.

| Tema | Decisión | Estado |
|---|---|---|
| Precintos | Solo importa el último número de cada reloj: una fila en uso que se sobrescribe; números repetidos permitidos; ningún trabajo exige precinto. Los precintos históricos ya cargados se conservan «por ahora» | **Usuario** |
| Tipos de orden | Reparación (por defecto), Diagnóstico y Nueva instalación. Las órdenes viejas conservan su tipo | **Usuario** |
| Entrega | Sin exigencias técnicas; el presupuesto aprobado sin cargar avisa, no bloquea | **Usuario** |
| Cliente | Sigue siendo obligatorio en la orden; licencia, vehículo y taxímetro son opcionales | **Usuario** |
| Recepción digital | Genera la orden con tipo Reparación por defecto. Los textos públicos y el aviso de privacidad no se tocaron | **Usuario** |
| Tarifadas y Certificados de precintado | Se retiran los módulos; se conservan tablas y filas; la `0008` quita los tres triggers sobre `ordenes_trabajo` | **Usuario** |
| Certificado | Rápido, desde la orden: prellenado, editable, sin validaciones, estados ni versiones; número de la orden; copia opcional como adjunto; mismo diseño de PDF | **Usuario** |
| Fecha y formato del precinto | Sin control: se acepta cualquier fecha y cualquier texto como número (el pedido fue «sin motivo obligatorio ni control de fecha»). La auditoría sugirió rechazar fechas futuras; no se repuso | **Usuario** |
| Licencia y taxímetro de una orden con precinto cargado | No se cambian, aunque otra orden cargue después otro precinto en el mismo reloj (se mira también `registro_actividad`) | Regla anterior, conservada |
| `CHECK` de tipos de orden | No cambia: la base acepta los 11 tipos y el servicio solo los 3 nuevos (evita recrear `ordenes_trabajo`) | Agente |

## Tarifadas y certificados (17/11/2026) — módulo retirado en la 0.8.0
| Tema | Decisión | Estado |
|---|---|---|
| Modelo del certificado | El del usuario (documento Word original, que queda solo en la PC y no se versiona porque tiene datos del taller y metadatos personales), sin tarifa aplicada, sin homologación INTI/fabricante, sin firma del titular ni firma digital; un único bloque de firma del responsable técnico y sello del taller, sin nombre de firmante | **Usuario** |
| Ordenanza Municipal N.º 9871/2011 | Se imprime: el usuario confirmó que es la vigente. Está en una sola constante (`ORDENANZA` en `app/services/certificado_pdf.py`) | **Usuario** (confirmada) |
| Precinto en la tarifada | La orden de trabajo de cambio de tarifa es la única fuente del precinto (se registra al colocarlo, sin «previsto/confirmado»). La tarifada elige la orden: solo «cambio de tarifa», mismo taxímetro y licencia, «listo para entregar» o «entregado»; una orden por renglón; la orden vinculada no se cancela ni se elimina. Sugerencia automática si hay una sola; si no hay, se ofrece crearla | **Usuario** (17/11/2026) |
| Órdenes vinculadas a una tarifada | Solo pasan entre «listo para entregar» y «entregado»; no retroceden, no se cancelan ni se eliminan (también lo impide la base). Para corregir el precinto, un administrador la reabre como «listo para entregar» y se genera una versión nueva del certificado; la anterior conserva copia, PDF y huella. La orden tiene que estar a nombre del titular de la licencia al vincularla | **Usuario** |
| Precinto vigente al emitir | El precinto de la orden tiene que seguir colocado en el taxímetro; una reparación posterior que lo reemplazó impide emitir hasta resolver la diferencia (la ficha lo advierte). La corrección del precinto se hace desde la orden: si ya lo retiró un trabajo posterior, se corrige el registro histórico sin tocar el precinto vigente, y la versión nueva del certificado usa el número corregido | **Usuario** (17/11/2026) |
| Titular en el certificado | Se emite a nombre del titular actual de la licencia; la orden conserva su titular | **Usuario** (17/11/2026) |
| Fecha de inicio de campaña | No se implementa una corrección administrativa; se mantiene el rechazo de fechas futuras | **Usuario** (17/11/2026) |
| Unidad del certificado | Uno por taxímetro en servicio | Propuesta del agente, **pendiente de confirmar** |
| Corrección | Mismo número con versión («2026-0001 v2») | Propuesta del agente, **pendiente de confirmar** |
| Datos del taller en el certificado (18/11/2026) | Fuera del código: configuración local `data/config/taller.json` (excluida de Git; modelo vacío en `docs/taller.ejemplo.json`). Todos los campos obligatorios: si falta alguno no se genera el certificado y se nombra el campo, nunca el valor. Se lee en cada emisión (sin caché). No viaja en el backup | Pedido del usuario (etapa 2 de cierre) |
| Generador de PDF | Propio, sin dependencias nuevas (fuentes estándar del PDF), tamaño A4 (el modelo original era Carta) | Agente |
| PDF guardado | Dentro de la base (columna `certificados.pdf`): atómico con el resto y viaja en los backups | Agente |

## Certificados de precintado (19/11/2026, versión 0.7.0) — módulo retirado en la 0.8.0
| Tema | Decisión | Estado |
|---|---|---|
| Módulo | Independiente de las tarifadas y de las órdenes de trabajo; tabla nueva `certificados_precinto` (no se modifica `certificados`) | **Usuario** |
| Motivos | Solo `rotura_precinto` («ROTURA DE PRECINTO») y `nueva_instalacion` («NUEVA INSTALACIÓN»); observaciones editables. No se menciona dónde se hizo el trabajo | **Usuario** |
| Nueva instalación | Certifica el precinto que registró la instalación (vigente, motivo «Instalación», misma fecha que el inicio de la unidad actual, sin otro certificado); no se pide otro número ni se toca `asignaciones.cambiar` | **Usuario** |
| PDF | El mismo generador y formato de las tarifadas, sin cambios en sus textos fijos | **Usuario** |
| Numeración | Serie propia `CP-AAAA-0001`, correlativa por año | **Usuario** |
| Anulación | Solo administradores, con motivo; el precinto se declara «bien colocado» o «número mal cargado» (se registra el correcto con la misma fecha). Nunca se revive el anterior ni se reescribe el historial. Un reemplazo por certificado anulado | **Usuario** (propuesta del agente aprobada) |
| Leyenda de reemplazo | En el PDF (la del generador) y en pantalla | **Usuario** |
| Estados posteriores | No (sin WhatsApp, presentación, firma ni entrega) | **Usuario** |
| Permisos | Emite cualquier usuario; anula solo administrador | **Usuario** |
| Tarifada pendiente | Aviso antes de confirmar; no bloquea | **Usuario** |
| Ficha del cliente | Sin cambios en esta etapa (acceso desde la ficha del taxímetro y el listado) | **Usuario** |
| Reutilización | Se llaman `tarifadas._limpiar_datos`, `_titular_vigente` y `certificado_vigente` sin extraerlas a otro módulo | **Usuario** |

## Recepción digital mediante QR (18/11/2026, versión 0.6.0)
| Tema | Decisión | Estado |
|---|---|---|
| Acceso de los clientes | El formulario se publica en Internet **solo** a través de una aplicación pública separada (`crear_app_publica`, `run_recepcion.bat`, `127.0.0.1:8001`) detrás de un túnel con HTTPS. El sistema interno sigue sin exponerse (excepción acotada a la regla «no exponer a Internet»: solo el formulario) | **Usuario** (opción B) |
| Destinatario del certificado | Si la orden que respalda la tarifada salió de una recepción, el WhatsApp de esa recepción (contacto de la operación); si no, el de la ficha, como antes. La ficha del titular no se modifica | **Usuario** (opción A) |
| Código QR | Generado localmente con `segno` (Python puro, sin dependencias), PNG y SVG | **Usuario** |
| Aviso de privacidad | Texto inicial redactado por el agente con los datos de `data/config/taller.json` (sin inventar datos). Versión `2026-11-v1`; cada recepción guarda la versión, el texto exacto y su huella. **Debe revisarse legalmente antes de usarlo en producción.** No se pide consentimiento para publicidad | **Usuario** (aprobó la redacción inicial) |
| Permisos | Operadores y administradores gestionan recepciones; solo un administrador reabre una cancelada y verifica la dirección del QR (con Tailscale) | Propuesta del agente, sin objeción |
| Duplicados | Misma licencia, patente y teléfono en las últimas 12 h con otra recepción abierta: se avisa, no se bloquea | Propuesta del agente, sin objeción |
| Orden generada | Tipo «reparación» por defecto desde la `0.8.0` (antes, «cambio de tarifa»); se puede elegir otro; se crea con `ordenes.crear`. Si un administrador elimina la orden, la recepción vuelve a «Lista para generar OT» | Propuesta del agente, sin objeción |
| Vínculo con la orden | En `recepciones.orden_id` (único), no en `ordenes_trabajo`, para no recrear esa tabla y perder sus triggers | Agente |
| Apertura y cierre manual (18/11/2026) | Dos procesos independientes (`run.bat` = solo SERMAR; `run_recepcion.bat` = formulario público + túnel; `stop_recepcion.bat`) y una habilitación administrativa en SERMAR, independiente del proceso. El formulario deja de servirse desde SERMAR | **Usuario** |
| Habilitación por defecto | Deshabilitada (falla cerrada) hasta que un administrador la habilite | Agente |
| Túnel (reemplazada el 18/11/2026, ver «Tailscale Funnel») | ~~Cloudflare Tunnel con nombre (dirección fija); credenciales en la carpeta `.cloudflared` del usuario~~. Se eliminaron el código, los ajustes (`recepcion_url_publica`, `recepcion_tunel_id`, `recepcion_puerto_metricas`) y las pruebas de cloudflared | Agente |
| Tailscale Funnel (18/11/2026) | Único mecanismo de publicación de la recepción digital (sin dominio ni suscripción; no se usan túneles rápidos de Cloudflare). `tailscale funnel http://127.0.0.1:<puerto>` en **primer plano** como hijo supervisado (alternativa A): nunca `--bg` ni `reset`. Si hay cualquier configuración de Serve/Funnel previa, SERMAR no abre y no la toca. Verificación estricta de la sesión al abrir, cada 2 s y al cerrar. Se conservan supervisor, mutex, arbitraje, Job Object, eventos y pedidos de cierre. Dirección: se guarda solo el nombre verificado de la PC (`recepcion_hostname`, opción B) para poder imprimir el QR con el túnel cerrado; un cambio de identidad no se reemplaza solo. IP del visitante: `X-Forwarded-For` solo con `Tailscale-Funnel-Request: ?1`; se deja de confiar en `CF-Connecting-IP`. El QR definitivo se genera y verifica en la notebook del taller | **Usuario** |
| Correcciones finales de auditoría (18/11/2026) | M-1: la configuración efectiva del túnel se compara completa con la esperada, con lista cerrada de claves y solo normalizaciones de formato conocidas. M-2: pedido de cierre persistente con hora + mutex de arbitraje entre iniciar y detener (un cierre no se pierde aunque el supervisor no haya creado nada; uno viejo no impide arrancar). B-10: pruebas propias de la migración 0006. Sin migración 0007 (la 0006 no se aplicó en ninguna base real) | Pedido del usuario (auditoría independiente) |
| Correcciones de la auditoría de Tailscale Funnel (19/11/2026) | H-1: la dirección pública se guarda con compensación (nombre nuevo → registro + commit → si falla, vuelve el nombre anterior); se documentan sus límites, sin prometer atomicidad entre SQLite y `settings.json`. H-2: se elimina el ajuste `recepcion_cookie_https`; `Secure` lo decide solo el supervisor. H-3: `null` en `funnel status --json` no cuenta como «sin configuración»: es un error que no se puede verificar. H-7: las pruebas con procesos informan el puerto elegido cuando fallan (solo diagnóstico). H-4 y H-5 quedan pendientes (ver el informe de entrega) | Pedido del usuario (auditoría OpenCode) |
| Correcciones de auditoría, segunda parte (18/11/2026) | M4: la habilitación pasa de `settings.json` a la tabla `recepcion_habilitacion` (fuente única, misma transacción que la auditoría; se amplió la migración 0006, que no se había aplicado en ninguna base real). B1: cabeceras como middleware más externo. B2: bloqueo de escritura de la fila de habilitación antes de verificar y guardar. B3: uso único del comprobante garantizado por la base al confirmar. B4: estado del túnel verificado (identidad del proceso, JSON, configuración). O1: clave de sesión propia. O3: cookie Secure con túnel. O5: comprobante atado a la sesión. O6: handles liberados si falla el grupo de procesos | Pedido del usuario (auditoría independiente) |
| Correcciones de auditoría (18/11/2026; A1, A2 y M3 reemplazadas el mismo día, ver «Tailscale Funnel») | ~~A1: no se lee YAML del usuario (se genera la configuración y se verifica la efectiva en vivo; sin dependencias nuevas).~~ ~~A2: solo el cloudflared de Archivos de programa con firma Authenticode válida de «Cloudflare, Inc.»~~; se eliminaron los ajustes `recepcion_tunel_exe`, `recepcion_tunel_config` y `recepcion_cabecera_ip`; el túnel simulado de las pruebas se inyecta solo desde código de pruebas. A3/M1: mutex, evento y Job Object con nombre; sin cierres por PID. M2: puertos validados al guardar y al usar. ~~M3: IP solo de `CF-Connecting-IP` válida~~. **Vigente hoy:** A1, A2 y M3 eran de Cloudflare Tunnel, que se eliminó. Rige la política de la fila «Tailscale Funnel»: solo el `tailscale.exe` oficial con firma válida de «Tailscale Inc.», sin ajustes para usar otro ejecutable; la publicación se verifica con el estado de Funnel, no con un YAML; IP del visitante solo de `X-Forwarded-For` con `Tailscale-Funnel-Request: ?1`. Siguen vigentes A3/M1, M2 y que el Tailscale simulado se inyecte solo desde código de pruebas | Pedido del usuario (auditoría independiente) |

## Aclaraciones posteriores
- **Precintos** *(reemplazada en la 0.8.0)***:** un taxímetro lleva un solo precinto a la vez; cada cambio de tarifa o instalación nueva retira el anterior y registra otro (`uq_precintos_vigente`).
- **Propiedad de los taxímetros:** el dueño es el titular de la licencia donde está instalado (decisión del taller). Se aplicó a los equipos importados y se mantiene en cada instalación y cambio de titular.
- **Cantidades:** enteras (unidades). Si hiciera falta vender por metro, se amplía.
- **Entrega de órdenes** *(reemplazada en la 0.8.0: no se exige nada)***:** se exigen los registros técnicos según el tipo de trabajo (precinto, asignación).
- **Varias unidades por licencia (aclaración posterior):** un titular puede tener varios vehículos y taxímetros en servicio al mismo tiempo, tanto en distintas licencias como dentro de una misma licencia. Se relajó la restricción «una asignación vigente por licencia»; las demás protecciones se mantienen.
