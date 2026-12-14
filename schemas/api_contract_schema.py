# schemas/api_contract_schema.py
from enum import Enum
from typing import List, Optional, Any
from pydantic import BaseModel, Field, model_validator


class HttpMethod(str, Enum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"
    PATCH = "PATCH"


class ApiEndpoint(BaseModel):
    entity: str
    path: str
    methods: List[HttpMethod] = Field(
        default_factory=lambda: [HttpMethod.GET, HttpMethod.POST, HttpMethod.PUT, HttpMethod.DELETE]
    )
    description: Optional[str] = None
    request_body: Optional[Any] = None

    @model_validator(mode="before")
    @classmethod
    def normalize_methods(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data_copy = dict(data)
            if "method" in data_copy and "methods" not in data_copy:
                m = data_copy.pop("method")
                data_copy["methods"] = [m] if isinstance(m, (str, HttpMethod)) else list(m)
            return data_copy
        return data

    @property
    def method(self) -> Optional[HttpMethod]:
        return self.methods[0] if self.methods else None


class ApiContractSchema(BaseModel):
    endpoints: List[ApiEndpoint] = Field(default_factory=list)
