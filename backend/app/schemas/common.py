from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    """Request base: unknown fields rejected, strings trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)
