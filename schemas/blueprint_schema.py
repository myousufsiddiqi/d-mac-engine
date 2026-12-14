# schemas/blueprint_schema.py
from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator, model_validator


class FieldType(str, Enum):
    INT = "Int"
    STRING = "String"
    FLOAT = "Float"
    BOOLEAN = "Boolean"
    DATETIME = "DateTime"


class EntityField(BaseModel):
    name: str
    type: FieldType
    primary: Optional[bool] = False
    autoIncrement: Optional[bool] = False
    unique: Optional[bool] = False

    @model_validator(mode="before")
    @classmethod
    def handle_aliases(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data_copy = dict(data)
            if "is_primary" in data_copy and "primary" not in data_copy:
                data_copy["primary"] = data_copy["is_primary"]
            if "is_unique" in data_copy and "unique" not in data_copy:
                data_copy["unique"] = data_copy["is_unique"]
            if "auto_increment" in data_copy and "autoIncrement" not in data_copy:
                data_copy["autoIncrement"] = data_copy["auto_increment"]
            return data_copy
        return data

    @property
    def is_primary(self) -> bool:
        return bool(self.primary)

    @field_validator("type", mode="before")
    @classmethod
    def sanitize_type(cls, v: Any) -> FieldType:
        if isinstance(v, FieldType):
            return v
        v_str = str(v).strip().lower()
        mapping = {
            "decimal": FieldType.FLOAT,
            "float": FieldType.FLOAT,
            "double": FieldType.FLOAT,
            "number": FieldType.FLOAT,
            "int": FieldType.INT,
            "integer": FieldType.INT,
            "string": FieldType.STRING,
            "text": FieldType.STRING,
            "varchar": FieldType.STRING,
            "bool": FieldType.BOOLEAN,
            "boolean": FieldType.BOOLEAN,
            "date": FieldType.DATETIME,
            "timestamp": FieldType.DATETIME,
            "datetime": FieldType.DATETIME,
            "time": FieldType.DATETIME,
        }
        return mapping.get(v_str, FieldType.STRING)


class EntityModel(BaseModel):
    name: str
    fields: List[EntityField] = Field(default_factory=list)
    relations: List[Dict[str, Any]] = Field(default_factory=list)

    @field_validator("fields", mode="after")
    @classmethod
    def ensure_primary_key(cls, fields: List[EntityField]) -> List[EntityField]:
        has_primary = any(f.name == "id" and f.primary for f in fields)
        if not has_primary:
            # Check if an 'id' exists
            id_field = next((f for f in fields if f.name.lower() == "id"), None)
            if id_field:
                id_field.primary = True
                id_field.autoIncrement = True
                id_field.type = FieldType.INT
            else:
                fields.insert(0, EntityField(name="id", type=FieldType.INT, primary=True, autoIncrement=True))
        return fields


class UXIntent(BaseModel):
    product_archetype: str = "portal"
    primary_interaction: str = "interactive_cards"
    theme_palette: str = "indigo"
    brand_vibe: str = "Modern responsive web application"
    layout_style: str = "topbar"
    primary_entity: Optional[str] = None
    secondary_entity: Optional[str] = None
    board_columns: List[str] = Field(default_factory=list)
    nav_label: Optional[str] = None
    hero_headline: Optional[str] = None
    hero_subtitle: Optional[str] = None

    @field_validator("board_columns", mode="before")
    @classmethod
    def coerce_columns(cls, v: Any) -> List[str]:
        if isinstance(v, str):
            return [c.strip() for c in v.split(",") if c.strip()]
        if isinstance(v, list):
            return [str(c).strip() for c in v if str(c).strip()]
        return []


class BlueprintSchema(BaseModel):
    project_name: str
    database: str = "PostgreSQL"
    entities: List[EntityModel] = Field(min_length=1)
    apis: List[Dict[str, Any]] = Field(default_factory=list)
    pages: List[str] = Field(default_factory=list)
    ux_intent: Optional[UXIntent] = Field(default_factory=UXIntent)
    user_roles: List[Dict[str, Any]] = Field(default_factory=list)
    # Image links the user pasted into their prompt (hero banner / gallery / quick-pick in forms)
    prompt_images: List[str] = Field(default_factory=list)
    user_prompt: Optional[str] = None