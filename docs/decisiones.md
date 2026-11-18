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

## Tarifadas y certificados (17/11/2026)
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

## Aclaraciones posteriores
- **Precintos:** un taxímetro lleva un solo precinto a la vez; cada cambio de tarifa o instalación nueva retira el anterior y registra otro (`uq_precintos_vigente`).
- **Propiedad de los taxímetros:** el dueño es el titular de la licencia donde está instalado (decisión del taller). Se aplicó a los equipos importados y se mantiene en cada instalación y cambio de titular.
- **Cantidades:** enteras (unidades). Si hiciera falta vender por metro, se amplía.
- **Entrega de órdenes:** se exigen los registros técnicos según el tipo de trabajo (precinto, asignación).
- **Varias unidades por licencia (aclaración posterior):** un titular puede tener varios vehículos y taxímetros en servicio al mismo tiempo, tanto en distintas licencias como dentro de una misma licencia. Se relajó la restricción «una asignación vigente por licencia»; las demás protecciones se mantienen.
