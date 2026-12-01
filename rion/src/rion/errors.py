class RionError(Exception):
    """Base class for all expected RION failures."""


class ConfigError(RionError):
    pass


class ApiError(RionError):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class ArchiveError(RionError):
    pass


class ResolutionError(RionError):
    pass


class InstallError(RionError):
    pass
