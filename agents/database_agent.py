# agents/database_agent.py
import json
import os
import re
from utils.ai_client import call_ai, clean_code
from utils.model_router import resolve_model, ModelTier


class DatabaseAgent:
    def __init__(self, blueprint_data):
        self.blueprint = blueprint_data

    def generate_schema_with_ai(self):
        """Use AI to generate Prisma schema using fast tier model."""
        blueprint_context = {
            "project_name": self.blueprint.get("project_name", "App"),
            "entities": self.blueprint.get("entities", [])
        }
        prompt = f"""Convert this database blueprint into a Prisma schema.

Blueprint:
{json.dumps(blueprint_context)}

Generate a complete Prisma schema with:
- generator client (provider = "prisma-client-js")
- datasource db (provider = "sqlite", url = "file:./dev.db")
- All models with their scalar fields exactly matching the blueprint.

CRITICAL PRISMA SYNTAX RULES:
- NEVER use pythonic types like `FieldType.INT`, `FieldType.STRING`, `FieldType.FLOAT`, `FieldType.BOOLEAN`, or `FieldType.DATETIME`.
- ALWAYS use strict native Prisma types: Int, String, Float, Boolean, DateTime.
- For primary keys, ALWAYS use strict Prisma syntax: `id Int @id @default(autoincrement())`.
- For non-id String fields (unless @unique), add `@default("")`.
- For non-id Int fields (including *_id fields, unless @unique), add `@default(0)`.
- For non-id Float fields, add `@default(0.0)`.
- For non-id Boolean fields, add `@default(false)`.
- For non-id DateTime fields, add `@default(now())`.
- DO NOT add `@relation` attributes or object relation arrays (keep `*_id` fields as plain `Int @default(0)` scalars so records can be created independently without foreign key constraint errors).
- NEVER use SQLite-unsupported types like Decimal, Json, or @db.* annotations.

Return ONLY the Prisma schema code, no explanations."""

        print("   [AI] AI generating Prisma schema (Fast Tier)...")

        schema = call_ai(
            prompt=prompt,
            max_tokens=2500,
            expect_json=False,
            model=resolve_model(ModelTier.FAST),
            step_name="database_schema_generation"
        )

        if schema:
            schema = clean_code(schema)
            # Remove any accidental Pythonic FieldType enum prefixes
            schema = re.sub(r'FieldType\.INT\b', 'Int', schema, flags=re.IGNORECASE)
            schema = re.sub(r'FieldType\.STRING\b', 'String', schema, flags=re.IGNORECASE)
            schema = re.sub(r'FieldType\.FLOAT\b', 'Float', schema, flags=re.IGNORECASE)
            schema = re.sub(r'FieldType\.BOOLEAN\b', 'Boolean', schema, flags=re.IGNORECASE)
            schema = re.sub(r'FieldType\.DATETIME\b', 'DateTime', schema, flags=re.IGNORECASE)
            schema = re.sub(r'FieldType\.(\w+)', r'\1', schema, flags=re.IGNORECASE)

            # Prisma SQLite does not support Decimal or @db. annotations
            schema = schema.replace('Decimal', 'Float')
            schema = schema.replace('Timestamp', 'DateTime')
            schema = schema.replace(' Text\n', ' String\n')
            schema = re.sub(r'@db\.\w+\([^)]*\)', '', schema)
            schema = re.sub(r'@db\.\w+', '', schema)
            schema = re.sub(r' Date\n', ' DateTime\n', schema)
            schema = re.sub(r' Date ', ' DateTime ', schema)

            # Strip any accidental @relation or non-scalar model relation lines
            schema = self._sanitize_relations_and_defaults(schema)

            if "datasource" in schema and "model" in schema and self.validate_prisma_schema(schema):
                return self._ensure_app_user_model(schema)

        # [TEMPLATES COMMENTED OUT] Retrying AI schema generation with Reasoning Tier
        print("   [AI-FIRST] Retrying Prisma schema generation with AI reasoning model...")
        retry_schema = call_ai(
            prompt=prompt + "\n\nIMPORTANT: Ensure strict valid Prisma syntax with @id, Int, String, Float, Boolean, DateTime scalars.",
            max_tokens=2500,
            expect_json=False,
            model=resolve_model(ModelTier.REASONING),
            step_name="database_schema_generation_retry"
        )
        if retry_schema:
            clean = clean_code(retry_schema)
            clean = self._sanitize_relations_and_defaults(clean)
            if "datasource" in clean and "model" in clean and self.validate_prisma_schema(clean):
                return self._ensure_app_user_model(clean)

        raise RuntimeError(f'AI could not generate valid Prisma schema for: {self.blueprint.get("project_name")}')

    def _ensure_app_user_model(self, schema: str) -> str:
        """Ensure the unified AppUser RBAC & ActivityLog tables exist in every generated Prisma schema."""
        out = schema.rstrip()
        if "model AppUser " not in out and "model AppUser{" not in out:
            out += """

model AppUser {
  id Int @id @default(autoincrement())
  name String @default("")
  email String @unique
  password String @default("")
  role String @default("CLIENT")
  title String @default("")
  is_verified Boolean @default(false)
  is_approved Boolean @default(true)
  verification_code String @default("")
  verification_expires DateTime?
  created_at DateTime @default(now())
}
"""
        if "model ActivityLog " not in out and "model ActivityLog{" not in out:
            out += """

model ActivityLog {
  id Int @id @default(autoincrement())
  user_email String @default("guest")
  user_name String @default("Guest")
  user_role String @default("GUEST")
  action String @default("")
  resource String @default("")
  method String @default("GET")
  status_code Int @default(200)
  created_at DateTime @default(now())
}
"""
        return out.rstrip() + "\n"

    def _sanitize_relations_and_defaults(self, schema: str) -> str:
        """Strip brittle @relation / non-scalar relation lines and ensure safe defaults."""
        scalar_types = {"Int", "String", "Float", "Boolean", "DateTime"}
        cleaned_lines = []
        in_model = False

        for raw_line in schema.splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("model ") and stripped.endswith("{"):
                in_model = True
                cleaned_lines.append(raw_line)
                continue
            if in_model and stripped == "}":
                in_model = False
                cleaned_lines.append(raw_line)
                continue

            if in_model and stripped and not stripped.startswith("//") and not stripped.startswith("@@"):
                # Drop any @relation line or array relation field
                if "@relation" in stripped or "[]" in stripped:
                    continue
                parts = stripped.split()
                if len(parts) >= 2:
                    fname = parts[0]
                    ftype = parts[1].rstrip("?")
                    if ftype not in scalar_types:
                        # Non-scalar model reference (e.g. `inventory Inventory?`)
                        continue
                    # Reconstruct clean scalar field line with safe defaults
                    rest = " ".join(parts[2:])
                    is_id = "@id" in rest or fname == "id"
                    is_unique = "@unique" in rest
                    if is_id:
                        cleaned_lines.append(f"  {fname} Int @id @default(autoincrement())")
                    elif is_unique:
                        cleaned_lines.append(f"  {fname} {ftype} @unique")
                    else:
                        default_map = {
                            "String": '@default("")',
                            "Int": "@default(0)",
                            "Float": "@default(0.0)",
                            "Boolean": "@default(false)",
                            "DateTime": "@default(now())",
                        }
                        d_val = default_map.get(ftype, "")
                        cleaned_lines.append(f"  {fname} {ftype} {d_val}".rstrip())
                    continue

            cleaned_lines.append(raw_line)

        return "\n".join(cleaned_lines)

    def validate_prisma_schema(self, schema: str) -> bool:
        """Validate that generated Prisma schema contains all blueprint entities and valid SQLite models."""
        if not schema:
            return False
        if "FieldType." in schema or "@relation" in schema:
            print("   [WARN] Prisma schema contains unsupported syntax.")
            return False
        if re.search(r'\bDecimal\b', schema):
            print("   [WARN] Prisma schema contains unsupported SQLite Decimal type.")
            return False
        for entity in self.blueprint.get("entities", []):
            name = entity.get("name") if isinstance(entity, dict) else getattr(entity, "name", "")
            if name and f"model {name}" not in schema:
                print(f"   [WARN] Prisma schema missing model for entity: {name}")
                return False
        return True

    def run(self):
        print(f"\n[Database] Generating schema for: {self.blueprint['project_name']}")
        schema = self.generate_schema_with_ai()

        os.makedirs("generated/backend/prisma", exist_ok=True)
        with open("generated/backend/prisma/schema.prisma", "w", encoding="utf-8") as f:
            f.write(schema)

        print(f"   [OK] AI-generated Prisma schema saved!")
        return schema
