# schemas/launch_schema.py
from typing import List, Optional, Literal
from pydantic import BaseModel, Field


class LaunchStatusSchema(BaseModel):
    status: Literal["LAUNCHING", "LIVE", "FAILED"] = "LAUNCHING"
    backend_url: Optional[str] = None
    frontend_url: Optional[str] = None
    errors: List[str] = Field(default_factory=list)
