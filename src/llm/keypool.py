"""Gemini access for the dispatcher: key pool, model pool, disk cache, replay mode.  Secrets live ONLY in .env, never here.

  KeyPool     round-robin over the API keys; a key that is rate-limited is put on a cooldown that grows exponentially (with jitter)
              and resets on success; a key that keeps failing is skipped for longer; a key rejected as invalid is skipped for good.
  ModelPool   GEMINI_MODEL is a comma list: the FIRST model is primary for EVERY request; the others are only fallbacks, used for a
              request when the primary fails with quota, rate-limit (after the keys were tried), unavailable or not-found errors.
              A model that returns not-found is DROPPED from the rotation (and reported). Every answer records the model and the
              key INDEX that produced it (never the key).
  Cache       one JSON file per call in src/llm/cache/, keyed by sha256(model, system prompt, conversation so far, tools, request id,
              temperature). Temperature is 0. The cache holds no keys and is committed, so reruns are free and reproducible.
  Replay      (default, no network, no key): answers come only from the cache; a missing entry raises CacheMiss.
  Live        (--live): cache first, then real calls, which are written to the cache.

SDK: `google-genai` (the current official one; `google-generativeai` is deprecated). The agent loop is our own, so no LangChain is needed.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = Path(__file__).resolve().parent / "cache"
REQUEST_TIMEOUT_MS = 25_000       # one Gemini call; without it a dead connection blocks for minutes
PLACEHOLDER_KEYS = {"", "key1", "key2", "key3", "your_key_here"}


# ------------------------------------------------------------------ data
@dataclass
class LLMResponse:
    text: str = ""
    calls: list = field(default_factory=list)       # [{"name": str, "args": dict}]
    raw: dict | None = None                          # provider content (kept so thought signatures survive a live round trip)
    usage: dict = field(default_factory=dict)


class LLMError(Exception):
    def __init__(self, kind, message=""):
        super().__init__(f"{kind}: {message}")
        self.kind, self.message = kind, message


class CacheMiss(LLMError):
    def __init__(self, request_id, models):
        super().__init__("cache_miss", f"no cached answer for request {request_id!r} with models {list(models)}; "
                                       "run with --live (needs GEMINI_API_KEYS in .env) to create it")


def classify_error(exc):
    """Map an exception from the SDK (or a fake client) to one of: rate_limit quota unavailable not_found auth bad_request other."""
    if isinstance(exc, LLMError):
        return exc.kind
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = (str(getattr(exc, "message", "")) or str(exc)).lower()
    if code == 429 or status == "RESOURCE_EXHAUSTED":
        return "quota" if any(w in msg for w in ("perday", "per day", "daily", "limit: 0", "exceeded your current quota")) else "rate_limit"
    if code == 404 or status == "NOT_FOUND":
        return "not_found"
    if code in (500, 502, 503, 504) or status in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED"):
        return "unavailable"
    if code in (401, 403) or status in ("PERMISSION_DENIED", "UNAUTHENTICATED") or "api key" in msg:
        return "auth"
    if code == 400 or status == "INVALID_ARGUMENT":
        return "bad_request"
    # connection problems, also those wrapped by the http library (httpx.ConnectError, ReadTimeout ... all derive from TransportError)
    if isinstance(exc, OSError) or any(c.__name__ == "TransportError" for c in type(exc).__mro__):
        return "unavailable"
    return "other"


def redact(text, keys):
    """Remove every key value from a string (used before anything is logged or written)."""
    for k in keys:
        if k and len(k) >= 8:
            text = text.replace(k, "***")
    return re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "***", text)


# ------------------------------------------------------------------ cache
def cache_key(model, system, turns, tools, request_id, temperature):
    simple = [{"role": t["role"], "parts": t["parts"]} for t in turns]       # 'raw' provider blobs are not part of the key
    blob = json.dumps({"model": model, "system": system, "turns": simple, "tools": tools, "request_id": request_id,
                       "temperature": temperature}, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(blob.encode()).hexdigest()


class Cache:
    def __init__(self, directory=CACHE_DIR):
        self.dir = Path(directory)

    def get(self, key):
        f = self.dir / f"{key}.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None

    def put(self, key, entry):
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / f"{key}.json").write_text(json.dumps(entry, sort_keys=True, indent=1, ensure_ascii=True), encoding="utf-8")


# ------------------------------------------------------------------ keys
class KeyPool:
    """Round-robin keys with exponential backoff + jitter. `clock`, `sleep` and `rng` are injectable so tests need no real time."""

    def __init__(self, keys, base_delay=2.0, max_delay=300.0, quota_delay=3600.0, jitter=0.25, min_interval=0.0, max_wait=90.0,
                 clock=time.monotonic, sleep=time.sleep, rng=None):
        self._keys = list(keys)
        self.base_delay, self.max_delay, self.quota_delay, self.jitter = base_delay, max_delay, quota_delay, jitter
        self.min_interval, self.max_wait = min_interval, max_wait
        self.clock, self.sleep, self.rng = clock, sleep, rng or random.Random(0)
        n = len(self._keys)
        # Rate limits are per MODEL per key, so cooldown / failure state is kept per scope (the model name; None = default scope).
        self._scopes = {None: ([0.0] * n, [0] * n)}
        self.dead = [False] * n                # rejected as invalid (for every model)
        self.last_used = [-1e9] * n
        self.uses = [0] * n
        self._next = 0

    @classmethod
    def from_env(cls, **kw):
        """Read the keys from .env / the environment. Values are never printed.
        Two forms are accepted and merged (duplicates dropped, order kept):
          GEMINI_API_KEYS=k1,k2,k3          (comma list)
          GEMINI_API_KEY_1=k1 ... GEMINI_API_KEY_<n>=kn   (one per line, numbered from 1; gaps allowed)
        Empty and placeholder values are ignored."""
        try:
            from dotenv import load_dotenv
            load_dotenv(ROOT / ".env")
        except ImportError:
            pass
        keys = [k.strip() for k in os.environ.get("GEMINI_API_KEYS", "").split(",")]
        numbered = sorted((int(name.rsplit("_", 1)[1]), value.strip()) for name, value in os.environ.items()
                          if name.startswith("GEMINI_API_KEY_") and name.rsplit("_", 1)[1].isdigit())
        keys += [value for _, value in numbered]
        unique = list(dict.fromkeys(k for k in keys if k not in PLACEHOLDER_KEYS))
        return cls(unique, **kw)

    def _s(self, scope):
        if scope not in self._scopes:
            n = len(self._keys)
            self._scopes[scope] = ([0.0] * n, [0] * n)
        return self._scopes[scope]

    @property
    def until(self):                           # cooldown end per key, default scope
        return self._s(None)[0]

    @property
    def fails(self):                           # consecutive failures per key, default scope
        return self._s(None)[1]

    def __len__(self):
        return len(self._keys)

    def __repr__(self):
        return f"KeyPool({len(self._keys)} keys)"          # never the values

    @property
    def values(self):
        return list(self._keys)

    def key(self, idx):
        return self._keys[idx]

    def next_key(self, scope=None):
        """Index of the next usable key (round-robin), waiting (up to max_wait) for a cooldown to end; None if none is usable."""
        until = self._s(scope)[0]
        n = len(self._keys)
        if n == 0:
            return None
        for _ in range(2):
            now = self.clock()
            for step in range(n):
                i = (self._next + step) % n
                if not self.dead[i] and until[i] <= now:
                    self._next = (i + 1) % n
                    gap = self.min_interval - (now - self.last_used[i])
                    if gap > 0:
                        self.sleep(gap)
                    self.last_used[i] = self.clock()
                    self.uses[i] += 1
                    return i
            alive = [until[i] for i in range(n) if not self.dead[i]]
            if not alive:
                return None
            wait = min(alive) - now
            if wait > self.max_wait:
                return None
            self.sleep(max(wait, 0.0))
        return None

    def success(self, i, scope=None):
        until, fails = self._s(scope)
        fails[i] = 0
        until[i] = 0.0

    def failure(self, i, kind, scope=None):
        """Record a failed call. rate_limit: exponential cooldown with jitter; quota: long cooldown; auth: dead for good;
        unavailable / other: short cooldown. A key that keeps failing waits longer each time (up to max_delay)."""
        if kind == "auth":
            self.dead[i] = True
            return
        until, fails = self._s(scope)
        fails[i] += 1
        base = self.quota_delay if kind == "quota" else self.base_delay * (2 ** (fails[i] - 1))
        delay = min(base, self.quota_delay if kind == "quota" else self.max_delay)
        until[i] = self.clock() + delay * (1 + self.jitter * self.rng.random())

    def usable(self):
        return sum(1 for i in range(len(self._keys)) if not self.dead[i])


def model_list_from_env():
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    return [m.strip() for m in os.environ.get("GEMINI_MODEL", "").split(",") if m.strip()]


# ------------------------------------------------------------------ real client (google-genai)
class GeminiClient:
    """One Gemini client per key. generate() returns an LLMResponse or raises the SDK's error (classified by the ModelPool)."""

    def __init__(self, api_key):
        from google import genai
        self._genai = genai
        from google.genai import types
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))

    def generate(self, model, system, turns, tools, temperature=0.0):
        from google.genai import types
        contents = []
        for t in turns:
            if t.get("raw") is not None and t["role"] == "model":
                contents.append(types.Content.model_validate(t["raw"]))
                continue
            parts = []
            for p in t["parts"]:
                if "text" in p:
                    parts.append(types.Part(text=p["text"]))
                elif "function_call" in p:
                    parts.append(types.Part(function_call=types.FunctionCall(name=p["function_call"]["name"], args=p["function_call"]["args"])))
                else:
                    fr = p["function_response"]
                    parts.append(types.Part.from_function_response(name=fr["name"], response=fr["response"]))
            contents.append(types.Content(role=t["role"], parts=parts))
        decls = [types.FunctionDeclaration(name=d["name"], description=d["description"], parameters_json_schema=d["parameters"]) for d in tools]
        cfg = types.GenerateContentConfig(system_instruction=system, tools=[types.Tool(function_declarations=decls)], temperature=temperature,
                                          automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        resp = self.client.models.generate_content(model=model, contents=contents, config=cfg)
        cand = resp.candidates[0] if resp.candidates else None
        text, calls = "", []
        if cand is not None and cand.content is not None and cand.content.parts:
            for p in cand.content.parts:
                if getattr(p, "function_call", None):
                    calls.append({"name": p.function_call.name, "args": dict(p.function_call.args or {})})
                elif getattr(p, "text", None) and not getattr(p, "thought", False):
                    text += p.text
        usage = {}
        if getattr(resp, "usage_metadata", None):
            um = resp.usage_metadata
            usage = {"prompt": um.prompt_token_count, "output": um.candidates_token_count}
        raw = cand.content.model_dump(mode="json", exclude_none=True) if cand is not None and cand.content is not None else None
        return LLMResponse(text=text.strip(), calls=calls, raw=raw, usage=usage)


# ------------------------------------------------------------------ the model pool
class ModelPool:
    """generate(request_id, system, turns, tools) -> (LLMResponse, meta). meta = {model, key_index, cached, attempts, fallback}.

    mode "replay": cache only (no network, no keys). mode "live": cache first, then real calls with key rotation and model fallback.
    `client_factory(api_key)` returns an object with generate(model, system, turns, tools, temperature); tests pass a fake one.
    """

    def __init__(self, models, keypool=None, mode="replay", cache=None, client_factory=GeminiClient, temperature=0.0,
                 sleep=time.sleep, max_attempts_per_model=None, unavailable_retries=2):
        self.models = list(models)
        self.keypool, self.mode, self.cache = keypool, mode, cache or Cache()
        self.client_factory, self.temperature, self.sleep = client_factory, temperature, sleep
        self.unavailable_retries = unavailable_retries
        self.max_attempts = max_attempts_per_model
        self.dropped = {}              # model -> reason (not found)
        self.calls = []                # one meta dict per generate()
        self._clients = {}

    def _client(self, idx):
        if idx not in self._clients:
            self._clients[idx] = self.client_factory(self.keypool.key(idx))
        return self._clients[idx]

    def _cached(self, request_id, system, turns, tools):
        for m in self.models:
            e = self.cache.get(cache_key(m, system, turns, tools, request_id, self.temperature))
            if e is not None:
                r = e["response"]
                return LLMResponse(r["text"], r["calls"], r.get("raw"), r.get("usage", {})), {
                    "model": e["model"], "key_index": e["key_index"], "cached": True, "attempts": 0, "fallback": m != self.models[0]}
        return None

    def generate(self, request_id, system, turns, tools):
        hit = self._cached(request_id, system, turns, tools)
        if hit:
            self.calls.append(hit[1])
            return hit
        if self.mode != "live":
            raise CacheMiss(request_id, self.models)
        if not self.keypool or self.keypool.usable() == 0:
            raise LLMError("no_keys", "live mode needs at least one real key in GEMINI_API_KEYS (.env)")
        last = None
        for mi, model in enumerate(self.models):
            if model in self.dropped:
                continue
            attempts, unav = 0, 0
            limit = self.max_attempts or (3 * len(self.keypool) + 3)
            while attempts < limit:
                idx = self.keypool.next_key(model)
                if idx is None:
                    last = LLMError("rate_limit", "no key available right now")
                    break
                attempts += 1
                try:
                    resp = self._client(idx).generate(model, system, turns, tools, self.temperature)
                except Exception as e:                                   # classified below; fatal kinds are re-raised
                    kind = classify_error(e)
                    last = e
                    if kind in ("rate_limit", "quota"):
                        self.keypool.failure(idx, kind, model)
                        continue                                          # try the next key for the SAME model
                    if kind == "unavailable":
                        self.keypool.failure(idx, kind, model)
                        unav += 1
                        if unav > self.unavailable_retries:
                            break                                         # give up on this model -> fallback
                        self.sleep(1.0 * unav)
                        continue
                    if kind == "not_found":
                        self.dropped[model] = redact(str(e), self.keypool.values)[:200]
                        break                                             # drop the model -> fallback
                    if kind == "auth":
                        self.keypool.failure(idx, "auth")                 # this key is invalid: skip it for good
                        continue
                    raise LLMError(kind, redact(str(e), self.keypool.values)[:300]) from None
                self.keypool.success(idx, model)
                meta = {"model": model, "key_index": idx, "cached": False, "attempts": attempts, "fallback": mi > 0}
                self.cache.put(cache_key(model, system, turns, tools, request_id, self.temperature), {
                    "model": model, "key_index": idx, "request_id": request_id, "temperature": self.temperature,
                    "response": {"text": resp.text, "calls": resp.calls, "raw": resp.raw, "usage": resp.usage}})
                self.calls.append(meta)
                return resp, meta
        raise LLMError("all_models_failed", redact(str(last), self.keypool.values)[:300] if last else "no model could answer")
