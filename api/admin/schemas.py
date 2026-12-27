from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    # Password whitespace is significant.
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=512)


class PairingCode(Input):
    phone_number: str = Field(pattern=r"^\+?[1-9]\d{6,14}$")


class TestSettings(Input):
    test_mode: bool = False
    test_number: str | None = Field(default=None, pattern=r"^\+?[1-9]\d{6,14}$")

    @model_validator(mode="after")
    def number_required(self):
        if self.test_mode and not self.test_number:
            raise ValueError("Informe um número para ativar o modo de teste.")
        return self


class SyncInput(Input):
    contacts: bool = True
    history: bool = False
    period: str = Field(default="3d", pattern=r"^(3d|5d|1w|2w|1m|3m|custom|all)$")
    start: datetime | None = None
    end: datetime | None = None

    @model_validator(mode="after")
    def valid_window(self):
        if not self.contacts and not self.history:
            raise ValueError("Selecione contatos ou histórico.")
        if self.period == "custom":
            if not self.start or not self.end or not self.start.tzinfo or not self.end.tzinfo:
                raise ValueError("Informe início e fim com fuso horário.")
            if self.start >= self.end or self.end > datetime.now(timezone.utc):
                raise ValueError("Use início anterior ao fim e datas até agora.")
        elif self.start or self.end:
            raise ValueError("Datas são aceitas apenas no período personalizado.")
        return self


class UserInput(Input):
    name: str = Field(min_length=1, max_length=255)
    phone_number: str | None = Field(default=None, pattern=r"^\+?[1-9]\d{6,14}$")
    lid: str | None = Field(default=None, pattern=r"^\d{1,25}(?:@lid)?$")

    @model_validator(mode="after")
    def needs_identity(self):
        if not self.phone_number and not self.lid:
            raise ValueError("Informe um telefone ou LID.")
        return self


class GroupInput(Input):
    name: str = Field(min_length=1, max_length=255)
    group_jid: str = Field(pattern=r"^\d+(?:-\d+)?(?:@g\.us)?$", max_length=100)


class WhitelistInput(Input):
    allowed: bool
    is_admin: bool = False


class GroupSettings(Input):
    auto_message: bool
    reply_to_media_quote: bool | None = None


class UserSettings(Input):
    reply_to_media_quote: bool


class BlacklistInput(Input):
    user_id: int = Field(gt=0)
    features: list[str] = Field(default_factory=list, max_length=50)


class AgentInput(Input):
    model_id: int | None = Field(default=None, gt=0)
    openrouter_id: str | None = Field(default=None, min_length=3, max_length=255, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]+$")
    prompt: str | None = Field(default=None, min_length=1, max_length=100000)
    disable_system_prompt: bool | None = None

    @model_validator(mode="after")
    def has_change(self):
        if self.model_id is None and self.openrouter_id is None and self.prompt is None and self.disable_system_prompt is None:
            raise ValueError("Informe um modelo ou instruções.")
        return self


class OverrideInput(Input):
    agent_id: int = Field(gt=0)
    model_id: int | None = Field(default=None, gt=0)
    openrouter_id: str | None = Field(default=None, min_length=3, max_length=255, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]+$")
    user_id: int | None = Field(default=None, gt=0)
    group_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def one_scope(self):
        if self.model_id is None and self.openrouter_id is None:
            raise ValueError("Escolha um modelo.")
        if (self.user_id is None) == (self.group_id is None):
            raise ValueError("Escolha um usuário ou um grupo.")
        return self


class CommandInput(Input):
    command: str = Field(min_length=1, max_length=50)
    user_id: int | None = Field(default=None, gt=0)
    group_id: int | None = Field(default=None, gt=0)
    message: str = Field(default="Este comando está temporariamente desativado.", min_length=1, max_length=1000)
    disabled_until: datetime | None = None

    @model_validator(mode="after")
    def future_expiry(self):
        if self.disabled_until is not None:
            if self.disabled_until.tzinfo is None or self.disabled_until <= datetime.now(timezone.utc):
                raise ValueError("Use uma data futura com fuso horário.")
        return self
