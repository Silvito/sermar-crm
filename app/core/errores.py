"""Excepciones propias de SERMAR. Los mensajes están pensados para mostrarse al usuario."""


class SermarError(Exception):
    def __init__(self, mensaje: str):
        super().__init__(mensaje)
        self.mensaje = mensaje


class ErrorValidacion(SermarError):
    pass


class ErrorAutenticacion(SermarError):
    pass


class ErrorBackup(SermarError):
    pass


class ErrorMigracion(SermarError):
    pass
