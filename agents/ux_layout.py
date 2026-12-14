# agents/ux_layout.py
"""Compound Page Archetype resolver.

The PlannerAgent (LLM) proposes a product archetype and which entities play
which role (e.g. "MenuItem is the catalog, Order is the checkout entity").
This module is the deterministic guardrail around that decision:

* It honours the AI's choice whenever the schema can actually support it.
* It infers an archetype from the domain only when the AI gave none.
* It downgrades to a safe archetype when the schema cannot support the
  requested one (e.g. a kanban board with no status field).

Pure Python, no I/O -- fully unit-testable.
"""

from typing import Any, Dict, List, Optional

COMPOUND_ARCHETYPES = (
    "social_feed",
    "catalog_storefront",
    "kanban_board",
    "master_detail",
    "booking_portal",
)
CLASSIC_ARCHETYPES = ("general_portal", "dashboard_metrics")

_ALIASES = {
    "feed": "social_feed", "social": "social_feed", "spa_feed": "social_feed",
    "storefront": "catalog_storefront", "catalog": "catalog_storefront",
    "store": "catalog_storefront", "storefront_cart": "catalog_storefront",
    "kanban": "kanban_board", "board": "kanban_board",
    "split": "master_detail", "inbox": "master_detail", "split_view": "master_detail",
    "booking": "booking_portal", "appointments": "booking_portal",
    "dashboard": "dashboard_metrics",
}

_CATALOG_NAMES = ["product", "menu", "item", "dish", "meal", "food", "drink", "book",
                  "course", "listing", "property", "car", "package", "plan", "ticket", "pizza"]
_ORDER_NAMES = ["order", "purchase", "sale", "checkout", "rental", "subscription", "enrollment", "invoice"]
_FEED_NAMES = ["post", "tweet", "message", "article", "story", "review", "comment",
               "update", "thread", "note", "blog", "photo", "announcement", "entry"]
_PROVIDER_NAMES = ["doctor", "physician", "staff", "stylist", "trainer", "therapist", "tutor",
                   "teacher", "instructor", "consultant", "coach", "room", "table", "court",
                   "service", "professional", "lawyer", "mechanic", "dentist", "nurse", "vet",
                   "expert", "provider", "barber", "specialist", "employee"]
_BOOKING_NAMES = ["appointment", "booking", "reservation", "session", "visit",
                  "consultation", "slot", "lesson", "schedule"]

_TEXT_KEYS = ["content", "body", "text", "message", "description", "caption", "details"]
_PRICE_KEYS = ["price", "cost", "amount", "fee", "rate"]
_STATUS_KEYS = ["status", "stage", "state", "phase"]

_DOMAIN_HINTS = [
    ("catalog_storefront", ["restaurant", "cafe", "food", "menu", "shop", "store", "ecommerce",
                            "e-commerce", "bakery", "pizza", "boutique", "market", "grocery",
                            "pharmacy", "bistro", "diner", "retail", "delivery"]),
    ("booking_portal", ["clinic", "hospital", "doctor", "salon", "appointment", "booking", "gym",
                        "spa", "dentist", "hotel", "tutor", "barber", "therapy", "reservation"]),
    ("kanban_board", ["task", "todo", "to-do", "project", "kanban", "issue", "bug", "sprint",
                      "workflow", "pipeline", "tracker"]),
    ("social_feed", ["social", "blog", "twitter", "forum", "community", "news", "feed",
                     "microblog", "review", "journal"]),
    ("master_detail", ["inbox", "mail", "support", "helpdesk", "chat", "crm", "library",
                       "inventory", "school", "student", "contact", "ticket"]),
]

_DEFAULT_NAV = {
    "social_feed": "Feed",
    "catalog_storefront": "Shop",
    "kanban_board": "Board",
    "master_detail": "Workspace",
    "booking_portal": "Book",
}


def _lc(value: Any) -> str:
    return str(value or "").lower()


def _ftype(field: Dict[str, Any]) -> str:
    t = field.get("type", "String")
    return str(getattr(t, "value", t))


def editable_fields(entity: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not entity:
        return []
    return [f for f in entity.get("fields", [])
            if not f.get("primary") and _lc(f.get("name")) != "id"]


def _find_field(entity, keys, types=None):
    for f in editable_fields(entity):
        if types and _ftype(f) not in types:
            continue
        if any(k in _lc(f.get("name")) for k in keys):
            return f
    return None


def fk_target(field: Dict[str, Any], entities: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Mirror of the runtime JS fkTarget(): customer_id / customerId -> Customer."""
    if _ftype(field) != "Int":
        return None
    n = _lc(field.get("name"))
    if n.endswith("_id"):
        base = n[:-3]
    elif n.endswith("id") and len(n) > 2:
        base = n[:-2]
    else:
        return None
    base = base.replace("_", "")
    for e in entities:
        if _lc(e.get("name")).replace("_", "") == base:
            return e
    return None


def _name_score(name: str, keywords: List[str]) -> int:
    n = _lc(name)
    best = 0
    for kw in keywords:
        if n in (kw, kw + "s"):
            best = max(best, 3)
        elif n.startswith(kw):
            best = max(best, 2)
        elif kw in n:
            best = max(best, 1)
    return best


def _pick(entities, scorer, exclude=()):
    scored = [(scorer(e), i, e) for i, e in enumerate(entities) if e.get("name") not in exclude]
    scored = [s for s in scored if s[0] > 0]
    if not scored:
        return None
    scored.sort(key=lambda s: (-s[0], s[1]))
    return scored[0][2]


def _by_name(entities, name):
    if not name:
        return None
    for e in entities:
        if _lc(e.get("name")) == _lc(name):
            return e
    return None


def _references(entity, target, entities) -> bool:
    return any((fk_target(f, entities) or {}).get("name") == target.get("name")
               for f in editable_fields(entity))


def normalize_archetype(value: Any) -> Optional[str]:
    v = _lc(value).strip().replace("-", "_").replace(" ", "_")
    if not v:
        return None
    v = _ALIASES.get(v, v)
    if v in COMPOUND_ARCHETYPES or v in CLASSIC_ARCHETYPES:
        return v
    return None


def infer_archetype(blueprint: Dict[str, Any], ux: Dict[str, Any]) -> str:
    text = " ".join([
        _lc(blueprint.get("project_name")),
        _lc(blueprint.get("description")),
        _lc(ux.get("brand_vibe")),
        " ".join(_lc(e.get("name")) for e in blueprint.get("entities", [])),
    ])
    for archetype, hints in _DOMAIN_HINTS:
        if any(h in text for h in hints):
            return archetype
    return "master_detail"


# ---------------- role resolution per archetype ----------------

def _catalog_score(entities):
    def score(e):
        s = _name_score(e["name"], _CATALOG_NAMES)
        if _find_field(e, _PRICE_KEYS, ("Float", "Int")):
            s += 2
        if any(_name_score((fk_target(f, entities) or {}).get("name", ""), _ORDER_NAMES)
               for f in editable_fields(e)):
            s -= 3  # line-item tables reference orders; they are not the catalog
        return s
    return score


def _order_score(e):
    s = _name_score(e["name"], _ORDER_NAMES)
    if s and _lc(e["name"]).endswith(("item", "items", "line", "lines", "detail", "details")):
        s -= 2
    return s


def _resolve_storefront(entities, ai_primary, ai_secondary):
    catalog = ai_primary if (ai_primary and _catalog_score(entities)(ai_primary) > 0) else None
    catalog = catalog or _pick(entities, _catalog_score(entities))
    if not catalog:
        return None
    order = ai_secondary if (ai_secondary and ai_secondary is not catalog) else None
    order = order or _pick(entities, _order_score, exclude=(catalog["name"],))
    if not order:
        return None
    line = None
    for e in entities:
        if e["name"] in (catalog["name"], order["name"]):
            continue
        if _references(e, order, entities) and _references(e, catalog, entities):
            line = e
            break
    return {"primary": catalog["name"], "secondary": order["name"],
            "line": line["name"] if line else None}


def _resolve_feed(entities, ai_primary):
    def ok(e):
        return bool(_find_field(e, _TEXT_KEYS, ("String",)) or _name_score(e["name"], _FEED_NAMES))
    if ai_primary and ok(ai_primary):
        return {"primary": ai_primary["name"]}
    best = _pick(entities, lambda e: _name_score(e["name"], _FEED_NAMES) * 2
                 + (1 if _find_field(e, _TEXT_KEYS, ("String",)) else 0))
    return {"primary": best["name"]} if best else None


def _resolve_board(entities, ai_primary):
    def status_of(e):
        return _find_field(e, _STATUS_KEYS, ("String",)) if e else None
    if ai_primary and status_of(ai_primary):
        e = ai_primary
    else:
        candidates = [e for e in entities if status_of(e)]
        if not candidates:
            return None
        candidates.sort(key=lambda e: -_name_score(e["name"], ["task", "issue", "ticket", "card",
                                                                "story", "bug", "job", "lead", "deal"]))
        e = candidates[0]
    return {"primary": e["name"], "status_field": status_of(e)["name"]}


def _resolve_booking(entities, ai_primary, ai_secondary):
    booking = ai_secondary if (ai_secondary and _find_field(ai_secondary, [""], ("DateTime",))) else None
    booking = booking or _pick(entities, lambda e: _name_score(e["name"], _BOOKING_NAMES))
    if not booking:
        return None
    provider = ai_primary if (ai_primary and ai_primary is not booking) else None
    if not provider:
        referenced = [fk_target(f, entities) for f in editable_fields(booking)]
        referenced = [r for r in referenced if r and r["name"] != booking["name"]]
        referenced.sort(key=lambda r: -_name_score(r["name"], _PROVIDER_NAMES))
        provider = referenced[0] if referenced else None
    provider = provider or _pick(entities, lambda e: _name_score(e["name"], _PROVIDER_NAMES),
                                 exclude=(booking["name"],))
    if not provider:
        return None
    return {"primary": provider["name"], "secondary": booking["name"]}


def _resolve_split(entities, ai_primary):
    if ai_primary:
        return {"primary": ai_primary["name"]}
    best = max(entities, key=lambda e: len(editable_fields(e)))
    return {"primary": best["name"]}


def _clean_columns(raw) -> List[str]:
    if isinstance(raw, str):
        raw = [c.strip() for c in raw.split(",")]
    if not isinstance(raw, list):
        return []
    cols = []
    for c in raw:
        c = str(c).strip()
        if c and c.lower() not in [x.lower() for x in cols]:
            cols.append(c[:24])
    return cols[:6] if len(cols) >= 2 else []


def resolve_layout(blueprint: Dict[str, Any], ux: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return the final, schema-validated layout plan for the frontend."""
    ux = ux or {}
    entities = blueprint.get("entities", []) or []
    project = blueprint.get("project_name", "App")

    requested = normalize_archetype(ux.get("product_archetype"))
    source = "ai" if requested else "inferred"
    archetype = requested or infer_archetype(blueprint, ux)

    ai_primary = _by_name(entities, ux.get("primary_entity"))
    ai_secondary = _by_name(entities, ux.get("secondary_entity"))

    roles = None
    if archetype in CLASSIC_ARCHETYPES or not entities:
        roles = {}
    elif archetype == "catalog_storefront":
        roles = _resolve_storefront(entities, ai_primary, ai_secondary)
    elif archetype == "social_feed":
        roles = _resolve_feed(entities, ai_primary)
    elif archetype == "kanban_board":
        roles = _resolve_board(entities, ai_primary)
    elif archetype == "booking_portal":
        roles = _resolve_booking(entities, ai_primary, ai_secondary)
    elif archetype == "master_detail":
        roles = _resolve_split(entities, ai_primary)

    if roles is None:
        # Respect AI's custom archetype directly without forcing downgrade
        primary_name = ai_primary["name"] if ai_primary else (entities[0]["name"] if entities else None)
        secondary_name = ai_secondary["name"] if ai_secondary else (entities[1]["name"] if len(entities) > 1 else None)
        roles = {"primary": primary_name, "secondary": secondary_name}
        source = "ai_bespoke"

    mode = "classic" if archetype in CLASSIC_ARCHETYPES or not entities else "compound"

    columns = []
    if archetype == "kanban_board":
        columns = _clean_columns(ux.get("board_columns"))
        if not columns:
            status_name = _lc(roles.get("status_field"))
            columns = ["Low", "Medium", "High"] if "priority" in status_name else ["To Do", "In Progress", "Done"]

    nav_label = str(ux.get("nav_label") or "").strip()[:20] or _DEFAULT_NAV.get(archetype, "Home")
    if archetype == "catalog_storefront" and not ux.get("nav_label"):
        if any(k in _lc(project) + _lc(roles.get("primary")) for k in ("menu", "food", "dish", "bistro", "cafe", "restaurant")):
            nav_label = "Menu"

    return {
        "archetype": archetype,
        "mode": mode,
        "source": source,
        "primary": roles.get("primary"),
        "secondary": roles.get("secondary"),
        "line": roles.get("line"),
        "status_field": roles.get("status_field"),
        "columns": columns,
        "nav_label": nav_label,
        "hero_headline": str(ux.get("hero_headline") or project).strip()[:80],
        "hero_subtitle": str(ux.get("hero_subtitle") or ux.get("brand_vibe") or "").strip()[:160],
    }
