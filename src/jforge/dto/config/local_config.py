from pydantic import BaseModel

from jforge.dto.config.repository import TemplateRepository


class LocalConfig(BaseModel):
    repositories: list[TemplateRepository] = []
