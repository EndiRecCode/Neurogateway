from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Provider(Strict):
    model: str = Field(pattern=r"^[a-zA-Z0-9._:/@+-]{1,200}$")
    enabled: bool
    priority: int = Field(ge=1, le=99)
    input_price: float = Field(default=0, ge=0, le=100000)
    output_price: float = Field(default=0, ge=0, le=100000)
    key: SecretStr | None = Field(default=None, max_length=2048)


class Character(Strict):
    name: str = Field(min_length=1, max_length=60, pattern=r"\S")
    personality: str = Field(default="", max_length=2000)
    prompt: str = Field(default="", max_length=12000)
    memory: str = Field(default="", max_length=4000)
    turns: int = Field(default=0, ge=0, le=20)


class Message(Strict):
    role: Literal["user", "system", "assistant"]
    content: str = Field(max_length=64000)


class Options(Strict):
    include_usage: bool = False


class Chat(Strict):
    model: str = Field(max_length=200)
    messages: list[Message] = Field(min_length=1, max_length=128)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=32768)
    stream: bool = False
    stream_options: Options | None = None
    character: int | None = Field(default=None, gt=0, lt=2**63)
    session: str | None = Field(default=None, pattern=r"^[\w.-]{1,100}$")
