import re
from utils.ai_client import call_ai_structured
from utils.model_router import resolve_model, ModelTier
from schemas.requirement_schema import RequirementSchema


def extract_requirements(user_input: str) -> dict:
    """Extract entities, roles, features using AI with Pydantic validation."""
    prompt = f"""You are a professional software architect.
Analyze the following user request for an application and extract the core requirements.

User Request: "{user_input}"

Extract the requirements into a strictly formatted JSON object adhering to this schema:
{{
  "app_purpose": "Brief domain description of the app",
  "entities": ["Entity1", "Entity2", "Entity3"],
  "roles": ["Admin", "Customer"],
  "features": ["Feature1", "Feature2", "Feature3"],
  "business_rules": ["Rule1", "Rule2"]
}}

Ensure you identify at least 3-5 core business data entities relevant to this specific domain.
CRITICAL: NEVER include visual/UI concepts like "Animation", "Style", "Theme", "Banner", "Layout", "Button", "Chart", or "Design" in `entities` — those belong in `features`, NOT database tables!
CRITICAL ROLE DETECTION:
Intelligently detect the exact 2 to 5 distinct user account roles required by this specific application domain (never force generic accounts).
- 2 roles: Blog, Portfolio, Personal Publishing (e.g. ["Author", "Reader"])
- 3 roles: E-Commerce, SaaS, Marketplace (e.g. ["Store Owner", "Seller", "Customer"])
- 4 roles: School, Real Estate, Restaurant (e.g. ["Principal", "Teacher", "Student", "Parent"] or ["Broker", "Realtor", "Landlord", "Tenant"] or ["Owner", "Chef", "Waiter", "Diner"])
- 5 roles: Hospital, Enterprise Logistics (e.g. ["Medical Director", "Doctor", "Nurse", "Pharmacist", "Patient"])
Return between 2 and 5 specific, domain-relevant role names in `roles`.
Return ONLY valid JSON.
"""

    print("[AI] AI extracting requirements...")

    validated_req, err = call_ai_structured(
        prompt=prompt,
        response_model=RequirementSchema,
        model=resolve_model(ModelTier.FAST),
        step_name="requirement_extraction",
        max_tokens=1500,
        temperature=0.2,
        max_retries=3
    )

    if validated_req and len(validated_req.entities) > 0:
        ui_blacklist = {
            "animation", "animations", "style", "styles", "theme", "themes",
            "banner", "layout", "button", "buttons", "chart", "charts",
            "effect", "effects", "widget", "widgets", "design", "ui", "color", "colors"
        }
        cleaned_entities = [e for e in validated_req.entities if e.strip().lower() not in ui_blacklist]
        if len(cleaned_entities) >= 2:
            validated_req.entities = cleaned_entities
        print("[OK] AI extracted & validated requirements via Pydantic!")
        return validated_req.model_dump()

    # [TEMPLATES COMMENTED OUT] Retrying AI extraction directly from prompt (no hardcoded keywords)
    print(f"[AI-FIRST] Extraction notice: {err}. Retrying with AI Reasoning Tier...")
    retry_req, retry_err = call_ai_structured(
        prompt=prompt + "\n\nIMPORTANT: Return valid JSON matching the schema. Extract entities and roles specific to this exact prompt.",
        response_model=RequirementSchema,
        model=resolve_model(ModelTier.REASONING),
        step_name="requirement_extraction_retry",
        max_tokens=1500,
        temperature=0.3,
        max_retries=2
    )
    if retry_req and len(retry_req.entities) > 0:
        cleaned = [e for e in retry_req.entities if e.strip().lower() not in ui_blacklist]
        if len(cleaned) >= 2:
            retry_req.entities = cleaned
        return retry_req.model_dump()

    raise RuntimeError(f"AI could not extract requirements from user prompt: {user_input[:80]}. Error: {retry_err or err}")


