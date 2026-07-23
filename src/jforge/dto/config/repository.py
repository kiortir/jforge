from pydantic import BaseModel


class TemplateRepository(BaseModel):
    url: str
    type: str
    description: str = ""
