from abc import ABC, abstractmethod

from jforge.template.template import ProjectTemplate


class TemplateRepository(ABC):

    @abstractmethod
    def __enter__(self) -> ProjectTemplate:
        raise NotImplementedError()

    @abstractmethod
    def __exit__(self):
        raise NotImplementedError()
