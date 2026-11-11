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

## Precintos
- Un solo precinto vigente por taxímetro (BD). Cada número se usa una sola vez (Servicio).
- Cambio de tarifa e instalación nueva exigen precinto nuevo; el anterior se retira (`fecha_retiro`), nunca se sobrescribe.
- Al retirar un taxímetro de una licencia, su precinto se cierra con motivo «Desinstalación».
- Los precintos importados del Excel son «último conocido», con fecha desconocida.

## Compraventa
- Tipos: `venta_sermar`, `compra_sermar`, `entre_taxistas`, `intermediacion` (única con comisión de SERMAR).
- Solo el propietario actual puede vender. Concretar cambia la propiedad y nada más. Estados: pendiente → concretada / anulada (solo pendientes).

## Órdenes de trabajo
- Numeración `OT-AAAA-0001` por año, transaccional (probada con concurrencia).
- Renglones con **precio y costo congelados** al cargarse. Orden entregada/cancelada = bloqueada; solo un administrador reabre.
- Entregar exige los registros técnicos del tipo de trabajo (ver README). Cancelar exige que no haya pagos vigentes.
- Vínculos de la orden: se crea por el **número de licencia** (trae el titular y las unidades; con una sola unidad se completa; con varias se elige). El número tipeado se resuelve en el servidor, así que vale aunque la pantalla no alcance a actualizarse. Alternativa por cliente: con una única licencia se infiere. Un cliente elegido a mano tiene prioridad sobre el titular. Se pueden editar mientras está abierta (cambiar a otra licencia cambia al titular, salvo que haya pagos o presupuestos); no se puede cambiar el cliente si hay pagos o presupuestos, ni la licencia/taxímetro si ya se registraron precintos o cambios desde la orden.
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

## Inventario
- `stock = suma de movimientos` (hay control visible). UPDATE condicional: el stock no queda negativo ni con consumo simultáneo (prueba con hilos).

## Permisos
- **Administrador:** todo. **Operador:** operación diaria; no cambia tarifas, no anula pagos, no autoriza excepciones, no reabre órdenes, no importa ni hace backups.

## Migraciones
- `0004` reemplaza el índice único «una asignación vigente por licencia» por uno común (sin tocar datos).
- `0003` convierte los vínculos `orden_id` / `transaccion_id` en claves foráneas y completa la propiedad de los equipos instalados según la regla del titular.
  Al arrancar, si hay migraciones pendientes, se hace antes un backup `sermar_premigracion_*`.
