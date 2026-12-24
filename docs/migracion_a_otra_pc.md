# Migrar SERMAR a otra computadora

## En la PC actual
1. Cerrar el sistema (ventana de `run.bat`).
2. `scripts\sermar.bat backup` y copiar el ZIP (de `data\backups\`) a un pendrive.
3. `scripts\sermar.bat verificar-backup RUTA.zip` → debe decir **VÁLIDO**.
4. Copiar también la carpeta del programa (sin `.venv`) o descargar la misma versión.

## En la PC nueva
1. Instalar Python 3.11+ y copiar la carpeta del programa. Ejecutar `scripts\install.bat`.
2. `scripts\sermar.bat restaurar D:\ruta\backup.zip` (escribir RESTAURAR cuando lo pida).
   Agregar `--con-configuracion` solo si se quieren traer también los ajustes de backups.
3. `scripts\sermar.bat estado` → comprobar usuarios y cantidad de datos.
4. `run.bat` y entrar con los usuarios existentes (las contraseñas viajan en el backup, ya cifradas).
5. Configurar de nuevo el destino externo: `scripts\sermar.bat config-backup --externo F:\SERMAR_BACKUPS`
   Copiar también `data\config\taller.json` de la PC vieja (datos del taller del certificado; el backup no lo
   incluye). Sin ese archivo los certificados salen sin los datos del taller y la recepción digital no abre el formulario (ver README, «Datos del taller en el certificado»).
6. Fijar la IP de la nueva PC en el router y habilitar el Firewall solo en red privada.
7. Verificar unos clientes y fotos, hacer un backup nuevo y recién entonces retirar la PC vieja.

## Alternativa: copiar la carpeta `data\`
Con el sistema cerrado se puede copiar `data\` completa a la PC nueva (o apuntar `SERMAR_DATA_DIR`
a ella). Es válido, pero el backup ZIP es preferible: se verifica y detecta daños.
