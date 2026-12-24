# Actualizar SERMAR en la notebook del taller

Desde la `0.8.0`, SERMAR se actualiza desde Internet con **`actualizar.bat`**. No hace falta pendrive.

Los datos del taller (carpeta `data`), el archivo `.env` y la identidad de Tailscale **no cambian** al actualizar.
Lo único que se agrega en `data` es un backup.

---

## La primera vez (una sola vez)

Hace falta porque la versión `0.7.0` se copió a mano y todavía no está conectada con GitHub.
**Antes de empezar**, la versión nueva tiene que estar publicada en `main`.

### 1. Guardar los certificados que se necesiten
La `0.8.0` **ya no muestra** los certificados de tarifadas ni los de precintado que se emitieron antes. No se borran, pero
no hay pantalla para verlos. Abrir SERMAR y **descargar los PDF** que se quieran tener a mano.

### 2. Cerrar todo
Cerrar la ventana de `run.bat`. Si la recepción digital está abierta, usar `stop_recepcion.bat`.

### 3. Instalar Git
Descargar **Git for Windows** de <https://git-scm.com/download/win> (64-bit) e instalarlo dejando **todas las opciones como
vienen**. No hace falta crear ninguna cuenta.

### 4. Descargar la carpeta de preparación
Abrir el menú Inicio, escribir `cmd`, presionar Enter, y pegar esta línea:

```
git clone -c core.autocrlf=true https://github.com/Silvito/sermar-crm.git "%USERPROFILE%\SERMAR-PREPARAR"
```

Tiene que quedar **aparte** de la carpeta de SERMAR. Si dice que `git` no se reconoce, cerrar esa ventana y abrir otra.

### 5. Preparar y actualizar
En la misma ventana, pegar:

```
"%USERPROFILE%\SERMAR-PREPARAR\scripts\primera_vez.bat"
```

1. Pide la carpeta de SERMAR: arrastrarla a la ventana y presionar Enter.
2. Muestra la carpeta, la versión y la migración de la base. **Tiene que decir versión `0.7.0` y migración `0007`.**
   Si dice otra cosa, no escribir `SI`: presionar Enter para cancelar y consultar.
3. Si está bien, escribir `SI`. Guarda una copia del programa actual y conecta la carpeta con GitHub.
4. Muestra la versión instalada y la disponible. Escribir `SI` para actualizar.
5. Esperar hasta que diga **TERMINÓ BIEN**.

Los archivos que la `0.8.0` eliminó se quitan solos. Si había restos de versiones más viejas, los aparta en la carpeta
`actualizaciones` (no los borra).

### 6. Comprobar
1. Abrir `run.bat`. La primera vez tarda un poco más: actualiza la base (de la `0007` a la `0008`) y antes hace otro backup.
2. Entrar y mirar que estén los clientes y las órdenes. El menú ya no tiene *Tarifadas* ni *Certificados de precintado*.
3. Abrir una orden, tocar **Certificado** y ver el PDF.
4. En *Recepciones → Recepción digital*, comprobar que la dirección sea la misma de antes. **No** hace falta cambiarla.
5. Abrir `run_recepcion.bat` y probar el QR desde un celular **con datos móviles**.

Conservar la carpeta `SERMAR-PREPARAR`: hace falta si alguna vez se vuelve a la `0.7.0` y se quiere actualizar de nuevo.

---

## Las próximas veces

1. Cerrar `run.bat` y la recepción digital.
2. Doble clic en **`actualizar.bat`**, en la carpeta de SERMAR.
3. Mirar las versiones y escribir `SI`.
4. Cuando diga **TERMINÓ BIEN**, abrir `run.bat`.

| Si dice… | Qué significa |
|---|---|
| **No hay novedades** | Ya está la última versión. No cambió nada |
| **Hay programas abiertos** | Cerrar SERMAR o la recepción y repetir. El actualizador no los cierra |
| **No se pudo consultar GitHub** | No hay Internet. No cambió nada; probar más tarde |
| **Hay archivos del programa modificados** | Alguien cambió el programa en esa PC. No cambió nada; consultar antes de seguir |
| **La actualización falló y se volvió a dejar la versión…** | Quedó como estaba. Se puede seguir trabajando; avisar |
| **NO abra SERMAR** | Quedó a medias. No abrirlo y avisar |

En `actualizaciones\registro.txt` queda anotado cada paso: versión, commit y backup.

---

## Volver a la versión anterior

El programa viejo **no puede abrir** una base que ya usó la versión nueva: hay que cambiar el programa **y** restaurar el
backup de antes. `volver_atras.bat` hace las dos cosas y elige solo el backup correcto.

> **Todo lo que se cargó después de actualizar se pierde de SERMAR.** Antes de volver se guarda en otro backup, pero la
> versión vieja no puede abrirlo. Si SERMAR no se abrió después de actualizar, no se pierde nada.

1. Cerrar `run.bat` y la recepción digital.
2. Doble clic en `scripts\volver_atras.bat`.
3. Leer lo que muestra y escribir `VOLVER`.
4. Cuando diga **TERMINÓ BIEN**, abrir `run.bat`.

Deshace **la última** actualización. Si hubo varias, se repite para volver de a una.

### A mano (solo si `volver_atras.bat` no funciona)
Con todo cerrado, en una ventana de `cmd`:

1. Abrir `actualizaciones\registro.txt` y buscar el renglón **«Antes de actualizar: versión 0.7.0»**. Ahí están el commit y
   el **backup correcto**.
2. `cd /d CARPETA-DE-SERMAR`
3. `git status` — si muestra archivos modificados, no seguir y consultar.
4. `git reset --hard COMMIT`
5. `scripts\sermar.bat restaurar "RUTA-DEL-BACKUP"` y escribir `RESTAURAR`.
6. Recién ahora abrir `run.bat`.

**Cuidado:** no abrir `run.bat` entre los pasos 4 y 5. El programa viejo no arranca con la base nueva, pero crea **otro**
`sermar_premigracion_…` que ya tiene la base nueva y **no sirve** para volver. El correcto es el del registro, no el más
reciente.

---

## Lo que nunca hay que hacer
- Copiar la carpeta `data` de otra PC sobre la notebook.
- Usar `git clean`: puede borrar archivos propios.
- Editar los archivos del programa en la notebook: la próxima actualización se detiene.
