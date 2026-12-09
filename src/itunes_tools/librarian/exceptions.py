"""Exceptions raised by iLibrarian's processes.

Every exception derives from ``LibrarianError``. Client errors are wrapped, keeping the original as
``__cause__``, so the window handles every process failure with a single ``except LibrarianError``.
"""


class LibrarianError(Exception):
    """Base class for all errors raised by iLibrarian's processes."""


class QueueLoadError(LibrarianError):
    """Raised when a queue cannot be built from its source, such as a playlist that is gone."""
