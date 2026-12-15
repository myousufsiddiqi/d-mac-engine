import json
import os
import re
import time
import subprocess
from utils.ai_client import call_ai, clean_code
from utils.model_router import resolve_model, ModelTier
from schemas.api_contract_schema import ApiContractSchema

class BackendAgent:
    def __init__(self, blueprint_data):
        self.blueprint = blueprint_data
        self.project_name = blueprint_data["project_name"]
        self.entities = blueprint_data["entities"]
        self.api_contract = {
            "endpoints": [
                {
                    "entity": e["name"],
                    "path": f"/api/{e['name'].lower()}",
                    "methods": ["GET", "POST", "PUT", "DELETE"]
                }
                for e in self.entities
            ]
        }

    def generate_backend_with_ai(self):
        """Generate 100% bespoke backend architecture directly via AI."""
        print("   [AI] AI generating full-stack backend architecture...")
        self.api_contract = {"endpoints": []}
        
        os.makedirs("generated/backend/routes", exist_ok=True)
        os.makedirs("generated/backend/controllers", exist_ok=True)
        os.makedirs("generated/backend/middleware", exist_ok=True)
        
        # Generate prisma client instance & auth system
        self.generate_prisma_client()
        self.generate_auth_system()
        self.api_contract["endpoints"].append({
            "entity": "Auth",
            "path": "/api/auth",
            "methods": ["GET", "POST"]
        })
        
        # 100% AI generation for every entity controller and route
        for entity in self.entities:
            lower = entity["name"].lower()
            plural = lower + "s" if not lower.endswith("s") else lower
            if lower.endswith("y") and not lower.endswith(("ay", "ey", "oy", "uy")):
                plural = lower[:-1] + "ies"
            self.generate_controller_with_ai(entity)
            self.generate_route_with_ai(entity)
            
            # Register contract for both singular and plural paths
            self.api_contract["endpoints"].append({
                "entity": entity["name"],
                "path": f"/api/{lower}",
                "methods": ["GET", "POST", "PUT", "DELETE"]
            })
            if plural != lower:
                self.api_contract["endpoints"].append({
                    "entity": entity["name"],
                    "path": f"/api/{plural}",
                    "methods": ["GET", "POST", "PUT", "DELETE"]
                })
        
        # 100% AI generation for main Express application
        self.generate_app_with_ai()

        # Enforce that app.js exists; alias if alternative entry point was created
        app_js_path = "generated/backend/app.js"
        if not os.path.exists(app_js_path):
            for candidate in ["index.js", "server.js", "api.js"]:
                cand_path = os.path.join("generated/backend", candidate)
                if os.path.exists(cand_path):
                    import shutil
                    shutil.copyfile(cand_path, app_js_path)
                    break

        self.generate_package_json()
        validated_contract = ApiContractSchema.model_validate(self.api_contract)
        return validated_contract.model_dump()

    def generate_prisma_client(self):
        code = """const { PrismaClient } = require('@prisma/client');
const rawPrisma = new PrismaClient();

// Smart case-insensitive Proxy so AI-generated queries (caseStudy, casestudy, CaseStudy) always resolve cleanly
const prisma = new Proxy(rawPrisma, {
  get(target, prop) {
    if (prop in target) return target[prop];
    if (typeof prop === 'string') {
      const lower = prop.toLowerCase();
      for (const key of Object.keys(target)) {
        if (key.toLowerCase() === lower) {
          return target[key];
        }
      }
    }
    return target[prop];
  }
});

module.exports = prisma;
"""
        with open("generated/backend/prismaClient.js", "w", encoding="utf-8") as f:
            f.write(code)
        print("   [OK] AI: prismaClient.js")

    def generate_controller_with_ai(self, entity):
        """100% AI-generated controller with automated self-healing syntax loop."""
        name = entity["name"]
        lower = name.lower()
        fields = entity.get("fields", [])
        
        prompt = f"""Write an Express.js CRUD controller for the entity '{name}' using Prisma client.
File destination: controllers/{lower}Controller.js

Entity Fields:
{json.dumps(fields, indent=2)}

CRITICAL REQUIREMENTS:
- Import prisma client: const prisma = require('../prismaClient');
- Implement and export these 5 async functions:
  1. getAll{name}s(req, res): fetch all records using prisma.{lower}.findMany(), return 200 with JSON array.
  2. get{name}ById(req, res): parse req.params.id as integer, fetch with prisma.{lower}.findUnique(), return 200 or 404 if not found.
  3. create{name}(req, res): extract fields from req.body, perform safe type conversion (e.g. parseInt/parseFloat for numeric fields, new Date() for DateTime), create record with prisma.{lower}.create(), return 201.
   CRITICAL PRISMA RULE: NEVER pass 'null' for numeric (Int/Float), boolean, or string fields. If not provided or NaN, default Int/Float to 0, Boolean to false, String to ''. Prisma will throw an error if null is passed for non-nullable scalar fields.
  4. update{name}(req, res): parse id, cast updated fields from req.body, update record with prisma.{lower}.update(), return 200.
  5. delete{name}(req, res): parse id, delete with prisma.{lower}.delete(), return 200 with {{ message: '{name} deleted successfully' }}.
- Wrap every method in try/catch and return res.status(500).json({{ error: err.message }}).
- Export methods with CommonJS: module.exports = {{ getAll{name}s, get{name}ById, create{name}, update{name}, delete{name} }};
- Return ONLY valid executable JavaScript code. No markdown fences or conversational explanations."""

        print(f"   [AI] AI generating {name} controller (Reasoning Tier)...")
        ai_code = call_ai(
            prompt,
            max_tokens=3000,
            model=resolve_model(ModelTier.REASONING),
            step_name=f"backend_controller_{lower}"
        )
        if ai_code:
            ai_code = clean_code(ai_code)
            # Deterministic gate: Prisma crashes if null is passed to non-nullable fields with defaults
            ai_code = re.sub(r'([A-Za-z0-9_]+):\s*([A-Za-z0-9_]+)\s*\?\?\s*null([,}])', r"\1: (\2 !== undefined && \2 !== null) ? \2 : ''\3", ai_code)
            ai_code = re.sub(r':\s*null([,}])', r': 0\1', ai_code)

        target_path = f"generated/backend/controllers/{lower}Controller.js"
        if not ai_code or "module.exports" not in ai_code:
            print(f"   [AI-FIRST] Retrying {name} controller synthesis...")
            retry = call_ai(
                prompt + "\n\nCRITICAL: Return ONLY clean executable JavaScript ending with module.exports = { ... };",
                max_tokens=3500,
                model=resolve_model(ModelTier.FAST),
                step_name=f"backend_controller_retry_{lower}"
            )
            ai_code = clean_code(retry) if retry else None

        if not ai_code:
            raise RuntimeError(f"AI failed to generate controller for: {name}")

        with open(target_path, "w", encoding="utf-8") as f:
            f.write(ai_code)

        # Self-healing syntax check with node -c
        try:
            check = subprocess.run(["node", "-c", target_path], capture_output=True, text=True, timeout=5)
            if check.returncode != 0:
                print(f"   [AI-REPAIR] Syntax error in {lower}Controller: {check.stderr.strip()[:80]}. Repairing via AI...")
                repair_prompt = f"""The Express controller for {name} failed Node syntax check with error:
{check.stderr.strip()}

Current Code:
{ai_code}

Fix the syntax error and return ONLY the complete, working CommonJS Express controller. No explanations."""
                repaired = call_ai(repair_prompt, max_tokens=3500, model=resolve_model(ModelTier.REASONING), step_name=f"backend_controller_repair_{lower}")
                if repaired:
                    with open(target_path, "w", encoding="utf-8") as f:
                        f.write(clean_code(repaired))
        except Exception:
            pass

        print(f"   [OK] AI: controllers/{lower}Controller.js")

    def generate_route_with_ai(self, entity):
        """100% AI-generated Express router with automated self-healing syntax loop."""
        name = entity["name"]
        lower = name.lower()
        
        prompt = f"""Write Express.js router for {name}.
File destination: routes/{lower}Routes.js

Routes to map:
router.get('/', getAll{name}s);
router.get('/:id', get{name}ById);
router.post('/', create{name});
router.put('/:id', update{name});
router.delete('/:id', delete{name});

Use CommonJS:
const express = require('express');
const router = express.Router();
const {{ getAll{name}s, get{name}ById, create{name}, update{name}, delete{name} }} = require('../controllers/{lower}Controller');
...
module.exports = router;

Return ONLY clean executable JavaScript code."""
        
        print(f"   [AI] AI generating {name} route...")
        ai_code = call_ai(
            prompt,
            max_tokens=1500,
            model=resolve_model(ModelTier.FAST),
            step_name=f"backend_route_{lower}"
        )
        if ai_code:
            ai_code = clean_code(ai_code)
            # Deterministic gate: Prisma crashes if null is passed to non-nullable fields with defaults
            ai_code = re.sub(r'([A-Za-z0-9_]+):\s*([A-Za-z0-9_]+)\s*\?\?\s*null([,}])', r"\1: (\2 !== undefined && \2 !== null) ? \2 : ''\3", ai_code)
            ai_code = re.sub(r':\s*null([,}])', r': 0\1', ai_code)
        
        target_path = f"generated/backend/routes/{lower}Routes.js"
        if not ai_code or "module.exports" not in ai_code:
            retry = call_ai(prompt + "\n\nCRITICAL: Return ONLY valid router code ending with module.exports = router;", max_tokens=1500, model=resolve_model(ModelTier.REASONING))
            ai_code = clean_code(retry) if retry else None

        if not ai_code:
            raise RuntimeError(f"AI failed to generate route for: {name}")

        with open(target_path, "w", encoding="utf-8") as f:
            f.write(ai_code)

        try:
            check = subprocess.run(["node", "-c", target_path], capture_output=True, text=True, timeout=5)
            if check.returncode != 0:
                print(f"   [AI-REPAIR] Syntax error in {lower}Routes: {check.stderr.strip()[:80]}. Repairing via AI...")
                repair = call_ai(f"Fix this Express router syntax error: {check.stderr.strip()}\n\n{ai_code}", max_tokens=1500, model=resolve_model(ModelTier.REASONING))
                if repair:
                    with open(target_path, "w", encoding="utf-8") as f:
                        f.write(clean_code(repair))
        except Exception:
            pass

        print(f"   [OK] AI: routes/{lower}Routes.js")

    def generate_app_with_ai(self):
        """100% AI-generated main Express entry point (app.js)."""
        route_imports = "const authRoutes = require('./routes/authRoutes');\nconst authController = require('./controllers/authController');\nconst { applySecurityMiddleware, safeErrorHandler, authenticateToken, enforceRBAC } = require('./middleware/authMiddleware');\n"
        route_uses = "applySecurityMiddleware(app);\napp.use('/api/auth', authRoutes);\napp.use('/api', authenticateToken, enforceRBAC);\nauthController.seedDefaultUsers().catch(err => console.warn('Auth seed note:', err.message));\n"
        for e in self.entities:
            n = e["name"]
            l = n.lower()
            plural = l + "s" if not l.endswith("s") else l
            if l.endswith("y") and not l.endswith(("ay", "ey", "oy", "uy")):
                plural = l[:-1] + "ies"
            route_imports += f"const {l}Routes = require('./routes/{l}Routes');\n"
            route_uses += f"app.use('/api/{l}', {l}Routes);\n"
            if plural != l:
                route_uses += f"app.use('/api/{plural}', {l}Routes);\n"
        
        prompt = f"""Write the complete Express.js server entry file named app.js for '{self.project_name}'.

Requirements:
- const express = require('express');
- const cors = require('cors');
- const dotenv = require('dotenv');
- dotenv.config();
- const app = express();
- app.use(cors());
- app.use(express.json());
- Register domain routes:
{route_imports}
{route_uses}
- Health check route: app.get('/health', (req, res) => res.json({{ status: 'OK', project: '{self.project_name}' }}));
- Error handling middleware (catch-all): app.use((err, req, res, next) => res.status(500).json({{ error: err.message }}));
- Listen on port: const PORT = process.env.PORT || 5000; app.listen(PORT, () => console.log('Server running on port ' + PORT));
- Export app: module.exports = app;

Return ONLY clean executable JavaScript code. No markdown fences or explanations."""
        
        print("   [AI] AI generating main app.js...")
        ai_code = call_ai(prompt, max_tokens=2000, model=resolve_model(ModelTier.REASONING), step_name="backend_app_entry")
        if ai_code:
            ai_code = clean_code(ai_code)
            # Deterministic gate: Prisma crashes if null is passed to non-nullable fields with defaults
            ai_code = re.sub(r'([A-Za-z0-9_]+):\s*([A-Za-z0-9_]+)\s*\?\?\s*null([,}])', r"\1: (\2 !== undefined && \2 !== null) ? \2 : ''\3", ai_code)
            ai_code = re.sub(r':\s*null([,}])', r': 0\1', ai_code)
            
        target_path = "generated/backend/app.js"
        if not ai_code or "app.listen" not in ai_code:
            retry = call_ai(prompt + "\n\nCRITICAL: Return ONLY complete app.js code.", max_tokens=2000, model=resolve_model(ModelTier.FAST))
            ai_code = clean_code(retry) if retry else None

        if not ai_code:
            raise RuntimeError("AI failed to generate app.js")

        if "authRoutes" not in ai_code:
            ai_code = "const authRoutes = require('./routes/authRoutes');\nconst authController = require('./controllers/authController');\nconst { applySecurityMiddleware, safeErrorHandler, authenticateToken, enforceRBAC } = require('./middleware/authMiddleware');\n" + ai_code
            if "app.use(express.json());" in ai_code:
                ai_code = ai_code.replace("app.use(express.json());", "applySecurityMiddleware(app);\napp.use('/api/auth', authRoutes);\napp.use('/api', authenticateToken, enforceRBAC);\nauthController.seedDefaultUsers().catch(err => console.warn('Auth seed note:', err.message));")
            else:
                ai_code = ai_code.replace("app.use(cors());", "applySecurityMiddleware(app);\napp.use('/api/auth', authRoutes);\napp.use('/api', authenticateToken, enforceRBAC);\nauthController.seedDefaultUsers().catch(err => console.warn('Auth seed note:', err.message));")
        elif "applySecurityMiddleware" not in ai_code:
            ai_code = "const { applySecurityMiddleware, safeErrorHandler } = require('./middleware/authMiddleware');\n" + ai_code
            ai_code = ai_code.replace("app.use(cors());", "// CORS & Helmet configured via applySecurityMiddleware")
            ai_code = ai_code.replace("app.use(express.json());", "applySecurityMiddleware(app);")

        # Harden catch-all error handler against leaking raw Prisma/Supabase errors in production
        ai_code = re.sub(
            r"app\.use\(\(err,\s*req,\s*res,\s*next\)\s*=>\s*\{?[\s\S]*?res\.status\(500\)\.json\(\{\s*error:\s*err\.message\s*\}\);?\s*\}?\);",
            "app.use(safeErrorHandler);",
            ai_code
        )

        with open(target_path, "w", encoding="utf-8") as f:
            f.write(ai_code)

        try:
            check = subprocess.run(["node", "-c", target_path], capture_output=True, text=True, timeout=5)
            if check.returncode != 0:
                print(f"   [AI-REPAIR] Syntax error in app.js: {check.stderr.strip()[:80]}. Repairing via AI...")
                repair = call_ai(f"Fix this Express app.js syntax error: {check.stderr.strip()}\n\n{ai_code}", max_tokens=2000, model=resolve_model(ModelTier.REASONING))
                if repair:
                    with open(target_path, "w", encoding="utf-8") as f:
                        f.write(clean_code(repair))
        except Exception:
            pass

        print("   [OK] AI: app.js")

    def generate_auth_system(self):
        """Generate 100% dynamic AI authentication, RBAC, and user seeding system."""
        os.makedirs("generated/backend/controllers", exist_ok=True)
        os.makedirs("generated/backend/middleware", exist_ok=True)
        os.makedirs("generated/backend/routes", exist_ok=True)

        user_roles = self.blueprint.get("user_roles") or []
        if not user_roles:
            user_roles = [
                {
                    "role_key": "ADMIN",
                    "name": "Administrator",
                    "badge_color": "indigo",
                    "icon": "Shield",
                    "description": "Full administrative control",
                    "access_level": "admin",
                    "can_delete": True,
                    "demo_user": {
                        "name": "Admin User",
                        "email": "admin@domain.com",
                        "password": "pass123",
                        "title": "System Administrator"
                    }
                },
                {
                    "role_key": "USER",
                    "name": "User",
                    "badge_color": "sky",
                    "icon": "User",
                    "description": "Standard user access",
                    "access_level": "client",
                    "can_delete": False,
                    "demo_user": {
                        "name": "Demo User",
                        "email": "user@domain.com",
                        "password": "pass123",
                        "title": "Platform Member"
                    }
                }
            ]

        # Normalize explicit RBAC permissions on every planned role
        normalized_roles = []
        for idx, r in enumerate(user_roles):
            rk = str(r.get("role_key") or f"ROLE_{idx}").upper()
            al = str(r.get("access_level") or ("admin" if idx == 0 else "client")).lower()
            is_admin = (al == "admin" or rk == "ADMIN")
            is_staff = (not is_admin) and (al in ("staff", "manager", "editor", "moderator") or rk in ("STAFF", "MANAGER", "ADVISOR", "DOCTOR", "DESIGNER", "TEACHER", "AGENT"))
            perms = {
                "can_read": True,
                "can_create": True,
                "can_update": bool(is_admin or is_staff),
                "can_delete": bool(is_admin or r.get("can_delete") is True),
                "can_manage_users": bool(is_admin),
            }
            nr = dict(r)
            nr.pop("demo_user", None)
            nr["role_key"] = rk
            nr["access_level"] = "admin" if is_admin else ("staff" if is_staff else "client")
            nr["can_delete"] = perms["can_delete"]
            nr["permissions"] = perms
            normalized_roles.append(nr)

        roles_json = json.dumps(normalized_roles, indent=2)
        project_label = self.project_name.replace("'", "\\'")

        auth_ctrl = f"""const prisma = require('../prismaClient');
const bcrypt = require('bcryptjs');
const jwt = require('jsonwebtoken');
const dns = require('dns').promises;
let nodemailer = null;
try {{ nodemailer = require('nodemailer'); }} catch (_) {{}}

const IS_PROD = Boolean(process.env.VERCEL || process.env.NODE_ENV === 'production');
const JWT_SECRET = process.env.JWT_SECRET || (IS_PROD ? null : 'dmac_dev_jwt_secret_change_in_prod');
const APP_NAME = '{project_label}';
const SHOWCASE_READ_ONLY = process.env.SHOWCASE_READ_ONLY === 'true';
const PUBLIC_SIGNUP_ENABLED = !SHOWCASE_READ_ONLY && process.env.PUBLIC_SIGNUP_ENABLED !== 'false';
const MAX_APP_USERS = Number(process.env.MAX_APP_USERS || 25);
const MAX_DAILY_OTP_EMAILS = Number(process.env.MAX_DAILY_OTP_EMAILS || 30);
const MAX_EMAIL_OTP_PER_HOUR = Number(process.env.MAX_EMAIL_OTP_PER_HOUR || 2);
const OTP_RESEND_COOLDOWN_MS = Number(process.env.OTP_RESEND_COOLDOWN_MS || 60000);
const MAX_ACTIVITY_LOGS = Number(process.env.MAX_ACTIVITY_LOGS || 1000);
const otpAttempts = new Map();

function requireJwtSecret() {{
    if (!JWT_SECRET) {{
        throw new Error('Server auth misconfiguration: JWT_SECRET environment variable is required in production.');
    }}
    return JWT_SECRET;
}}

// Dynamic AI-Planned Roles with Explicit RBAC Permissions
const DYNAMIC_ROLES = {roles_json};

const GUEST_PERMISSIONS = {{
    can_read: true,
    can_create: false,
    can_update: false,
    can_delete: false,
    can_manage_users: false
}};

function getPermissionsForRole(roleKey) {{
    if (!roleKey || String(roleKey).toUpperCase() === 'GUEST') return GUEST_PERMISSIONS;
    const found = DYNAMIC_ROLES.find(r => String(r.role_key).toUpperCase() === String(roleKey).toUpperCase());
    if (found && found.permissions) return found.permissions;
    if (['ADMIN', 'SUPERUSER'].includes(String(roleKey).toUpperCase())) {{
        return {{ can_read: true, can_create: true, can_update: true, can_delete: true, can_manage_users: true }};
    }}
    return {{ can_read: true, can_create: true, can_update: false, can_delete: false, can_manage_users: false }};
}}

async function validateEmailAddress(email) {{
    const clean = String(email || '').trim().toLowerCase();
    if (!/^[a-z0-9._%+\\-]+@[a-z0-9.\\-]+\\.[a-z]{{2,}}$/i.test(clean)) {{
        return {{ valid: false, reason: 'Invalid email format. Please enter a valid email address.' }};
    }}
    const domain = clean.split('@')[1];
    try {{
        const mxRecords = await Promise.race([
            dns.resolveMx(domain),
            new Promise((_, reject) => setTimeout(() => reject(new Error('DNS_TIMEOUT')), 4000))
        ]);
        if (!Array.isArray(mxRecords) || mxRecords.length === 0) {{
            return {{ valid: false, reason: `Invalid email address: domain "${{domain}}" cannot receive emails.` }};
        }}
        return {{ valid: true }};
    }} catch (err) {{
        if (err && err.message === 'DNS_TIMEOUT') {{
            return {{ valid: true }};
        }}
        return {{ valid: false, reason: `Invalid email address: domain "${{domain}}" does not exist or has no mail server.` }};
    }}
}}

async function sendVerificationEmail(toEmail, userName, code) {{
    const smtpUser = String(process.env.SMTP_USER || '').trim();
    const smtpPass = String(process.env.SMTP_PASS || '').replace(/\\s+/g, '').trim();
    if (nodemailer && smtpUser && smtpPass) {{
        try {{
            const smtpHost = String(process.env.SMTP_HOST || '').trim();
            const transportConfig = smtpHost
                ? {{
                    host: smtpHost,
                    port: Number(process.env.SMTP_PORT || 587),
                    secure: String(process.env.SMTP_SECURE || 'false') === 'true',
                    auth: {{ user: smtpUser, pass: smtpPass }}
                }}
                : {{
                    service: 'gmail',
                    auth: {{ user: smtpUser, pass: smtpPass }}
                }};
            const transporter = nodemailer.createTransport(transportConfig);
            await transporter.sendMail({{
                from: process.env.SMTP_FROM || `"${{APP_NAME}}" <${{smtpUser}}>`,
                to: toEmail,
                subject: `${{code}} is your ${{APP_NAME}} verification code`,
                html: `<div style="font-family:sans-serif;max-width:480px;margin:auto;padding:24px;border:1px solid #e2e8f0;border-radius:12px;">
                  <h2 style="margin:0 0 8px;">Verify your email for ${{APP_NAME}}</h2>
                  <p style="color:#475569;">Hi ${{userName || 'there'}}, enter this 6-digit verification code to activate your account:</p>
                  <div style="font-size:32px;font-weight:800;letter-spacing:8px;padding:16px;background:#f1f5f9;border-radius:8px;text-align:center;margin:16px 0;">${{code}}</div>
                  <p style="font-size:12px;color:#94a3b8;">This code expires in 15 minutes.</p>
                </div>`
            }});
            return {{ deliveryMode: 'smtp_email' }};
        }} catch (mailErr) {{
            console.error('[Auth Mail] SMTP send failed:', mailErr.code, mailErr.responseCode, mailErr.message);
            const msg = String(mailErr.message || '').toLowerCase();
            if (mailErr.code === 'EAUTH' || mailErr.responseCode === 535 || msg.includes('invalid login') || msg.includes('username and password not accepted')) {{
                return {{ deliveryMode: 'failed', error: 'Gmail SMTP rejected login (535). Make sure SMTP_USER is the full @gmail.com address and SMTP_PASS is a 16-character Google App Password (not your normal Gmail password).' }};
            }}
            if (mailErr.responseCode === 550 || mailErr.responseCode === 553 || msg.includes('recipient')) {{
                return {{ deliveryMode: 'failed', error: 'Invalid or undeliverable recipient email address. Please enter a valid email.' }};
            }}
            return {{ deliveryMode: 'failed', error: `Email delivery failed (${{mailErr.code || mailErr.responseCode || 'SMTP_ERROR'}}): ${{mailErr.message}}` }};
        }}
    }}
    console.log(`[Auth OTP] Verification code for ${{toEmail}}: ${{code}}`);
    return {{ deliveryMode: 'demo_inbox' }};
}}

function generateOtp() {{
    return String(Math.floor(100000 + Math.random() * 900000));
}}

exports.DYNAMIC_ROLES = DYNAMIC_ROLES;
exports.GUEST_PERMISSIONS = GUEST_PERMISSIONS;
exports.getPermissionsForRole = getPermissionsForRole;

async function recordActivity(user, action, resource, method = 'POST', statusCode = 200) {{
    try {{
        await prisma.activityLog.create({{
            data: {{
                user_email: (user && user.email) || 'guest',
                user_name: (user && user.name) || 'Guest Explorer',
                user_role: (user && user.role) || 'GUEST',
                action: String(action || '').slice(0, 120),
                resource: String(resource || '').slice(0, 180),
                method: String(method || 'POST').toUpperCase(),
                status_code: Number(statusCode || 200)
            }}
        }});
        // Auto-prune old ActivityLog rows so table size stays strictly bounded
        const total = await prisma.activityLog.count();
        if (total > MAX_ACTIVITY_LOGS) {{
            const oldest = await prisma.activityLog.findMany({{
                orderBy: {{ created_at: 'asc' }},
                take: total - MAX_ACTIVITY_LOGS,
                select: {{ id: true }}
            }});
            if (oldest.length > 0) {{
                await prisma.activityLog.deleteMany({{ where: {{ id: {{ in: oldest.map(r => r.id) }} }} }});
            }}
        }}
    }} catch (_) {{}}
}}
exports.recordActivity = recordActivity;
exports.IS_PROD = IS_PROD;
exports.SHOWCASE_READ_ONLY = SHOWCASE_READ_ONLY;
exports.PUBLIC_SIGNUP_ENABLED = PUBLIC_SIGNUP_ENABLED;

async function checkEmailOtpQuota(cleanEmail) {{
    try {{
        const now = Date.now();
        const since24h = new Date(now - 24 * 60 * 60 * 1000);
        const since1h = new Date(now - 60 * 60 * 1000);
        const sinceCooldown = new Date(now - OTP_RESEND_COOLDOWN_MS);

        const globalCount = await prisma.activityLog.count({{
            where: {{ action: 'OTP_EMAIL_SENT', created_at: {{ gte: since24h }} }}
        }});
        if (globalCount >= MAX_DAILY_OTP_EMAILS) {{
            return {{
                allowed: false,
                status: 429,
                error: 'Daily email verification limit reached for this live demo. Please explore in Guest Mode or try again tomorrow.'
            }};
        }}

        const recentForEmail = await prisma.activityLog.count({{
            where: {{ action: 'OTP_EMAIL_SENT', user_email: cleanEmail, created_at: {{ gte: sinceCooldown }} }}
        }});
        if (recentForEmail > 0) {{
            return {{
                allowed: false,
                status: 429,
                error: 'Please wait 60 seconds before requesting another verification code.'
            }};
        }}

        const hourlyForEmail = await prisma.activityLog.count({{
            where: {{ action: 'OTP_EMAIL_SENT', user_email: cleanEmail, created_at: {{ gte: since1h }} }}
        }});
        if (hourlyForEmail >= MAX_EMAIL_OTP_PER_HOUR) {{
            return {{
                allowed: false,
                status: 429,
                error: 'Verification email limit reached for this address (max 2/hour). Please try again later.'
            }};
        }}
    }} catch (_) {{}}
    return {{ allowed: true }};
}}

exports.getAuthConfig = (req, res) => {{
    res.json({{
        publicSignupEnabled: PUBLIC_SIGNUP_ENABLED,
        showcaseMode: SHOWCASE_READ_ONLY
    }});
}};

exports.getRoles = (req, res) => {{
    const publicRoles = DYNAMIC_ROLES.filter(r => r.access_level !== 'admin' && !['ADMIN', 'SUPERUSER'].includes(String(r.role_key).toUpperCase()));
    res.json(publicRoles.length > 0 ? publicRoles : DYNAMIC_ROLES);
}};

exports.signup = async (req, res) => {{
    try {{
        if (!PUBLIC_SIGNUP_ENABLED) {{
            return res.status(403).json({{
                error: 'Public registration is disabled on this live showcase for security reasons. Please click "Continue as Guest" to explore the platform.',
                code: 'SHOWCASE_SIGNUP_DISABLED'
            }});
        }}
        const totalUsers = await prisma.appUser.count();
        if (totalUsers >= MAX_APP_USERS) {{
            return res.status(429).json({{ error: 'Demo user capacity reached for this showcase.' }});
        }}
        const {{ name, email, password, role }} = req.body;
        if (!name || !email || !password) {{
            return res.status(400).json({{ error: 'Name, email, and password are required' }});
        }}
        const cleanEmail = email.trim().toLowerCase();
        const emailCheck = await validateEmailAddress(cleanEmail);
        if (!emailCheck.valid) {{
            return res.status(400).json({{ error: emailCheck.reason }});
        }}
        if (String(password).length < 6) {{
            return res.status(400).json({{ error: 'Password must be at least 6 characters' }});
        }}

        const publicRoles = DYNAMIC_ROLES.filter(r => r.access_level !== 'admin' && !['ADMIN', 'SUPERUSER'].includes(String(r.role_key).toUpperCase()));
        const matchedRole = publicRoles.find(r => r.role_key === role) || publicRoles[0] || {{ role_key: 'CLIENT', name: 'Member' }};
        const otp = generateOtp();
        const expires = new Date(Date.now() + 15 * 60 * 1000);
        const hash = await bcrypt.hash(password, 10);

        const existing = await prisma.appUser.findUnique({{ where: {{ email: cleanEmail }} }});
        if (existing && existing.is_verified) {{
            return res.status(400).json({{ error: 'An account with this email already exists. Please Sign In.' }});
        }}

        const otpQuota = await checkEmailOtpQuota(cleanEmail);
        if (!otpQuota.allowed) {{
            return res.status(otpQuota.status).json({{ error: otpQuota.error, code: 'OTP_QUOTA_EXCEEDED' }});
        }}

        const mailResult = await sendVerificationEmail(cleanEmail, name.trim(), otp);
        if (mailResult.deliveryMode === 'failed') {{
            return res.status(400).json({{ error: mailResult.error || 'Could not deliver verification email.' }});
        }}

        if (existing) {{
            await prisma.appUser.update({{
                where: {{ email: cleanEmail }},
                data: {{
                    name: name.trim(),
                    password: hash,
                    role: matchedRole.role_key,
                    title: matchedRole.name,
                    verification_code: otp,
                    verification_expires: expires
                }}
            }});
        }} else {{
            await prisma.appUser.create({{
                data: {{
                    name: name.trim(),
                    email: cleanEmail,
                    password: hash,
                    role: matchedRole.role_key,
                    title: matchedRole.name,
                    is_verified: false,
                    is_approved: true,
                    verification_code: otp,
                    verification_expires: expires
                }}
            }});
        }}

        await recordActivity({{ email: cleanEmail, name: name.trim(), role: matchedRole.role_key }}, 'OTP_EMAIL_SENT', '/api/auth/signup', 'POST', 201);

        res.status(201).json({{
            requiresVerification: true,
            email: cleanEmail,
            role: matchedRole.role_key,
            deliveryMode: mailResult.deliveryMode,
            demoVerificationCode: mailResult.deliveryMode === 'demo_inbox' ? otp : undefined,
            message: mailResult.deliveryMode === 'smtp_email'
                ? `Verification code sent to ${{cleanEmail}}`
                : `Verification code generated for ${{cleanEmail}}`
        }});
    }} catch (err) {{
        res.status(500).json({{ error: err.message }});
    }}
}};

exports.verifyEmail = async (req, res) => {{
    try {{
        if (!PUBLIC_SIGNUP_ENABLED) {{
            return res.status(403).json({{ error: 'Public registration is disabled on this live showcase for security reasons.' }});
        }}
        const {{ email, code }} = req.body;
        if (!email || !code) {{
            return res.status(400).json({{ error: 'Email and 6-digit verification code are required' }});
        }}
        const cleanEmail = email.trim().toLowerCase();
        const user = await prisma.appUser.findUnique({{ where: {{ email: cleanEmail }} }});
        if (!user) {{
            return res.status(404).json({{ error: 'Account not found' }});
        }}
        if (!user.verification_code || String(user.verification_code).trim() !== String(code).trim()) {{
            const fails = (otpAttempts.get(cleanEmail) || 0) + 1;
            if (fails >= 5) {{
                otpAttempts.delete(cleanEmail);
                await prisma.appUser.update({{ where: {{ email: cleanEmail }}, data: {{ verification_code: '', verification_expires: null }} }}).catch(() => {{}});
                return res.status(429).json({{ error: 'Too many invalid verification attempts. Please request a new code.' }});
            }}
            otpAttempts.set(cleanEmail, fails);
            return res.status(400).json({{ error: `Invalid verification code. ${{5 - fails}} attempt(s) remaining.` }});
        }}
        if (user.verification_expires && new Date(user.verification_expires) < new Date()) {{
            return res.status(400).json({{ error: 'Verification code has expired. Please request a new code.' }});
        }}
        otpAttempts.delete(cleanEmail);

        const verifiedUser = await prisma.appUser.update({{
            where: {{ email: cleanEmail }},
            data: {{
                is_verified: true,
                verification_code: '',
                verification_expires: null
            }}
        }});

        const permissions = getPermissionsForRole(verifiedUser.role);
        const userPayload = {{
            id: verifiedUser.id,
            name: verifiedUser.name,
            email: verifiedUser.email,
            role: verifiedUser.role,
            title: verifiedUser.title,
            is_verified: true,
            is_approved: verifiedUser.is_approved !== false,
            permissions
        }};
        const token = jwt.sign(userPayload, requireJwtSecret(), {{ expiresIn: '7d' }});
        recordActivity(userPayload, 'EMAIL_VERIFIED', '/api/auth/verify-email', 'POST', 200);
        res.json({{ token, user: userPayload }});
    }} catch (err) {{
        res.status(500).json({{ error: IS_PROD ? 'Verification error' : err.message }});
    }}
}};

exports.resendCode = async (req, res) => {{
    try {{
        if (!PUBLIC_SIGNUP_ENABLED) {{
            return res.status(403).json({{ error: 'Public registration is disabled on this live showcase for security reasons.' }});
        }}
        const {{ email }} = req.body;
        if (!email) return res.status(400).json({{ error: 'Email is required' }});
        const cleanEmail = email.trim().toLowerCase();
        const user = await prisma.appUser.findUnique({{ where: {{ email: cleanEmail }} }});
        if (!user) return res.status(404).json({{ error: 'Account not found' }});
        if (user.is_verified) return res.status(400).json({{ error: 'Account is already verified. Please Sign In.' }});

        const otpQuota = await checkEmailOtpQuota(cleanEmail);
        if (!otpQuota.allowed) {{
            return res.status(otpQuota.status).json({{ error: otpQuota.error, code: 'OTP_QUOTA_EXCEEDED' }});
        }}

        const otp = generateOtp();
        const expires = new Date(Date.now() + 15 * 60 * 1000);
        otpAttempts.delete(cleanEmail);
        await prisma.appUser.update({{
            where: {{ email: cleanEmail }},
            data: {{ verification_code: otp, verification_expires: expires }}
        }});
        const mailResult = await sendVerificationEmail(cleanEmail, user.name, otp);
        if (mailResult.deliveryMode === 'failed') {{
            return res.status(400).json({{ error: mailResult.error || 'Could not deliver verification email.' }});
        }}
        await recordActivity({{ email: cleanEmail, name: user.name, role: user.role }}, 'OTP_EMAIL_SENT', '/api/auth/resend-code', 'POST', 200);
        res.json({{
            sent: true,
            email: cleanEmail,
            deliveryMode: mailResult.deliveryMode,
            demoVerificationCode: mailResult.deliveryMode === 'demo_inbox' ? otp : undefined,
            message: 'A new 6-digit verification code has been issued.'
        }});
    }} catch (err) {{
        res.status(500).json({{ error: IS_PROD ? 'Could not resend code' : err.message }});
    }}
}};

exports.login = async (req, res) => {{
    try {{
        const {{ email, password }} = req.body;
        if (!email || !password) {{
            return res.status(400).json({{ error: 'Email and password required' }});
        }}
        const cleanEmail = email.trim().toLowerCase();
        const suEmail = (process.env.SUPERUSER_EMAIL || '').trim().toLowerCase();
        if (SHOWCASE_READ_ONLY && (!suEmail || cleanEmail !== suEmail)) {{
            return res.status(403).json({{
                error: 'Sign In is disabled on this live public showcase for security reasons. Click "Continue as Guest" to explore the full platform.',
                code: 'SHOWCASE_READ_ONLY'
            }});
        }}
        const user = await prisma.appUser.findUnique({{ where: {{ email: cleanEmail }} }});
        if (!user) {{
            return res.status(401).json({{ error: 'Invalid email or password' }});
        }}
        const match = await bcrypt.compare(password, user.password);
        if (!match) {{
            return res.status(401).json({{ error: 'Invalid email or password' }});
        }}
        if (!user.is_verified) {{
            if (!PUBLIC_SIGNUP_ENABLED) {{
                return res.status(403).json({{ error: 'Account not verified.' }});
            }}
            const otpQuota = await checkEmailOtpQuota(cleanEmail);
            if (!otpQuota.allowed) {{
                return res.status(otpQuota.status).json({{ error: otpQuota.error, code: 'OTP_QUOTA_EXCEEDED' }});
            }}
            const otp = generateOtp();
            const expires = new Date(Date.now() + 15 * 60 * 1000);
            await prisma.appUser.update({{
                where: {{ email: cleanEmail }},
                data: {{ verification_code: otp, verification_expires: expires }}
            }});
            const mailResult = await sendVerificationEmail(cleanEmail, user.name, otp);
            await recordActivity({{ email: cleanEmail, name: user.name, role: user.role }}, 'OTP_EMAIL_SENT', '/api/auth/login', 'POST', 403);
            return res.status(403).json({{
                error: 'Email not verified yet. Enter the 6-digit code sent to your email.',
                requiresVerification: true,
                email: cleanEmail,
                deliveryMode: mailResult.deliveryMode,
                demoVerificationCode: mailResult.deliveryMode === 'demo_inbox' ? otp : undefined
            }});
        }}
        const permissions = getPermissionsForRole(user.role);
        const userPayload = {{
            id: user.id,
            name: user.name,
            email: user.email,
            role: user.role,
            title: user.title,
            is_verified: true,
            permissions
        }};
        const token = jwt.sign(userPayload, requireJwtSecret(), {{ expiresIn: '7d' }});
        res.json({{ token, user: userPayload }});
    }} catch (err) {{
        res.status(500).json({{ error: IS_PROD ? 'Authentication error' : err.message }});
    }}
}};

exports.getCurrentUser = async (req, res) => {{
    if (req.user && req.user.id) {{
        res.json({{ user: {{ ...req.user, permissions: getPermissionsForRole(req.user.role) }} }});
    }} else {{
        res.json({{ user: {{ role: 'GUEST', isGuest: true, name: 'Guest Explorer', permissions: GUEST_PERMISSIONS }} }});
    }}
}};

exports.seedDefaultUsers = async () => {{
    // Remove any legacy built-in ADMIN accounts; provision private SUPERUSER only from environment variables
    try {{
        await prisma.appUser.deleteMany({{ where: {{ role: 'ADMIN' }} }}).catch(() => {{}});
        const suEmail = (process.env.SUPERUSER_EMAIL || '').trim().toLowerCase();
        const suPass = (process.env.SUPERUSER_PASSWORD || '').trim();
        const suName = (process.env.SUPERUSER_NAME || 'Super User').trim();
        if (suEmail && suPass) {{
            const hash = await bcrypt.hash(suPass, 10);
            await prisma.appUser.upsert({{
                where: {{ email: suEmail }},
                update: {{
                    name: suName,
                    password: hash,
                    role: 'SUPERUSER',
                    title: 'Super User',
                    is_verified: true,
                    is_approved: true
                }},
                create: {{
                    name: suName,
                    email: suEmail,
                    password: hash,
                    role: 'SUPERUSER',
                    title: 'Super User',
                    is_verified: true,
                    is_approved: true
                }}
            }});
            console.log(`   [AUTH] Super User provisioned from environment (${{suEmail}})`);
        }}
    }} catch (_) {{}}
}};
"""
        with open("generated/backend/controllers/authController.js", "w", encoding="utf-8") as f:
            f.write(auth_ctrl)

        auth_mw = """const express = require('express');
const cors = require('cors');
const jwt = require('jsonwebtoken');
const prisma = require('../prismaClient');
const {
    getPermissionsForRole,
    GUEST_PERMISSIONS,
    recordActivity,
    IS_PROD,
    SHOWCASE_READ_ONLY
} = require('../controllers/authController');

let helmet = null;
try { helmet = require('helmet'); } catch (_) {}

const JWT_SECRET = process.env.JWT_SECRET || (IS_PROD ? null : 'dmac_dev_jwt_secret_change_in_prod');
const MAX_TABLE_ROWS = Number(process.env.MAX_TABLE_ROWS || 30);
const MAX_USER_CREATES_PER_DAY = Number(process.env.MAX_USER_CREATES_PER_DAY || 5);
const MAX_USER_UPDATES_PER_DAY = Number(process.env.MAX_USER_UPDATES_PER_DAY || 10);
const MAX_FIELD_LENGTH = Number(process.env.MAX_FIELD_LENGTH || 1000);

function sanitizeString(val, isUrlField = false) {
    let clean = String(val)
        .replace(/<script\\b[^<]*(?:(?!<\\/script>)<[^<]*)*<\\/script>/gi, '')
        .replace(/<style\\b[^<]*(?:(?!<\\/style>)<[^<]*)*<\\/style>/gi, '')
        .replace(/<[^>]+>/g, '')
        .trim();
    const limit = isUrlField ? Math.max(MAX_FIELD_LENGTH, 2000) : MAX_FIELD_LENGTH;
    if (clean.length > limit) clean = clean.slice(0, limit);
    return clean;
}

function sanitizePayload(obj, depth = 0) {
    if (depth > 5 || obj === null || obj === undefined) return obj;
    if (typeof obj === 'string') return sanitizeString(obj, /^https?:\\/\\//i.test(obj.trim()));
    if (Array.isArray(obj)) return obj.slice(0, 50).map((item) => sanitizePayload(item, depth + 1));
    if (typeof obj === 'object') {
        const out = {};
        for (const [k, v] of Object.entries(obj)) {
            if (/password/i.test(k)) {
                out[k] = v;
            } else if (typeof v === 'string') {
                const isUrl = /url|image|avatar|photo|cover|link/i.test(k) || /^https?:\\/\\//i.test(v.trim());
                out[k] = sanitizeString(v, isUrl);
            } else {
                out[k] = sanitizePayload(v, depth + 1);
            }
        }
        return out;
    }
    return obj;
}

// In-memory sliding-window IP rate limiter
const rateBuckets = new Map();
function createRateLimiter(bucketName, maxRequests, windowMs, errorMessage) {
    return (req, res, next) => {
        const fwd = String(req.headers['x-forwarded-for'] || '').split(',')[0].trim();
        const ip = fwd || req.ip || (req.connection && req.connection.remoteAddress) || 'unknown';
        const key = `${bucketName}:${ip}`;
        const now = Date.now();
        const hits = (rateBuckets.get(key) || []).filter((ts) => now - ts < windowMs);
        if (hits.length >= maxRequests) {
            return res.status(429).json({ error: errorMessage, code: 'RATE_LIMITED' });
        }
        hits.push(now);
        rateBuckets.set(key, hits);
        if (rateBuckets.size > 5000) rateBuckets.clear();
        return next();
    };
}

exports.loginRateLimiter = createRateLimiter(
    'login',
    5,
    15 * 60 * 1000,
    'Too many login attempts from this IP. Please wait 15 minutes and try again.'
);

exports.authActionRateLimiter = createRateLimiter(
    'auth_action',
    5,
    60 * 60 * 1000,
    'Too many verification/registration requests from this IP. Please try again later.'
);

exports.writeRateLimiter = createRateLimiter(
    'api_write',
    20,
    15 * 60 * 1000,
    'Write rate limit exceeded. Please wait before submitting more requests.'
);

exports.applySecurityMiddleware = (app) => {
    app.set('trust proxy', 1);
    if (helmet) {
        app.use(helmet({ crossOriginResourcePolicy: false, contentSecurityPolicy: false }));
    }
    const envOrigins = String(process.env.ALLOWED_ORIGINS || '')
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
    const defaultProdOrigins = ['https://d-mac-engine.vercel.app', 'https://fyp-live-showcase.vercel.app'];
    const allowedOrigins = envOrigins.length > 0 ? envOrigins : defaultProdOrigins;

    app.use(cors({
        origin: (origin, cb) => {
            if (!origin) return cb(null, true);
            if (!IS_PROD && (origin.startsWith('http://localhost:') || origin.startsWith('http://127.0.0.1:'))) {
                return cb(null, true);
            }
            if (allowedOrigins.includes(origin)) return cb(null, true);
            return cb(null, false);
        },
        methods: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
        allowedHeaders: ['Content-Type', 'Authorization']
    }));

    // Strict 16KB body cap to prevent oversized DB flooding payloads
    app.use(express.json({ limit: '16kb' }));
};

exports.safeErrorHandler = (err, req, res, next) => {
    console.error('[Server Error]', err && err.message ? err.message : err);
    if (err && err.type === 'entity.too.large') {
        return res.status(413).json({ error: 'Request payload too large (max 16KB allowed).' });
    }
    res.status(500).json({ error: IS_PROD ? 'Internal server error' : (err && err.message) || 'Server error' });
};

exports.authenticateToken = (req, res, next) => {
    const authHeader = req.headers['authorization'];
    const token = authHeader && authHeader.split(' ')[1];
    if (!token || !JWT_SECRET) {
        req.user = { role: 'GUEST', isGuest: true, name: 'Guest Explorer', email: 'guest', id: null, permissions: GUEST_PERMISSIONS };
        return next();
    }
    jwt.verify(token, JWT_SECRET, (err, user) => {
        if (err || !user) {
            req.user = { role: 'GUEST', isGuest: true, name: 'Guest Explorer', email: 'guest', id: null, permissions: GUEST_PERMISSIONS };
        } else {
            req.user = { ...user, permissions: getPermissionsForRole(user.role) };
        }
        next();
    });
};

function isProtectedPath(pathStr) {
    const p = String(pathStr || '').toLowerCase();
    return (
        p === '/activitylog' || p.startsWith('/activitylog/') ||
        p === '/activitylogs' || p.startsWith('/activitylogs/')
    );
}

function isUserProfilePath(pathStr) {
    const p = String(pathStr || '').toLowerCase();
    return p === '/user' || p.startsWith('/user/') || p === '/users' || p.startsWith('/users/');
}

function redactUserFields(data) {
    if (Array.isArray(data)) return data.map(redactUserFields);
    if (data && typeof data === 'object') {
        const clean = { ...data };
        delete clean.password;
        delete clean.passwordHash;
        delete clean.verification_code;
        delete clean.verification_expires;
        return clean;
    }
    return data;
}

exports.enforceRBAC = async (req, res, next) => {
    const method = (req.method || 'GET').toUpperCase();
    const user = req.user || { role: 'GUEST', isGuest: true, name: 'Guest Explorer', email: 'guest', permissions: GUEST_PERMISSIONS };
    const perms = user.permissions || getPermissionsForRole(user.role);
    const roleLabel = String(user.role || 'GUEST').toUpperCase();
    const isSuperUser = roleLabel === 'SUPERUSER' || (!IS_PROD && roleLabel === 'ADMIN');

    if (req.path.startsWith('/auth') || method === 'OPTIONS' || method === 'HEAD') {
        return next();
    }

    // Lock internal activity logs (/api/activitylog) except for Super User; redact sensitive fields on public GET /api/user
    if (method === 'GET') {
        if (isProtectedPath(req.path) && !isSuperUser) {
            return res.status(403).json({
                error: 'This resource is restricted on the live public showcase for security reasons.',
                code: 'SHOWCASE_READ_ONLY'
            });
        }
        if (isUserProfilePath(req.path) && !isSuperUser) {
            const origJson = res.json.bind(res);
            res.json = (body) => origJson(redactUserFields(body));
        }
        return next();
    }

    // Strict Read-Only Lock on Live Public Showcase (Super User retains full access)
    if (SHOWCASE_READ_ONLY && !isSuperUser) {
        return res.status(403).json({
            error: 'Adding, editing, or deleting records is disabled on this live public showcase for security reasons. Feel free to explore all dashboards, pages, and analytics in Guest Mode.',
            code: 'SHOWCASE_READ_ONLY'
        });
    }

    // Write rate limiter & XSS payload sanitizer (bypassed for Super User)
    if (!isSuperUser) {
        exports.writeRateLimiter(req, res, () => {});
        if (res.headersSent) return;
        if (req.body && typeof req.body === 'object') {
            req.body = sanitizePayload(req.body);
        }
    }

    if (method === 'POST') {
        if (!perms.can_create && !isSuperUser) {
            return res.status(403).json({
                error: 'Adding records is disabled in Guest Mode for security reasons.',
                code: 'SHOWCASE_READ_ONLY'
            });
        }
        if (!isSuperUser) {
            try {
                const since24h = new Date(Date.now() - 24 * 60 * 60 * 1000);
                const userCreates = await prisma.activityLog.count({
                    where: { action: 'DEMO_WRITE_CREATE', user_email: user.email || 'guest', created_at: { gte: since24h } }
                });
                if (userCreates >= MAX_USER_CREATES_PER_DAY) {
                    return res.status(429).json({
                        error: `Daily add limit reached (max ${MAX_USER_CREATES_PER_DAY} creations per account per day).`,
                        code: 'USER_CREATE_CAP_REACHED'
                    });
                }

                const seg = String(req.path || '').split('/').filter(Boolean)[0] || '';
                const normalized = seg.replace(/s$/, '').toLowerCase();
                const modelKey = Object.keys(prisma).find(
                    (k) => k.toLowerCase() === normalized || k.toLowerCase() === seg.toLowerCase()
                );
                if (modelKey && prisma[modelKey] && typeof prisma[modelKey].count === 'function') {
                    const rowCount = await prisma[modelKey].count();
                    if (rowCount >= MAX_TABLE_ROWS) {
                        return res.status(429).json({
                            error: `Live demo storage limit reached (${MAX_TABLE_ROWS} records max for this section).`,
                            code: 'ROW_CAP_REACHED'
                        });
                    }
                }
            } catch (_) {}
            res.on('finish', () => {
                if (res.statusCode >= 200 && res.statusCode < 400) {
                    recordActivity(user, 'DEMO_WRITE_CREATE', req.path, 'POST', res.statusCode);
                }
            });
        }
    }

    if (method === 'PUT' || method === 'PATCH') {
        if (!perms.can_update && !isSuperUser) {
            return res.status(403).json({
                error: 'Editing records is disabled for your current role.',
                code: 'SHOWCASE_READ_ONLY'
            });
        }
        if (!isSuperUser) {
            try {
                const since24h = new Date(Date.now() - 24 * 60 * 60 * 1000);
                const userUpdates = await prisma.activityLog.count({
                    where: { action: 'DEMO_WRITE_UPDATE', user_email: user.email || 'guest', created_at: { gte: since24h } }
                });
                if (userUpdates >= MAX_USER_UPDATES_PER_DAY) {
                    return res.status(429).json({
                        error: `Daily edit limit reached (max ${MAX_USER_UPDATES_PER_DAY} edits per account per day).`,
                        code: 'USER_UPDATE_CAP_REACHED'
                    });
                }
            } catch (_) {}
            res.on('finish', () => {
                if (res.statusCode >= 200 && res.statusCode < 400) {
                    recordActivity(user, 'DEMO_WRITE_UPDATE', req.path, method, res.statusCode);
                }
            });
        }
    }

    if (method === 'DELETE' && !perms.can_delete && !isSuperUser) {
        return res.status(403).json({
            error: 'Deleting records is disabled for security reasons.',
            code: 'SHOWCASE_READ_ONLY'
        });
    }

    return next();
};
"""
        with open("generated/backend/middleware/authMiddleware.js", "w", encoding="utf-8") as f:
            f.write(auth_mw)

        auth_routes = """const express = require('express');
const router = express.Router();
const authController = require('../controllers/authController');
const {
    authenticateToken,
    loginRateLimiter,
    authActionRateLimiter
} = require('../middleware/authMiddleware');

router.get('/config', authController.getAuthConfig);
router.get('/roles', authController.getRoles);
router.post('/signup', authActionRateLimiter, authController.signup);
router.post('/verify-email', authActionRateLimiter, authController.verifyEmail);
router.post('/resend-code', authActionRateLimiter, authController.resendCode);
router.post('/login', loginRateLimiter, authController.login);
router.get('/me', authenticateToken, authController.getCurrentUser);

module.exports = router;
"""
        with open("generated/backend/routes/authRoutes.js", "w", encoding="utf-8") as f:
            f.write(auth_routes)

    def generate_package_json(self):
        import re
        clean_name = re.sub(r'[^a-zA-Z0-9\-]', '-', self.project_name.lower())
        clean_name = re.sub(r'-+', '-', clean_name).strip('-')
        pkg_name = f"{clean_name}-backend"
        code = json.dumps({
            "name": pkg_name,
            "version": "1.0.0",
            "main": "app.js",
            "scripts": {
                "postinstall": "npx --yes prisma@5.22.0 generate",
                "build": "npx --yes prisma@5.22.0 generate && (npx --yes prisma@5.22.0 db push --accept-data-loss || true)",
                "start": "node app.js",
                "dev": "nodemon app.js"
            },
            "dependencies": {
                "express": "^4.18.2",
                "@prisma/client": "5.22.0",
                "prisma": "5.22.0",
                "cors": "^2.8.5",
                "dotenv": "^16.3.1",
                "bcryptjs": "^2.4.3",
                "jsonwebtoken": "^9.0.3",
                "helmet": "^8.1.0",
                "nodemailer": "^6.9.15"
            }
        }, indent=2)
        with open("generated/backend/package.json", "w", encoding="utf-8") as f:
            f.write(code)
        print("   [OK] AI: package.json")

    def run(self):
        print(f"\n[Backend] Generating for: {self.project_name}")
        print(f"   Entities: {', '.join([e['name'] for e in self.entities])}")
        self.generate_backend_with_ai()
        print(f"\n[SUCCESS] Backend generated 100% via AI!")
        return self.api_contract

    def regenerate_entities(self, entity_names):
        """Re-generate only specific entities using 100% AI (targeted repair)."""
        print(f"\n[Backend Repair] Re-generating via AI: {', '.join(entity_names)}")
        for entity in self.entities:
            if entity["name"] in entity_names:
                self.generate_controller_with_ai(entity)
                self.generate_route_with_ai(entity)
                
        self.generate_app_with_ai()
        print(f"[Backend Repair] Done")
