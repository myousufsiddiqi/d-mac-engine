import os
import json
import time
import requests
import re
import hashlib
from typing import Optional, Any
from dotenv import load_dotenv

from utils.model_router import resolve_model, ModelTier
from utils.observability import record_llm_generation

load_dotenv()

_PROMPT_CACHE = {}


def _get_groq_keys():
    """Return ordered list of unique configured Groq API keys (GROQ_API_KEY, GROQ_API_KEY_2, ...)."""
    keys = []
    for var in ("GROQ_API_KEY", "GROQ_API_KEY_2", "GROQ_API_KEY_3"):
        val = (os.getenv(var) or "").strip()
        if val and val not in keys:
            keys.append(val)
    return keys



def call_gemini(prompt: str, expect_json: bool = False, max_tokens: int = 3500) -> Optional[Any]:
    """Call Google Gemini API with native JSON mode and high context capacity."""
    gemini_key = os.getenv("GEMINI_API_KEY")
    if not gemini_key:
        return None
    models = [os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"), "gemini-3.5-flash"]
    for m in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={gemini_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "maxOutputTokens": max_tokens,
                "temperature": 0.2
            }
        }
        if expect_json:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        try:
            r = requests.post(url, json=payload, timeout=75)
            if r.status_code == 200:
                resp_json = r.json()
                candidates = resp_json.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts:
                        non_thought = [p.get("text", "") for p in parts if not p.get("thought") and p.get("text")]
                        text = "\n".join(non_thought).strip() if non_thought else parts[0].get("text", "")
                        if expect_json:
                            parsed = extract_json(text)
                            if parsed:
                                return parsed
                        if text:
                            return text
            elif r.status_code == 503:
                print(f"   [GEMINI] Model {m} high demand (503). Trying next model...")
                continue
            else:
                print(f"   [GEMINI] Model {m} status {r.status_code}: {r.text[:120]}")
        except Exception as e:
            print(f"   [GEMINI] Model {m} notice: {e}")
            continue
    return None


def _cache_key(model: str, prompt: str, expect_json: bool) -> str:
    raw = f"{model}::{expect_json}::{prompt.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def extract_json(text: str):
    try:
        start = text.find('{')
        end = text.rfind('}')
        if start != -1 and end != -1:
            return json.loads(text[start:end+1])

        start_arr = text.find('[')
        end_arr = text.rfind(']')
        if start_arr != -1 and end_arr != -1:
            return json.loads(text[start_arr:end_arr+1])
    except:
        pass
    return None


def clean_code(text: str) -> str:
    """Extract code from markdown blocks"""
    if "```" in text:
        parts = text.split("```")
        for i in range(1, len(parts), 2):
            if len(parts[i].strip()) > 20:
                block = parts[i].strip()
                first_nl = block.find("\n")
                if first_nl != -1 and first_nl < 20 and not block[:first_nl].strip().startswith(("import", "//", "/*", "const", "function", "export")):
                    block = block[first_nl + 1:]
                return block.strip()
    return text.strip()


def call_ai(
    prompt: str,
    max_tokens: int = 2000,
    temperature: float = 0.2,
    expect_json: bool = False,
    max_retries: int = 4,
    model: Optional[str] = None,
    trace: Optional[Any] = None,
    step_name: str = "llm_generation",
    prefer_groq: bool = False
):
    groq_keys = _get_groq_keys()
    key_idx = 0
    api_key = groq_keys[0] if groq_keys else None
    selected_model = model or resolve_model(ModelTier.FAST)
    cache_model = f"{selected_model}::groq" if prefer_groq else selected_model
    cache_key = _cache_key(cache_model, prompt, expect_json)
    if cache_key in _PROMPT_CACHE:
        return _PROMPT_CACHE[cache_key]

    # Dual-Engine: Use Gemini for creative frontend landing, complex JSX, or self-healing (unless retry forces Groq)
    if (not prefer_groq) and (any(w in step_name.lower() for w in ["home", "self_heal", "heal", "creative", "landing", "frontend"]) or max_tokens >= 4000) and os.getenv("GEMINI_API_KEY"):
        print(f"   [DUAL-ENGINE] Routing {step_name} to Google Gemini...")
        gemini_tokens = max(max_tokens, 7500)
        gemini_res = call_gemini(prompt, expect_json=expect_json, max_tokens=gemini_tokens)
        if gemini_res:
            _PROMPT_CACHE[cache_key] = gemini_res
            return gemini_res
        print("   [DUAL-ENGINE] Gemini busy; falling over to Groq LPU engine...")

    if not api_key:
        print("[WARN] GROQ_API_KEY not found!")
        return None

    for attempt in range(max_retries):
        start_time = time.time()
        try:
            messages = [{"role": "user", "content": prompt}]
            if expect_json:
                messages = [
                    {"role": "system", "content": "You are a software architect. Output valid json."},
                    {"role": "user", "content": prompt}
                ]
            payload = {
                "model": selected_model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens
            }
            if "gpt-oss" in selected_model:
                payload["reasoning_effort"] = "low"
            if expect_json:
                payload["response_format"] = {"type": "json_object"}

            response = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json"
                },
                json=payload,
                timeout=60
            )

            latency = round(time.time() - start_time, 3)

            if response.status_code == 200:
                resp_json = response.json()
                content = resp_json["choices"][0]["message"]["content"]
                usage = resp_json.get("usage", {})

                # Record in Langfuse
                record_llm_generation(
                    trace=trace,
                    name=step_name,
                    model=selected_model,
                    prompt=prompt,
                    output=content,
                    usage=usage,
                    latency_seconds=latency
                )

                if expect_json:
                    parsed = extract_json(content)
                    if parsed:
                        _PROMPT_CACHE[cache_key] = parsed
                        return parsed
                    else:
                        print("[WARN] AI returned invalid JSON. Retrying...")
                else:
                    _PROMPT_CACHE[cache_key] = content
                    return content
            else:
                if "response_format" in str(response.text) and expect_json:
                    del payload["response_format"]
                    retry_res = requests.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json"
                        },
                        json=payload,
                        timeout=60
                    )
                    if retry_res.status_code == 200:
                        retry_json = retry_res.json()
                        content = retry_json["choices"][0]["message"]["content"]
                        usage = retry_json.get("usage", {})
                        record_llm_generation(
                            trace=trace,
                            name=step_name,
                            model=selected_model,
                            prompt=prompt,
                            output=content,
                            usage=usage,
                            latency_seconds=round(time.time() - start_time, 3)
                        )
                        parsed = extract_json(content)
                        if parsed:
                            _PROMPT_CACHE[cache_key] = parsed
                            return parsed

                if response.status_code in (429, 413) or "rate_limit_exceeded" in str(response.text):
                    # First rotate to backup Groq API key if configured (doubles daily/minute quota instantly)
                    if len(groq_keys) > 1 and key_idx + 1 < len(groq_keys):
                        key_idx += 1
                        api_key = groq_keys[key_idx]
                        print(f"   [FAILOVER] Groq key #{key_idx} rate-limited ({response.status_code}). Rotating to GROQ_API_KEY_{key_idx + 1}...")
                        time.sleep(0.5)
                        continue

                    # Next try rotating to an alternate high-capacity Groq model bucket
                    fallback_models = [
                        "openai/gpt-oss-120b",
                        "qwen/qwen3.8-27b",
                        "openai/gpt-oss-20b",
                    ]
                    next_models = [m for m in fallback_models if m != selected_model]
                    if next_models and attempt < len(next_models):
                        new_model = next_models[attempt % len(next_models)]
                        print(f"   [RATE-LIMIT] {selected_model} TPM/rate limit ({response.status_code}). Switching to {new_model}...")
                        selected_model = new_model
                        max_tokens = min(max_tokens, 3800)
                        time.sleep(1)
                        continue

                    wait_time = 5
                    header_wait = response.headers.get("Retry-After")
                    if header_wait and header_wait.isdigit():
                        wait_time = max(2, int(header_wait) + 1)
                    else:
                        m = re.search(r"try again in (\d+\.?\d*)s", response.text, re.IGNORECASE)
                        if m:
                            wait_time = max(2, int(float(m.group(1))) + 1)
                    print(f"   [RATE-LIMIT] Groq {response.status_code} hit. Pausing {wait_time}s before automatic retry...")
                    time.sleep(wait_time)
                    continue
                else:
                    print(f"[WARN] API Error ({response.status_code}): {response.text}")

        except Exception as e:
            print(f"[WARN] AI Exception: {e}")

        time.sleep(3)

    return None


def call_ai_structured(
    prompt: str,
    response_model: type,
    max_tokens: int = 2000,
    temperature: float = 0.2,
    max_retries: int = 3,
    model: Optional[str] = None,
    trace: Optional[Any] = None,
    step_name: str = "structured_llm_call"
):
    """
    Call AI and validate output directly using a Pydantic model.
    Implements bounded recovery: if validation fails, feedback is supplied to the model.
    Records token usage and latency in Langfuse if trace is active.
    Returns (validated_instance, error_message).
    """
    groq_keys = _get_groq_keys()
    key_idx = 0
    api_key = groq_keys[0] if groq_keys else None
    selected_model = model or resolve_model(ModelTier.FAST)
    cache_key = _cache_key(selected_model, prompt, True)
    if cache_key in _PROMPT_CACHE:
        return _PROMPT_CACHE[cache_key], None

    # Dual-Engine: Route structured architectural planning to Google Gemini first
    if os.getenv("GEMINI_API_KEY"):
        try:
            print(f"   [DUAL-ENGINE] Routing {step_name} to Google Gemini Architect...")
            gemini_data = call_gemini(prompt, expect_json=True, max_tokens=max_tokens)
            if gemini_data:
                try:
                    validated = response_model.model_validate(gemini_data)
                    _PROMPT_CACHE[cache_key] = validated
                    print(f"   [DUAL-ENGINE] Gemini Architect successfully validated {response_model.__name__}!")
                    return validated, None
                except Exception as ve:
                    print(f"   [DUAL-ENGINE] Gemini schema note: {ve}. Falling over to Groq LPU engine...")
            else:
                print(f"   [DUAL-ENGINE] Gemini busy or unavailable; falling over to Groq LPU engine...")
        except Exception as ge:
            print(f"   [DUAL-ENGINE] Gemini notice: {ge}. Falling over to Groq LPU engine...")

    if not api_key:
        print("[WARN] GROQ_API_KEY not found!")
        return None, "GROQ_API_KEY not configured"

    current_prompt = prompt
    last_error = None

    for attempt in range(max_retries):
        start_time = time.time()
        try:
            payload = {
                "model": selected_model,
                "messages": [
                    {"role": "system", "content": "You are a software architect. Output valid json adhering strictly to the requested schema."},
                    {"role": "user", "content": current_prompt}
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
                "response_format": {"type": "json_object"}
            }
            if "gpt-oss" in selected_model:
                payload["reasoning_effort"] = "low"

            response = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json"
                },
                json=payload,
                timeout=60
            )

            latency = round(time.time() - start_time, 3)

            if response.status_code == 200:
                resp_json = response.json()
                content = resp_json["choices"][0]["message"]["content"]
                usage = resp_json.get("usage", {})

                # Record in Langfuse
                record_llm_generation(
                    trace=trace,
                    name=step_name,
                    model=selected_model,
                    prompt=current_prompt,
                    output=content,
                    usage=usage,
                    latency_seconds=latency
                )

                parsed = extract_json(content)
                if not parsed:
                    last_error = "Response did not contain valid JSON"
                    current_prompt = (
                        f"{prompt}\n\n[Correction Notice]: Output was not valid JSON. "
                        "Return ONLY a valid JSON object matching the requested schema."
                    )
                    time.sleep(2)
                    continue

                try:
                    validated = response_model.model_validate(parsed)
                    _PROMPT_CACHE[cache_key] = validated
                    return validated, None
                except Exception as ve:
                    last_error = f"Schema validation error: {ve}"
                    print(f"   [WARN] Schema validation error on attempt {attempt + 1}: {ve}")
                    current_prompt = (
                        f"{prompt}\n\n[Correction Notice]: The previous response failed Pydantic validation:\n{ve}\n"
                        "Please fix these fields and return valid JSON adhering strictly to the schema."
                    )
                    time.sleep(2)
                    continue
            elif response.status_code == 429:
                if len(groq_keys) > 1 and key_idx + 1 < len(groq_keys):
                    key_idx += 1
                    api_key = groq_keys[key_idx]
                    print(f"   [FAILOVER] Groq key #{key_idx} hit 429. Rotating to GROQ_API_KEY_{key_idx + 1}...")
                    time.sleep(0.5)
                    continue
                wait_time = 5
                header_wait = response.headers.get("Retry-After")
                if header_wait and header_wait.isdigit():
                    wait_time = max(2, int(header_wait) + 1)
                else:
                    m = re.search(r"try again in (\d+\.?\d*)s", response.text, re.IGNORECASE)
                    if m:
                        wait_time = max(2, int(float(m.group(1))) + 1)
                print(f"   [RATE-LIMIT] Groq 429 hit. Pausing {wait_time}s before automatic retry...")
                time.sleep(wait_time)
                continue
            else:
                if "response_format" in str(response.text):
                    del payload["response_format"]
                    retry_res = requests.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json"
                        },
                        json=payload,
                        timeout=60
                    )
                    if retry_res.status_code == 200:
                        retry_json = retry_res.json()
                        content = retry_json["choices"][0]["message"]["content"]
                        usage = retry_json.get("usage", {})
                        record_llm_generation(
                            trace=trace,
                            name=step_name,
                            model=selected_model,
                            prompt=current_prompt,
                            output=content,
                            usage=usage,
                            latency_seconds=round(time.time() - start_time, 3)
                        )
                        parsed = extract_json(content)
                        if parsed:
                            try:
                                validated = response_model.model_validate(parsed)
                                _PROMPT_CACHE[cache_key] = validated
                                return validated, None
                            except Exception as ve:
                                last_error = f"Schema validation error: {ve}"

                last_error = f"API Error ({response.status_code}): {response.text[:200]}"
                print(f"[WARN] API Error ({response.status_code})")
        except Exception as e:
            last_error = str(e)
            print(f"[WARN] AI Exception: {e}")
        time.sleep(2)

    return None, last_error
