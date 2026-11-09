# Importación de Excel/CSV

Columnas esperadas (se detectan solas por el encabezado; se pueden reasignar en pantalla):
`LICENCIA` (obligatoria), `ID_RELOJ`, `MARCA_RELOJ`, `TITULAR`, `PRECINTO`, `AUTO_MARCA`, `PATENTE`.

## Garantías
- El archivo subido se **copia** a `data\imports\`; el original no se toca.
- Los valores originales de cada fila quedan guardados tal cual (`import_filas`).
- Antes de importar se crea un backup `sermar_preimportacion_*.zip`. La importación es todo o nada.
- No se inventan datos: lo que falta queda vacío; fechas desconocidas quedan en blanco; no se asigna propietario a los taxímetros.

## Qué pasa con cada fila
| Resultado | Cuándo | Qué se hace |
|---|---|---|
| Lista | Sin observaciones | Se importa |
| Con avisos | ID_RELOJ repetido o con letras, marca del reloj dudosa, patente de formato raro, titular con nombre repetido, licencia sin titular, precinto repetido | Se importa y se crea un aviso en *Para revisar* |
| Retenida | Licencia repetida en el archivo, patente repetida, patente ya existente, falta la licencia | **No se importa**; queda en el informe |
| Ya existe | La licencia ya está en el sistema | Se omite |
| Vacía | Sin datos | Se ignora |

## Criterios
- **Titulares:** cada fila crea una persona. Nombres iguales **no se fusionan**; se avisa. El texto se guarda con mayúscula inicial en *Nombre* (el original sigue en `import_filas`).
- **ID_RELOJ repetido:** cada fila crea su propio taxímetro; todos quedan marcados para revisar.
- **Marca del reloj:** solo se normalizan variantes seguras (FUL-MAR, FULMAR, FUL MAR, DIGITAC). Otras (p. ej. «f», «DIGITAX») se guardan como vinieron y se avisan.
- **Precinto:** queda como precinto vigente, fecha de colocación desconocida, origen `importado`.
- **Vehículo:** `AUTO_MARCA` va a *Marca* (la planilla mezcla marca y modelo).

## Resolver filas retenidas
Corregir una copia de la planilla (o cargar la licencia a mano) y volver a importar: lo que ya existe se omite.
