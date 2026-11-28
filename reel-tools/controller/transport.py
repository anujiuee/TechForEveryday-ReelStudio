"""Authenticated, bounded free-router calls; private receipts contain actual replies."""
from public_runtime import runtime_path
import base64
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from store import Journal, atomic, canonical
from routes import candidates, pinned_route
from hard_http import RouterHTTPFailure,request as hard_request

BASE_URL = "http://127.0.0.1:3001/v1"
CLIENT = Path(runtime_path('REEL_ROUTER_CLIENT'))
INVENTORY = Path(runtime_path('REEL_ROUTER_INVENTORY'))
PROFILES = {"auto:reelstudio", *["auto:reelstudio-" + x for x in ("writing", "code", "vision", "av")]}
CANDIDATES = {
    "planner": ["qwen3.8-27b", "auto:reelstudio-writing", "reflection-beam-1.0", "nemotron-3-ultra-550b", "auto:reelstudio"],
    "writing": ["qwen3.8-27b", "reflection-beam-1.0", "nemotron-3-ultra-550b", "auto:reelstudio-writing"],
    "code": ["qwen3.8-27b", "nemotron-3-ultra-550b", "auto:reelstudio-code"],
    "review": ["gemini-3.6-flash", "gemini-3.5-flash-lite", "nemotron-3-ultra-550b", "qwen3.8-27b", "auto:reelstudio-writing"],
    "vision": ["nemotron-3.5-super-vl", "gemini-3.6-flash", "auto:reelstudio-vision"],
    "av": ["gemini-3.5-flash-lite", "gemini-3.6-flash", "auto:reelstudio-av"],
}
MODELS = PROFILES | {m for values in CANDIDATES.values() for m in values}


class ModelsUnavailable(RuntimeError):
    def __init__(self,errors,retry_at):
        self.errors=errors;self.retry_at=retry_at
        super().__init__('MODEL_BLOCKED: suitable free routes unavailable; '+json.dumps(errors))

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Router redirects are forbidden")


def parsed_reply(record):
    if record.get("kind") != "model" or record.get("finish_reason") != "stop":
        raise ValueError("A complete recorded model response is required")
    text = record["content"].strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object from reviewer")
    return value


def media_digests(messages):
    result = []
    for message in messages:
        parts = message.get("content")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if "video_url" in part:
                raise ValueError("Use MIME-preserving image_url for this router's video adapter")
            url = (part.get("image_url") or {}).get("url", "")
            if url.startswith("data:") and ";base64," in url:
                prefix, encoded = url.split(";base64,", 1)
                data = base64.b64decode(encoded, validate=True)
                result.append({"mime": prefix[5:], "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    return result


class FreeRouterClient:
    def __init__(self, state_dir, config_path=CLIENT, opener=None, inventory_path=INVENTORY, clock=time.time):
        self.journal = Journal(state_dir)
        self.config_path = Path(config_path)
        self.inventory_path = Path(inventory_path)
        self.native_transport = opener is None
        self.opener = opener or urllib.request.build_opener(NoRedirect)
        self.clock = clock
        self.on_activity = lambda event: None

    def request(self, role, messages, artifact_hashes=None, family="writing", max_tokens=2400, model=None, timeout=75, exclude_routes=(), policy_sha256=None, validate_response=None, defer_routes=()):
        cfg = json.loads(self.config_path.read_text())
        if cfg.get("baseURL") != BASE_URL or cfg.get("model", cfg.get("profile")) != "auto:reelstudio":
            raise ValueError("The authorized local free-router configuration is required")
        key = cfg.get("apiKey")
        if not isinstance(key, str) or not key:
            raise ValueError("Missing local router authorization")
        available=candidates(family,self.inventory_path) if family in CANDIDATES else []
        if family not in CANDIDATES or (model and model not in CANDIDATES[family] and model not in available):
            raise ValueError("Unapproved free route")
        if not model and defer_routes:
            delayed=[m for m in available if pinned_route(m) in defer_routes];other=[m for m in available if m not in delayed]
            available=other[:4]+delayed+other[4:]
        permitted = {(r["platform"], r["model"]) for r in json.loads(self.inventory_path.read_text())["routes"]}
        media = media_digests(messages)
        cooldown_file = self.journal.path / "cooldowns.json"
        cooldowns = json.loads(cooldown_file.read_text()) if cooldown_file.exists() else {}
        errors = []
        protocol_rejected_routes = set()
        token_budget = min(int(max_tokens),9000)
        validation_hint = None
        request_started = time.monotonic()
        attempt_timeout = min(timeout, {"planner":30,"writing":45,"code":60,"review":60,"vision":75,"av":120}[family])
        total_budget = 600 if family in ["av","vision"] else 480
        attempted_routes=set()
        for selected in ([model] if model else available):
            expected=pinned_route(selected)
            if expected and (expected in attempted_routes or expected in exclude_routes):continue
            if expected:attempted_routes.add(expected)
            if time.monotonic()-request_started>=total_budget:break
            if cooldowns.get(selected, 0) > self.clock():
                continue
            payload = {"model": selected, "stream": False, "max_tokens": token_budget, "messages": messages}
            if protocol_rejected_routes and role=="planner":
                payload["messages"] = messages + [{"role": "user", "content": 'A prior route returned an invalid action. Return ONLY one JSON object, e.g. {"action":"files"} or {"action":"read","path":"brief.json"}. No thoughts, prose, or multiple actions. Repair missing prerequisites before retrying a failed tool. Format/handoff error: '+str(validation_hint or 'invalid action')}]
            if validation_hint and role!='planner':
                payload['messages']=messages+[{'role':'user','content':'Prior route returned invalid file/review syntax. Preserve the original task and factual scope. Repair this format error and return ONLY the requested output: '+validation_hint}]
            if not selected.startswith("llm7:") and any(x in selected.lower() for x in ["gpt-oss","gemini","nemotron","deepseek"]):
                payload["reasoning_effort"] = "low"
            if role=='planner' or role.endswith('_review'):
                payload['response_format']={'type':'json_object'}
                payload['temperature']=0
            started = time.monotonic()
            result = None
            protocol_error = None
            request = urllib.request.Request(BASE_URL + "/chat/completions", data=canonical(payload), headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
            self.on_activity({'type':'model_attempt','role':role,'family':family,'requested_model':selected,'timeout_seconds':attempt_timeout,'at':self.clock()})
            try:
                deadline=max(.05,min(attempt_timeout,total_budget-(time.monotonic()-request_started)))
                if self.native_transport:result=hard_request(payload,self.config_path,deadline)
                else:
                    with self.opener.open(request,timeout=deadline) as response:result=json.load(response)
                route = result.get("_routed_via", {})
                if (route.get("platform"), route.get("model")) not in permitted:
                    raise ValueError("Unverified or unauthorized actual model route")
                if (route.get('platform'),route.get('model')) in exclude_routes:
                    raise ValueError('Creator route cannot act as independent reviewer')
                if expected and (route.get('platform'),route.get('model'))!=expected:
                    raise ValueError('Pinned free route was not honored')
                choice = (result.get("choices") or [{}])[0]
                content = (choice.get("message") or {}).get("content", "")
                if choice.get("finish_reason") != "stop" or not isinstance(content, str) or not content.strip():
                    raise ValueError("incomplete_model_output")
                if (route.get('platform'), route.get('model')) in protocol_rejected_routes:
                    raise ValueError('Previously rejected planner route')
                usage = result.get("usage") or {}
                if float(usage.get("cost") or 0) > 0:
                    raise ValueError("Unexpected nonzero route cost; approval prohibited")
                if validate_response is not None:
                    try:
                        validate_response({"kind":"model", "finish_reason":choice["finish_reason"], "content":content})
                    except (ValueError, KeyError, TypeError) as exc:
                        protocol_error = type(exc).__name__
                        validation_hint = str(exc)[:300]
                        protocol_rejected_routes.add((route['platform'], route['model']))
                        raise ValueError('invalid_planner_protocol' if role=='planner' else 'invalid_response_protocol') from exc
                record = self.journal.put({"kind": "model", "role": role, "requested_model": selected, "actual_route": route, "usage": usage, "finish_reason": choice["finish_reason"], "content": content, "response_sha256": hashlib.sha256(canonical(result)).hexdigest(), "input_sha256": hashlib.sha256(canonical(payload)).hexdigest(), "artifact_hashes": artifact_hashes or {}, "media": media, "seconds": round(time.monotonic() - started, 3), "at": self.clock(),"policy_sha256":policy_sha256})
                return record
            except RouterHTTPFailure as exc:
                delay=exc.info['retry_after_seconds'];cooldowns[selected]=self.clock()+delay
                error={'model':selected,'error':'router_http_error',**exc.info}
            except urllib.error.HTTPError as exc:
                # Provider bodies can echo credentials. Store classification, never raw bodies.
                delay = 60
                try:
                    delay = max(1, min(3600, float(exc.headers.get("Retry-After", "60"))))
                except (TypeError, ValueError):
                    pass
                cooldowns[selected] = self.clock() + delay
                # Classify upstream failures without preserving any raw provider text.
                body=exc.read(65536).decode(errors='replace').lower()
                exc.close()
                category='unknown'
                for label,terms in [('context_budget',['context_length','too large','request too large','tokens per minute']),('daily_quota',['per day','daily','rpd','tpd']),('account_auth',['signup','sign up','invalid api key','unauthorized','authentication failed']),('media_schema',['unsupported','mime','image_url','invalid argument']),('upstream_capacity',['overload','capacity','high demand'])]:
                    if any(term in body for term in terms):category=label;break
                error = {"model": selected, "status": exc.code, "error": "router_http_error",'category':category,'retry_after_seconds':delay}
            except Exception as exc:
                cooldowns[selected] = self.clock() + 30
                error = {"model": selected, "error": type(exc).__name__}
                if isinstance(exc,ValueError) and str(exc) in ["incomplete_model_output","Unverified or unauthorized actual model route","Unexpected nonzero route cost; approval prohibited",'Creator route cannot act as independent reviewer','Pinned free route was not honored']:error["reason"]=str(exc)
                if protocol_error:
                    error.update(reason='invalid_review_evidence' if protocol_error=='ReviewProtocolError' else 'workflow_action_rejected' if protocol_error=='WorkflowActionError' else 'invalid_planner_protocol' if role=='planner' else 'invalid_response_protocol', protocol_error=protocol_error, validation_error=validation_hint, content=content)
                if "result" in locals() and isinstance(result,dict):
                    c=(result.get("choices") or [{}])[0];error.update(finish_reason=c.get("finish_reason"),actual_route=result.get("_routed_via"),usage=result.get("usage"))
            if isinstance(result,dict) and (result.get('choices') or [{}])[0].get('finish_reason')=='length':
                token_budget=min(9000,max(token_budget+1000,token_budget*2))
            errors.append({k:v for k,v in error.items() if k not in ["content","usage"]})
            self.journal.put({"kind": "model_failure", "role": role, **error, "at": self.clock()})
            atomic(cooldown_file, cooldowns)
            self.on_activity({"type":"model_fallback","role":role,"requested_model":selected,"reason":error.get("reason",error.get("category",error["error"])),"at":self.clock()})
        future=[t for m,t in cooldowns.items() if m in available and t>self.clock()]
        raise ModelsUnavailable(errors,max(self.clock()+5,min(future) if future else self.clock()+30))


def attach(path, mime):
    return {"type": "image_url", "image_url": {"url": "data:" + mime + ";base64," + base64.b64encode(Path(path).read_bytes()).decode()}}

