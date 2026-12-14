import re
import json
from utils.ai_client import call_ai_structured
from utils.model_router import resolve_model, ModelTier
from schemas.blueprint_schema import BlueprintSchema, EntityModel, EntityField, FieldType, UXIntent


def create_blueprint(user_input: str, requirements: dict) -> dict:
    """Generate database blueprint and UX architecture using AI with Pydantic validation."""
    app_type = requirements.get("app_purpose", "General Application")
    print(f"[INFO] Planning schema & UX for: {app_type}")

    extracted_entities = requirements.get("entities", [])
    extracted_features = requirements.get("features", [])

    prompt = f"""You are an expert full-stack software and UX architect.
Design a relational database schema AND a domain-tailored user experience architecture for this application:
App Purpose: {app_type}
Original Request: "{user_input}"
Extracted Entities: {', '.join(extracted_entities)}
Extracted Features: {', '.join(extracted_features)}

Return ONLY valid JSON strictly adhering to this schema:
{{
  "project_name": "Concise 2-4 word app title (e.g. MedCare Clinic, DineHub Bistro, ShopWave)",
  "database": "PostgreSQL",
  "ux_intent": {{
    "product_archetype": "Descriptive archetype tailored dynamically to this prompt (e.g. 'catalog_storefront', 'interactive_dashboard', 'social_feed', 'b2b_portal', 'kanban_board', 'creative_showcase', 'booking_hub', etc.)",
    "primary_interaction": "Dynamic interaction model designed specifically for this application",
    "primary_entity": "EntityName anchoring the main workspace",
    "secondary_entity": "Secondary paired entity if applicable, or null",
    "board_columns": ["Dynamic Stage 1", "Dynamic Stage 2", "..."],
    "nav_label": "Short 1-2 word label for primary workspace tab",
    "hero_headline": "Compelling 4-8 word product headline",
    "theme_palette": "Color theme chosen autonomously by AI to match user prompt (e.g. 'neon_cyan', 'dark_obsidian', 'gold_luxury', 'emerald_minimal', 'sunset_rose', 'slate_tech', 'warm_amber', 'crimson_dark', 'clean_indigo', etc.)",
    "brand_vibe": "Detailed aesthetic description reflecting the user's desired style, tone, and visual mood",
    "layout_style": "one of: 'topbar', 'sidebar', 'minimalist_floating'"
  }},
  "entities": [
    {{
      "name": "EntityName",
      "fields": [
        {{"name": "id", "type": "Int", "primary": true, "autoIncrement": true}},
        {{"name": "field_name", "type": "String"}}
      ],
      "relations": []
    }}
  ],
  "user_roles": [
    {{
      "role_key": "Unique uppercase key (e.g. 'ADMIN', 'DOCTOR', 'NURSE', 'PATIENT')",
      "name": "Display name (e.g. 'Attending Doctor')",
      "badge_color": "one of: 'amber', 'emerald', 'sky', 'violet', 'rose', 'indigo'",
      "icon": "one of: 'Shield', 'UserCheck', 'Stethoscope', 'GraduationCap', 'ShoppingBag', 'Utensils', 'User', 'HeartPulse', 'CreditCard'",
      "description": "Brief description of responsibilities in this app",
      "access_level": "one of: 'admin' (full ownership & deletes), 'staff' (operational duties, inventory/scheduling), 'client' (consumer, self-service)",
      "can_delete": false,
      "demo_user": {{
        "name": "Full Name",
        "email": "role@domain.com",
        "password": "pass123",
        "title": "Professional Title"
      }}
    }}
  ],
  "apis": [],
  "pages": []
}}

CRITICAL USER ROLE & ACCOUNT DESIGN RULES:
- Intelligently detect the EXACT roles needed by this application (between 2, 3, 4, or 5 roles depending on the domain).
  * 2 roles example: Blog/Portfolio (Author [admin], Reader [client])
  * 3 roles example: Ecommerce Store (Store Owner [admin], Seller/Staff [staff], Customer [client])
  * 4 roles example: Real Estate (Agency Owner [admin], Realtor [staff], Landlord [staff], Tenant/Buyer [client])
  * 5 roles example: Hospital (Director [admin], Doctor [staff], Nurse [staff], Pharmacist [staff], Patient [client])
- Always include at least 1 'admin' role, 1 'client' (consumer) role, and domain-appropriate 'staff' roles.
- Provide realistic pre-seeded `demo_user` credentials for every role so anyone can test each role with 1 click.
- Ensure EVERY entity includes an 'id' primary key (type Int, autoIncrement: true) and appropriate fields.
- If product_archetype is 'kanban_board', ensure primary_entity has a 'status' or 'stage' String field.
- Do NOT use unsupported types like Decimal or Timestamp (use Float and DateTime instead).
"""

    print("[AI] AI generating database schema...")

    validated_blueprint, err = call_ai_structured(
        prompt=prompt,
        response_model=BlueprintSchema,
        model=resolve_model(ModelTier.REASONING),
        step_name="blueprint_planning",
        max_tokens=4000,
        temperature=0.2,
        max_retries=3
    )

    if validated_blueprint and len(validated_blueprint.entities) > 0:
        pname = validated_blueprint.project_name.strip()
        if len(pname.split()) > 5:
            pname = " ".join(pname.split()[:3]) + " App"
        validated_blueprint.project_name = pname
        print(f"[OK] AI generated & validated {len(validated_blueprint.entities)} dynamic entities via Pydantic!")
        bp_dict = validated_blueprint.model_dump(mode="json")
        bp_dict["user_roles"] = ensure_dynamic_user_roles(bp_dict, requirements, user_input)
        return bp_dict

    if err:
        print(f"[WARN] AI schema generation failed ({err}). Using fallback.")
    else:
        print("[WARN] AI schema generation failed. Using fallback.")

    # [AI-FIRST] Commented out hardcoded template_fallback to let AI dynamically plan architecture
    print("[AI-FIRST] Templates commented out. Retrying AI architectural blueprint generation...")
    retry_bp, retry_err = call_ai_structured(
        prompt=prompt + "\n\nIMPORTANT: Return valid JSON adhering to the schema. Design the architecture dynamically based on the prompt.",
        response_model=BlueprintSchema,
        model=resolve_model(ModelTier.REASONING),
        step_name="blueprint_generation_retry",
        max_tokens=4000,
        temperature=0.3,
        max_retries=2
    )
    if retry_bp and len(retry_bp.entities) > 0:
        bp_dict = retry_bp.model_dump(mode="json")
        bp_dict["user_roles"] = ensure_dynamic_user_roles(bp_dict, requirements, user_input)
        return bp_dict

    # Emergency fallback only if LLM completely unavailable
    raise RuntimeError(f"AI could not generate architectural blueprint for: {user_input[:80]}. Error: {retry_err or err}")


def ensure_dynamic_user_roles(bp_data: dict, requirements: dict = None, user_input: str = "") -> list:
    """Ensure blueprint has between 2 and 5 dynamic, domain-specific roles."""
    roles = bp_data.get("user_roles") or []

    # 1. If AI already planned 2-5 valid roles, sanitize and return
    if isinstance(roles, list) and len(roles) >= 2:
        sanitized = []
        valid_icons = {
            "Shield", "UserCheck", "Stethoscope", "GraduationCap", "ShoppingBag",
            "Utensils", "User", "HeartPulse", "CreditCard", "Building", "FileText", "Sparkles"
        }
        valid_colors = {
            "amber", "emerald", "sky", "violet", "rose", "indigo", "cyan", "blue",
            "teal", "green", "lime", "yellow", "orange", "red", "purple", "fuchsia",
            "pink", "slate", "zinc", "neutral"
        }
        has_admin = False
        has_client = False

        for idx, r in enumerate(roles):
            if not isinstance(r, dict):
                continue
            rkey = re.sub(r'[^A-Z0-9_]', '', str(r.get("role_key", f"ROLE_{idx}")).upper()) or f"ROLE_{idx}"
            rname = str(r.get("name", rkey.capitalize())).strip()
            color = str(r.get("badge_color", "sky")).lower()
            if color not in valid_colors:
                color = "sky"
            icon = str(r.get("icon", "User"))
            if icon not in valid_icons:
                icon = "User"
            acc_level = str(r.get("access_level", "staff")).lower()
            if acc_level not in ("admin", "staff", "client"):
                acc_level = "staff"
            if acc_level == "admin":
                has_admin = True
            if acc_level == "client":
                has_client = True

            demo = r.get("demo_user") if isinstance(r.get("demo_user"), dict) else {}
            sanitized.append({
                "role_key": rkey,
                "name": rname,
                "badge_color": color,
                "icon": icon,
                "description": str(r.get("description", f"Access level for {rname}")),
                "access_level": acc_level,
                "can_delete": bool(r.get("can_delete", acc_level == "admin")),
                "demo_user": {
                    "name": demo.get("name") or f"{rname} Demo",
                    "email": (demo.get("email") or f"{rkey.lower()}@domain.com").lower(),
                    "password": demo.get("password") or "pass123",
                    "title": demo.get("title") or f"{rname} Specialist"
                }
            })

        if len(sanitized) >= 2:
            if not has_admin:
                sanitized[0]["access_level"] = "admin"
                sanitized[0]["can_delete"] = True
                sanitized[0]["icon"] = "Shield"
                sanitized[0]["badge_color"] = "amber"
            if not has_client:
                sanitized[-1]["access_level"] = "client"
                sanitized[-1]["can_delete"] = False
                sanitized[-1]["icon"] = "User"
                sanitized[-1]["badge_color"] = "sky"
            return sanitized[:5]

    # 2. Derive dynamically from requirements['roles'] if provided by RequirementAgent
    req_roles = (requirements.get("roles") if isinstance(requirements, dict) else []) or []
    if isinstance(req_roles, list) and len(req_roles) >= 2:
        dyn_roles = []
        for idx, rname_raw in enumerate(req_roles[:5]):
            rstr = str(rname_raw).strip()
            rkey = re.sub(r'[^A-Z0-9_]', '', rstr.upper().replace(' ', '_')) or f"ROLE_{idx}"
            rlower = rstr.lower()

            # Infer role attributes
            if idx == 0 or any(k in rlower for k in ["admin", "director", "owner", "manager", "principal", "head", "dean", "chief"]):
                acc = "admin"
                can_del = True
                color = "amber"
                icon = "Shield"
            elif idx == len(req_roles) - 1 or any(k in rlower for k in ["patient", "customer", "client", "student", "guest", "user", "reader", "tenant", "buyer"]):
                acc = "client"
                can_del = False
                color = "sky"
                icon = "User"
            else:
                acc = "staff"
                can_del = False
                if any(k in rlower for k in ["doctor", "physician"]):
                    color = "emerald"
                    icon = "Stethoscope"
                elif any(k in rlower for k in ["nurse", "care"]):
                    color = "sky"
                    icon = "HeartPulse"
                elif any(k in rlower for k in ["teacher", "prof"]):
                    color = "emerald"
                    icon = "GraduationCap"
                elif any(k in rlower for k in ["chef", "cook"]):
                    color = "rose"
                    icon = "Utensils"
                elif any(k in rlower for k in ["author", "writer"]):
                    color = "violet"
                    icon = "FileText"
                else:
                    color = "emerald"
                    icon = "UserCheck"

            dyn_roles.append({
                "role_key": rkey,
                "name": rstr,
                "badge_color": color,
                "icon": icon,
                "description": f"{rstr} role in {bp_data.get('project_name', 'Application')}",
                "access_level": acc,
                "can_delete": can_del,
                "demo_user": {
                    "name": f"{rstr} User",
                    "email": f"{rkey.lower()}@domain.com",
                    "password": "pass123",
                    "title": f"Verified {rstr}"
                }
            })
        return dyn_roles

    # 3. Domain detection based on user input, app purpose, or entities
    text = f"{user_input} {requirements.get('app_purpose', '') if isinstance(requirements, dict) else ''} {bp_data.get('project_name', '')}".lower()

    if any(k in text for k in ["hospital", "clinic", "medical", "doctor", "health", "patient", "dentist", "healthcare"]):
        # 5 distinct healthcare roles
        return [
            {
                "role_key": "DIRECTOR",
                "name": "Medical Director (Super Admin)",
                "badge_color": "amber",
                "icon": "Shield",
                "description": "Full clinical and hospital governance, staff management, and system deletions.",
                "access_level": "admin",
                "can_delete": True,
                "demo_user": {"name": "Dr. Sarah Sterling", "email": "director@hospital.com", "password": "admin123", "title": "Chief of Hospital Operations"}
            },
            {
                "role_key": "DOCTOR",
                "name": "Attending Physician (Staff)",
                "badge_color": "emerald",
                "icon": "Stethoscope",
                "description": "Clinical care: diagnose patients, manage medical records, and update prescriptions.",
                "access_level": "staff",
                "can_delete": False,
                "demo_user": {"name": "Dr. Emily Watson", "email": "doctor@hospital.com", "password": "doctor123", "title": "Senior Attending Physician"}
            },
            {
                "role_key": "NURSE",
                "name": "Head Triage Nurse (Staff)",
                "badge_color": "sky",
                "icon": "HeartPulse",
                "description": "Patient vitals, bedside care, triage flow, and appointment scheduling.",
                "access_level": "staff",
                "can_delete": False,
                "demo_user": {"name": "Nurse Marcus Vance", "email": "nurse@hospital.com", "password": "nurse123", "title": "Clinical Head Nurse"}
            },
            {
                "role_key": "PHARMACIST",
                "name": "Clinical Pharmacist (Staff)",
                "badge_color": "violet",
                "icon": "UserCheck",
                "description": "Pharmacy dispensary, medication inventory tracking, and dosage fulfillment.",
                "access_level": "staff",
                "can_delete": False,
                "demo_user": {"name": "Elena Rostova", "email": "pharmacy@hospital.com", "password": "pharma123", "title": "Lead Clinical Pharmacist"}
            },
            {
                "role_key": "PATIENT",
                "name": "Registered Patient (Client)",
                "badge_color": "rose",
                "icon": "User",
                "description": "Patient portal: book appointments, view diagnostic records, and update profile.",
                "access_level": "client",
                "can_delete": False,
                "demo_user": {"name": "Alex Rivera", "email": "patient@client.com", "password": "client123", "title": "Verified Outpatient"}
            }
        ]

    if any(k in text for k in ["school", "college", "university", "education", "course", "student", "academy"]):
        # 4 distinct education roles
        return [
            {
                "role_key": "PRINCIPAL",
                "name": "Dean & Academic Principal (Admin)",
                "badge_color": "indigo",
                "icon": "Shield",
                "description": "Curriculum approval, faculty administration, enrollment oversight, and record deletions.",
                "access_level": "admin",
                "can_delete": True,
                "demo_user": {"name": "Dean Arthur Sterling", "email": "dean@school.edu", "password": "admin123", "title": "Executive Academic Dean"}
            },
            {
                "role_key": "TEACHER",
                "name": "Professor & Instructor (Staff)",
                "badge_color": "emerald",
                "icon": "GraduationCap",
                "description": "Course management, lecture scheduling, assignments, and grading.",
                "access_level": "staff",
                "can_delete": False,
                "demo_user": {"name": "Prof. Clara Higgins", "email": "teacher@school.edu", "password": "teacher123", "title": "Faculty Department Head"}
            },
            {
                "role_key": "STUDENT",
                "name": "Enrolled Student (Client)",
                "badge_color": "sky",
                "icon": "User",
                "description": "Course attendance, assignment submissions, grade reports, and student dashboard.",
                "access_level": "client",
                "can_delete": False,
                "demo_user": {"name": "Jordan Lee", "email": "student@school.edu", "password": "student123", "title": "Undergraduate Scholar"}
            },
            {
                "role_key": "PARENT",
                "name": "Guardian & Parent (Client)",
                "badge_color": "amber",
                "icon": "UserCheck",
                "description": "Progress tracking, parent-teacher messaging, and academic fee payments.",
                "access_level": "client",
                "can_delete": False,
                "demo_user": {"name": "Morgan Lee", "email": "parent@client.com", "password": "parent123", "title": "Registered Student Guardian"}
            }
        ]

    if any(k in text for k in ["restaurant", "cafe", "food", "dining", "menu", "bakery", "bistro", "pizza"]):
        # 4 distinct hospitality/restaurant roles
        return [
            {
                "role_key": "OWNER",
                "name": "Restaurateur & General Manager (Admin)",
                "badge_color": "amber",
                "icon": "Shield",
                "description": "Full restaurant control: menus, revenue metrics, staff shifts, and record deletes.",
                "access_level": "admin",
                "can_delete": True,
                "demo_user": {"name": "Chef Marco Bellini", "email": "owner@bistro.com", "password": "admin123", "title": "Founder & Executive Director"}
            },
            {
                "role_key": "CHEF",
                "name": "Executive Head Chef (Staff)",
                "badge_color": "rose",
                "icon": "Utensils",
                "description": "Kitchen prep display, live ticket order status, recipe curation, and ingredient stock.",
                "access_level": "staff",
                "can_delete": False,
                "demo_user": {"name": "Chef Antonio Rossi", "email": "kitchen@bistro.com", "password": "chef123", "title": "Head Cuisine Chef"}
            },
            {
                "role_key": "WAITER",
                "name": "Floor Waiter & Host (Staff)",
                "badge_color": "emerald",
                "icon": "UserCheck",
                "description": "Table bookings, order entry, guest seating flow, and bill settlement.",
                "access_level": "staff",
                "can_delete": False,
                "demo_user": {"name": "Sofia Chen", "email": "floor@bistro.com", "password": "staff123", "title": "Senior Front-of-House Host"}
            },
            {
                "role_key": "DINER",
                "name": "Guest & Customer (Client)",
                "badge_color": "sky",
                "icon": "User",
                "description": "Explore culinary menu, book dining reservations, place orders, and review dishes.",
                "access_level": "client",
                "can_delete": False,
                "demo_user": {"name": "Liam Bennett", "email": "diner@client.com", "password": "client123", "title": "VIP Dining Member"}
            }
        ]

    if any(k in text for k in ["real estate", "property", "rental", "realtor", "apartment", "estate", "house"]):
        # 4 distinct real estate roles
        return [
            {
                "role_key": "BROKER",
                "name": "Managing Broker & Owner (Admin)",
                "badge_color": "indigo",
                "icon": "Shield",
                "description": "Agency portfolio oversight, commission rates, listing approvals, and deletions.",
                "access_level": "admin",
                "can_delete": True,
                "demo_user": {"name": "Victoria Stone", "email": "broker@realty.com", "password": "admin123", "title": "Principal Managing Broker"}
            },
            {
                "role_key": "REALTOR",
                "name": "Licensed Realtor (Staff)",
                "badge_color": "emerald",
                "icon": "UserCheck",
                "description": "Create and update listings, organize open houses, and respond to buyer inquiries.",
                "access_level": "staff",
                "can_delete": False,
                "demo_user": {"name": "David Miller", "email": "realtor@realty.com", "password": "staff123", "title": "Senior Residential Agent"}
            },
            {
                "role_key": "LANDLORD",
                "name": "Property Owner (Staff)",
                "badge_color": "amber",
                "icon": "Building",
                "description": "Monitor rental properties, view tenant applications, and track lease payments.",
                "access_level": "staff",
                "can_delete": False,
                "demo_user": {"name": "Robert Hayes", "email": "landlord@realty.com", "password": "owner123", "title": "Commercial Property Owner"}
            },
            {
                "role_key": "TENANT",
                "name": "Tenant & Buyer (Client)",
                "badge_color": "sky",
                "icon": "User",
                "description": "Search listings, schedule showings, submit rental applications, and contact agents.",
                "access_level": "client",
                "can_delete": False,
                "demo_user": {"name": "Chloe Adams", "email": "tenant@client.com", "password": "client123", "title": "Verified Homebuyer & Tenant"}
            }
        ]

    if any(k in text for k in ["blog", "article", "news", "journal", "portfolio", "post"]):
        # 2 distinct publishing roles
        return [
            {
                "role_key": "AUTHOR",
                "name": "Author & Chief Editor (Admin)",
                "badge_color": "violet",
                "icon": "FileText",
                "description": "Write, publish, format articles, curate featured posts, and moderate discussions.",
                "access_level": "admin",
                "can_delete": True,
                "demo_user": {"name": "Jonathan Vance", "email": "author@editorial.com", "password": "admin123", "title": "Editor-in-Chief"}
            },
            {
                "role_key": "READER",
                "name": "Reader & Subscriber (Client)",
                "badge_color": "sky",
                "icon": "User",
                "description": "Read published articles, bookmark favorites, join discussions, and write comments.",
                "access_level": "client",
                "can_delete": False,
                "demo_user": {"name": "Hannah Wright", "email": "reader@client.com", "password": "reader123", "title": "Subscribed Reader"}
            }
        ]

    # Default 3-tier system (Ecommerce, SaaS, Marketplace, General)
    return [
        {
            "role_key": "ADMIN",
            "name": "System Administrator & Owner",
            "badge_color": "amber",
            "icon": "Shield",
            "description": "Full platform administration, user management, and record deletions.",
            "access_level": "admin",
            "can_delete": True,
            "demo_user": {"name": "Sarah Jenkins", "email": "admin@store.com", "password": "admin123", "title": "Platform Administrator"}
        },
        {
            "role_key": "STAFF",
            "name": "Operations Staff & Manager",
            "badge_color": "emerald",
            "icon": "UserCheck",
            "description": "Operational duties: manage listings, update records, and service client requests.",
            "access_level": "staff",
            "can_delete": False,
            "demo_user": {"name": "Marcus Vance", "email": "staff@store.com", "password": "staff123", "title": "Operations Specialist"}
        },
        {
            "role_key": "CLIENT",
            "name": "Client & Registered Member",
            "badge_color": "sky",
            "icon": "User",
            "description": "Consumer portal: browse catalog, place orders/bookings, and manage personal profile.",
            "access_level": "client",
            "can_delete": False,
            "demo_user": {"name": "Alex Rivera", "email": "client@client.com", "password": "client123", "title": "Verified Member"}
        }
    ]


