"""Certificado técnico del reloj taxímetro en PDF (una página, A4).

Generador propio y mínimo (sin dependencias externas): usa las fuentes estándar del PDF (Helvetica) con
codificación WinAnsi (cp1252), que cubre todo el español: tildes, ñ, ü, ¿, ¡, «º», «ª», «°», comillas tipográficas,
guiones largos, «€». El contenido se escribe sin comprimir;
con el logo (un JPEG incrustado tal cual) el PDF pesa unos 100 KB.

No valida ni rechaza nada (0.8.0): siempre sale un PDF.
  - Un dato vacío se imprime como «—»; un dato del taller que falta, en blanco.
  - Un carácter que la fuente no puede imprimir (p. ej. emojis) se imprime como «?».
  - Los textos largos bajan de tamaño de letra; si aun así no entran, se cortan con «…».
  - Los textos se imprimen en MAYÚSCULAS (formato del modelo) y los espacios repetidos se imprimen como uno solo.
Una fuente Unicode incrustada (TrueType) exigiría distribuir el archivo de la fuente y un generador mucho más
complejo (o una dependencia nueva); con WinAnsi alcanza para los textos del taller.

Basado en el modelo acordado por el usuario (el documento original no se versiona: tiene datos del taller y
metadatos personales). Respecto del original, por decisión expresa:
  - NO llevan: tarifa aplicada, «Certificado homologación INTI / fabricante», firma del titular de licencia,
    firma digital, ni el nombre de una única persona como firmante.
  - Lleva un único bloque centrado de firma del responsable técnico y espacio para el sello del taller
    (firma y sello físicos, en el taller).
Los textos fijos del modelo están SOLO en este archivo. No modificarlos sin el usuario.

Los datos que identifican al taller (nombre, titular, habilitación, domicilio, teléfono, Ingresos Brutos y CUIT) NO
están en el código: se leen de la configuración local `data/config/taller.json` (carpeta excluida de Git; ver
`docs/taller.ejemplo.json` y el README). El certificado usa lo que haya; el aviso de privacidad de la recepción
digital, en cambio, los exige todos (`datos_taller`). Los mensajes de error nombran los campos, nunca sus valores.
"""
from __future__ import annotations

import json
import struct
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.config import BASE_DIR, get_rutas
from app.core.errores import ErrorValidacion

# ---- Textos fijos del modelo acordado (no inventar ni modificar) ----
TITULO_1 = "CERTIFICADO TÉCNICO"
TITULO_2 = "RELOJ TAXÍMETRO"
# Referencia normativa del certificado original (norma pública). El usuario confirmó que es la vigente (17/11/2026).
# Vacío = no se imprime.
ORDENANZA = "ORDENANZA MUNICIPAL N.º 9871/2011"
DECLARACION = "CERTIFICO: QUE EL RELOJ TAXÍMETRO CUMPLE CON LAS DISPOSICIONES DE REGLAMENTACIÓN MUNICIPAL."
LEYENDA_PRECINTO = "(LA VIOLACIÓN DEL PRECINTO DEL RELOJ ES RESPONSABILIDAD DEL TITULAR)"
LEYENDA_FIRMA = "FIRMA DEL RESPONSABLE TÉCNICO"
LEYENDA_SELLO = "SELLO DEL TALLER"

# ---- Datos del taller: configuración local (data/config/taller.json) ----
# clave del archivo -> descripción para los mensajes
CAMPOS_TALLER = {
    "nombre": "nombre del taller",
    "subtitulo": "renglón debajo del nombre, con el titular del taller",
    "habilitacion": "número de habilitación municipal",
    "direccion": "domicilio del taller",
    "telefono": "teléfono del taller",
    "ingresos_brutos": "número de Ingresos Brutos",
    "cuit": "CUIT del taller",
}


@dataclass(frozen=True)
class DatosTaller:
    nombre: str
    subtitulo: str
    habilitacion: str
    direccion: str
    telefono: str
    ingresos_brutos: str
    cuit: str


def datos_taller() -> DatosTaller:
    """Lee y EXIGE la configuración completa del taller (la usa el aviso de privacidad de la recepción digital). Se lee
    en cada uso (sin caché): un cambio en el archivo vale enseguida. ErrorValidacion con los campos que faltan; nunca muestra los valores."""
    archivo = get_rutas().taller_file
    ayuda = (f"Complete el archivo {archivo} (hay un modelo en docs/taller.ejemplo.json) y vuelva a intentar. "
             "No se generó nada.")
    try:
        leido = json.loads(archivo.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ErrorValidacion("Faltan los datos del taller: no existe el archivo de "
                              f"configuración. {ayuda}") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorValidacion("No se pudo leer la configuración de los datos del taller (el archivo está dañado o "
                              f"mal escrito). {ayuda}") from None
    if not isinstance(leido, dict):
        raise ErrorValidacion(f"La configuración de los datos del taller tiene un formato incorrecto. {ayuda}")
    valores, faltan, invalidos = {}, [], []
    for clave, descripcion in CAMPOS_TALLER.items():
        valor = leido.get(clave)
        valor = " ".join(valor.split()) if isinstance(valor, str) else ""
        if not valor:
            faltan.append(f"{clave} ({descripcion})")
        elif caracteres_no_imprimibles(valor):
            invalidos.append(f"{clave} ({descripcion})")
        valores[clave] = valor
    if faltan:
        raise ErrorValidacion(f"Faltan datos del taller: {', '.join(faltan)}. {ayuda}")
    if invalidos:
        raise ErrorValidacion("Datos del taller con caracteres que no se pueden imprimir: "
                              f"{', '.join(invalidos)}. {ayuda}")
    return DatosTaller(**valores)


def _taller_disponible() -> DatosTaller:
    """Los datos del taller que haya, sin exigir ninguno: lo que falta (o no se puede leer) queda vacío."""
    try:
        leido = json.loads(get_rutas().taller_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        leido = None
    leido = leido if isinstance(leido, dict) else {}
    return DatosTaller(**{k: " ".join(leido[k].split()) if isinstance(leido.get(k), str) else "" for k in CAMPOS_TALLER})


def faltantes_taller() -> list[str]:
    """Descripción de los datos del taller que saldrán en blanco (para avisar en pantalla)."""
    taller = _taller_disponible()
    return [descripcion for clave, descripcion in CAMPOS_TALLER.items() if not getattr(taller, clave)]


LOGO = BASE_DIR / "app" / "static" / "img" / "logo-completo.jpg"
NOMBRE_EN_LOGO = "SERMAR"          # si el taller se llama así, el logo ya lo dice y no se repite
ALTO_LOGO = 88.0
ALTO_LOGO_CHICO = 50.0             # con observaciones muy largas: deja a los datos el mismo lugar que sin logo

ANCHO, ALTO = 595.28, 841.89      # A4 en puntos
MARGEN = 56.0
PIE = 48.0                        # lo último impreso no baja de acá
TAMANIOS_OBSERVACIONES = (10.5, 10, 9.5, 9, 8.5, 8, 7, 6)

# Anchos de las fuentes estándar (unidades de 1/1000), caracteres ASCII 32..126 (métricas AFM de Adobe).
_W_REG = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
          556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278,
          500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469,
          556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
          278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
_W_BOLD = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
           556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278,
           556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584,
           556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556,
           333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584]
_EXTRA = {"º": 365, "ª": 370, "°": 400, "«": 556, "»": 556, "·": 278, "–": 556, "—": 1000, "“": 333, "”": 333,
          "‘": 222, "’": 222, "…": 1000, "•": 350, "€": 556, "¿": 611, "¡": 333, "×": 584, "±": 584}


def _ancho_car(c: str, negrita: bool) -> int:
    tabla = _W_BOLD if negrita else _W_REG
    if " " <= c <= "~":
        return tabla[ord(c) - 32]
    if c in _EXTRA:
        return _EXTRA[c]
    base = unicodedata.normalize("NFKD", c)[:1]          # Á -> A, ñ -> n (mismo ancho)
    return tabla[ord(base) - 32] if base and " " <= base <= "~" else 556


def ancho_texto(texto: str, tam: float, negrita: bool = False) -> float:
    return sum(_ancho_car(c, negrita) for c in texto) * tam / 1000


def preparar(texto: str | None) -> str:
    """Forma canónica del texto: NFC (tildes compuestas), saltos de línea «\\n», tabulaciones como espacios."""
    texto = unicodedata.normalize("NFC", texto or "")
    return texto.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")


def caracteres_no_imprimibles(texto: str | None, mayusculas: bool = True) -> list[str]:
    """Caracteres que el certificado no puede imprimir tal cual (fuera de WinAnsi o de control). Por defecto se revisa
    el texto en mayúsculas, que es como se imprimen los datos."""
    malos: list[str] = []
    texto = preparar(texto)
    for c in (texto.upper() if mayusculas else texto):
        if c == "\n":
            continue
        try:
            c.encode("cp1252")
            imprimible = not unicodedata.category(c).startswith("C")
        except UnicodeEncodeError:
            imprimible = False
        if not imprimible and c not in malos:
            malos.append(c)
    return malos


def _cp1252(texto: str) -> bytes:
    """Texto -> bytes WinAnsi, escapando lo que el PDF exige. Lo que no se puede imprimir sale como «?»."""
    texto = preparar(texto)                      # al pasar a mayúsculas pueden aparecer tildes sueltas
    for malo in caracteres_no_imprimibles(texto, mayusculas=False):
        texto = texto.replace(malo, "?")
    crudo = texto.encode("cp1252", errors="replace")
    return crudo.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _trozos(palabra: str, tam: float, ancho_max: float, negrita: bool) -> list[str]:
    """Parte una palabra que sola no entra en el renglón (sin perder caracteres)."""
    trozos, actual = [], ""
    for c in palabra:
        if actual and ancho_texto(actual + c, tam, negrita) > ancho_max:
            trozos.append(actual)
            actual = c
        else:
            actual += c
    return trozos + [actual]


def _cortar(renglones: list[str], cuantos: int, tam: float, ancho_max: float, negrita: bool = False) -> list[str]:
    """Los primeros `cuantos` renglones; si sobraba texto, el último termina en «…»."""
    if len(renglones) <= cuantos:
        return renglones
    ultimo = renglones[cuantos - 1]
    while ultimo and ancho_texto(ultimo + "…", tam, negrita) > ancho_max:
        ultimo = ultimo[:-1]
    return [*renglones[:cuantos - 1], ultimo + "…"]


def partir_lineas(texto: str, tam: float, ancho_max: float, negrita: bool = False) -> list[str]:
    """Renglones que entran en ancho_max. Respeta los saltos de línea; no descarta texto."""
    lineas: list[str] = []
    for parrafo in preparar(texto).split("\n"):
        actual = ""
        for palabra in parrafo.split():
            for trozo in (_trozos(palabra, tam, ancho_max, negrita)
                          if ancho_texto(palabra, tam, negrita) > ancho_max else [palabra]):
                prueba = f"{actual} {trozo}".strip()
                if actual and ancho_texto(prueba, tam, negrita) > ancho_max:
                    lineas.append(actual)
                    actual = trozo
                else:
                    actual = prueba
        lineas.append(actual)
    return lineas


def _ajustar(texto: str, tam: float, ancho_max: float, negrita: bool = False, minimo: float = 6) -> tuple[str, float]:
    """Un solo renglón que entra en ancho_max: baja la letra hasta `minimo` y, si aun así no entra, corta con «…»."""
    texto = preparar(texto).replace("\n", " ").strip()[:500]      # 500 letras no entran nunca en un renglón: se cortan igual
    while tam > minimo and ancho_texto(texto, tam, negrita) > ancho_max:
        tam = max(minimo, tam - 0.5)
    if ancho_texto(texto, tam, negrita) > ancho_max:
        while texto and ancho_texto(texto + "…", tam, negrita) > ancho_max:
            texto = texto[:-1]
        texto += "…"
    return texto, tam


@lru_cache(maxsize=4)
def _leer_logo(archivo: Path) -> tuple[bytes, int, int] | None:
    """(JPEG, ancho, alto) o None si falta, está cortado o no es un JPEG a color: el certificado sale igual, con el nombre escrito."""
    try:
        datos = archivo.read_bytes()
        if datos[:2] != b"\xff\xd8" or datos[-2:] != b"\xff\xd9":      # comienzo y final de un JPEG entero
            return None
        i = 2
        while datos[i] == 0xFF:
            marca, largo = datos[i + 1], struct.unpack(">H", datos[i + 2:i + 4])[0]
            if marca in (0xC0, 0xC2):                                  # encabezado con las medidas
                alto, ancho, canales = struct.unpack(">HHB", datos[i + 5:i + 10])
                return (datos, ancho, alto) if canales == 3 and ancho and alto else None
            i += 2 + largo
    except (OSError, IndexError, struct.error):
        pass
    return None


class _Lienzo:
    def __init__(self) -> None:
        self.ops: list[bytes] = []

    def texto(self, x: float, y: float, texto: str, tam: float, negrita: bool = False) -> None:
        fuente = b"/F2" if negrita else b"/F1"
        self.ops.append(b"BT " + fuente + b" %.2f Tf %.2f %.2f Td (" % (tam, x, y) + _cp1252(texto) + b") Tj ET")

    def centrado(self, y: float, texto: str, tam: float, negrita: bool = False) -> None:
        texto, tam = _ajustar(texto, tam, ANCHO - 2 * MARGEN, negrita)
        self.texto((ANCHO - ancho_texto(texto, tam, negrita)) / 2, y, texto, tam, negrita)

    def linea(self, x1: float, y1: float, x2: float, y2: float, grosor: float = 0.8) -> None:
        self.ops.append(b"%.2f w %.2f %.2f m %.2f %.2f l S" % (grosor, x1, y1, x2, y2))

    def rect(self, x: float, y: float, w: float, h: float, grosor: float = 0.8, punteado: bool = False) -> None:
        guion = b"[3 3] 0 d " if punteado else b"[] 0 d "
        self.ops.append(guion + b"%.2f w %.2f %.2f %.2f %.2f re S [] 0 d" % (grosor, x, y, w, h))

    def logo(self, x: float, y: float, w: float, h: float) -> None:
        self.ops.append(b"q %.2f 0 0 %.2f %.2f %.2f cm /Logo Do Q" % (w, h, x, y))

    def gris(self, nivel: float) -> None:
        self.ops.append(b"%.2f g" % nivel)


def _armar_pdf(contenido: bytes, titulo: str, logo: tuple[bytes, int, int] | None = None) -> bytes:
    recurso_logo = b" /XObject << /Logo 8 0 R >>" if logo else b""
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /Font << /F1 4 0 R /F2 5 0 R >>%s >> "
        b"/Contents 6 0 R >>" % (ANCHO, ALTO, recurso_logo),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(contenido) + contenido + b"\nendstream",
        b"<< /Title (" + _cp1252(titulo) + b") /Producer (SERMAR) >>",
    ]
    if logo:
        jpeg, ancho, alto = logo
        objetos.append(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 "
                       b"/Filter /DCTDecode /Length %d >>\nstream\n" % (ancho, alto, len(jpeg)) + jpeg + b"\nendstream")
    salida = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    posiciones = []
    for n, obj in enumerate(objetos, 1):
        posiciones.append(len(salida))
        salida += b"%d 0 obj\n" % n + obj + b"\nendobj\n"
    inicio_xref = len(salida)
    salida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    for pos in posiciones:
        salida += b"%010d 00000 n \n" % pos
    salida += (b"trailer\n<< /Size %d /Root 1 0 R /Info 7 0 R >>\nstartxref\n%d\n%%%%EOF\n"
               % (len(objetos) + 1, inicio_xref))
    return bytes(salida)


def generar(datos: dict) -> bytes:
    """datos: numero, fecha (texto), vehiculo_marca, dominio, reloj_numero, reloj_marca, titular, licencia, precinto,
    observaciones. Nada es obligatorio: los vacíos se imprimen como raya para completarlos a mano si hiciera falta."""
    logo = _leer_logo(LOGO)
    contenido, tam_obs, cortado = _componer(datos, logo, ALTO_LOGO)
    if logo and (cortado or tam_obs < TAMANIOS_OBSERVACIONES[0]):        # antes que el texto, se achica el logo
        contenido, _, _ = _componer(datos, logo, ALTO_LOGO_CHICO)
    return _armar_pdf(contenido, f"CERTIFICADO {datos.get('numero', '')}", logo)


def _componer(datos: dict, logo: tuple[bytes, int, int] | None, alto_logo: float) -> tuple[bytes, float, bool]:
    """-> (contenido de la página, tamaño de letra de las observaciones, si hubo que cortarlas)."""
    taller = _taller_disponible()

    def v(clave: str) -> str:
        valor = " ".join(preparar(datos.get(clave)).split())
        return valor.upper() if valor else "—"

    c = _Lienzo()
    izq, der = MARGEN, ANCHO - MARGEN
    if logo:
        con_nombre = taller.nombre.upper() not in ("", NOMBRE_EN_LOGO)
        if con_nombre and alto_logo == ALTO_LOGO_CHICO:
            alto_logo -= 16
        ancho_logo = alto_logo * logo[1] / logo[2]
        y = ALTO - 24 - alto_logo
        c.logo((ANCHO - ancho_logo) / 2, y, ancho_logo, alto_logo)
        if con_nombre:
            y -= 16
            c.centrado(y, taller.nombre.upper(), 15, True)
        y -= 16
    else:
        y = ALTO - 70
        c.centrado(y, taller.nombre.upper(), 30, True)
        y -= 20
    c.centrado(y, taller.subtitulo.upper(), 12, True)
    y -= 14
    c.linea(izq + 120, y, der - 120, y, 1.2)
    y -= 26
    c.centrado(y, TITULO_1, 17, True)
    y -= 20
    c.centrado(y, TITULO_2, 13, True)
    y -= 22
    institucional = [l for l in (ORDENANZA, f"HABILITACIÓN MUNICIPAL N.º {taller.habilitacion}".upper()
                                  if taller.habilitacion else "") if l]
    c.centrado(y, "  ·  ".join(institucional), 8.5)
    y -= 12
    contacto = [f"{prefijo}{valor}" for prefijo, valor in (("", taller.direccion), ("TEL. ", taller.telefono),
                                                           ("I.B. ", taller.ingresos_brutos), ("CUIT ", taller.cuit))
                if valor]
    c.centrado(y, "  ·  ".join(contacto).upper(), 8.5)

    # Número y fecha
    y -= 34
    numero = f"CERTIFICADO {datos.get('numero', '')}"
    c.texto(izq, y, numero, 12, True)
    etiqueta_fecha, tam_fecha = _ajustar(f"FECHA: {v('fecha')}", 11, der - izq - ancho_texto(numero, 12, True) - 14, True)
    c.texto(der - ancho_texto(etiqueta_fecha, tam_fecha, True), y, etiqueta_fecha, tam_fecha, True)
    y -= 12

    # Tabla de datos (dos columnas)
    filas = [
        (("MARCA DEL VEHÍCULO", v("vehiculo_marca")), ("DOMINIO", v("dominio"))),
        (("N.º DE RELOJ", v("reloj_numero")), ("MARCA DEL TAXÍMETRO", v("reloj_marca"))),
        (("TITULAR DE LA LICENCIA", v("titular")), None),
        (("N.º DE LICENCIA", v("licencia")), ("PRECINTO", v("precinto"))),
    ]
    alto_fila = 38
    mitad = (izq + der) / 2
    for fila in filas:
        y -= alto_fila
        celdas = [(izq, der - izq)] if fila[1] is None else [(izq, mitad - izq), (mitad, der - mitad)]
        for (x, w), celda in zip(celdas, fila):
            c.rect(x, y, w, alto_fila, 0.6)
            etiqueta, valor = celda
            c.gris(0.35)
            c.texto(x + 7, y + alto_fila - 12, etiqueta, 7.5, True)
            c.gris(0)
            tam = 12
            while tam > 7 and ancho_texto(valor, tam, True) > w - 14:
                tam -= 0.5
            if ancho_texto(valor, tam, True) <= w - 14:
                c.texto(x + 7, y + 9, valor, tam, True)
            else:                                            # no entra ni en letra chica: dos renglones
                renglones = _cortar(partir_lineas(valor, 7, w - 14, True), 2, 7, w - 14, True)
                c.texto(x + 7, y + 16, renglones[0], 7, True)
                c.texto(x + 7, y + 7, renglones[1], 7, True)

    # Observaciones: todo el texto. Si no entra a 10,5 pt se achica (hasta 6 pt); si aun así no entra en la página,
    # se corta con «…».
    texto_obs = preparar(datos.get("observaciones")).strip("\n ").upper()
    lineas_decl = partir_lineas(DECLARACION, 10, der - izq, True)
    debajo = 30 + 14 * len(lineas_decl) + 80 + 13 + 18 + 95 + 13      # declaración, firma y sello
    alto_max = y - 10 - debajo - PIE
    for tam_obs in TAMANIOS_OBSERVACIONES:
        interlineado = round(tam_obs * 1.33, 2)
        lineas_obs = partir_lineas(texto_obs, tam_obs, der - izq - 14)
        alto_obs = 22 + interlineado * max(2, len(lineas_obs))
        if alto_obs <= alto_max:
            cortado = False
            break
    else:
        cortado = True
        lineas_obs = _cortar(lineas_obs, int((alto_max - 22) // interlineado), tam_obs, der - izq - 14)
        alto_obs = 22 + interlineado * len(lineas_obs)
    y -= alto_obs + 10
    c.rect(izq, y, der - izq, alto_obs, 0.6)
    c.gris(0.35)
    c.texto(izq + 7, y + alto_obs - 12, "OBSERVACIONES", 7.5, True)
    c.gris(0)
    ly = y + alto_obs - 28
    for linea in lineas_obs:
        c.texto(izq + 7, ly, linea, tam_obs)
        ly -= interlineado

    # Declaración técnica
    y -= 30
    for linea in lineas_decl:
        c.centrado(y, linea, 10, True)
        y -= 14
    c.centrado(y, LEYENDA_PRECINTO, 9.5, True)

    # Bloque único y centrado: firma arriba, sello abajo
    y -= 80
    ancho_firma = 230
    c.linea((ANCHO - ancho_firma) / 2, y, (ANCHO + ancho_firma) / 2, y, 0.8)
    y -= 13
    c.centrado(y, LEYENDA_FIRMA, 9, True)
    alto_sello, ancho_sello = 95, 190
    y -= 18 + alto_sello
    c.rect((ANCHO - ancho_sello) / 2, y, ancho_sello, alto_sello, 0.6, punteado=True)
    y -= 13
    c.centrado(y, LEYENDA_SELLO, 9, True)

    return b"\n".join(c.ops), tam_obs, cortado
