"""Unit tests for deterministic checks module."""

import os
import pytest
from evaluation.deterministic_checks import (
    check_requirements_contract,
    check_blueprint_contract,
    check_prisma_schema_file,
    check_backend_files,
    check_frontend_files
)


def test_check_requirements_contract():
    # Valid requirements
    valid_req = {
        "entities": ["Customer", "Order"],
        "features": ["Create orders"],
        "summary": "E-commerce system"
    }
    ok, errors = check_requirements_contract(valid_req)
    assert ok is True
    assert len(errors) == 0

    # Empty entities should fail
    empty_req = {"entities": [], "features": []}
    ok, errors = check_requirements_contract(empty_req)
    assert ok is False
    assert any("at least 1 entity" in e for e in errors)


def test_check_blueprint_contract():
    valid_bp = {
        "project_name": "ShopApp",
        "entities": [
            {
                "name": "Product",
                "fields": [
                    {"name": "id", "type": "Int", "primary": True},
                    {"name": "price", "type": "Float"}
                ],
                "relationships": []
            }
        ]
    }
    ok, errors = check_blueprint_contract(valid_bp)
    assert ok is True
    assert len(errors) == 0

    # Entity without id primary key should fail
    missing_id_bp = {
        "project_name": "ShopApp",
        "entities": [
            {
                "name": "Product",
                "fields": [
                    {"name": "title", "type": "String"}
                ],
                "relationships": []
            }
        ]
    }
    ok, errors = check_blueprint_contract(missing_id_bp)
    assert ok is False
    assert any("missing an 'id' primary key" in e for e in errors)


def test_check_prisma_schema_file(tmp_path):
    schema_file = tmp_path / "schema.prisma"
    blueprint = {
        "entities": [{"name": "User"}]
    }

    # Missing file
    ok, errs = check_prisma_schema_file(str(schema_file), blueprint)
    assert ok is False

    # Valid sqlite schema
    valid_prisma = """
datasource db {
  provider = "sqlite"
  url      = "file:./dev.db"
}

generator client {
  provider = "prisma-client-js"
}

model User {
  id Int @id @default(autoincrement())
  name String
}
"""
    schema_file.write_text(valid_prisma, encoding="utf-8")
    ok, errs = check_prisma_schema_file(str(schema_file), blueprint)
    assert ok is True
    assert len(errs) == 0

    # Prohibited type in SQLite (Decimal)
    invalid_prisma = valid_prisma + "\n  balance Decimal\n"
    schema_file.write_text(invalid_prisma, encoding="utf-8")
    ok, errs = check_prisma_schema_file(str(schema_file), blueprint)
    assert ok is False
    assert any("incompatible" in e for e in errs)

    # Prohibited pythonic type (FieldType.INT)
    fieldtype_prisma = valid_prisma + "\n  count FieldType.INT\n"
    schema_file.write_text(fieldtype_prisma, encoding="utf-8")
    ok, errs = check_prisma_schema_file(str(schema_file), blueprint)
    assert ok is False
    assert any("incompatible" in e for e in errs)


def test_check_backend_files_entry_alias(tmp_path):
    backend_dir = tmp_path / "backend"
    backend_dir.mkdir()
    (backend_dir / "package.json").write_text("{}", encoding="utf-8")
    (backend_dir / "prismaClient.js").write_text("// prisma", encoding="utf-8")
    # Instead of app.js, generate index.js
    (backend_dir / "index.js").write_text("// index server", encoding="utf-8")

    blueprint = {"entities": []}
    ok, errs = check_backend_files(str(backend_dir), blueprint)
    assert ok is True
    assert (backend_dir / "app.js").exists()
