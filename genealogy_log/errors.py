"""Error types raised by the genealogy research log."""


class GenealogyLogError(Exception):
    """Base class for expected, user-facing errors."""


class ValidationError(GenealogyLogError, ValueError):
    """Raised when input fails a domain or schema rule."""


class NotFoundError(ValidationError):
    """Raised when a referenced record does not exist."""


class StorageError(GenealogyLogError):
    """Raised when local data cannot be read or written safely."""
