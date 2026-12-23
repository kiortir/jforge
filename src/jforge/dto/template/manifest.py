from pydantic import BaseModel, Field, model_validator


class TemplateVariable(BaseModel):
    name: str
    prompt: str | None = None
    default: str | None = None


class TemplateMetadata(BaseModel):
    name: str
    description: str | None = None


class TemplateManifest(BaseModel):
    meta: TemplateMetadata
    variables: list[TemplateVariable] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_variables_names_are_unique(self) -> "TemplateManifest":
        seen: set[str] = set()
        duplicates: list[str] = []
        for variable in self.variables:
            if variable.name in seen and variable.name not in duplicates:
                duplicates.append(variable.name)
            seen.add(variable.name)
        if duplicates:
            raise ValueError(
                "Дублирующиеся имена переменных шаблона: " + ", ".join(duplicates)
            )
        return self
