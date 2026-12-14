"""
utils/blueprint_enhancer.py - Deterministic blueprint post-processing.

1. extract_image_urls(): pulls image links the user pasted into their prompt.
2. ensure_image_fields(): guarantees the main showcase entities have an `image_url`
   column so staff/admin accounts have somewhere to store uploaded pictures.
3. get_upload_roles(): role keys that are allowed to upload images (admin + staff tiers).
4. enhance_blueprint(): one-call helper used by the pipeline (initial build + refinement).
"""

import re

IMAGE_FIELD_HINTS = ("image", "photo", "picture", "thumbnail", "thumb", "avatar", "banner", "cover", "logo")

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".svg", ".bmp")
IMAGE_HOSTS = (
    "images.unsplash.com", "plus.unsplash.com", "i.imgur.com", "res.cloudinary.com",
    "images.pexels.com", "cdn.pixabay.com", "i.ibb.co", "lh3.googleusercontent.com",
    "upload.wikimedia.org", "supabase.co/storage", "picsum.photos", "placehold.co",
)

# Entities that hold transactions / people / logs - these never get an image column.
NON_SHOWCASE_KEYWORDS = (
    "order", "invoice", "payment", "transaction", "booking", "reservation", "appointment",
    "attendance", "record", "log", "audit", "user", "account", "client", "customer",
    "review", "rating", "message", "notification", "cart", "item_line", "orderitem",
    "enrollment", "grade", "session", "token", "role", "permission", "setting", "config",
)

# Entities that are typically shown off visually.
SHOWCASE_KEYWORDS = (
    "product", "menu", "dish", "food", "cake", "pastry", "service", "listing", "property",
    "course", "event", "post", "gallery", "room", "vehicle", "car", "book", "recipe",
    "package", "item", "article", "project", "portfolio", "hotel", "tour", "destination",
    "shoe", "sneaker", "artwork", "photo", "school", "campaign", "category", "brand",
)

MAX_PROMPT_IMAGES = 12


def is_image_field(field_name: str) -> bool:
    lower = str(field_name or "").lower()
    return any(h in lower for h in IMAGE_FIELD_HINTS)


def extract_image_urls(text: str) -> list:
    """Return de-duplicated image URLs found in free text (prompt)."""
    if not text:
        return []
    found = []
    for raw in re.findall(r"https?://[^\s\"'<>()\[\]{}]+", text):
        url = raw.rstrip(".,;:!?")
        path = url.split("?", 1)[0].split("#", 1)[0].lower()
        looks_like_image = path.endswith(IMAGE_EXTENSIONS) or any(h in url.lower() for h in IMAGE_HOSTS)
        if looks_like_image and url not in found:
            found.append(url)
        if len(found) >= MAX_PROMPT_IMAGES:
            break
    return found


def _entity_has_image_field(entity: dict) -> bool:
    return any(is_image_field(f.get("name")) for f in entity.get("fields", []))


def _is_showcase_entity(entity: dict, primary_name: str) -> bool:
    name = str(entity.get("name", "")).lower()
    if primary_name and name == primary_name.lower():
        return True
    if any(k in name for k in NON_SHOWCASE_KEYWORDS):
        return False
    if any(k in name for k in SHOWCASE_KEYWORDS):
        return True
    field_names = {str(f.get("name", "")).lower() for f in entity.get("fields", [])}
    has_price = any("price" in fn or "cost" in fn for fn in field_names)
    has_title = bool(field_names & {"name", "title"})
    has_desc = "description" in field_names
    return has_price and (has_title or has_desc)


def ensure_image_fields(blueprint: dict) -> list:
    """Append an `image_url` String column to showcase entities lacking one.
    Returns the list of entity names that were modified."""
    entities = blueprint.get("entities") or []
    if not entities:
        return []
    ux = blueprint.get("ux_intent") or {}
    primary_name = (ux.get("primary_entity") if isinstance(ux, dict) else None) or ""

    targets = [e for e in entities if _is_showcase_entity(e, primary_name)]
    if not targets:
        targets = [entities[0]]

    changed = []
    for entity in targets:
        if _entity_has_image_field(entity):
            continue
        entity.setdefault("fields", []).append({
            "name": "image_url",
            "type": "String",
            "primary": False,
            "autoIncrement": False,
            "unique": False,
        })
        changed.append(entity.get("name"))
    return changed


def get_upload_roles(blueprint: dict) -> list:
    """Role keys allowed to upload images: every admin-tier and staff-tier role."""
    roles = blueprint.get("user_roles") or []
    if len(roles) < 2:
        try:
            from agents.planner_agent import ensure_dynamic_user_roles
            roles = ensure_dynamic_user_roles(blueprint)
        except Exception:
            roles = roles or []
    keys = [
        str(r.get("role_key", "")).upper()
        for r in roles
        if str(r.get("access_level", "")).lower() in ("admin", "staff") and r.get("role_key")
    ]
    if not keys and roles:
        keys = [str(roles[0].get("role_key", "ADMIN")).upper()]
    return keys or ["ADMIN"]


def enhance_blueprint(blueprint: dict, prompt: str = "", merge_existing_images: bool = False) -> dict:
    """Apply image-field + prompt-image enhancements in place and return the blueprint."""
    changed = ensure_image_fields(blueprint)
    if changed:
        print(f"   [MEDIA] Added image_url field to: {', '.join(changed)}")

    new_urls = extract_image_urls(prompt)
    existing = list(blueprint.get("prompt_images") or []) if merge_existing_images else []
    merged = existing + [u for u in new_urls if u not in existing]
    blueprint["prompt_images"] = merged[:MAX_PROMPT_IMAGES]
    if new_urls:
        print(f"   [MEDIA] Using {len(new_urls)} image link(s) from your prompt")
    return blueprint
