class AnesError(Exception):
    """Base application error."""


class ConfigurationError(AnesError):
    pass


class NotFoundError(AnesError):
    pass


class ValidationError(AnesError):
    pass


class PermissionDenied(AnesError):
    pass


class ConcurrencyError(AnesError):
    pass
