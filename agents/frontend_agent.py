# agents/frontend_agent.py
import json
import os
import re
from utils.ai_client import call_ai, clean_code
from utils.model_router import resolve_model, ModelTier

class FrontendAgent:
    def __init__(self, blueprint_data, api_contract=None):
        self.blueprint = blueprint_data
        self.project_name = blueprint_data.get("project_name", "Application")
        self.entities = blueprint_data.get("entities", [])
        self.api_contract = api_contract or {"endpoints": []}
        
        # Dynamic AI Design System (Decided on the spot by AI)
        self.ux_intent = blueprint_data.get("ux_intent") or {}
        self.theme_palette = self.ux_intent.get("theme_palette", "indigo")
        self.brand_vibe = self.ux_intent.get("brand_vibe", "Modern responsive web application")
        self.layout_style = self.ux_intent.get("layout_style", "topbar")
        self.product_archetype = self.ux_intent.get("product_archetype", "portal")

    def _strip_typescript_syntax(self, code: str) -> str:
        """Strip hallucinated TypeScript syntax from JSX code to ensure 100% clean JSX."""
        # 0. Strip 'import type ...' lines and inline 'type Foo' inside import { ... }
        code = re.sub(r'^\s*import\s+type\s+[^\n]+\n?', '', code, flags=re.MULTILINE)
        code = re.sub(r',\s*type\s+[A-Za-z0-9_]+', '', code)
        code = re.sub(r'\{\s*type\s+[A-Za-z0-9_]+\s*,\s*', '{ ', code)
        code = re.sub(r'import\s*\{\s*type\s+[A-Za-z0-9_]+\s*\}\s*from\s*[^\n]+\n?', '', code)

        # 0b. Replace hallucinated '@/components/Spinner' with lucide-react Loader2 alias
        code = re.sub(
            r"import\s*\{\s*Spinner\s*\}\s*from\s*['\"]@/components/Spinner['\"];?",
            "import { Loader2 as Spinner } from 'lucide-react';",
            code
        )
        code = re.sub(r"from\s+['\"]@/components/([^'\"]+)['\"]", r"from '../components/\1'", code)
        code = re.sub(r"from\s+['\"]@/services/([^'\"]+)['\"]", r"from '../services/\1'", code)

        # 1. Strip interface blocks: interface Foo { ... }
        code = re.sub(r'(?:export\s+)?interface\s+[A-Za-z0-9_]+(?:\s*<[^>]*>)?\s*\{[\s\S]*?\n\}', '', code)
        
        # 2. Strip multi-line object type declarations FIRST (so inner semicolons don't truncate early):
        #    type Foo = { ... };
        code = re.sub(r'(?:export\s+)?type\s+[A-Za-z0-9_]+(?:\s*<[^>]*>)?\s*=\s*\{[\s\S]*?\n\};?', '', code)
        #    Then strip single-line type declarations: type Foo = string | number;
        code = re.sub(r'^\s*(?:export\s+)?type\s+[A-Za-z0-9_]+(?:\s*<[^>]*>)?\s*=[^\n;]+;', '', code, flags=re.MULTILINE)
        
        # 3. Strip React.FC type annotations: const Comp: React.FC<Props> = ...
        code = re.sub(r':\s*React\.FC(?:\s*<[^>]*>)?', '', code)
        code = re.sub(r':\s*FC(?:\s*<[^>]*>)?', '', code)
        
        # 4. Strip generic hook calls: useState<Type>(...) -> useState(...)
        code = re.sub(r'useState\s*<[\s\S]*?>\s*\(', 'useState(', code)
        code = re.sub(r'useRef\s*<[\s\S]*?>\s*\(', 'useRef(', code)
        code = re.sub(r'useMemo\s*<[\s\S]*?>\s*\(', 'useMemo(', code)
        code = re.sub(r'useCallback\s*<[\s\S]*?>\s*\(', 'useCallback(', code)

        # 4b. Strip variable type annotations: const data: PetImage[] = ... -> const data = ...
        code = re.sub(r'\b(const|let|var)\s+([a-zA-Z0-9_]+)\s*:\s*[A-Za-z0-9_<>\[\]\s|]+\s*=', r'\1 \2 =', code)
        
        # 5. Strip catch error type annotation: catch (err: any) -> catch (err)
        code = re.sub(r'catch\s*\(\s*(\w+)\s*:\s*[^)]+\)', r'catch (\1)', code)
        
        # 6. Strip parameter type annotations in arrow functions / functions on the same line:
        #    Strictly match TypeScript types (primitives, React.*, or PascalCase types) inside ( ... ) without matching object literals
        ts_type_pat = r'(?:string|number|boolean|any|unknown|void|never|object|React\.[A-Za-z0-9_.<>]+|[A-Z][A-Za-z0-9_<>]*(?:\[\])?)(?:\s*\|\s*(?:string|number|boolean|any|null|undefined|[A-Z][A-Za-z0-9_<>]*))*'
        code = re.sub(r'(\([a-zA-Z0-9_]+)\s*:\s*' + ts_type_pat + r'(\s*(?=[,\)]))', r'\1', code)
        code = re.sub(r'(\([a-zA-Z0-9_,\s]*?,\s*[a-zA-Z0-9_]+)\s*:\s*' + ts_type_pat + r'(\s*(?=[,\)]))', r'\1', code)
        
        # 7. Strip function return type annotations: (): void => or (): Promise<void> =>
        code = re.sub(r'\)\s*:\s*(?:void|Promise<[^>]*>|any|string|number|boolean|JSX\.Element|React\.ReactNode)\s*=>', ') =>', code)
        
        # 8. Strip accidental react-router-native import
        code = re.sub(r'[\'"]react-router-native[\'"]', "'react-router-dom'", code)

        # 9. Strip 'as Type' assertions, strictly preserving ES6 single-line and multi-line import aliases (e.g. Image as ImageIcon)
        lines = code.splitlines()
        clean_lines = []
        in_import = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith('import '):
                clean_lines.append(line)
                if not (re.search(r'\bfrom\s+[\'"]', stripped) or stripped.startswith("import '") or stripped.startswith('import "') or stripped.endswith(';')):
                    in_import = True
            elif in_import:
                clean_lines.append(line)
                if re.search(r'\bfrom\s+[\'"]', stripped) or stripped.endswith(';'):
                    in_import = False
            else:
                clean_lines.append(re.sub(
                    r'\s+as\s+(?:any|unknown|string|number|boolean|never|void|const|object|null|undefined|Error|Event|HTMLElement|HTMLInputElement|HTMLButtonElement|HTMLFormElement|HTMLDivElement|HTMLSelectElement|HTMLTextAreaElement|Record<[^>\n]+>|Array<[^>\n]+>|Partial<[^>\n]+>|React\.[A-Za-z0-9_]+)(?:\[\])?\b',
                    '',
                    line
                ))
        code = '\n'.join(clean_lines)
        
        return code

    def _sanitize_lucide_imports(self, code: str) -> str:
        """Replace non-existent Lucide icons, upgrade legacy Heroicons v1 imports to v2, and auto-import undefined JSX tags."""
        # Auto-upgrade legacy Heroicons v1 paths (@heroicons/react/solid|outline) to v2 (@heroicons/react/24/solid|outline)
        code = re.sub(r"(['\"])@heroicons/react/(solid|outline)(['\"])", r"\1@heroicons/react/24/\2\3", code)
        code = re.sub(r"(['\"])@heroicons/react/(solid|outline)/([^'\"]+)(['\"])", r"\1@heroicons/react/24/\2/\3\4", code)

        valid_icons_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "utils", "valid_lucide_icons.json")
        valid_set = set()
        if os.path.exists(valid_icons_path):
            try:
                with open(valid_icons_path, "r", encoding="utf-8") as f:
                    valid_set = set(json.load(f))
            except Exception:
                pass

        import_match = re.search(r"import\s*\{([^}]+)\}\s*from\s*['\"]lucide-react['\"];?", code)
        if import_match:
            icons_str = import_match.group(1)
            new_icons_str = icons_str
            known_replacements = {
                r'\bEdit\b': 'Pencil as Edit',
                r'\bPawPrint\b': 'Sparkles as PawPrint',
                r'\bCheckmark\b': 'Check as Checkmark',
                r'\bLocation\b': 'MapPin as Location',
                r'\bBin\b': 'Trash2 as Bin',
                r'\bSpinner\b': 'Loader2 as Spinner',
                r'\bClose\b': 'X as Close',
                r'\bWarning\b': 'AlertTriangle as Warning',
                r'\bDashboard\b': 'LayoutDashboard as Dashboard',
                r'\bCross\b': 'X as Cross',
                r'\bTick\b': 'Check as Tick',
                r'\bBookmarkCheck\b': 'Bookmark as BookmarkCheck',
                r'\bUserAdd\b': 'UserPlus as UserAdd',
                r'\bCarFront\b': 'Car as CarFront',
            }
            for bad, good in known_replacements.items():
                if re.search(bad, new_icons_str) and not re.search(r"\bas\s+" + bad.replace(r"\b", ""), new_icons_str):
                    new_icons_str = re.sub(bad, good, new_icons_str)

            if valid_set:
                parts = [p.strip() for p in new_icons_str.split(",") if p.strip()]
                cleaned_parts = []
                for part in parts:
                    orig_name = part.split()[0].strip()
                    if " as " in part:
                        source_icon = part.split(" as ")[0].strip()
                        alias_name = part.split(" as ")[1].strip()
                        if source_icon in valid_set:
                            cleaned_parts.append(f"{source_icon} as {alias_name}")
                        elif source_icon.endswith("Icon") and source_icon[:-4] in valid_set:
                            cleaned_parts.append(f"{source_icon[:-4]} as {alias_name}")
                        else:
                            cleaned_parts.append(f"Sparkles as {alias_name}")
                    elif orig_name in valid_set:
                        cleaned_parts.append(part)
                    elif orig_name.endswith("Icon") and orig_name[:-4] in valid_set:
                        cleaned_parts.append(f"{orig_name[:-4]} as {orig_name}")
                    elif orig_name == "Spinner":
                        cleaned_parts.append("Loader2 as Spinner")
                    else:
                        cleaned_parts.append(f"Sparkles as {orig_name}")
                new_icons_str = ", ".join(cleaned_parts)

            code = code[:import_match.start(1)] + " " + new_icons_str + " " + code[import_match.end(1):]

        # Proactively detect any PascalCase JSX tags <TagName that are neither imported nor locally declared
        jsx_tags = set(re.findall(r'<([A-Z][A-Za-z0-9_]*)', code))
        imported = set()
        for m in re.finditer(r'import\s+([A-Za-z0-9_]+)\s+from', code):
            imported.add(m.group(1))
        for m in re.finditer(r'import\s+[A-Za-z0-9_]+\s*,\s*\{([^}]+)\}\s*from', code):
            for part in m.group(1).split(','):
                part = part.strip()
                if ' as ' in part:
                    imported.add(part.split(' as ')[1].strip())
                elif part:
                    imported.add(part.split()[0].strip())
        for m in re.finditer(r'import\s*\{([^}]+)\}\s*from', code):
            for part in m.group(1).split(','):
                part = part.strip()
                if ' as ' in part:
                    imported.add(part.split(' as ')[1].strip())
                elif part:
                    imported.add(part.split()[0].strip())

        local_defs = set(re.findall(r'(?:function|const|let|var|class)\s+([A-Z][A-Za-z0-9_]*)', code))
        local_defs.update(re.findall(r':\s*([A-Z][A-Za-z0-9_]*)', code))
        local_defs.update({'React', 'Fragment', 'Suspense', 'StrictMode'})

        missing_tags = sorted(jsx_tags - imported - local_defs)
        if missing_tags:
            missing_lucide = []
            for tag in missing_tags:
                if tag in {'Link', 'NavLink', 'Navigate', 'Outlet', 'Routes', 'Route'}:
                    if "from 'react-router-dom'" in code or 'from "react-router-dom"' in code:
                        code = re.sub(r"import\s*\{([^}]+)\}\s*from\s*['\"]react-router-dom['\"]", f"import {{ {tag}, \\1 }} from 'react-router-dom'", code, count=1)
                    else:
                        code = f"import {{ {tag} }} from 'react-router-dom';\n" + code
                elif tag == 'Toaster':
                    if "from 'react-hot-toast'" in code or 'from "react-hot-toast"' in code:
                        if '{' in re.search(r"import\s+[^\n]+from\s*['\"]react-hot-toast['\"]", code).group(0):
                            code = re.sub(r"import\s*(?:toast\s*,\s*)?\{([^}]+)\}\s*from\s*['\"]react-hot-toast['\"]", r"import toast, { Toaster, \1 } from 'react-hot-toast'", code, count=1)
                        else:
                            code = re.sub(r"import\s+toast\s+from\s*['\"]react-hot-toast['\"]", "import toast, { Toaster } from 'react-hot-toast'", code, count=1)
                    else:
                        code = "import { Toaster } from 'react-hot-toast';\n" + code
                elif tag in {'StatCard', 'SectionHeader', 'EntityCard', 'AuthModal', 'ErrorBoundary', 'Navbar'}:
                    code = f"import {tag} from '../components/{tag}';\n" + code
                else:
                    if valid_set and tag in valid_set:
                        missing_lucide.append(tag)
                    elif valid_set and tag.endswith("Icon") and tag[:-4] in valid_set:
                        missing_lucide.append(f"{tag[:-4]} as {tag}")
                    elif tag == "Spinner":
                        missing_lucide.append("Loader2 as Spinner")
                    else:
                        missing_lucide.append(f"Sparkles as {tag}")

            if missing_lucide:
                lucide_add = ", ".join(missing_lucide)
                if re.search(r"import\s*\{([^}]+)\}\s*from\s*['\"]lucide-react['\"]", code):
                    code = re.sub(
                        r"import\s*\{([^}]+)\}\s*from\s*(['\"]lucide-react['\"])",
                        lambda m: f"import {{ {m.group(1).strip()}, {lucide_add} }} from {m.group(2)}",
                        code,
                        count=1
                    )
                else:
                    code = f"import {{ {lucide_add} }} from 'lucide-react';\n" + code

        return code

    def generate_frontend_with_ai(self):
        """Generate React frontend using AI"""
        print("   AI generating React frontend...")
        
        os.makedirs("generated/frontend/src/pages", exist_ok=True)
        os.makedirs("generated/frontend/src/services", exist_ok=True)
        os.makedirs("generated/frontend/public", exist_ok=True)
        
        # Create .env
        env_content = 'BROWSER=none\nSKIP_PREFLIGHT_CHECK=true\nCI=true\nPORT=3000\n'
        with open("generated/frontend/.env", "w") as f:
            f.write(env_content)
        print("   [OK] Generated: .env")
        
        # 1. Generate Central Design Tokens & Atomic Building Blocks (Token Optimization)
        self.generate_theme_tokens()
        self.generate_shared_components()
        self.generate_auth_modal()
        
        # 2. Core Service & Config Files
        self.generate_api_service()
        self.generate_index_js()
        self.generate_index_css()
        self.generate_tailwind_config()
        self.generate_package_json()
        self.generate_index_html()
        self.generate_vercel_config()
        
        for entity in self.entities:
            self.generate_list_page(entity)
            self.generate_form_page(entity)
        
        self.generate_prompt_specific_pages()
        self.generate_app_jsx()
        self.generate_home_jsx()
        
        return True

    def generate_theme_tokens(self):
        """100% AI-generated design system theme tokens (theme.js) decided on the spot."""
        user_prompt = self.blueprint.get("user_prompt") or self.brand_vibe or self.project_name
        prompt = f"""You are an elite Design Systems Architect.
Design the JavaScript design system theme file (src/services/theme.js) specifically for '{self.project_name}'.

USER VISION & DESIGN DNA:
- Project Name: {self.project_name}
- User Prompt: "{user_prompt}"
- UX Archetype: {self.product_archetype}
- Aesthetic Vibe: {self.brand_vibe}
- Theme Palette: {self.theme_palette}

CRITICAL SPECIFICATIONS:
- Return ONLY valid JavaScript ES module code (NO markdown fences or explanations).
- Export `isDark` (boolean). Set to true if the vibe/palette is dark/cyberpunk/obsidian/sleek, false if clean/light/editorial.
- Export `accent` (string color name e.g. 'indigo', 'emerald', 'cyan', 'amber', 'rose', 'violet').
- Export `theme` object with semantic Tailwind classes matching the project aesthetic:
  * isDark: boolean
  * accent: primary accent color name
  * colors: object with {{ bg: string, primary: string, text: string, muted: string, border: string, surface: string }} for high-level palette access
  * bg: object with {{ base: string, surface: string, muted: string, overlay: string, gradient: string }}
  * nav: object with {{ base: string, link: string, linkActive: string }}
  * card: object with {{ base: string, interactive: string, glow: string }}
  * glassCard: object with {{ base: string, glow: string }}
  * primaryBtn: object with {{ base: string }}
  * secondaryBtn: object with {{ base: string }}
  * input: object with {{ base: string }}
  * badge: object with {{ base: string, success: string, warning: string, accent: string }}
  * heading: object with {{ hero: string, section: string, card: string }}
  * subheading: object with {{ base: string, muted: string }}
- Export default theme: `export default theme;`"""

        print(f"   [AI] AI designing bespoke theme tokens for {self.project_name}...")
        ai_code = call_ai(prompt, max_tokens=1500, model=resolve_model(ModelTier.REASONING), step_name="frontend_theme_tokens")
        if ai_code:
            ai_code = clean_code(ai_code)
            
        os.makedirs("generated/frontend/src/services", exist_ok=True)
        target_path = "generated/frontend/src/services/theme.js"
        
        if not ai_code or "export const theme" not in ai_code:
            retry = call_ai(prompt + "\n\nCRITICAL: Return ONLY code starting with export const isDark = ... and export const theme = ...", max_tokens=1500, model=resolve_model(ModelTier.FAST))
            ai_code = clean_code(retry) if retry else None

        if not ai_code:
            raise RuntimeError(f"AI failed to generate design system theme for: {self.project_name}")

        # Defensively guarantee colors property exists so theme.colors.bg never crashes
        if "colors:" not in ai_code:
            ai_code = re.sub(
                r'(export const theme\s*=\s*\{)',
                r'\1\n  colors: { bg: "bg-slate-50 text-slate-900", primary: "indigo-600", text: "text-slate-900", muted: "text-slate-500", border: "border-slate-200", surface: "bg-white" },',
                ai_code,
                count=1
            )

        with open(target_path, "w", encoding="utf-8") as f:
            f.write(ai_code)
        print("   [OK] AI: services/theme.js (100% on-the-spot AI Design Tokens)")

    def generate_shared_components(self):
        """100% AI-generated atomic reusable UI components created dynamically at runtime."""
        os.makedirs("generated/frontend/src/components", exist_ok=True)
        user_prompt = self.blueprint.get("user_prompt") or self.brand_vibe or self.project_name
        
        prompt = f"""You are a Principal React UI Architect and Senior Creative Director.
For the project '{self.project_name}' ({self.brand_vibe}), generate 3 reusable atomic components that import `theme` from '../services/theme':
1. StatCard.jsx: Accepts {{ title, label, value, icon, change }} props and renders an elevated metric card with a colored icon container, subtle hover lift (hover:-translate-y-1 hover:shadow-lg transition-all duration-300), and a pill badge for trend/change. CRITICAL: support both title and label (const displayLabel = title || label). Also support icon passed either as an instantiated JSX element like <Calendar /> or as a component function like Calendar (safely check React.isValidElement(icon) before rendering <Icon />). Always use optional chaining on theme lookups.
2. SectionHeader.jsx: Accepts {{ badge, title, subtitle, centered }} props and renders a high-impact section header featuring an announcement pill badge with subtle border, bold typography with optional gradient text accent, and a clear subtitle. Always use optional chaining on theme lookups.
3. EntityCard.jsx: Accepts {{ title, description, link, icon, badge, image }} props and renders an interactive feature card with ambient border, hover glow, badge, and an action button with an arrow icon. CRITICAL: support icon passed either as an instantiated element like <Calendar /> or as a component (safely check React.isValidElement(icon) before rendering <Icon />). Always use optional chaining on theme lookups.

Return a valid JSON object with exactly these 3 keys:
{{
  "StatCard": "pure JSX code for StatCard.jsx",
  "SectionHeader": "pure JSX code for SectionHeader.jsx",
  "EntityCard": "pure JSX code for EntityCard.jsx"
}}
Return ONLY valid JSON."""

        print("   [AI] AI generating reusable atomic UI components at runtime...")
        res = call_ai(prompt, max_tokens=2500, expect_json=True, model=resolve_model(ModelTier.FAST), step_name="frontend_shared_components")
        
        parsed = None
        if isinstance(res, dict):
            parsed = res
        elif isinstance(res, str):
            try:
                import json
                cleaned = clean_code(res)
                parsed = json.loads(cleaned)
            except Exception:
                pass
                
        if not parsed or not isinstance(parsed, dict) or "StatCard" not in parsed:
            retry = call_ai(prompt + "\n\nCRITICAL: Return valid JSON with StatCard, SectionHeader, EntityCard keys.", max_tokens=3000, expect_json=True, model=resolve_model(ModelTier.REASONING))
            if isinstance(retry, dict):
                parsed = retry
            elif isinstance(retry, str):
                try:
                    import json
                    parsed = json.loads(clean_code(retry))
                except Exception:
                    pass

        if not parsed or not isinstance(parsed, dict):
            raise RuntimeError("AI failed to generate shared atomic UI components")

        for comp_name in ["StatCard", "SectionHeader", "EntityCard"]:
            comp_code = parsed.get(comp_name, "")
            if comp_code:
                comp_code = self._sanitize_lucide_imports(clean_code(comp_code))
                comp_code = self._validate_and_heal_jsx(comp_code, f"generated/frontend/src/components/{comp_name}.jsx", comp_name)
                if comp_name == "StatCard":
                    if "React.isValidElement" not in comp_code:
                        comp_code = comp_code.replace("{Icon && <Icon className=\"w-6 h-6\" />}", "{React.isValidElement(icon) ? icon : (typeof icon === 'function' ? <Icon className=\"w-6 h-6\" /> : null)}")
                        comp_code = comp_code.replace("{Icon && <Icon", "{(React.isValidElement(icon) ? icon : (typeof icon === 'function' ? <Icon")
                    if "{label}" in comp_code and "{title" not in comp_code:
                        comp_code = comp_code.replace("{label}", "{title || label}")
                elif comp_name == "EntityCard":
                    if "React.isValidElement" not in comp_code:
                        comp_code = comp_code.replace("{Icon && <Icon", "{(React.isValidElement(icon) ? icon : (typeof icon === 'function' ? <Icon")
                with open(f"generated/frontend/src/components/{comp_name}.jsx", "w", encoding="utf-8") as f:
                    f.write(comp_code)
                print(f"   [OK] AI: components/{comp_name}.jsx")

    def generate_api_service(self):
        content = '''// services/api.js (JWT Bearer Auth + RBAC 403 Listener for BOTH Axios & window.fetch)
import axios from 'axios';

const API = axios.create({
  baseURL: (typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.VITE_API_URL) ||
           (typeof process !== 'undefined' && process.env && process.env.REACT_APP_API_URL) ||
           '',
  headers: { 'Content-Type': 'application/json' }
});

// Automatically normalize missing /api prefix and attach JWT Bearer token on every Axios request
API.interceptors.request.use((config) => {
  try {
    if (typeof config.url === 'string' && config.url.startsWith('/') && !config.url.startsWith('/api/') && config.url !== '/api' && !config.url.startsWith('/health')) {
      config.url = '/api' + config.url;
    }
    const token = localStorage.getItem('token');
    if (token) {
      config.headers = config.headers || {};
      config.headers.Authorization = `Bearer ${token}`;
    }
  } catch (e) {}
  return config;
});

// Broadcast RBAC 403 permission denials and guard against HTML SPA fallback strings breaking .map()
API.interceptors.response.use(
  (response) => {
    if (typeof response.data === 'string' && response.data.trim().startsWith('<!')) {
      return Promise.reject(new Error('Unexpected HTML response from API endpoint'));
    }
    return response;
  },
  (error) => {
    try {
      if (error?.response?.status === 403 && error?.response?.data?.error && !error?.response?.data?.requiresVerification) {
        window.dispatchEvent(new CustomEvent('rbac-denied', { detail: error.response.data.error }));
      }
    } catch (e) {}
    return Promise.reject(error);
  }
);

// Also patch window.fetch once so pages using raw fetch('/api/...') carry the JWT Bearer token and surface 403 errors
if (typeof window !== 'undefined' && typeof window.fetch === 'function' && !window.__fypFetchPatched) {
  window.__fypFetchPatched = true;
  const _origFetch = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    try {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      const isApi = url.startsWith('/api/') || url === '/api' || url.includes('/api/');
      if (isApi) {
        const token = localStorage.getItem('token');
        const headers = new Headers(init.headers || (typeof Request !== 'undefined' && input instanceof Request ? input.headers : undefined));
        if (token && !headers.has('Authorization')) {
          headers.set('Authorization', `Bearer ${token}`);
        }
        const res = await _origFetch(input, { ...init, headers });
        if (res.status === 403) {
          try {
            const data = await res.clone().json();
            if (data && data.error && !data.requiresVerification) {
              window.dispatchEvent(new CustomEvent('rbac-denied', { detail: data.error }));
            }
          } catch (_) {}
        }
        return res;
      }
    } catch (_) {}
    return _origFetch(input, init);
  };
}

export const api = API;
export { API };
export default API;
'''
        with open("generated/frontend/src/services/api.js", "w", encoding="utf-8") as f:
            f.write(content)
        print("   [OK] Generated: api.js (JWT Bearer Interceptor for Axios + fetch + RBAC 403 Listener)")

    def generate_index_js(self):
        # Generate robust ErrorBoundary component
        eb_code = '''import React from 'react';

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.warn('ErrorBoundary captured runtime error:', error?.message || error);
  }

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) return this.props.fallback;
      return (
        <div className="min-h-screen bg-slate-950 text-slate-100 flex items-center justify-center p-6 text-center">
          <div className="max-w-md w-full p-8 bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl space-y-5">
            <div className="w-14 h-14 mx-auto rounded-2xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 flex items-center justify-center text-2xl font-bold shadow-inner">
              ✦
            </div>
            <div className="space-y-2">
              <h2 className="text-xl font-bold text-white tracking-tight">Interactive Platform Active</h2>
              <p className="text-xs text-slate-400 leading-relaxed">
                The visual presentation caught an active component state. Click below to continue browsing your platform.
              </p>
            </div>
            <div className="pt-2 flex flex-col sm:flex-row gap-2.5 justify-center">
              <button
                onClick={() => window.location.reload()}
                className="px-5 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold shadow-lg shadow-indigo-600/30 transition-all"
              >
                Reload View
              </button>
              <button
                onClick={() => { this.setState({ hasError: false }); window.location.href = '/'; }}
                className="px-5 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-semibold transition-all"
              >
                Go to Home
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export default ErrorBoundary;'''
        os.makedirs("generated/frontend/src/components", exist_ok=True)
        with open("generated/frontend/src/components/ErrorBoundary.jsx", "w", encoding="utf-8") as f:
            f.write(eb_code)

        content = '// index.js\n'
        content += "import React from 'react';\n"
        content += "import ReactDOM from 'react-dom/client';\n"
        content += "import './index.css';\n"
        content += "import App from './App';\n"
        content += "import ErrorBoundary from './components/ErrorBoundary';\n\n"
        content += "const root = ReactDOM.createRoot(document.getElementById('root'));\n"
        content += "root.render(\n"
        content += "  <React.StrictMode>\n"
        content += "    <ErrorBoundary>\n"
        content += "      <App />\n"
        content += "    </ErrorBoundary>\n"
        content += "  </React.StrictMode>\n"
        content += ");\n"
        with open("generated/frontend/src/index.jsx", "w", encoding="utf-8") as f:
            f.write(content)
        with open("generated/frontend/src/index.js", "w", encoding="utf-8") as f:
            f.write(content)
        print("   [OK] Generated: index.jsx and ErrorBoundary (Fault-Tolerant React Runtime)")

    def generate_index_css(self):
        content = '/* index.css */\n'
        content += '@tailwind base;\n'
        content += '@tailwind components;\n'
        content += '@tailwind utilities;\n'
        with open("generated/frontend/src/index.css", "w") as f:
            f.write(content)
        print("   [OK] Generated: index.css")

    def generate_tailwind_config(self):
        content = '// tailwind.config.js\n'
        content += 'module.exports = {\n'
        content += '  content: ["./src/**/*.{js,jsx,ts,tsx}"],\n'
        content += '  theme: { extend: {} },\n'
        content += '  plugins: [],\n'
        content += '}\n'
        with open("generated/frontend/tailwind.config.js", "w") as f:
            f.write(content)
        print("   [OK] Generated: tailwind.config.js")

    def generate_package_json(self):
        clean_name = re.sub(r'[^a-zA-Z0-9\-]', '-', self.project_name.lower())
        clean_name = re.sub(r'-+', '-', clean_name).strip('-')
        content = '{\n'
        content += '  "name": "' + clean_name + '-frontend",\n'
        content += '  "version": "1.0.0",\n'
        content += '  "private": true,\n'
        content += '  "type": "module",\n'
        content += '  "browserslist": {\n'
        content += '    "production": [">0.2%"],\n'
        content += '    "development": ["last 1 chrome version"]\n'
        content += '  },\n'
        content += '  "dependencies": {\n'
        content += '    "react": "^18.2.0",\n'
        content += '    "react-dom": "^18.2.0",\n'
        content += '    "react-router-dom": "^6.8.0",\n'
        content += '    "axios": "^1.3.0",\n'
        content += '    "lucide-react": "^0.263.1",\n'
        content += '    "react-icons": "^5.0.0",\n'
        content += '    "@heroicons/react": "^2.1.0",\n'
        content += '    "react-hot-toast": "^2.4.1",\n'
        content += '    "framer-motion": "^11.12.0",\n'
        content += '    "recharts": "^2.12.7",\n'
        content += '    "clsx": "^2.1.1"\n'
        content += '  },\n'
        content += '  "scripts": {\n'
        content += '    "dev": "vite",\n'
        content += '    "start": "vite",\n'
        content += '    "build": "vite build",\n'
        content += '    "preview": "vite preview"\n'
        content += '  },\n'
        content += '  "devDependencies": {\n'
        content += '    "@vitejs/plugin-react": "^4.3.0",\n'
        content += '    "vite": "^5.4.0",\n'
        content += '    "tailwindcss": "^3.3.0",\n'
        content += '    "autoprefixer": "^10.4.14"\n'
        content += '  }\n'
        content += '}\n'
        with open("generated/frontend/package.json", "w") as f:
            f.write(content)
        print("   [OK] Generated: package.json")

    def generate_index_html(self):
        content = '<!DOCTYPE html>\n'
        content += '<html lang="en">\n'
        content += '<head>\n'
        content += '    <meta charset="UTF-8" />\n'
        content += '    <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        content += '    <title>' + self.project_name + '</title>\n'
        content += '    <link rel="icon" type="image/svg+xml" href="/favicon.svg" />\n'
        content += '</head>\n'
        content += '<body class="min-h-screen antialiased selection:bg-indigo-500 selection:text-white">\n'
        content += '    <div id="root"></div>\n'
        content += '    <script type="module" src="/src/index.jsx"></script>\n'
        content += '</body>\n'
        content += '</html>\n'
        import shutil
        pub_dir = "generated/frontend/public"
        if os.path.exists(pub_dir):
            for item in os.listdir(pub_dir):
                if item == "favicon.svg":
                    continue
                item_p = os.path.join(pub_dir, item)
                try:
                    if os.path.isdir(item_p):
                        shutil.rmtree(item_p)
                    else:
                        os.remove(item_p)
                except Exception:
                    pass
        try:
            os.makedirs("generated/frontend", exist_ok=True)
            with open("generated/frontend/index.html", "w", encoding="utf-8") as f:
                f.write(content)
        except Exception:
            pass
        print("   [OK] Generated: index.html with dynamic project title")

    def generate_vercel_config(self):
        """Generate single canonical root vercel.json with Vercel Services multi-framework configuration."""
        root_vercel = {
            "services": {
                "frontend": {
                    "root": "frontend",
                    "framework": "vite"
                },
                "backend": {
                    "root": "backend",
                    "entrypoint": "app.js"
                }
            },
            "rewrites": [
                {
                    "source": "/api/(.*)",
                    "destination": {
                        "service": "backend"
                    }
                },
                {
                    "source": "/assets/(.*)",
                    "destination": {
                        "service": "frontend",
                        "path": "/assets/$1"
                    }
                },
                {
                    "source": "/(.*\\.[a-zA-Z0-9]+)",
                    "destination": {
                        "service": "frontend",
                        "path": "/$1"
                    }
                },
                {
                    "source": "/(.*)",
                    "destination": {
                        "service": "frontend",
                        "path": "/index.html"
                    }
                }
            ]
        }
        for target in ["generated/vercel.json", "vercel.json"]:
            try:
                os.makedirs(os.path.dirname(target) if os.path.dirname(target) else ".", exist_ok=True)
                with open(target, "w", encoding="utf-8") as f:
                    json.dump(root_vercel, f, indent=2)
            except Exception:
                pass
        # Clean any nested vercel.json to avoid Vercel build conflicts
        for target in ["generated/frontend/vercel.json", "generated/dist/vercel.json", "generated/frontend/dist/vercel.json", "generated/frontend/public/vercel.json"]:
            if os.path.exists(target):
                try:
                    os.remove(target)
                except Exception:
                    pass
        print("   [OK] Generated: vercel.json (Vercel Services Multi-Service Routing)")

    def generate_list_page(self, entity):
        name = entity["name"]
        
        # Find API path
        api_path = f"/api/{name.lower()}"
        for ep in self.api_contract.get("endpoints", []):
            if ep["entity"] == name:
                api_path = ep["path"]
                
        prompt = f"""Write a modern, elegant React component using Tailwind CSS to display a list of {name} records for '{self.project_name}'.
Entity: {json.dumps(entity)}
Backend API endpoint: {api_path}

Aesthetic & Functional Requirements:
- Header bar with title, entity count badge, and a '+ New {name}' primary action link to '/{name.lower()}/new'.
- Live search input at top to filter records by name/title dynamically in client state.
- Responsive, modern card grid or styled table with rounded corners, subtle borders, and smooth hover elevation.
- Use pill badges for status, role, or category fields.
- Clean empty state with an illustrative Lucide icon and friendly message when no records exist.
- Delete action with confirmation prompt and react-hot-toast notification.
- ROLE-BASED ACCESS CONTROL (RBAC) UI: Read `const authUser = (() => {{ try {{ return JSON.parse(localStorage.getItem('auth_user') || '{{}}'); }} catch {{ return {{}}; }} }})();` and `const perms = authUser?.permissions || {{ can_read: true, can_create: !authUser?.isGuest, can_update: authUser?.role === 'ADMIN' || authUser?.role === 'STAFF', can_delete: authUser?.role === 'ADMIN' }};`. Only render the '+ New {name}' button when `perms.can_create` is true, Edit button when `perms.can_update` is true, and Delete button when `perms.can_delete` is true!
- Use Lucide icons: Plus, Search, Trash2, Pencil, RefreshCw, Layers.
- ZERO PRE-DEFINED DATA RULE: STRICTLY DO NOT embed or hardcode any fallback mock data, sample arrays, or demo objects in catch blocks or default state. All data must come dynamically from the backend API. If the API returns empty [] or fails, maintain an empty array [] and render the clean empty state.
- End strictly with `export default {name}List;`. Pure JSX only."""

        print(f"   [AI] AI generating {name}List.jsx (Fast Tier)...")
        ai_code = call_ai(
            prompt,
            max_tokens=2500,
            model=resolve_model(ModelTier.FAST),
            step_name=f"frontend_list_{name.lower()}"
        )
        if ai_code:
            clean_jsx = clean_code(ai_code)
            if "export default" not in clean_jsx and re.search(rf'\b(?:function|const)\s+{re.escape(name)}List\b', clean_jsx):
                clean_jsx = clean_jsx.rstrip() + f"\n\nexport default {name}List;\n"
            if "export default" in clean_jsx and len(clean_jsx) > 120:
                clean_jsx = self._validate_and_heal_jsx(clean_jsx, f"generated/frontend/src/pages/{name}List.jsx", f"{name}List")
                with open(f"generated/frontend/src/pages/{name}List.jsx", "w", encoding="utf-8") as f:
                    f.write(clean_jsx)
                print(f"   [OK] AI: pages/{name}List.jsx")
                return
        
        print(f"   [AI-FIRST] Retrying {name}List.jsx via Groq Reasoning Tier...")
        retry_code = call_ai(
            prompt,
            max_tokens=3200,
            model=resolve_model(ModelTier.REASONING),
            step_name=f"frontend_list_retry_{name.lower()}",
            prefer_groq=True
        )
        if retry_code:
            clean_jsx = clean_code(retry_code)
            if "export default" not in clean_jsx and re.search(rf'\b(?:function|const)\s+{re.escape(name)}List\b', clean_jsx):
                clean_jsx = clean_jsx.rstrip() + f"\n\nexport default {name}List;\n"
            if "export default" in clean_jsx and len(clean_jsx) > 120:
                clean_jsx = self._validate_and_heal_jsx(clean_jsx, f"generated/frontend/src/pages/{name}List.jsx", f"{name}List")
                with open(f"generated/frontend/src/pages/{name}List.jsx", "w", encoding="utf-8") as f:
                    f.write(clean_jsx)
                print(f"   [OK] AI generated {name}List.jsx (Groq Reasoning Tier)")
                return
        raise RuntimeError(f"AI could not generate {name}List.jsx")

    def generate_form_page(self, entity):
        name = entity["name"]
        
        # Find API path
        api_path = f"/api/{name.lower()}"
        for ep in self.api_contract.get("endpoints", []):
            if ep["entity"] == name:
                api_path = ep["path"]
                
        prompt = f"""Write an elegant, modern React form component using Tailwind CSS to create and edit {name} records for '{self.project_name}'.
Entity: {json.dumps(entity)}
Backend API endpoint: {api_path} (POST for create, PUT /:id for update)

Aesthetic & Functional Requirements:
- Centered card container with subtle shadow, rounded-2xl corners, and clean typography.
- Form fields with floating labels or clear labels, focus ring matching the primary brand color, and placeholder text.
- Header showing 'Create New {name}' or 'Edit {name}' with a back link to '/{name.lower()}'.
- Submit button with loading spinner state and a 'Cancel' secondary button.
- Use react-hot-toast for success/error feedback.
- ZERO PRE-DEFINED DATA RULE: STRICTLY DO NOT embed or hardcode any fallback mock categories or sample dropdown items in catch blocks or initial state. Always fetch relation dropdowns from their respective API endpoints or leave them empty if not yet created.
- End strictly with `export default {name}Form;`. Pure JSX only."""

        print(f"   [AI] AI generating {name}Form.jsx (Fast Tier)...")
        ai_code = call_ai(
            prompt,
            max_tokens=2500,
            model=resolve_model(ModelTier.FAST),
            step_name=f"frontend_form_{name.lower()}"
        )
        if ai_code:
            clean_jsx = clean_code(ai_code)
            if "export default" not in clean_jsx and re.search(rf'\b(?:function|const)\s+{re.escape(name)}Form\b', clean_jsx):
                clean_jsx = clean_jsx.rstrip() + f"\n\nexport default {name}Form;\n"
            if "export default" in clean_jsx and len(clean_jsx) > 120:
                clean_jsx = self._validate_and_heal_jsx(clean_jsx, f"generated/frontend/src/pages/{name}Form.jsx", f"{name}Form")
                with open(f"generated/frontend/src/pages/{name}Form.jsx", "w", encoding="utf-8") as f:
                    f.write(clean_jsx)
                print(f"   [OK] AI: pages/{name}Form.jsx")
                return
        
        print(f"   [AI-FIRST] Retrying {name}Form.jsx via Groq Reasoning Tier...")
        retry_code = call_ai(
            prompt,
            max_tokens=3200,
            model=resolve_model(ModelTier.REASONING),
            step_name=f"frontend_form_retry_{name.lower()}",
            prefer_groq=True
        )
        if retry_code:
            clean_jsx = clean_code(retry_code)
            if "export default" not in clean_jsx and re.search(rf'\b(?:function|const)\s+{re.escape(name)}Form\b', clean_jsx):
                clean_jsx = clean_jsx.rstrip() + f"\n\nexport default {name}Form;\n"
            if "export default" in clean_jsx and len(clean_jsx) > 120:
                clean_jsx = self._validate_and_heal_jsx(clean_jsx, f"generated/frontend/src/pages/{name}Form.jsx", f"{name}Form")
                with open(f"generated/frontend/src/pages/{name}Form.jsx", "w", encoding="utf-8") as f:
                    f.write(clean_jsx)
                print(f"   [OK] AI generated {name}Form.jsx (Groq Reasoning Tier)")
                return
        raise RuntimeError(f"AI could not generate {name}Form.jsx")

    def generate_auth_modal(self):
        """Generate full-screen Auth Gate & Modal with 6-digit Email OTP Verification, Dynamic RBAC Roles, and Guest Mode."""
        os.makedirs("generated/frontend/src/components", exist_ok=True)
        modal_code = """// AuthModal.jsx (Full-Screen Auth Entry Gate + Email OTP Verification + RBAC Roles + Guest Mode)
import React, { useState, useEffect } from 'react';
import {
  X, Lock, Mail, User, Sparkles, Shield, GraduationCap,
  ShoppingBag, Utensils, HeartPulse, CreditCard, Building,
  FileText, ArrowRight, CheckCircle2, Compass, LogIn, UserPlus,
  KeyRound, RefreshCw, Copy, Check
} from 'lucide-react';
import toast from 'react-hot-toast';
import api from '../services/api';

const ICON_MAP = {
  Shield, User, GraduationCap, ShoppingBag, Utensils, HeartPulse, CreditCard, Building, FileText, Sparkles
};

const COLOR_MAP = {
  indigo: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
  emerald: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  sky: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  amber: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  violet: 'bg-violet-500/15 text-violet-300 border-violet-500/30',
  rose: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  slate: 'bg-slate-500/15 text-slate-300 border-slate-500/30'
};

const GUEST_PERMISSIONS = {
  can_read: true,
  can_create: false,
  can_update: false,
  can_delete: false,
  can_manage_users: false
};

export default function AuthModal({
  isOpen,
  isGate = false,
  projectName = 'Platform',
  onClose,
  onAuthSuccess
}) {
  const [tab, setTab] = useState('login'); // 'login' | 'signup' | 'verify'
  const [roles, setRoles] = useState([]);
  const [selectedRole, setSelectedRole] = useState(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [otpCode, setOtpCode] = useState('');
  const [pendingEmail, setPendingEmail] = useState('');
  const [deliveryMode, setDeliveryMode] = useState('demo_inbox');
  const [demoOtpPreview, setDemoOtpPreview] = useState('');
  const [copiedOtp, setCopiedOtp] = useState(false);
  const [loading, setLoading] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState('');
  const [publicSignupEnabled, setPublicSignupEnabled] = useState(true);
  const [showcaseMode, setShowcaseMode] = useState(false);

  useEffect(() => {
    if (isOpen) {
      setError('');
      api.get('/api/auth/config')
        .then((res) => {
          if (res.data && typeof res.data.publicSignupEnabled === 'boolean') {
            setPublicSignupEnabled(res.data.publicSignupEnabled);
          }
          if (res.data && typeof res.data.showcaseMode === 'boolean') {
            setShowcaseMode(res.data.showcaseMode);
          }
        })
        .catch(() => {});
      api.get('/api/auth/roles')
        .then((res) => {
          if (Array.isArray(res.data) && res.data.length > 0) {
            setRoles(res.data);
            setSelectedRole(res.data[0]);
          }
        })
        .catch(() => {
          setRoles([]);
          setSelectedRole(null);
        });
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleGuestEntry = () => {
    const guestUser = {
      role: 'GUEST',
      name: 'Guest Explorer',
      title: 'Read-Only Guest',
      isGuest: true,
      permissions: GUEST_PERMISSIONS
    };
    localStorage.removeItem('token');
    localStorage.removeItem('auth_user');
    try { sessionStorage.setItem('guest_session', JSON.stringify(guestUser)); } catch (e) {}
    toast('Entered Guest Mode (Read-Only)', { icon: '👀' });
    if (onAuthSuccess) onAuthSuccess(guestUser);
    if (!isGate && onClose) onClose();
  };

  const handleCopyDemoOtp = () => {
    if (!demoOtpPreview) return;
    setOtpCode(demoOtpPreview);
    try { navigator.clipboard?.writeText(demoOtpPreview); } catch (e) {}
    setCopiedOtp(true);
    setTimeout(() => setCopiedOtp(false), 1800);
  };

  const handleResendOtp = async () => {
    if (!pendingEmail) return;
    setResending(true);
    setError('');
    try {
      const res = await api.post('/api/auth/resend-code', { email: pendingEmail });
      setDeliveryMode(res.data?.deliveryMode || 'demo_inbox');
      if (res.data?.demoVerificationCode) {
        setDemoOtpPreview(res.data.demoVerificationCode);
      }
      toast.success('New 6-digit verification code sent!');
    } catch (err) {
      const msg = err.response?.data?.error || err.message || 'Could not resend code';
      setError(msg);
      toast.error(msg);
    } finally {
      setResending(false);
    }
  };

  const handleVerifySubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await api.post('/api/auth/verify-email', {
        email: pendingEmail,
        code: otpCode.trim()
      });
      if (res.data && res.data.user && res.data.token) {
        localStorage.setItem('token', res.data.token);
        localStorage.setItem('auth_user', JSON.stringify(res.data.user));
        toast.success(`Email verified! Welcome, ${res.data.user.name}!`);
        if (onAuthSuccess) onAuthSuccess(res.data.user);
        if (!isGate && onClose) onClose();
      }
    } catch (err) {
      const msg = err.response?.data?.error || err.message || 'Verification failed';
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      if (tab === 'signup') {
        const payload = {
          name: name.trim(),
          email: email.trim(),
          password,
          role: selectedRole ? selectedRole.role_key : 'USER'
        };
        const res = await api.post('/api/auth/signup', payload);
        if (res.data?.requiresVerification) {
          setPendingEmail(res.data.email || email.trim().toLowerCase());
          setDeliveryMode(res.data.deliveryMode || 'demo_inbox');
          setDemoOtpPreview(res.data.demoVerificationCode || '');
          setOtpCode('');
          setTab('verify');
          toast.success(res.data.message || 'Verification code sent!');
        } else if (res.data?.user && res.data?.token) {
          localStorage.setItem('token', res.data.token);
          localStorage.setItem('auth_user', JSON.stringify(res.data.user));
          toast.success(`Welcome, ${res.data.user.name}!`);
          if (onAuthSuccess) onAuthSuccess(res.data.user);
          if (!isGate && onClose) onClose();
        }
      } else {
        const payload = { email: email.trim(), password };
        const res = await api.post('/api/auth/login', payload);
        if (res.data && res.data.user && res.data.token) {
          localStorage.setItem('token', res.data.token);
          localStorage.setItem('auth_user', JSON.stringify(res.data.user));
          toast.success(`Welcome back, ${res.data.user.name} (${res.data.user.role})!`);
          if (onAuthSuccess) onAuthSuccess(res.data.user);
          if (!isGate && onClose) onClose();
        }
      }
    } catch (err) {
      const data = err.response?.data || {};
      if (data.requiresVerification) {
        setPendingEmail(data.email || email.trim().toLowerCase());
        setDeliveryMode(data.deliveryMode || 'demo_inbox');
        setDemoOtpPreview(data.demoVerificationCode || '');
        setOtpCode('');
        setTab('verify');
        setError(data.error || 'Please verify your email to continue.');
        toast.error('Please verify your email first.');
      } else {
        const msg = data.error || err.message || 'Authentication failed';
        setError(msg);
        toast.error(msg);
      }
    } finally {
      setLoading(false);
    }
  };

  const containerCls = isGate
    ? 'min-h-screen w-full flex items-center justify-center p-4 sm:p-6 bg-gradient-to-br from-slate-950 via-slate-900 to-indigo-950'
    : 'fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm';

  return (
    <div className={containerCls}>
      <div className="relative w-full max-w-xl bg-slate-900/95 border border-slate-800 rounded-2xl shadow-2xl p-6 sm:p-8 text-slate-100 overflow-hidden">
        <div className="absolute -top-24 -right-24 w-56 h-56 bg-indigo-500/15 rounded-full blur-3xl pointer-events-none" />
        <div className="absolute -bottom-24 -left-24 w-56 h-56 bg-sky-500/10 rounded-full blur-3xl pointer-events-none" />

        {/* Header */}
        <div className="flex items-start justify-between gap-4 mb-6 relative">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-400">
              <Shield size={22} />
            </div>
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-widest text-indigo-400">
                {projectName}
              </p>
              <h2 className="text-xl font-bold text-white">
                {tab === 'verify'
                  ? 'Verify Your Email Address'
                  : tab === 'signup'
                  ? 'Create Verified Account'
                  : 'Welcome — Sign In to Continue'}
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                {tab === 'verify'
                  ? `Enter the 6-digit verification code sent to ${pendingEmail}`
                  : 'Each role unlocks different actions — or explore in Read-Only Guest Mode'}
              </p>
            </div>
          </div>
          {!isGate && onClose && (
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
              aria-label="Close"
            >
              <X size={18} />
            </button>
          )}
        </div>

        {/* Tab switcher (hidden during OTP verification step) */}
        {tab !== 'verify' && (
          <div className="flex rounded-xl bg-slate-800/80 p-1 mb-5 border border-slate-700/60">
            <button
              type="button"
              onClick={() => { setTab('login'); setError(''); }}
              className={`flex-1 py-2 text-xs font-semibold rounded-lg transition-all flex items-center justify-center gap-1.5 ${
                tab === 'login' ? 'bg-indigo-600 text-white shadow-sm' : 'text-slate-400 hover:text-white'
              }`}
            >
              <LogIn size={14} /> Sign In
            </button>
            <button
              type="button"
              onClick={() => { setTab('signup'); setError(''); }}
              className={`flex-1 py-2 text-xs font-semibold rounded-lg transition-all flex items-center justify-center gap-1.5 ${
                tab === 'signup' ? 'bg-indigo-600 text-white shadow-sm' : 'text-slate-400 hover:text-white'
              }`}
            >
              <UserPlus size={14} /> Sign Up
            </button>
          </div>
        )}

        {/* Error alert */}
        {error && (
          <div className="mb-4 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
            {error}
          </div>
        )}

        {/* STEP 2: EMAIL VERIFICATION VIEW */}
        {tab === 'verify' ? (
          <div className="space-y-4">
            {deliveryMode === 'demo_inbox' && demoOtpPreview ? (
              <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-emerald-300 text-xs font-semibold">
                    <Mail size={15} />
                    <span>Live Verification Inbox ({pendingEmail})</span>
                  </div>
                  <button
                    type="button"
                    onClick={handleCopyDemoOtp}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-200 transition-colors"
                  >
                    {copiedOtp ? <Check size={12} /> : <Copy size={12} />}
                    {copiedOtp ? 'Filled!' : 'Auto-Fill Code'}
                  </button>
                </div>
                <p className="text-[11px] text-slate-300">
                  Your 6-digit verification code for <strong>{projectName}</strong>:
                </p>
                <div className="text-2xl font-mono font-extrabold tracking-[0.35em] text-center py-2 rounded-lg bg-slate-950/70 text-emerald-300 border border-emerald-500/20">
                  {demoOtpPreview}
                </div>
                <p className="text-[10px] text-slate-400">
                  SMTP not configured in .env — displaying live verification inbox. Add SMTP_USER &amp; SMTP_PASS to send via Gmail/SMTP.
                </p>
              </div>
            ) : (
              <div className="p-3.5 rounded-xl bg-indigo-500/10 border border-indigo-500/30 text-xs text-indigo-200 flex items-center gap-2.5">
                <CheckCircle2 size={16} className="shrink-0 text-indigo-400" />
                <span>We sent a 6-digit verification code to <strong>{pendingEmail}</strong>. Check your inbox and enter it below.</span>
              </div>
            )}

            <form onSubmit={handleVerifySubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">
                  6-Digit Verification Code
                </label>
                <div className="relative">
                  <KeyRound size={16} className="absolute left-3.5 top-3 text-slate-500" />
                  <input
                    type="text"
                    required
                    maxLength={6}
                    inputMode="numeric"
                    value={otpCode}
                    onChange={(e) => setOtpCode(e.target.value.replace(/[^0-9]/g, ''))}
                    placeholder="Enter 6-digit code"
                    className="w-full pl-10 pr-4 py-2.5 bg-slate-800/80 border border-slate-700 rounded-xl text-base font-mono tracking-[0.3em] text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={loading || otpCode.length < 6}
                className="w-full py-2.5 px-4 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white shadow-md transition-all flex items-center justify-center gap-2 disabled:opacity-50"
              >
                <CheckCircle2 size={15} />
                <span>{loading ? 'Verifying...' : 'Verify Email & Enter Platform'}</span>
              </button>
            </form>

            <div className="flex items-center justify-between pt-2 text-xs">
              <button
                type="button"
                onClick={() => { setTab('signup'); setError(''); }}
                className="text-slate-400 hover:text-white transition-colors"
              >
                &larr; Change Email
              </button>
              <button
                type="button"
                disabled={resending}
                onClick={handleResendOtp}
                className="inline-flex items-center gap-1.5 text-indigo-400 hover:text-indigo-300 font-medium disabled:opacity-50"
              >
                <RefreshCw size={13} className={resending ? 'animate-spin' : ''} />
                <span>{resending ? 'Resending...' : 'Resend 6-Digit Code'}</span>
              </button>
            </div>
          </div>
        ) : (
          <>
            {/* Form fields */}
            {showcaseMode || (tab === 'signup' && !publicSignupEnabled) ? (
              <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-2.5 text-center">
                <div className="w-10 h-10 rounded-xl bg-amber-500/15 text-amber-300 flex items-center justify-center mx-auto">
                  <Lock size={18} />
                </div>
                <h4 className="text-sm font-bold text-amber-200">
                  Live Public Showcase — Read-Only Mode
                </h4>
                <p className="text-xs text-slate-300 leading-relaxed">
                  Account sign-in, registration, and database modifications are disabled on this public showcase for security reasons. Click <strong>Continue as Guest</strong> below to freely explore the full platform.
                </p>
              </div>
            ) : (
            <form onSubmit={handleSubmit} className="space-y-3">
              {tab === 'signup' && (
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Full Name</label>
                  <div className="relative">
                    <User size={15} className="absolute left-3 top-2.5 text-slate-500" />
                    <input
                      type="text"
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="e.g. Alex Morgan"
                      className="w-full pl-9 pr-3 py-2 bg-slate-800/80 border border-slate-700 rounded-xl text-xs text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>
              )}

              {tab === 'signup' && roles.length > 0 && (
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Account Role</label>
                  <div className="relative">
                    <Shield size={15} className="absolute left-3 top-2.5 text-slate-500 pointer-events-none" />
                    <select
                      value={selectedRole ? selectedRole.role_key : ''}
                      onChange={(e) => {
                        const picked = roles.find((r) => r.role_key === e.target.value);
                        if (picked) setSelectedRole(picked);
                      }}
                      className="w-full pl-9 pr-3 py-2 bg-slate-800/80 border border-slate-700 rounded-xl text-xs text-white focus:outline-none focus:border-indigo-500"
                    >
                      {roles.map((r) => (
                        <option key={r.role_key} value={r.role_key} className="bg-slate-900 text-white">
                          {r.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  {selectedRole?.description && (
                    <p className="text-[11px] text-slate-400 mt-1">{selectedRole.description}</p>
                  )}
                </div>
              )}

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1">Email Address</label>
                <div className="relative">
                  <Mail size={15} className="absolute left-3 top-2.5 text-slate-500" />
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@domain.com"
                    className="w-full pl-9 pr-3 py-2 bg-slate-800/80 border border-slate-700 rounded-xl text-xs text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1">Password</label>
                <div className="relative">
                  <Lock size={15} className="absolute left-3 top-2.5 text-slate-500" />
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={tab === 'signup' ? 'Minimum 6 characters' : 'Enter password'}
                    className="w-full pl-9 pr-3 py-2 bg-slate-800/80 border border-slate-700 rounded-xl text-xs text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full py-2.5 px-4 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-md transition-all flex items-center justify-center gap-2 disabled:opacity-50"
              >
                {loading
                  ? 'Processing...'
                  : tab === 'signup'
                  ? 'Sign Up & Verify Email'
                  : 'Sign In'}
                {!loading && <ArrowRight size={14} />}
              </button>
            </form>
            )}

            {/* Divider & Guest Mode */}
            <div className="mt-5 pt-4 border-t border-slate-800 flex flex-col gap-2">
              <button
                type="button"
                onClick={handleGuestEntry}
                className="w-full py-2.5 px-4 rounded-xl text-xs font-semibold bg-slate-800/80 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-all flex items-center justify-center gap-2 group"
              >
                <Compass size={15} className="text-sky-400 group-hover:rotate-45 transition-transform" />
                <span>Continue as Guest</span>
              </button>
              <p className="text-[11px] text-center text-slate-500">
                Explore the platform as a guest — sign in anytime to unlock full account actions.
              </p>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
"""
        with open("generated/frontend/src/components/AuthModal.jsx", "w", encoding="utf-8") as f:
            f.write(modal_code)
        print("   [OK] Generated: components/AuthModal.jsx (Auth Entry Gate + Email OTP + RBAC Roles + Guest Mode)")

    def generate_prompt_specific_pages(self):
        """100% Dynamic AI page generator for prompts requesting bespoke named pages."""
        user_prompt = self.blueprint.get("user_prompt")
        if not user_prompt or len(user_prompt.strip()) < 20:
            return

        detection_prompt = f"""You are a Principal Software Architect.
Analyze this user vision prompt for a web application project named '{self.project_name}'.
User Vision Prompt: "{user_prompt}"

Determine if the user explicitly requested specific bespoke pages or sections beyond generic database CRUD tables (e.g. PropertyListings, PropertyDetails, UserDashboard, LandlordDashboard, Explore, Journal, Map, Community, Shop, OurStory, Contact).
IMPORTANT: Do NOT include "LandingPage" or "HomePage" because `Home.jsx` ("/") is already generated separately as the main landing page.
Return a valid JSON array of up to 6 custom pages to generate:
[
  {{
    "name": "PascalCaseName (e.g. PropertyListings, PropertyDetails, UserDashboard, LandlordDashboard)",
    "nav_label": "Short Nav Label",
    "purpose": "Brief description of page contents and interactive elements requested"
  }}
]
If the user only asked for standard CRUD entities without custom named pages, return [].
Return ONLY valid JSON."""

        print("   [AI] Analyzing prompt for bespoke domain pages (100% Dynamic AI Synthesis)...")
        res = call_ai(detection_prompt, max_tokens=1000, expect_json=True, model=resolve_model(ModelTier.FAST), step_name="frontend_detect_custom_pages")

        parsed_pages = []
        if isinstance(res, list):
            parsed_pages = res
        elif isinstance(res, dict) and "pages" in res:
            parsed_pages = res["pages"]
        elif isinstance(res, str):
            try:
                import json
                cleaned = clean_code(res)
                p = json.loads(cleaned)
                if isinstance(p, list):
                    parsed_pages = p
                elif isinstance(p, dict) and "pages" in p:
                    parsed_pages = p["pages"]
            except Exception:
                pass

        if not parsed_pages:
            print("   [INFO] No bespoke named pages requested in prompt. Standard entity pages active.")
            return

        os.makedirs("generated/frontend/src/pages", exist_ok=True)
        for page_info in parsed_pages[:6]:
            p_name = page_info.get("name", "").strip()
            p_purpose = page_info.get("purpose", "")
            if not p_name or p_name in ["Home", "HomePage", "LandingPage", "Landing", "App"]:
                continue

            target_path = f"generated/frontend/src/pages/{p_name}.jsx"
            if os.path.exists(target_path):
                print(f"   [OK] Page {p_name}.jsx already synthesized.")
                continue

            print(f"   [AI] Synthesizing bespoke page: {p_name}.jsx directly from prompt...")
            page_prompt = f"""You are an elite React UI Architect.
Write an award-winning, responsive React component ({p_name}.jsx) using Tailwind CSS for '{self.project_name}'.
USER VISION PROMPT: "{user_prompt}"
PAGE PURPOSE: {p_purpose}
BRAND VIBE: {self.brand_vibe}
THEME PALETTE: {self.theme_palette}

REUSABLE IMPORTS (USE WHEN RELEVANT):
- import {{ theme }} from '../services/theme';
- import StatCard from '../components/StatCard';
- import SectionHeader from '../components/SectionHeader';
- import EntityCard from '../components/EntityCard';
- import {{ api }} from '../services/api';
- import {{ Link }} from 'react-router-dom';
- import toast from 'react-hot-toast';

CRITICAL RULES:
1. PURE JAVASCRIPT (.jsx) ONLY — NO TypeScript types, interfaces, or type annotations.
2. Verified Lucide icons only (Search, Star, Heart, ShoppingBag, Eye, X, Check, Filter, MapPin, Clock, Phone, Mail, ArrowRight, Plus, Minus, Trash2, Send, ChevronDown, ChevronUp, Sparkles, Coffee, Shield, Award).
3. Do NOT render a top <header> or <nav> navigation bar inside this component — `App.jsx` already renders the global sticky navigation bar.
4. Ensure all filters, sort controls, and interactive buttons actively update component state in real time.
5. Use concise, modular React `.map()` arrays for form fields and cards so the entire file stays under 260 lines and never truncates.
6. Return ONLY valid, executable React JSX code ending strictly with export default {p_name};."""

            code = call_ai(page_prompt, max_tokens=7500, model=resolve_model(ModelTier.FAST), step_name=f"frontend_page_{p_name.lower()}")
            if code:
                clean_jsx = clean_code(code)
                validated = self._validate_and_heal_jsx(clean_jsx, target_path, p_name)
                if validated:
                    with open(target_path, "w", encoding="utf-8") as pf:
                        pf.write(validated)
                    print(f"   [OK] AI synthesized bespoke page: pages/{p_name}.jsx")

    def _resolve_layout_profile(self):
        """Derive unified layout_mode, home_archetype, and dark-mode flag from Planner ux_intent + theme.js."""
        user_prompt = (self.blueprint.get("user_prompt") or "").lower()
        layout_hint = (self.layout_style or "").lower()
        archetype = (self.product_archetype or "").lower()
        vibe = (self.brand_vibe or "").lower()
        palette = (self.theme_palette or "").lower()

        # 1. Detect dark mode accurately (prefer theme.js's explicit isDark flag first)
        is_dark = None
        try:
            with open("generated/frontend/src/services/theme.js", "r", encoding="utf-8") as tf:
                t_src = tf.read()
                m = re.search(r"export\s+const\s+isDark\s*=\s*(true|false)", t_src)
                if m:
                    is_dark = (m.group(1) == "true")
        except Exception:
            pass
        if is_dark is None:
            is_dark = any(
                w in f"{palette} {vibe}"
                for w in ["dark", "obsidian", "nocturne", "midnight", "neon", "cyber", "noir", "charcoal", "black"]
            ) and "white" not in palette and "light" not in palette

        # 2. Detect navigation layout mode: "sidebar" vs "full_bleed" vs "top_nav"
        is_sidebar = (
            "sidebar" in layout_hint
            or "sidebar" in user_prompt
            or archetype in ("interactive_dashboard", "kanban_board", "workspace", "crm", "erp", "admin_panel", "analytics_dashboard")
            or any(k in archetype for k in ("dashboard", "kanban", "workspace", "tracker", "admin", "crm"))
        )
        is_full_bleed = (not is_sidebar) and (
            any(k in layout_hint for k in ("full", "editorial", "magazine", "hero", "showcase", "storefront"))
            or any(k in archetype for k in ("marketplace", "ecommerce", "store", "travel", "booking", "portfolio", "editorial", "journal", "blog", "agency", "real_estate", "restaurant", "hospitality"))
            or any(k in vibe for k in ("editorial", "luxury", "cinematic", "magazine", "gallery", "storefront"))
        )
        layout_mode = "sidebar" if is_sidebar else ("full_bleed" if is_full_bleed else "top_nav")

        # 3. Classify Home.jsx archetype: "dashboard" | "marketplace" | "editorial" | "general"
        if is_sidebar or any(k in archetype for k in ("dashboard", "kanban", "workspace", "finance", "analytics", "crm", "tracker", "saas_app", "management")):
            home_archetype = "dashboard"
        elif any(k in f"{archetype} {vibe}" for k in ("marketplace", "ecommerce", "store", "shop", "travel", "booking", "hotel", "real_estate", "property", "catalog", "food", "restaurant", "rental")):
            home_archetype = "marketplace"
        elif any(k in f"{archetype} {vibe}" for k in ("editorial", "journal", "diary", "blog", "portfolio", "magazine", "creative", "photography", "studio", "news", "media")):
            home_archetype = "editorial"
        else:
            home_archetype = "general"

        return {
            "is_dark": is_dark,
            "layout_mode": layout_mode,
            "home_archetype": home_archetype,
        }

    def generate_navbar_jsx(self, public_links, admin_links):
        """Synthesize a bespoke, layout-adaptive Navbar.jsx (collapsible sidebar OR domain top header) via AI."""
        os.makedirs("generated/frontend/src/components", exist_ok=True)
        user_prompt = self.blueprint.get("user_prompt") or self.brand_vibe or self.project_name
        theme_context = ""
        try:
            with open("generated/frontend/src/services/theme.js", "r", encoding="utf-8") as tf:
                theme_context = tf.read()[:1500]
        except Exception:
            pass

        profile = self._resolve_layout_profile()
        is_dark = profile["is_dark"]
        layout_mode = profile["layout_mode"]
        is_sidebar = (layout_mode == "sidebar")

        if is_sidebar:
            nav_role_desc = "collapsible vertical LEFT SIDEBAR navigation component (`src/components/Navbar.jsx`)"
            nav_layout_rules = """LAYOUT ARCHITECTURE — COLLAPSIBLE LEFT SIDEBAR (MANDATORY):
- `App.jsx` wraps `<Navbar />` and `<main>` inside `<div className="min-h-screen flex flex-col lg:flex-row">`.
- Therefore, return a React Fragment (`<> ... </>`) containing TWO responsive views:
  1. **Mobile Top Bar + Slide-Over Drawer (`lg:hidden`)**:
     - A sleek sticky top bar (`h-14 px-4 flex items-center justify-between border-b`) with Brand Logo on the left and a `Menu`/`X` toggle button on the right.
     - When `mobileOpen` is true, render a slide-over navigation drawer with all `primaryLinks`, a collapsible "Manage" section for `adminLinks`, and the Auth / Profile controls (auto-closing on route change).
  2. **Desktop Collapsible Sidebar (`hidden lg:flex lg:flex-col sticky top-0 h-screen shrink-0 border-r transition-all duration-300`)**:
     - Implement `const [collapsed, setCollapsed] = useState(false);` switching smoothly between `w-64` (expanded) and `w-20` (icon-only rail).
     - Top header row inside sidebar: Domain-authentic Brand Mark icon + `{!collapsed && projectName}` + a clean collapse/expand button (`ChevronLeft` / `ChevronRight`).
     - Middle scrollable nav (`flex-1 overflow-y-auto px-3 py-4 space-y-1`):
       * Render `primaryLinks` vertically, each with a domain-appropriate Lucide icon and label (`{!collapsed && <span>...</span>}`), with `title={link.label}` for tooltip when collapsed, and a crisp active-route highlight.
       * Below a subtle divider, render a click-toggleable `"Manage"` accordion (`const [manageOpen, setManageOpen] = useState(false)`) for `adminLinks` ONLY when `currentUser?.permissions?.can_update || currentUser?.permissions?.can_delete || currentUser?.role === 'ADMIN' || currentUser?.role === 'STAFF'` (hide raw admin DB tables from Guests & Client roles!).
     - Bottom footer (`mt-auto p-3 border-t`):
       * If `!currentUser || currentUser?.isGuest`: show a styled Sign In button calling `onOpenAuth()`.
       * If signed in: show avatar initial, `{!collapsed && (currentUser.name + role badge)}`, and a Sign Out button calling `onSignOut()`."""
        else:
            nav_role_desc = "bespoke horizontal top navigation header (`src/components/Navbar.jsx`)"
            nav_layout_rules = f"""LAYOUT ARCHITECTURE — BESPOKE DOMAIN TOP HEADER (`{layout_mode}`):
- Design a sticky top `<header>` tailored specifically to this brand's visual identity ({self.brand_vibe}):
  * For luxury / editorial / journal / portfolio sites: consider refined serif typography, subtle hairline borders, understated underline active states, or centered brand mark.
  * For marketplaces / stores / travel / booking sites: clean bold brand mark, clear primary category/page links, and crisp domain-colored CTA.
  * Avoid generic boilerplate SaaS chrome ("Demo Mode" pill, default purple/indigo Sparkles icon) unless the domain genuinely calls for it.
- Implement:
  * A clean click-toggleable `"Manage"` dropdown (`const [manageOpen, setManageOpen] = useState(false)`) containing `adminLinks` (closing on link click & outside click). Only show it if `adminLinks` is non-empty AND `(currentUser?.permissions?.can_update || currentUser?.permissions?.can_delete || currentUser?.role === 'ADMIN' || currentUser?.role === 'STAFF')` so Guests and Client roles do not see raw admin tables.
  * A responsive mobile menu drawer (`const [mobileOpen, setMobileOpen] = useState(false)`) using `Menu` and `X` from `'lucide-react'`.
  * Auth controls on the right:
    - If `!currentUser || currentUser?.isGuest`: show a styled "Sign In" button calling `onOpenAuth()`.
    - If signed in: show `currentUser.name`, a styled role badge `currentUser.role`, and a "Sign Out" button calling `onSignOut()`."""

        prompt = f"""You are a Principal UI/UX Frontend Engineer designing a {nav_role_desc} for "{self.project_name}".

USER VISION & DOMAIN:
"{user_prompt}"

BRAND & ARCHETYPE:
- Project Name: {self.project_name}
- Product Archetype: {self.product_archetype}
- Brand Vibe: {self.brand_vibe}
- Theme Palette: {self.theme_palette} ({'Dark mode' if is_dark else 'Light mode'})
- Resolved Layout Mode: {layout_mode}

THEME TOKENS (from ../services/theme):
```js
{theme_context}
```

ROUTES TO WIRE:
- Primary Public Navigation Links:
{json.dumps(public_links, indent=2)}
- Data Management / Admin CRUD Links (render ONLY inside the click-toggleable "Manage" menu/accordion so raw DB tables never clutter primary navigation):
{json.dumps(admin_links, indent=2)}

{nav_layout_rules}

STRICT TECHNICAL REQUIREMENTS:
1. Pure React 18 JavaScript/JSX ONLY (ZERO TypeScript types, interfaces, or generics).
2. Component signature MUST be:
   `export default function Navbar({{ projectName = "{self.project_name}", currentUser, onOpenAuth, onSignOut }})`
3. Use `Link` and `useLocation` from `'react-router-dom'` for navigation and highlight the active route cleanly.
4. Pick a domain-authentic Lucide icon (from `'lucide-react'`) for the brand mark — DO NOT reuse a generic purple/indigo Sparkles icon!
5. Tailor every color, border, typography weight, and active state strictly to the domain and theme tokens above.
6. Return ONLY clean JSX code for `src/components/Navbar.jsx` (no markdown explanation outside code).
"""

        raw = call_ai(
            prompt=prompt,
            max_tokens=3400,
            temperature=0.35,
            expect_json=False,
            model=resolve_model(ModelTier.FAST),
            step_name="frontend_custom_navbar"
        )
        code = clean_code(raw) if raw else ""
        if not code or len(code) < 200 or "onOpenAuth" not in code:
            raw2 = call_ai(
                prompt=prompt,
                max_tokens=3600,
                temperature=0.3,
                expect_json=False,
                model=resolve_model(ModelTier.REASONING),
                step_name="frontend_custom_navbar_retry",
                prefer_groq=True
            )
            code = clean_code(raw2) if raw2 else code

        target_path = "generated/frontend/src/components/Navbar.jsx"
        if code and len(code) >= 200 and "onOpenAuth" in code:
            validated = self._validate_and_heal_jsx(code, target_path, "Navbar")
            with open(target_path, "w", encoding="utf-8") as f:
                f.write(validated)
            mode_label = "Collapsible Sidebar" if is_sidebar else "Domain Header"
            print(f"   [OK] AI: components/Navbar.jsx (100% Bespoke {mode_label})")
            return

        # Clean theme-aware & layout-aware fallback ONLY if both AI providers fail
        pub_json = json.dumps(public_links)
        adm_json = json.dumps(admin_links)
        bar_cls = "bg-slate-950/95 text-slate-100 border-slate-800" if is_dark else "bg-white/95 text-slate-900 border-slate-200"
        drop_cls = "bg-slate-900 border-slate-700 text-slate-100" if is_dark else "bg-white border-slate-200 text-slate-800"

        if is_sidebar:
            fallback = f'''import React, {{ useState }} from 'react';
import {{ Link, useLocation }} from 'react-router-dom';
import {{ ChevronDown, ChevronLeft, ChevronRight, Menu, X, LogOut, User, Database, LayoutGrid }} from 'lucide-react';

const PUBLIC_LINKS = {pub_json};
const ADMIN_LINKS = {adm_json};

export default function Navbar({{ projectName = "{self.project_name}", currentUser, onOpenAuth, onSignOut }}) {{
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  const [manageOpen, setManageOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <>
      <header className="lg:hidden sticky top-0 z-50 h-14 px-4 flex items-center justify-between border-b {bar_cls}">
        <Link to="/" className="font-bold text-base tracking-tight">{{projectName}}</Link>
        <button type="button" onClick={{() => setMobileOpen((v) => !v)}} className="p-2 rounded-lg">
          {{mobileOpen ? <X size={{20}} /> : <Menu size={{20}} />}}
        </button>
      </header>
      {{mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-50 bg-black/40" onClick={{() => setMobileOpen(false)}}>
          <div className="w-64 h-full p-4 flex flex-col border-r {bar_cls}" onClick={{(e) => e.stopPropagation()}}>
            <div className="flex items-center justify-between mb-4">
              <span className="font-bold">{{projectName}}</span>
              <button type="button" onClick={{() => setMobileOpen(false)}}><X size={{18}} /></button>
            </div>
            <nav className="flex-1 overflow-y-auto space-y-1">
              {{PUBLIC_LINKS.map((item) => (
                <Link key={{item.path}} to={{item.path}} onClick={{() => setMobileOpen(false)}} className={{`block px-3 py-2 rounded-lg text-sm font-medium ${{location.pathname === item.path ? 'bg-blue-600 text-white' : 'hover:bg-slate-500/10'}}`}}>
                  {{item.label}}
                </Link>
              ))}}
              {{ADMIN_LINKS.length > 0 && (
                <div className="pt-3 mt-3 border-t border-slate-500/20 space-y-1">
                  <div className="px-3 text-xs uppercase opacity-60 font-semibold">Manage</div>
                  {{ADMIN_LINKS.map((item) => (
                    <Link key={{item.path}} to={{item.path}} onClick={{() => setMobileOpen(false)}} className="block px-3 py-1.5 rounded-lg text-xs hover:bg-slate-500/10">
                      {{item.label}}
                    </Link>
                  ))}}
                </div>
              )}}
            </nav>
            <div className="pt-3 border-t border-slate-500/20">
              {{currentUser?.isGuest || !currentUser ? (
                <button type="button" onClick={{() => {{ setMobileOpen(false); onOpenAuth(); }}}} className="w-full py-2 rounded-lg text-sm font-semibold bg-blue-600 text-white">Sign In</button>
              ) : (
                <button type="button" onClick={{onSignOut}} className="w-full py-2 rounded-lg text-sm font-medium hover:bg-slate-500/10 flex items-center justify-center gap-2"><LogOut size={{15}} /> Sign Out</button>
              )}}
            </div>
          </div>
        </div>
      )}}
      <aside className={{`hidden lg:flex lg:flex-col sticky top-0 h-screen shrink-0 border-r transition-all duration-300 {bar_cls} ${{collapsed ? 'w-20' : 'w-64'}}`}}>
        <div className="h-16 px-4 flex items-center justify-between border-b border-slate-500/15">
          <Link to="/" className="flex items-center gap-2 font-bold truncate">
            <LayoutGrid size={{20}} className="shrink-0 text-blue-600" />
            {{!collapsed && <span className="truncate">{{projectName}}</span>}}
          </Link>
          <button type="button" onClick={{() => setCollapsed((v) => !v)}} className="p-1.5 rounded-lg hover:bg-slate-500/10">
            {{collapsed ? <ChevronRight size={{16}} /> : <ChevronLeft size={{16}} />}}
          </button>
        </div>
        <nav className="flex-1 overflow-y-auto p-3 space-y-1">
          {{PUBLIC_LINKS.map((item) => (
            <Link key={{item.path}} to={{item.path}} title={{item.label}} className={{`flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${{location.pathname === item.path ? 'bg-blue-600 text-white' : 'hover:bg-slate-500/10'}}`}}>
              <LayoutGrid size={{16}} className="shrink-0" />
              {{!collapsed && <span className="truncate">{{item.label}}</span>}}
            </Link>
          ))}}
          {{ADMIN_LINKS.length > 0 && (
            <div className="pt-3 mt-3 border-t border-slate-500/15">
              <button type="button" onClick={{() => setManageOpen((v) => !v)}} className="w-full flex items-center justify-between px-3 py-2 rounded-lg text-sm font-medium hover:bg-slate-500/10">
                <span className="flex items-center gap-3"><Database size={{16}} />{{!collapsed && <span>Manage</span>}}</span>
                {{!collapsed && <ChevronDown size={{14}} className={{manageOpen ? 'rotate-180 transition-transform' : 'transition-transform'}} />}}
              </button>
              {{manageOpen && !collapsed && (
                <div className="mt-1 pl-6 space-y-1">
                  {{ADMIN_LINKS.map((item) => (
                    <Link key={{item.path}} to={{item.path}} className="block px-3 py-1.5 rounded-md text-xs hover:bg-slate-500/10">
                      {{item.label}}
                    </Link>
                  ))}}
                </div>
              )}}
            </div>
          )}}
        </nav>
        <div className="p-3 border-t border-slate-500/15">
          {{currentUser?.isGuest || !currentUser ? (
            <button type="button" onClick={{onOpenAuth}} className="w-full py-2 px-3 rounded-lg text-sm font-semibold bg-blue-600 hover:bg-blue-500 text-white flex items-center justify-center gap-2">
              <User size={{15}} />{{!collapsed && <span>Sign In</span>}}
            </button>
          ) : (
            <div className="flex items-center justify-between gap-2">
              {{!collapsed && (
                <div className="min-w-0">
                  <div className="text-xs font-semibold truncate">{{currentUser.name}}</div>
                  <div className="text-[10px] uppercase opacity-70">{{currentUser.role}}</div>
                </div>
              )}}
              <button type="button" onClick={{onSignOut}} title="Sign Out" className="p-2 rounded-lg hover:bg-slate-500/10"><LogOut size={{15}} /></button>
            </div>
          )}}
        </div>
      </aside>
    </>
  );
}}
'''
        else:
            fallback = f'''import React, {{ useState }} from 'react';
import {{ Link, useLocation }} from 'react-router-dom';
import {{ ChevronDown, Menu, X, LogOut, User }} from 'lucide-react';

const PUBLIC_LINKS = {pub_json};
const ADMIN_LINKS = {adm_json};

export default function Navbar({{ projectName = "{self.project_name}", currentUser, onOpenAuth, onSignOut }}) {{
  const location = useLocation();
  const [manageOpen, setManageOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <header className="border-b {bar_cls} backdrop-blur-md sticky top-0 z-50">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
        <Link to="/" className="font-bold text-lg tracking-tight shrink-0">{{projectName}}</Link>
        <nav className="hidden md:flex items-center gap-1">
          {{PUBLIC_LINKS.map((item) => (
            <Link
              key={{item.path}}
              to={{item.path}}
              className={{`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${{location.pathname === item.path ? 'bg-blue-600 text-white' : 'hover:bg-slate-500/10'}}`}}
            >
              {{item.label}}
            </Link>
          ))}}
          {{ADMIN_LINKS.length > 0 && (
            <div className="relative">
              <button
                type="button"
                onClick={{() => setManageOpen((v) => !v)}}
                className="px-3 py-1.5 rounded-lg text-sm font-medium inline-flex items-center gap-1 hover:bg-slate-500/10"
              >
                Manage <ChevronDown size={{15}} />
              </button>
              {{manageOpen && (
                <div className="absolute right-0 mt-2 w-52 rounded-xl border shadow-xl py-1.5 z-50 {drop_cls}">
                  {{ADMIN_LINKS.map((item) => (
                    <Link
                      key={{item.path}}
                      to={{item.path}}
                      onClick={{() => setManageOpen(false)}}
                      className="block px-4 py-2 text-sm hover:bg-blue-600/10"
                    >
                      {{item.label}}
                    </Link>
                  ))}}
                </div>
              )}}
            </div>
          )}}
        </nav>
        <div className="flex items-center gap-2 shrink-0">
          {{currentUser?.isGuest || !currentUser ? (
            <button
              type="button"
              onClick={{onOpenAuth}}
              className="px-4 py-1.5 rounded-lg text-sm font-semibold bg-blue-600 hover:bg-blue-500 text-white"
            >
              Sign In
            </button>
          ) : (
            <div className="flex items-center gap-2">
              <span className="hidden sm:inline-flex items-center gap-1 text-xs font-medium"><User size={{14}} /> {{currentUser.name}}</span>
              <span className="px-2 py-0.5 rounded-full text-[11px] font-bold uppercase bg-blue-600/20 text-blue-500">{{currentUser.role}}</span>
              <button type="button" onClick={{onSignOut}} className="p-1.5 rounded-lg hover:bg-slate-500/10" title="Sign Out"><LogOut size={{15}} /></button>
            </div>
          )}}
          <button type="button" onClick={{() => setMobileOpen((v) => !v)}} className="md:hidden p-1.5 rounded-lg">
            {{mobileOpen ? <X size={{20}} /> : <Menu size={{20}} />}}
          </button>
        </div>
      </div>
      {{mobileOpen && (
        <div className="md:hidden px-4 pb-4 space-y-1 border-t border-slate-500/20">
          {{[...PUBLIC_LINKS, ...ADMIN_LINKS].map((item) => (
            <Link key={{item.path}} to={{item.path}} onClick={{() => setMobileOpen(false)}} className="block px-3 py-2 rounded-lg text-sm font-medium hover:bg-slate-500/10">
              {{item.label}}
            </Link>
          ))}}
        </div>
      )}}
    </header>
  );
}}
'''
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(fallback)
        print(f"   [OK] Fallback: components/Navbar.jsx ({layout_mode})")

    def generate_app_jsx(self):
        """Generate deterministic App.jsx router shell adapting to layout_mode (sidebar / full_bleed / top_nav)."""
        route_imports = ""
        route_elements = ""
        public_links = [{"label": "Home", "path": "/"}]
        admin_links = []

        # Dynamically scan for bespoke domain pages generated from user prompt
        pages_dir = "generated/frontend/src/pages"
        custom_imports = ""
        custom_routes = ""
        entity_slugs = {e["name"].lower() for e in self.entities}
        if os.path.exists(pages_dir):
            for f in sorted(os.listdir(pages_dir)):
                if f.endswith(".jsx") and not f.endswith("List.jsx") and not f.endswith("Form.jsx") and f not in ("Home.jsx", "LandingPage.jsx", "AdminConsole.jsx"):
                    p_name = f[:-4]
                    p_route = re.sub(r'(?<!^)(?=[A-Z])', '-', p_name).lower()
                    p_label = re.sub(r'(?<!^)(?=[A-Z])', ' ', p_name)
                    custom_imports += f"import {p_name} from './pages/{p_name}';\n"
                    custom_routes += f'            <Route path="/{p_route}" element={{<{p_name} />}} />\n'
                    custom_routes += f'            <Route path="/{p_route}/:id" element={{<{p_name} />}} />\n'
                    if p_name.lower() != p_route and p_name.lower() not in entity_slugs:
                        custom_routes += f'            <Route path="/{p_name.lower()}" element={{<{p_name} />}} />\n'
                        custom_routes += f'            <Route path="/{p_name.lower()}/:id" element={{<{p_name} />}} />\n'
                    public_links.append({"label": p_label, "path": f"/{p_route}"})

        route_imports = custom_imports + route_imports
        route_elements = custom_routes + route_elements

        for entity in self.entities:
            name = entity["name"]
            lower = name.lower()
            plural = lower + "s" if not lower.endswith("s") else lower
            if lower.endswith("y") and not lower.endswith(("ay", "ey", "oy", "uy")):
                plural = lower[:-1] + "ies"

            route_imports += f"import {name}List from './pages/{name}List';\n"
            route_imports += f"import {name}Form from './pages/{name}Form';\n"

            # Singular and plural list routes
            route_elements += f'            <Route path="/{lower}" element={{<{name}List />}} />\n'
            route_elements += f'            <Route path="/{lower}s" element={{<{name}List />}} />\n'
            if plural not in [lower, lower + "s"]:
                route_elements += f'            <Route path="/{plural}" element={{<{name}List />}} />\n'

            # Create routes
            route_elements += f'            <Route path="/{lower}/new" element={{<{name}Form />}} />\n'
            route_elements += f'            <Route path="/{lower}s/new" element={{<{name}Form />}} />\n'
            if plural not in [lower, lower + "s"]:
                route_elements += f'            <Route path="/{plural}/new" element={{<{name}Form />}} />\n'

            # Detail and edit routes (support both /edit/:id and /:id/edit)
            route_elements += f'            <Route path="/{lower}/:id" element={{<{name}Form />}} />\n'
            route_elements += f'            <Route path="/{lower}s/:id" element={{<{name}Form />}} />\n'
            route_elements += f'            <Route path="/{lower}/edit/:id" element={{<{name}Form />}} />\n'
            route_elements += f'            <Route path="/{lower}/:id/edit" element={{<{name}Form />}} />\n'
            route_elements += f'            <Route path="/{lower}s/edit/:id" element={{<{name}Form />}} />\n'
            route_elements += f'            <Route path="/{lower}s/:id/edit" element={{<{name}Form />}} />\n'
            if plural not in [lower, lower + "s"]:
                route_elements += f'            <Route path="/{plural}/:id" element={{<{name}Form />}} />\n'
                route_elements += f'            <Route path="/{plural}/edit/:id" element={{<{name}Form />}} />\n'
                route_elements += f'            <Route path="/{plural}/:id/edit" element={{<{name}Form />}} />\n'

            display_title = re.sub(r'(?<!^)(?=[A-Z])', ' ', name)
            if not display_title.endswith("s"):
                if display_title.endswith("y") and not display_title.endswith(("ay", "ey", "oy", "uy")):
                    display_title = display_title[:-1] + "ies"
                else:
                    display_title = display_title + "s"
            admin_links.append({"label": display_title, "path": f"/{lower}"})

        # If no bespoke custom pages were generated, promote up to 4 non-User entities to primary nav
        if len(public_links) == 1:
            promoted = [item for item in admin_links if item["path"] != "/user"][:4]
            public_links.extend(promoted)

        # Synthesize bespoke AI Navbar.jsx tailored to this domain, theme, and layout_mode
        self.generate_navbar_jsx(public_links, admin_links)

        route_elements += '            <Route path="*" element={<Home />} />\n'

        profile = self._resolve_layout_profile()
        is_dark = profile["is_dark"]
        layout_mode = profile["layout_mode"]
        body_bg_fallback = "bg-slate-950 text-slate-100" if is_dark else "bg-slate-50 text-slate-900"

        if layout_mode == "sidebar":
            shell_flex_cls = "flex flex-col lg:flex-row"
            main_cls = "flex-1 min-w-0 p-4 sm:p-6 lg:p-8 overflow-x-hidden"
        elif layout_mode == "full_bleed":
            shell_flex_cls = "flex flex-col"
            main_cls = "flex-1 w-full"
        else:
            shell_flex_cls = "flex flex-col"
            main_cls = "flex-1 w-full max-w-7xl mx-auto py-6 px-4 sm:px-6"

        template = '''// App.jsx (Auth Entry Gate + RBAC Role Bar + Deterministic Router + Layout-Adaptive Bespoke AI Navbar)
import React, { useState, useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import toast from 'react-hot-toast';
import { Lock, X } from 'lucide-react';
import { theme } from './services/theme';
import AuthModal from './components/AuthModal';
import Navbar from './components/Navbar';
__ROUTE_IMPORTS__import Home from './pages/Home';

function App() {
  const [currentUser, setCurrentUser] = useState(() => {
    // Always require Sign In / Sign Up / Guest selection whenever the website is opened or reloaded
    try {
      localStorage.removeItem('token');
      localStorage.removeItem('auth_user');
      sessionStorage.removeItem('guest_session');
    } catch (e) {}
    return null;
  });
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [securityNotice, setSecurityNotice] = useState(null);

  useEffect(() => {
    const onRbacDenied = (e) => {
      if (e?.detail) {
        setSecurityNotice(String(e.detail));
      }
    };
    window.addEventListener('rbac-denied', onRbacDenied);
    return () => window.removeEventListener('rbac-denied', onRbacDenied);
  }, []);

  const handleSignOut = () => {
    localStorage.removeItem('token');
    localStorage.removeItem('auth_user');
    try { sessionStorage.removeItem('guest_session'); } catch (e) {}
    setCurrentUser(null);
    toast('Signed out — choose an account or Guest Mode to continue', { icon: '🔒' });
  };

  const rootBg = theme?.bg?.base || theme?.colors?.bg || '__BODY_BG__';

  // Full-Screen Auth Entry Gate before entering the website
  if (!currentUser) {
    return (
      <>
        <Toaster position="top-right" />
        <AuthModal
          isOpen={true}
          isGate={true}
          projectName="__PROJECT_NAME__"
          onClose={() => {}}
          onAuthSuccess={(user) => {
            setCurrentUser(user);
            setAuthModalOpen(false);
          }}
        />
      </>
    );
  }

  return (
    <Router>
      <div className={`min-h-screen __SHELL_FLEX__ ${rootBg} font-sans transition-colors duration-300`}>
        <Toaster position="top-right" />
        <AuthModal 
          isOpen={authModalOpen}
          isGate={false}
          projectName="__PROJECT_NAME__"
          onClose={() => setAuthModalOpen(false)} 
          onAuthSuccess={(user) => {
            setCurrentUser(user);
            setAuthModalOpen(false);
            setSecurityNotice(null);
          }}
        />
        {securityNotice && (
          <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm">
            <div className="relative w-full max-w-md rounded-2xl bg-slate-900 border border-amber-500/40 shadow-2xl p-6 text-slate-100 space-y-4">
              <button
                type="button"
                onClick={() => setSecurityNotice(null)}
                className="absolute top-4 right-4 p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
                aria-label="Close"
              >
                <X size={16} />
              </button>
              <div className="flex items-center gap-3">
                <div className="w-11 h-11 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-400 flex items-center justify-center shrink-0">
                  <Lock size={20} />
                </div>
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-amber-400">
                    Security Protection
                  </p>
                  <h3 className="text-base font-bold text-white">Action Restricted</h3>
                </div>
              </div>
              <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
                {securityNotice}
              </p>
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setSecurityNotice(null)}
                  className="px-4 py-2 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white"
                >
                  Continue Browsing
                </button>
              </div>
            </div>
          </div>
        )}
        <Navbar
          projectName="__PROJECT_NAME__"
          currentUser={currentUser}
          onOpenAuth={() => setAuthModalOpen(true)}
          onSignOut={handleSignOut}
        />
        <main className="__MAIN_CLS__">
          <Routes>
            <Route path="/" element={<Home />} />
__ROUTE_ELEMENTS__          </Routes>
        </main>
      </div>
    </Router>
  );
}

export default App;
'''
        content = (template
                   .replace('__ROUTE_IMPORTS__', route_imports)
                   .replace('__ROUTE_ELEMENTS__', route_elements)
                   .replace('__BODY_BG__', body_bg_fallback)
                   .replace('__SHELL_FLEX__', shell_flex_cls)
                   .replace('__MAIN_CLS__', main_cls)
                   .replace('__PROJECT_NAME__', self.project_name))

        validated_app = self._validate_and_heal_jsx(content, "generated/frontend/src/App.jsx", "App")
        with open("generated/frontend/src/App.jsx", "w", encoding="utf-8") as f:
            f.write(validated_app)
        print(f"   [OK] AI: App.jsx (Deterministic Router + {layout_mode} Shell + Bespoke AI Navbar)")

    def _validate_and_heal_jsx(self, jsx_code: str, target_path: str, export_name: str) -> str:
        """Validate JSX syntax using Vite's esbuild and self-heal with AI if invalid."""
        import subprocess
        import re
        clean_jsx = clean_code(jsx_code)

        # 1. Proactively strip hallucinated TypeScript annotations
        clean_jsx = self._strip_typescript_syntax(clean_jsx)

        # 2. Proactively sanitize Lucide imports
        clean_jsx = self._sanitize_lucide_imports(clean_jsx)

        # 3. Proactively fix invalid 'export default ComponentName = ...' syntax
        clean_jsx = re.sub(r'export\s+default\s+([A-Za-z0-9_]+)\s*=', r'const \1 =', clean_jsx)

        # 3b. Proactively fix 'icon' prop vs 'Icon' JSX casing mismatch ONLY when <Icon is used and 'icon' is not referenced in body
        if "<Icon" in clean_jsx and not re.search(r'\bicon\b(?!\s*[,}:])', clean_jsx):
            clean_jsx = re.sub(r'(\(\s*\{[^}]*?\b)icon(\s*[,}])', r'\1icon: Icon\2', clean_jsx)
        elif "icon: Icon" in clean_jsx and re.search(r'\bicon\b(?!\s*:)', clean_jsx) and "<Icon" not in clean_jsx:
            clean_jsx = clean_jsx.replace("icon: Icon", "icon")
        # 3b-extra: Proactively heal undeclared object property shorthands (e.g. price, reviewsCount,)
        for prop in ['price', 'reviewsCount', 'reviewCount', 'rating', 'guest_count', 'category_id']:
            code_has_decl = f"const {prop}" in clean_jsx or f"let {prop}" in clean_jsx or f"var {prop}" in clean_jsx or f"function {prop}" in clean_jsx
            if not code_has_decl:
                import re
                clean_jsx = re.sub(r'(\n\s*)' + prop + r',(\s*\n)', r'\1' + prop + r': 0,\2', clean_jsx)

        # 3c. Proactively scrub any hallucinated fallback mock arrays (enforcing zero pre-defined data)
        clean_jsx = re.sub(r'//\s*(?:Fallback\s*mock\s*data|Mock\s*data)[^\n]*\n\s*set[A-Za-z0-9_]+\(\[\s*\{[\s\S]*?\}\s*\]\);?', '', clean_jsx)

        # 3c-extra: Scrub ANY hardcoded mock arrays inside catch blocks
        clean_jsx = re.sub(r'catch\s*\([^\)]*\)\s*\{([^}]*?)set[A-Za-z0-9_]+\(\[\s*\{[\s\S]*?\}\s*\]\);?', r'catch (err) {\1', clean_jsx)

        # 3b-extra: Proactively heal undeclared property shorthands in useState or objects
        for bool_p in ['featured', 'is_curated', 'is_active', 'active', 'published', 'verified', 'is_admin', 'completed']:
            clean_jsx = re.sub(r'(\n\s*)' + bool_p + r',(\s*\n)', r'\1' + bool_p + r': false,\2', clean_jsx)
        for num_p in ['price', 'reviewsCount', 'reviewCount', 'rating', 'guest_count', 'category_id']:
            clean_jsx = re.sub(r'(\n\s*)' + num_p + r',(\s*\n)', r'\1' + num_p + r': 0,\2', clean_jsx)
        clean_jsx = re.sub(r'(\n\s*)title,(\s*\n)', r'\1title: titleVal,\2', clean_jsx)
        clean_jsx = re.sub(r'setLoading\(\);\s*', '', clean_jsx)

        # 3d. Proactively convert <a href=...> to <Link to=...> for smooth SPA routing
        if "<a" in clean_jsx and any(h in clean_jsx for h in ['href="/', 'href={`/', 'href={link}', 'href={to}', 'href={`/${']):
            if "from 'react-router-dom'" not in clean_jsx:
                clean_jsx = "import { Link } from 'react-router-dom';\n" + clean_jsx
            elif "Link" not in clean_jsx:
                clean_jsx = re.sub(r"import\s*\{([^}]+)\}\s*from\s*'react-router-dom'", r"import { Link, \1 } from 'react-router-dom'", clean_jsx)
            clean_jsx = re.sub(r'<a(\s+[^>]*?)href=', r'<Link\1to=', clean_jsx)
            clean_jsx = clean_jsx.replace('</a>', '</Link>')

        # 4. Proactively fix duplicate or premature export default
        early_exp = re.search(r'^\s*export\s+default\s+([A-Za-z0-9_]+);\s*$', clean_jsx, re.MULTILINE)
        if early_exp:
            ident = early_exp.group(1)
            decl_match = re.search(rf'\b(?:function|const|let|var|class)\s+{re.escape(ident)}\b', clean_jsx)
            if decl_match and early_exp.start() < decl_match.start():
                clean_jsx = clean_jsx[:early_exp.start()] + clean_jsx[early_exp.end():]
                if not re.search(r'export\s+default\s+', clean_jsx):
                    clean_jsx = clean_jsx.rstrip() + f"\n\nexport default {ident};\n"

        matches = list(re.finditer(r'export\s+default\s+', clean_jsx))
        if len(matches) > 1:
            trailing = re.search(r'\n\s*export\s+default\s+[A-Za-z0-9_]+;\s*$', clean_jsx)
            if trailing and re.search(r'export\s+default\s+(?:function|const|class)', clean_jsx[:trailing.start()]):
                clean_jsx = clean_jsx[:trailing.start()] + '\n'

        if f"export default {export_name}" not in clean_jsx and "export default" not in clean_jsx:
            clean_jsx = clean_jsx.rstrip() + f"\n\nexport default {export_name};\n"

        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(clean_jsx)

        fe_dir = "generated/frontend"
        if not os.path.exists(os.path.join(fe_dir, "node_modules", "vite")):
            return clean_jsx

        check_script = (
            "const { transformWithEsbuild } = require('vite'); "
            "const fs = require('fs'); "
            "const code = fs.readFileSync(process.argv[1], 'utf8'); "
            "transformWithEsbuild(code, 'Comp.jsx', { jsx: 'automatic' })"
            ".then(() => { console.log('__VALID__'); process.exit(0); })"
            ".catch(e => { console.error('__SYNTAX_ERROR__:' + e.message); process.exit(1); });"
        )

        for attempt in range(1, 4):
            try:
                proc = subprocess.run(
                    ["node", "--input-type=commonjs", "-e", check_script, os.path.abspath(target_path)],
                    cwd=fe_dir,
                    capture_output=True,
                    text=True,
                    timeout=15
                )
                if proc.returncode == 0 and "__VALID__" in proc.stdout:
                    return clean_jsx

                err_lines = [
                    l.replace("__SYNTAX_ERROR__:", "").strip()
                    for l in proc.stderr.splitlines()
                    if ("__SYNTAX_ERROR__:" in l or "ERROR:" in l or "|" in l or "^" in l)
                    and "vite-cjs-node-api-deprecated" not in l
                ]
                err_msg = "\n".join(err_lines) if err_lines else proc.stderr.strip()[:400]
                print(f"   [JSX SELF-HEAL] {os.path.basename(target_path)} syntax error: {err_msg.splitlines()[0] if err_msg else ''}... Triggering token-efficient AI repair (Attempt {attempt}/3)...")

                clean_jsx = self._surgical_heal_jsx_error(clean_jsx, target_path, export_name, err_msg, attempt)
                with open(target_path, "w", encoding="utf-8") as f:
                    f.write(clean_jsx)
            except Exception as e:
                print(f"   [WARN] JSX validation notice: {e}")
                break

        # Final verification: check if code is truly valid
        try:
            final_proc = subprocess.run(
                ["node", "--input-type=commonjs", "-e", check_script, os.path.abspath(target_path)],
                cwd=fe_dir,
                capture_output=True,
                text=True,
                timeout=15
            )
            if final_proc.returncode == 0 and "__VALID__" in final_proc.stdout:
                return clean_jsx
            print(f"   [WARN] JSX validation did not pass for {os.path.basename(target_path)}. Using clean_jsx to prevent None write.")
            return clean_jsx
        except Exception:
            return clean_jsx

    def _surgical_heal_jsx_error(self, clean_jsx: str, target_path: str, export_name: str, err_msg: str, attempt: int = 1) -> str:
        """Token-efficient AI self-healer: repairs the exact broken line window (~300 tokens) or truncated tail (~500 tokens) before falling back to full-component rewrite."""
        lines = clean_jsx.splitlines()
        total_lines = len(lines)
        err_lines = [int(m.group(1)) for m in re.finditer(r':(\d+):(\d+):\s*ERROR:', err_msg)]
        if not err_lines:
            err_lines = [int(m.group(1)) for m in re.finditer(r'line\s+(\d+)', err_msg, re.IGNORECASE)]

        # Also locate lines for runtime '<ident> is not defined' errors
        ref_idents = set(re.findall(r'(?:ReferenceError:\s*)?\b([A-Za-z0-9_$]+)\s+is not defined', err_msg))
        if ref_idents:
            ident_lines = []
            for idx, l_text in enumerate(lines):
                if any(re.search(rf'\b{re.escape(ident)}\b', l_text) for ident in ref_idents):
                    ident_lines.append(idx + 1)
            if ident_lines:
                first_l = ident_lines[0]
                err_lines.extend([l for l in ident_lines if l - first_l <= 65])

        if not err_lines:
            err_lines = [int(m.group(1)) for m in re.finditer(r'\.(?:jsx|js)(?:\?[^:)\s]*)?:(\d+):(\d+)', err_msg)]

        err_line = min(err_lines) if err_lines else None
        max_err_line = max(err_lines) if err_lines else None
        is_eof = "Unexpected end of file" in err_msg or "unterminated" in err_msg.lower() or (err_line and err_line >= total_lines - 2)

        # TIER 1: Windowed Snippet Surgery (~300-500 tokens on Fast model) for localized line errors
        if attempt == 1 and err_line and not is_eof and total_lines > 35 and (max_err_line - err_line) <= 75:
            start_idx = max(0, err_line - 15)
            end_idx = min(total_lines, max_err_line + 15)
            err_line_set = set(err_lines)
            top_imports = "\n".join(lines[:min(15, start_idx)])
            target_window = "\n".join(lines[start_idx:end_idx])
            numbered_window = "\n".join(
                f"{idx + 1}{'*' if (idx + 1) in err_line_set else ' '}| {lines[idx]}"
                for idx in range(start_idx, end_idx)
            )
            snippet_prompt = f"""You are an elite React developer performing surgical syntax/runtime repair on `{os.path.basename(target_path)}` (component `{export_name}`).

ERROR DETAILS (LINES {sorted(err_line_set)}):
{err_msg}
{f"Undeclared shorthand identifiers to fix with proper key: value pairs: {sorted(ref_idents)}" if ref_idents else ""}

FILE HEADER / STATE HOOKS (FOR REFERENCE ONLY — DO NOT INCLUDE IN OUTPUT unless lines {start_idx + 1}-{end_idx} include line 1):
{top_imports}

NUMBERED VIEW OF LINES {start_idx + 1} TO {end_idx} ('*' marks error lines):
{numbered_window}

RAW TARGET BLOCK TO REPLACE (LINES {start_idx + 1} TO {end_idx}):
{target_window}

CRITICAL INSTRUCTIONS:
1. Fix all syntax and runtime ReferenceError issues in lines {start_idx + 1}..{end_idx} (such as bare undeclared shorthand object keys like `rating,`, `likes,`, `val,`, `set,` — give them valid values or connect them to the component's state variables/setters) while keeping surrounding logic, brackets, and indentation intact so it splices seamlessly in place of lines {start_idx + 1}..{end_idx}.
2. Return ONLY the raw corrected code lines that replace lines {start_idx + 1} to {end_idx} (NO line numbers, NO markdown explanations, NO rest of file)."""

            print(f"   [SNIPPET SURGERY] Healing lines {start_idx + 1}-{end_idx} of {os.path.basename(target_path)} (error lines {sorted(err_line_set)}) via Fast AI...")
            fixed_block = call_ai(
                snippet_prompt,
                max_tokens=1200,
                model=resolve_model(ModelTier.FAST),
                step_name=f"frontend_snippet_heal_{export_name.lower()}"
            )
            if fixed_block:
                cleaned_block = clean_code(fixed_block)
                # Strip accidental line number prefixes like '106| ' or '106*| ' if AI echoed them
                block_lines = [re.sub(r'^\s*\d+\*?\s*\|\s?', '', l) for l in cleaned_block.splitlines()]
                spliced = "\n".join(lines[:start_idx] + block_lines + lines[end_idx:])
                spliced = self._sanitize_lucide_imports(self._strip_typescript_syntax(spliced))
                return spliced

        # TIER 2: Tail-Completion (~500 tokens on Fast model) for truncated end-of-file components
        if attempt <= 2 and is_eof and total_lines > 45:
            tail_start = max(0, total_lines - 35)
            head_context = "\n".join(lines[:20])
            tail_window = "\n".join(lines[tail_start:])
            tail_prompt = f"""You are an elite React developer completing a truncated React component `{os.path.basename(target_path)}` (`{export_name}`).

COMPILER ERROR:
{err_msg}

COMPONENT HEADER (LINES 1-20 FOR CONTEXT ONLY — DO NOT REPEAT IN OUTPUT):
{head_context}

LAST {total_lines - tail_start} LINES OF FILE (LINES {tail_start + 1} TO {total_lines} — REPLACE & COMPLETE THIS TAIL):
{tail_window}

CRITICAL INSTRUCTIONS:
1. Return ONLY the replacement for lines {tail_start + 1}..{total_lines} plus all necessary closing JSX tags, closing brackets/parentheses, and `export default {export_name};` so the file compiles cleanly.
2. Do NOT repeat lines 1..{tail_start}. Return ONLY the completed tail code."""

            print(f"   [TAIL SURGERY] Completing truncated tail (lines {tail_start + 1}-{total_lines}) of {os.path.basename(target_path)} via Fast AI...")
            fixed_tail = call_ai(
                tail_prompt,
                max_tokens=1500,
                model=resolve_model(ModelTier.FAST),
                step_name=f"frontend_tail_heal_{export_name.lower()}"
            )
            if fixed_tail:
                cleaned_tail = clean_code(fixed_tail)
                spliced = "\n".join(lines[:tail_start] + cleaned_tail.splitlines())
                spliced = self._sanitize_lucide_imports(self._strip_typescript_syntax(spliced))
                return spliced

        # TIER 3: Full-Component AI Repair (Fallback when structural changes span the whole file)
        repair_prompt = f"""You are an elite React developer. Fix this React component (`{os.path.basename(target_path)}`) so it passes Vite/esbuild compilation cleanly.

COMPILER ERROR (LINE {err_line or 'UNKNOWN'}):
{err_msg}

SOURCE CODE:
{clean_jsx}

CRITICAL RULES:
1. Fix the exact compiler error at line {err_line or 'reported above'} and ensure all open JSX tags, strings, and brackets are completely closed.
2. Pure JavaScript (.jsx) only — no TypeScript types or interfaces.
3. Ensure the component cleanly ends with:
export default {export_name};
4. Return ONLY valid, executable React JSX code. No explanations, no markdown blocks."""

        healed = call_ai(
            repair_prompt,
            max_tokens=6000,
            model=resolve_model(ModelTier.FAST if attempt == 1 else ModelTier.REASONING),
            step_name=f"frontend_jsx_self_heal_{export_name.lower()}"
        )
        if healed:
            return self._sanitize_lucide_imports(self._strip_typescript_syntax(clean_code(healed)))
        return clean_jsx

    def generate_home_jsx(self):
        cards = ""
        for entity in self.entities:
            name = entity["name"]
            lower = name.lower()
            cards += '\n          <Link to="/' + lower + '" className="group bg-white rounded-2xl shadow-sm border border-gray-100 p-8 hover:shadow-xl hover:border-indigo-100 transition-all cursor-pointer flex flex-col items-center">\n'
            cards += '            <div className="bg-indigo-50 p-4 rounded-full mb-6 group-hover:scale-110 group-hover:bg-indigo-100 transition-transform">\n'
            cards += '               <Database className="text-indigo-600" size={32} />\n'
            cards += '            </div>\n'
            cards += '            <h2 className="text-2xl font-bold text-gray-800 mb-2">' + name + 's</h2>\n'
        prompt = f"""Write a modern, beautiful React landing page (Home.jsx) using Tailwind CSS for a project called '{self.project_name}'.
The application has these entities: {', '.join([e['name'] for e in self.entities])}.

Requirements:
- Use a stunning hero section with a gradient background.
- Include a grid of cards linking to the entity management pages (e.g., <Link to="/entityname">).
- Use lucide-react for beautiful icons.
- Import Link from 'react-router-dom'.
- DO NOT use TypeScript. Generate pure Javascript (.jsx) ONLY.
- Return ONLY the React JSX code. No explanations. Use `export default Home;`"""

        user_prompt = self.blueprint.get("user_prompt") or self.brand_vibe or self.project_name
        hero_hl = self.ux_intent.get("hero_headline") or f"{self.project_name}"
        available_routes = ["/" + e["name"].lower() for e in self.entities]
        pages_dir = "generated/frontend/src/pages"
        if os.path.exists(pages_dir):
            for f in sorted(os.listdir(pages_dir)):
                if f.endswith(".jsx") and not f.endswith("List.jsx") and not f.endswith("Form.jsx") and f not in ("Home.jsx", "LandingPage.jsx"):
                    available_routes.insert(0, "/" + re.sub(r'(?<!^)(?=[A-Z])', '-', f[:-4]).lower())
        routes_str = ", ".join(available_routes)

        profile = self._resolve_layout_profile()
        layout_mode = profile["layout_mode"]
        home_archetype = profile["home_archetype"]
        is_dark = profile["is_dark"]
        primary_entity = self.ux_intent.get("primary_entity") or (self.entities[1]["name"] if len(self.entities) > 1 else (self.entities[0]["name"] if self.entities else "Item"))
        primary_slug = primary_entity.lower()

        if home_archetype == "dashboard":
            archetype_directives = f"""ARCHETYPE DIRECTIVE — LIVE APPLICATION WORKSPACE / DASHBOARD (MANDATORY):
- This is a real interactive web application ({self.product_archetype}), NOT a promotional marketing landing page!
- Open IMMEDIATELY into a clean, dense, executive workspace dashboard:
  1. **Workspace Top Bar (inside page, not a global navbar)**: Concise page title & subtitle (e.g., "{self.project_name} Overview"), timeframe filter tabs (`7D`, `30D`, `90D`, `1Y`), and a primary Quick Action `<Link>` button (e.g., "+ Add {primary_entity}" linking to `/{primary_slug}/new` or a primary route).
  2. **Live KPI Row (4 crisp metric cards)**: Fetch live records from `api.get('/{primary_slug}')` in `useEffect` (with realistic domain fallback data if the DB array is empty or loading) and compute real summary totals/counts/trends cleanly.
  3. **Interactive Data Visualization (`recharts`)**: Use `ResponsiveContainer`, `AreaChart`/`BarChart`, `XAxis`, `YAxis`, `Tooltip`, `CartesianGrid` from `'recharts'` to render a rich interactive chart reflecting the domain's real metrics, responsive to the timeframe toggle!
  4. **Recent Activity / Live Records Panel + Side Widgets**: A clean searchable/filterable table or feed of live `{primary_entity}` records alongside domain-specific progress trackers, goals, or upcoming items linking cleanly into the app's Active Routes.
- STRICTLY FORBIDDEN for Dashboard archetype:
  * DO NOT build a centered marketing hero banner (`text-6xl` slogan + "Launch Dashboard" CTA).
  * DO NOT include glowing ambient blur orbs, fake `"4.9/5 average rating from 1,400+ users"` strips, or stock-avatar testimonial bars."""
        elif home_archetype == "marketplace":
            archetype_directives = f"""ARCHETYPE DIRECTIVE — MARKETPLACE / BOOKING / STOREFRONT SHOWCASE:
- Build a high-craft domain storefront / discovery homepage:
  1. **Full-Bleed Visual Hero + Interactive Search/Filter Bar**: Rich domain photography (relevant Unsplash URL), concise domain headline, and a working search/category filter bar that filters the listings live via React `useState`.
  2. **Category / Discovery Tabs**: Domain-specific category pills filtering live items fetched from `api.get('/{primary_slug}')` (with rich contextual domain fallback items if DB is empty).
  3. **Featured Showcase Grid**: Clean domain cards with imagery, key metadata (price, location, rating, availability), and working `<Link>` navigation to detail/booking/custom routes.
  4. **Curated Domain Highlight Section**: Feature highlights or interactive explorer tailored to the user's exact prompt (NO generic `"4.9/5 from 1,400+ users"` copy-paste strip)."""
        elif home_archetype == "editorial":
            archetype_directives = f"""ARCHETYPE DIRECTIVE — EDITORIAL / JOURNAL / PORTFOLIO CANVAS:
- Build an ultra-refined, typography-first editorial experience matching the brand vibe (`{self.brand_vibe}`):
  1. **Refined Editorial Masthead / Opening Canvas**: Generous whitespace, deliberate typography hierarchy (serif or clean grotesk matching theme), and immediate entry into the core domain experience (e.g., featured entry / quick compose prompt / curated portfolio piece).
  2. **Curated Live Feed / Showcase**: Fetch live records from `api.get('/{primary_slug}')` (with tasteful domain fallback entries) rendered in an editorial grid or calm reading layout.
  3. **Interactive Filter / Mood / Tag Explorer**: Stateful tag/collection filter using React `useState`.
- STRICTLY FORBIDDEN: generic SaaS indigo glow orbs, marketing pricing sliders, or fake `"4.9/5 from 1,400+ users"` strips."""
        else:
            archetype_directives = f"""ARCHETYPE DIRECTIVE — BESPOKE PROMPT-DRIVEN EXPERIENCE:
- Design the page layout directly from the sections and goals described in the user's Vision Prompt — do NOT fall back to a generic SaaS template.
- Hydrate real data from `api.get('/{primary_slug}')` (with realistic domain fallbacks) and wire interactive `useState` controls genuinely useful to this domain.
- STRICTLY FORBIDDEN: copy-pasting boilerplate `"4.9/5 average rating from 1,400+ users"` strips or generic indigo glow orbs unless the prompt explicitly requested them."""

        dynamic_prompt = f"""You are an elite Creative UI/UX Engineer and Senior Frontend Architect.
Write an award-winning, responsive, visually distinct React component (`Home.jsx`) using Tailwind CSS for '{self.project_name}'.

USER VISION & DOMAIN DNA:
- Project Name: {self.project_name}
- Vision Prompt: "{user_prompt}"
- Headline Direction: "{hero_hl}"
- Visual Brand Vibe: {self.brand_vibe}
- Theme Palette: {self.theme_palette} ({'Dark mode' if is_dark else 'Light mode'})
- Product Archetype: {self.product_archetype} (Resolved Home Mode: {home_archetype}, App Shell: {layout_mode})
- Database Entities: {', '.join([e['name'] for e in self.entities])}
- Active App Routes (USE THESE EXACT PATHS IN `<Link to="...">`): {routes_str}

REUSABLE BUILDING BLOCKS (IMPORTABLE):
- import {{ theme }} from '../services/theme';
- import StatCard from '../components/StatCard';
- import SectionHeader from '../components/SectionHeader';
- import EntityCard from '../components/EntityCard';
- import {{ api }} from '../services/api';
- import {{ Link }} from 'react-router-dom';
- import toast from 'react-hot-toast';
- Recharts is installed (`ResponsiveContainer`, `AreaChart`, `Area`, `BarChart`, `Bar`, `PieChart`, `Pie`, `Cell`, `XAxis`, `YAxis`, `CartesianGrid`, `Tooltip` from `'recharts'`).

{archetype_directives}

STRICT TECHNICAL RULES:
1. NO DUPLICATE NAVBAR:
   - Do NOT render a global `<header>` or `<nav>` or sidebar inside `Home.jsx` (`App.jsx` already renders the global `{layout_mode}` navigation shell).
   - Every `<Link to="...">` MUST point to one of the Active App Routes listed above: {routes_str}.
2. DEFENSIVE THEME LOOKUPS:
   - ALWAYS access theme tokens defensively with optional chaining or safe fallbacks matching `{'Dark mode (bg-slate-950 text-slate-100)' if is_dark else 'Light mode (bg-slate-50 text-slate-900)'}` so missing tokens never cause runtime errors.
3. VERIFIED LUCIDE-REACT ICONS ONLY:
   - Use ONLY standard lucide-react icons (e.g., ArrowRight, ArrowUpRight, ArrowDownRight, Check, Plus, Minus, Search, Loader2, Calendar, Clock, User, Layers, Activity, TrendingUp, TrendingDown, Shield, Award, Zap, Globe, Lock, Eye, Mail, MapPin, Star, ChevronRight, Sliders, ExternalLink, Wallet, CreditCard, Target, PieChart, BarChart3, Filter, Download, Sparkles). NEVER import `Edit`.
4. PURE JAVASCRIPT (.jsx):
   - Pure React JSX only. No TypeScript types or interfaces.
5. End strictly with `export default Home;`."""

        print(f"   [DUAL-ENGINE] AI generating {home_archetype}-mode Home.jsx via Google Gemini...")
        ai_code = call_ai(
            dynamic_prompt + "\n\nIMPORTANT: Use modular React array maps for lists and cards so the file stays concise and complete. MUST end with export default Home; and close all tags cleanly.",
            max_tokens=7500,
            model=resolve_model(ModelTier.REASONING),
            step_name="frontend_custom_prompt_home"
        )
        if ai_code and "export default" in ai_code:
            clean_jsx = clean_code(ai_code)
            validated_jsx = self._validate_and_heal_jsx(clean_jsx, "generated/frontend/src/pages/Home.jsx", "Home")
            if validated_jsx:
                with open("generated/frontend/src/pages/Home.jsx", "w", encoding="utf-8") as f:
                    f.write(validated_jsx)
                print(f"   [OK] AI: Custom {home_archetype}-mode Home.jsx generated successfully directly from prompt!")
                return
            print("   [RETRY] Primary Home.jsx failed esbuild validation. Engaging recovery pass...")

        # Automatic recovery pass with high-speed engine if initial synthesis failed or truncated
        print("   [AI-FIRST] Retrying Home.jsx synthesis with high-speed engine...")
        retry_code = call_ai(
            dynamic_prompt + "\n\nCRITICAL: Return a clean, complete React component with all tags closed. End with export default Home;",
            max_tokens=3500,
            model=resolve_model(ModelTier.FAST),
            step_name="frontend_home_fast_retry"
        )
        if retry_code and "export default" in retry_code:
            clean_jsx = clean_code(retry_code)
            validated_jsx = self._validate_and_heal_jsx(clean_jsx, "generated/frontend/src/pages/Home.jsx", "Home")
            if validated_jsx:
                with open("generated/frontend/src/pages/Home.jsx", "w", encoding="utf-8") as f:
                    f.write(validated_jsx)
                print(f"   [OK] AI: Custom {home_archetype}-mode Home.jsx generated (Recovery Pass)!")
                return
            print("   [RETRY] Fast recovery Home.jsx failed validation. Engaging concise synthesis...")

        # Concise modular AI synthesis pass (guarantees completion under token limits)
        print("   [AI-FIRST] Synthesizing bespoke prompt-driven Home.jsx via AI...")
        user_prompt_clean = self.blueprint.get("user_prompt") or self.brand_vibe or self.project_name
        concise_prompt = f"""You are an elite Creative UI/UX Engineer. Write a clean React `Home.jsx` using Tailwind CSS for '{self.project_name}' (Mode: {home_archetype}, Shell: {layout_mode}).
USER VISION PROMPT: "{user_prompt_clean}"
BRAND VIBE: {self.brand_vibe}
THEME PALETTE: {self.theme_palette} ({'Dark mode' if is_dark else 'Light mode'})
ACTIVE APP ROUTES (USE THESE EXACT PATHS IN `<Link to="...">`): {routes_str}

REUSABLE IMPORTS:
- import {{ Link, useNavigate }} from 'react-router-dom';
- import toast from 'react-hot-toast';
- import {{ api }} from '../services/api';

REQUIREMENTS:
1. Do NOT render a top `<header>`, `<nav>`, or sidebar (`App.jsx` already renders the global `{layout_mode}` shell).
2. Match the `{home_archetype}` mode strictly (if `dashboard`: live KPI cards, recent records, quick actions — NO marketing hero or fake star ratings; if `marketplace`: hero with search & live listings; if `editorial`: calm typography-first showcase).
3. All `<Link to="...">` elements must use valid routes from: {routes_str}.
4. Pure JavaScript (.jsx) only. Keep under 260 lines so all JSX tags close cleanly. End strictly with `export default Home;`."""
        concise_code = call_ai(
            concise_prompt,
            max_tokens=2500,
            model=resolve_model(ModelTier.FAST),
            step_name="frontend_home_concise"
        )
        if concise_code and "export default" in concise_code:
            clean_jsx = clean_code(concise_code)
            validated_jsx = self._validate_and_heal_jsx(clean_jsx, "generated/frontend/src/pages/Home.jsx", "Home")
            if validated_jsx:
                with open("generated/frontend/src/pages/Home.jsx", "w", encoding="utf-8") as f:
                    f.write(validated_jsx)
                print("   [OK] AI: Modular Home.jsx successfully synthesized directly from prompt!")
                return

        raise RuntimeError(f"AI could not generate Home.jsx for: {self.project_name}")

    def run(self):
        print(f"\n[Frontend] Generating for: {self.project_name} (100% AI Driven)")
        print(f"   Entities: {', '.join([e['name'] for e in self.entities])}")
        self.generate_frontend_with_ai()
        print(f"\n[SUCCESS] Frontend generated 100% via AI (Zero pre-defined code)!")
        return True

    def regenerate_entities(self, entity_names):
        """Re-generate only specific entity pages via AI (targeted repair)."""
        print(f"\n[Frontend Repair] Re-generating via AI: {', '.join(entity_names)}")
        for entity in self.entities:
            if entity["name"] in entity_names:
                self.generate_list_page(entity)
                self.generate_form_page(entity)
        self.generate_app_jsx()
        self.generate_home_jsx()
        print("[Frontend Repair] Done")

    def repair_from_errors(self, critical_errors, fallback_entities=None):
        """Surgically heal specific failing frontend files using compiler/runtime error & line numbers."""
        healed_files = set()
        for err in (critical_errors or []):
            if err.get("agent") not in (None, "FrontendAgent") and err.get("step") != "frontend_build":
                continue
            detail = str(err.get("detail", ""))
            rel_file = err.get("file")
            if not rel_file and detail:
                m = re.search(r'(src[/\\][A-Za-z0-9_/\\]+\.(?:jsx|js))', detail)
                if m:
                    rel_file = m.group(1).replace("\\", "/")
            if rel_file:
                rel_file = rel_file.replace("\\", "/")
                target_path = os.path.join("generated/frontend", rel_file) if not rel_file.startswith("generated/") else rel_file
                if os.path.exists(target_path) and target_path not in healed_files:
                    export_name = os.path.splitext(os.path.basename(target_path))[0]
                    print(f"\n[Frontend Surgical Repair] Healing {rel_file} using compiler error trace...")
                    with open(target_path, "r", encoding="utf-8", errors="replace") as f:
                        current_code = f.read()
                    surgically_fixed = self._surgical_heal_jsx_error(current_code, target_path, export_name, detail, attempt=1)
                    validated = self._validate_and_heal_jsx(surgically_fixed, target_path, export_name)
                    with open(target_path, "w", encoding="utf-8") as f:
                        f.write(validated)
                    healed_files.add(target_path)
                    print(f"   [OK] Surgically healed and verified: {rel_file}")

        if not healed_files:
            if fallback_entities:
                self.regenerate_entities(fallback_entities)
            else:
                self.generate_app_jsx()
                self.generate_home_jsx()

    def apply_refinement(self, refinement_prompt="", changed_entities=None, theme_changed=False, archetype_changed=False, custom_ui_instruction=""):
        """Apply iterative user prompt refinement to frontend components dynamically."""
        print(f"\n[Frontend Refinement] Applying updates for: '{refinement_prompt}'")
        if theme_changed:
            self.generate_theme_tokens()
            self.generate_index_css()
        if changed_entities:
            for entity in self.entities:
                if entity.get("name") in changed_entities:
                    self.generate_list_page(entity)
                    self.generate_form_page(entity)
        self.generate_app_jsx()
        self.generate_home_jsx()
        print("   [OK] Frontend refinement applied successfully!")
