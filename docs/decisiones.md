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

## Aclaraciones posteriores
- **Precintos:** un taxímetro lleva un solo precinto a la vez; cada cambio de tarifa o instalación nueva retira el anterior y registra otro (`uq_precintos_vigente`).
- **Propiedad de los taxímetros:** el dueño es el titular de la licencia donde está instalado (decisión del taller). Se aplicó a los equipos importados y se mantiene en cada instalación y cambio de titular.
- **Cantidades:** enteras (unidades). Si hiciera falta vender por metro, se amplía.
- **Entrega de órdenes:** se exigen los registros técnicos según el tipo de trabajo (precinto, asignación).
- **Varias unidades por licencia (aclaración posterior):** un titular puede tener varios vehículos y taxímetros en servicio al mismo tiempo, tanto en distintas licencias como dentro de una misma licencia. Se relajó la restricción «una asignación vigente por licencia»; las demás protecciones se mantienen.
