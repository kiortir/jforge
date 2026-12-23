from pydantic import BaseModel


class TemplateMetadata(BaseModel):
    name: str


class TemplateManifest(BaseModel):
    meta: TemplateMetadata
