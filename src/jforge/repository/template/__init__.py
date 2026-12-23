from ._abc import TemplateRepository
from .impl.local import LocalTemplateRepository

__all__ = ("TemplateRepository", "LocalTemplateRepository")
