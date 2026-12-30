from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class TemplateVariable(BaseModel):
    name: str
    prompt: str | None = None
    default: str | list[str] | None = None
    kind: Literal["text", "choice", "confirm", "int", "float", "password", "multiselect"] | None = (
        None
    )
    options: list[str] | None = None
    computed: str | None = None
    type: Literal["maven"] | None = None
    artifact: str | None = None
    repo: str | None = None
    channel: Literal["release", "latest", "snapshot"] | None = None
    when: str | None = None

    @model_validator(mode="after")
    def check_variable_kind_consistency(self) -> "TemplateVariable":
        if self.channel is not None and self.type is None:
            raise ValueError("Поле channel допустимо только вместе с type")
        if self.when is not None and self.type is None:
            raise ValueError("Поле when допустимо только вместе с type")
        if self.computed is not None:
            self._check_computed_conflicts()
            return self
        if self.type is not None:
            self._check_typed_conflicts()
            return self
        self._check_list_default_kind()
        self._check_choice_default()
        self._check_multiselect_default()
        self._check_confirm_default()
        return self

    def _check_computed_conflicts(self) -> None:
        self._check_no_conflicting_fields(
            forbidden=("prompt", "default", "kind", "options", "type"),
            message_prefix="Вычисляемая переменная (computed) не допускает поля: ",
        )

    def _check_typed_conflicts(self) -> None:
        self._check_no_conflicting_fields(
            forbidden=("prompt", "default", "kind"),
            message_prefix="Типизированная переменная (type) не допускает поля: ",
        )
        if self.type == "maven" and (not self.artifact or not self.repo):
            raise ValueError("Для переменной с type=maven необходимо указать artifact и repo")

    def _check_list_default_kind(self) -> None:
        if (
            self.default is not None
            and isinstance(self.default, list)
            and self.kind != "multiselect"
        ):
            raise ValueError("Список default допустим только для kind=multiselect")

    def _check_choice_default(self) -> None:
        if self.kind != "choice":
            return
        if not self.options:
            raise ValueError("Переменная с kind=choice должна иметь непустой список options")
        # A templated default (jinja) cannot be checked here: it is validated
        # against options after rendering, when the referenced variables are
        # collected (see ask_variables).
        if (
            self.default is not None
            and "{{" not in self.default
            and self.default not in self.options
        ):
            raise ValueError(
                "Переменная с kind=choice: значение default должно быть одним из options"
            )

    def _check_multiselect_default(self) -> None:
        if self.kind != "multiselect":
            return
        if not self.options:
            raise ValueError("Переменная с kind=multiselect должна иметь непустой список options")
        default_is_valid_list = isinstance(self.default, list) and all(
            item in self.options for item in self.default
        )
        if self.default is not None and not default_is_valid_list:
            raise ValueError(
                "Переменная с kind=multiselect: значение default должно быть списком из options"
            )

    def _check_confirm_default(self) -> None:
        if self.kind != "confirm":
            return
        if self.default is not None and self.default not in ("true", "false"):
            raise ValueError(
                "Переменная с kind=confirm: значение default должно быть 'true' или 'false'"
            )

    def _check_no_conflicting_fields(self, forbidden: tuple[str, ...], message_prefix: str) -> None:
        conflicts = [field for field in forbidden if getattr(self, field) is not None]
        if conflicts:
            raise ValueError(message_prefix + ", ".join(conflicts))


class TemplateMetadata(BaseModel):
    name: str
    description: str | None = None


class PluginSpec(BaseModel):
    path: str
    entrypoints: list[Literal["compute", "before_render", "after_generate"]] = Field(
        default_factory=list
    )
    capabilities: list[Literal["network"]] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_plugin_path_shape(self) -> "PluginSpec":
        if not self.path:
            raise ValueError("Путь к плагину не может быть пустым")
        posix_path = PurePosixPath(self.path)
        if "\\" in self.path:
            raise ValueError(
                "Путь к плагину должен быть в posix-формате, с разделителем «/»: " + self.path
            )
        first_part = posix_path.parts[0] if posix_path.parts else ""
        looks_absolute = posix_path.is_absolute() or (
            len(first_part) == 2 and first_part[1] == ":" and first_part[0].isalpha()
        )
        if looks_absolute:
            raise ValueError(
                "Путь к плагину должен быть относительным, а не абсолютным: " + self.path
            )
        if ".." in posix_path.parts:
            raise ValueError(
                "Путь к плагину не должен содержать переход вверх («..»): " + self.path
            )
        return self


class TemplateManifest(BaseModel):
    meta: TemplateMetadata
    variables: list[TemplateVariable] = Field(default_factory=list)
    plugins: list[PluginSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_variables_names_are_unique(self) -> "TemplateManifest":
        seen: set[str] = set()
        duplicates: list[str] = []
        for variable in self.variables:
            if variable.name in seen and variable.name not in duplicates:
                duplicates.append(variable.name)
            seen.add(variable.name)
        if duplicates:
            raise ValueError("Дублирующиеся имена переменных шаблона: " + ", ".join(duplicates))
        return self
