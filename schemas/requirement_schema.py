# schemas/requirement_schema.py
from pydantic import BaseModel, Field, model_validator
from typing import List, Optional, Any


class RequirementSchema(BaseModel):
    app_purpose: str = Field(
        default="General Application",
        description="Brief domain description of the application"
    )
    summary: Optional[str] = Field(
        default=None,
        description="Optional summary of requirements"
    )
    entities: List[str] = Field(
        default_factory=list,
        description="List of domain entities (nouns)"
    )
    roles: List[str] = Field(
        default_factory=lambda: ["Admin", "User"],
        description="User roles for the system"
    )
    features: List[str] = Field(
        default_factory=list,
        description="Core functional features requested"
    )
    business_rules: List[str] = Field(
        default_factory=list,
        description="Business logic constraints"
    )

    @model_validator(mode="before")
    @classmethod
    def sync_summary_and_purpose(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data_copy = dict(data)
            if "summary" in data_copy and "app_purpose" not in data_copy:
                data_copy["app_purpose"] = data_copy["summary"]
            elif "app_purpose" in data_copy and "summary" not in data_copy:
                data_copy["summary"] = data_copy["app_purpose"]

            # Coerce rich dict items (e.g. from Gemini: {'name': 'Screen'}) into plain strings
            for list_field in ("entities", "roles", "features", "business_rules"):
                if list_field in data_copy and isinstance(data_copy[list_field], list):
                    coerced = []
                    for item in data_copy[list_field]:
                        if isinstance(item, dict):
                            val = item.get("name") or item.get("title") or item.get("rule") or next(iter(item.values()), str(item))
                            coerced.append(str(val))
                        elif item is not None:
                            coerced.append(str(item))
                    data_copy[list_field] = coerced

            return data_copy
        return data