from enum import StrEnum
from pydantic import BaseModel, Field, ConfigDict, field_validator

class FreqEnum(StrEnum):
    MONTH = "M"
    YEAR = "Y"

class Source(BaseModel):
    target: str
    frequency: FreqEnum
    source: str
    config_dict = ConfigDict(
        populate_by_name=True,
        validate_by_alias=True,
        validate_by_name=True,
    )