"""AI service: provider abstraction with NVIDIA NIM (OpenAI-compatible) provider."""
import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Generator

import requests

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

MSG_TIMEOUT = "AI સેવા ધીમી છે. થોડા સમય પછી ફરી પ્રયાસ કરો."


class AIServiceError(RuntimeError):
    """Provider failure with a stable machine-readable code.

    The chat SSE stream surfaces ``message`` to the student and logs ``code``
    plus ``detail``, so a failure names its cause instead of every case
    collapsing into one generic "કંઈક સમસ્યા આવી છે".
    """

    def __init__(self, code: str, message: str, detail: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


def _classify_http(status: int | None) -> tuple[str, str]:
    """Map an upstream HTTP status to (code, student-facing Gujarati message)."""
    if status in (401, 403):
        return "ai_auth", "AI સેવાની ચાવી માન્ય નથી. કૃપા કરીને એડમિનને જાણ કરો."
    if status == 404:
        return "ai_model", "AI મોડેલ ઉપલબ્ધ નથી. કૃપા કરીને એડમિનને જાણ કરો."
    if status in (400, 422):
        # The provider rejects the request itself (e.g. an unsupported body
        # field) — not a transient outage, so it must not read as "unavailable".
        return "ai_request", "AI વિનંતી સ્વીકારી શકાઈ નથી. થોડીવાર પછી ફરી પ્રયાસ કરો."
    if status == 413:
        return "ai_payload", "પ્રશ્ન ખૂબ મોટો છે. ટૂંકો પ્રશ્ન પૂછીને ફરી પ્રયાસ કરો."
    if status == 429:
        return "ai_rate_limit", "AI સેવા પર ભાર વધારે છે. થોડીવાર પછી ફરી પ્રયાસ કરો."
    if status is not None:
        return "ai_unavailable", "AI સેવા હાલમાં ઉપલબ્ધ નથી. થોડીવાર પછી ફરી પ્રયાસ કરો."
    return "ai_error", "AI સેવામાં સમસ્યા. થોડીવાર પછી ફરી પ્રયાસ કરો."


def _post_json(session: "requests.Session", url: str, headers: dict, payload: dict, **kw):
    """POST with raw UTF-8 body. requests' json= uses ensure_ascii=True, which
    turns every Gujarati char into a 6-byte \\uXXXX escape and triples payload
    size (breaks Groq's request-size cap)."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {**headers, "Content-Type": "application/json"}
    return session.post(url, data=body, headers=headers, **kw)


class AIProvider(ABC):
    name = "base"

    @abstractmethod
    def chat(self, messages: list[dict], model: str | None = None,
             temperature: float = 0.3, max_tokens: int = 1500,
             stream: bool = False) -> Generator[str, None, None] | str:
        ...

    @abstractmethod
    def embed(self, texts: list[str], input_type: str = "query") -> list[list[float]]:
        ...


class NVIDIAProvider(AIProvider):
    """NVIDIA NIM — OpenAI-compatible endpoint (integrate.api.nvidia.com/v1)."""
    name = "nvidia"

    def __init__(self, api_key: str, base_url: str):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._session = requests.Session()

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    @staticmethod
    def _payload(model: str, messages: list[dict], temperature: float,
                 max_tokens: int, stream: bool) -> dict:
        payload: dict = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }
        # Nemotron models: disable thinking so content is clean student-facing text.
        # The hosted NIM schema is additionalProperties=false and answers any
        # unknown field with HTTP 400 "Unsupported parameter(s)" — on EVERY call.
        # The documented switch is chat_template_kwargs.enable_thinking; the older
        # {"thinking": false} spelling is what made the tutor report "AI સેવા
        # હાલમાં ઉપલબ્ધ નથી" for even a plain "Hi".
        if "nemotron" in model.lower():
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        return payload

    @staticmethod
    def _candidate_models(model: str) -> list[str]:
        """The configured model first, then the fallbacks it degrades to.

        A model id can stop being served for an account (NVIDIA returned 404 for
        nvidia/nemotron-3-super-120b-a12b) or be rejected outright. Falling
        forward keeps the tutor answering instead of failing every request.
        """
        models = [model]
        for fallback in settings.ai_model_fallback_list:
            if fallback not in models:
                models.append(fallback)
        return models

    def chat(
        self,
        messages: list[dict],
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1500,
        stream: bool = False,
    ):
        model = model or settings.ai_model
        url = f"{self.base_url}/chat/completions"
        if stream:
            return self._stream_response(
                url, self._payload(model, messages, temperature, max_tokens, True))

        errors: list[AIServiceError] = []
        for candidate in self._candidate_models(model):
            body = self._payload(candidate, messages, temperature, max_tokens, False)
            for strip_extras in (False, True):
                if strip_extras:
                    # A provider that rejects an optional field still answers a
                    # plain OpenAI body, so drop the extras before giving up.
                    body.pop("chat_template_kwargs", None)
                try:
                    return self._chat_once(url, body)
                except AIServiceError as exc:
                    errors.append(exc)
                    logger.warning("AI model %s failed [%s]: %s",
                                   candidate, exc.code, exc.detail or exc.message)
                    if exc.code in ("ai_auth", "ai_payload"):
                        raise  # key or question size: another model cannot help
                    if exc.code == "ai_request" and not strip_extras:
                        continue
                    break
        raise errors[0]

    def _chat_once(self, url: str, payload: dict) -> dict:
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = _post_json(self._session, url, self._headers(), payload,
                                  timeout=settings.ai_request_timeout)
            except requests.Timeout as exc:
                last_exc = exc
                time.sleep(1.5 * (attempt + 1))
                continue
            except requests.RequestException as exc:
                last_exc = exc
                time.sleep(1.5 * (attempt + 1))
                continue
            # NVIDIA free tier also signals transient overload with plain 500s
            if resp.status_code in (429, 500, 502, 503, 504):
                last_exc = RuntimeError(f"AI HTTP {resp.status_code}: {resp.text[:200]}")
                time.sleep(1.5 * (attempt + 1))
                continue
            if resp.status_code >= 400:
                code, message = _classify_http(resp.status_code)
                raise AIServiceError(code, message,
                                     detail=f"HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            # Some errors arrive as HTTP 200 with an error body instead of an error status
            if isinstance(data, dict) and data.get("error"):
                err = data["error"]
                detail = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                code, message = _classify_http(400)
                raise AIServiceError(code, message, detail=str(detail)[:300])
            content = data["choices"][0]["message"].get("content") or ""
            usage = data.get("usage", {}) or {}
            return {"content": content, "tokens": usage.get("total_tokens", 0)}
        if isinstance(last_exc, requests.Timeout):
            raise AIServiceError("ai_timeout", MSG_TIMEOUT, detail=str(last_exc)) from last_exc
        code, message = _classify_http(503)
        raise AIServiceError(code, message, detail=str(last_exc)) from last_exc

    def _stream_response(self, url: str, payload: dict) -> Generator[str, None, None]:
        """Yield content deltas, falling forward across models.

        Nothing has been yielded on the failure paths that retry, so another
        model (or the same one without provider extras) can still answer. Once
        partial text has reached the student we must not retry: it would
        duplicate what they already read.
        """
        errors: list[AIServiceError] = []
        for candidate in self._candidate_models(payload["model"]):
            body = self._payload(candidate, payload["messages"], payload["temperature"],
                                 payload["max_tokens"], True)
            for strip_extras in (False, True):
                if strip_extras:
                    body.pop("chat_template_kwargs", None)
                pieces = 0
                try:
                    for piece in self._stream_once(url, body):
                        pieces += 1
                        yield piece
                    return
                except AIServiceError as exc:
                    errors.append(exc)
                    logger.warning("AI model %s failed [%s]: %s",
                                   candidate, exc.code, exc.detail or exc.message)
                    if pieces:
                        raise
                    if exc.code in ("ai_auth", "ai_payload"):
                        raise
                    if exc.code == "ai_request" and not strip_extras:
                        continue
                    break
        raise errors[0]

    def _stream_once(self, url: str, payload: dict) -> Generator[str, None, None]:
        """One model's SSE stream, with retries for transient upstream errors.

        NVIDIA's free tier sometimes returns HTTP 200 whose stream carries an
        in-band error (e.g. ResourceExhausted) and no content at all.
        """
        last_exc: Exception | None = None
        last_status: int | None = None
        for attempt in range(3):
            pieces = 0
            err_msg = ""
            try:
                with _post_json(self._session, url, self._headers(), payload,
                                stream=True, timeout=(15, settings.ai_request_timeout)) as resp:
                    last_status = resp.status_code
                    if resp.status_code in (429, 500, 502, 503, 504):
                        last_exc = RuntimeError(f"AI HTTP {resp.status_code}: {resp.text[:200]}")
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    if resp.status_code >= 400:
                        # The body names the rejected field / missing model, which
                        # is the difference between a fixable bug and "unavailable".
                        code, message = _classify_http(resp.status_code)
                        raise AIServiceError(code, message,
                                             detail=f"HTTP {resp.status_code}: {resp.text[:300]}")
                    # SSE bodies carry no charset; requests would decode text/* as
                    # ISO-8859-1 and turn Gujarati into mojibake. Force UTF-8.
                    resp.encoding = "utf-8"
                    for line in resp.iter_lines(decode_unicode=True):
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(chunk, dict) and chunk.get("error"):
                            err_msg = str(chunk["error"].get("message", ""))[:200]
                            break
                        try:
                            delta = chunk["choices"][0].get("delta", {}) or {}
                            piece = delta.get("content")
                            if piece:
                                pieces += 1
                                yield piece
                        except (KeyError, IndexError):
                            continue
                if pieces:
                    return
                last_exc = RuntimeError(f"AI ખાલી જવાબ: {err_msg}" if err_msg else "AI ખાલી જવાબ")
            except AIServiceError:
                raise
            except requests.Timeout:
                last_exc = TimeoutError("AI સેવા ધીમી છે.")
            except Exception as exc:
                logger.exception("AI stream failed")
                last_exc = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
        if isinstance(last_exc, TimeoutError):
            raise AIServiceError("ai_timeout", MSG_TIMEOUT,
                                 detail=str(last_exc)) from last_exc
        if last_status is None or last_status == 200:
            # 200 with no content is the in-band ResourceExhausted/empty case.
            code, message = "ai_empty", "AI એ ખાલી જવાબ આપ્યો. થોડીવાર પછી ફરી પ્રયાસ કરો."
        else:
            code, message = _classify_http(last_status)
        raise AIServiceError(code, message, detail=str(last_exc)) from last_exc

    def embed(self, texts: list[str], input_type: str = "query") -> list[list[float]]:
        """Embed texts, degrading across embedding ids the way chat does.

        An embedding id can be retired — nvidia/nemotron-3-embed-1b now answers
        HTTP 410 Gone — which quietly dropped the tutor back to keyword-only
        retrieval. Try the configured id, then the fallbacks; skip any model
        whose vectors do not match the dimension the index stores, or every
        insert and every vector search would fail.
        NVIDIA NIM limits ~8 inputs/call for some models; batch accordingly.
        """
        url = f"{self.base_url}/embeddings"
        batch = 8
        models = list(dict.fromkeys([settings.ai_embedding_model,
                                     *settings.ai_embedding_fallback_list]))
        last_exc: Exception | None = None
        for model in models:
            out: list[list[float]] = []
            try:
                for i in range(0, len(texts), batch):
                    payload = {
                        "input": texts[i:i + batch],
                        "model": model,
                        "input_type": input_type,
                        "encoding_format": "float",
                    }
                    resp = _post_json(self._session, url, self._headers(), payload,
                                      timeout=settings.ai_request_timeout)
                    if resp.status_code in (404, 409, 410):
                        raise AIServiceError(
                            "ai_embedding", "AI જ્ઞાન કોશ શોધ હાલમાં ઉપલબ્ધ નથી.",
                            detail=f"{model}: HTTP {resp.status_code} {resp.text[:200]}")
                    resp.raise_for_status()
                    data = sorted(resp.json()["data"], key=lambda d: d["index"])
                    vecs = [d["embedding"] for d in data]
                    if vecs and len(vecs[0]) != settings.ai_embedding_dim:
                        raise ValueError(
                            f"{model} returns {len(vecs[0])}-dim vectors but the index "
                            f"stores {settings.ai_embedding_dim}")
                    out.extend(vecs)
                if model != settings.ai_embedding_model:
                    logger.warning("Embeddings served by fallback model %s", model)
                return out
            except (AIServiceError, ValueError) as exc:
                last_exc = exc
                logger.warning("Embedding model %s unusable (%s)", model,
                               getattr(exc, "detail", "") or exc)
                continue
        raise RuntimeError(f"AI embeddings unavailable: {last_exc}") from last_exc


class GroqProvider(AIProvider):
    """Groq — OpenAI-compatible endpoint (api.groq.com/openai/v1).
    Chat/quiz generation runs here (fast); embeddings still go to NVIDIA
    so query vectors match the ones stored in the database."""
    name = "groq"

    def __init__(self, api_key: str, base_url: str):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "GyanSathi/1.0"})

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def chat(
        self,
        messages: list[dict],
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1500,
        stream: bool = False,
    ):
        model = model or settings.ai_model
        payload: dict = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }
        # Reasoning models (gpt-oss): keep answers short-hygiene, low reasoning effort
        if "gpt-oss" in model:
            payload["reasoning_effort"] = "low"
        url = f"{self.base_url}/chat/completions"
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                if stream:
                    return self._stream_response(url, payload)
                resp = _post_json(
                    self._session, url, self._headers(), payload, timeout=settings.ai_request_timeout
                )
                if resp.status_code in (429, 502, 503, 504):
                    last_exc = RuntimeError(f"AI HTTP {resp.status_code}")
                    time.sleep(1.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"].get("content") or ""
                usage = data.get("usage", {}) or {}
                return {"content": content, "tokens": usage.get("total_tokens", 0)}
            except requests.HTTPError as exc:
                raise exc
            except requests.Timeout as exc:
                last_exc = exc
                time.sleep(1.5 * (attempt + 1))
            except requests.RequestException as exc:
                last_exc = exc
                time.sleep(1.5 * (attempt + 1))
        if isinstance(last_exc, requests.Timeout):
            raise TimeoutError("AI સેવા ધીમી છે. થોડા સમય પછી ફરી પ્રયાસ કરો.")
        raise RuntimeError("AI સેવા હાલમાં ઉપલબ્ધ નથી. થોડીવાર પછી ફરી પ્રયાસ કરો.")

    def _stream_response(self, url: str, payload: dict) -> Generator[str, None, None]:
        """Yield content deltas from an SSE stream."""
        pieces = 0
        try:
            with _post_json(self._session, url, self._headers(), payload,
                            stream=True, timeout=(15, settings.ai_request_timeout)) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines(decode_unicode=True):
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                        delta = chunk["choices"][0].get("delta", {}) or {}
                        piece = delta.get("content")
                        if piece:
                            pieces += 1
                            yield piece
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue
        except requests.HTTPError as exc:
            status = getattr(exc.response, "status_code", None)
            code, message = _classify_http(status)
            raise AIServiceError(code, message, detail=f"HTTP {status}") from exc
        except requests.Timeout:
            raise AIServiceError("ai_timeout", "AI સેવા ધીમી છે. થોડા સમય પછી ફરી પ્રયાસ કરો.")
        except Exception as exc:
            logger.exception("AI stream failed")
            raise AIServiceError("ai_error", "AI સેવામાં સમસ્યા. થોડીવાર પછી ફરી પ્રયાસ કરો.",
                                 detail=str(exc)) from exc
        if not pieces:
            raise AIServiceError("ai_empty", "AI એ ખાલી જવાબ આપ્યો. થોડીવાર પછી ફરી પ્રયાસ કરો.")

    def embed(self, texts: list[str], input_type: str = "query") -> list[list[float]]:
        """Embeddings stay on NVIDIA (vectors in DB were built with it)."""
        provider = NVIDIAProvider(settings.nvidia_api_key, settings.nvidia_base_url)
        return provider.embed(texts, input_type)


class MockProvider(AIProvider):
    """Offline provider for development without an API key."""
    name = "mock"

    def chat(self, messages, model=None, temperature=0.3, max_tokens=1500, stream=False):
        text = " ".join(m["content"] for m in messages if m["role"] == "user")[:200]
        reply = (
            "આ એક ડેમો (offline) જવાબ છે કારણ કે AI key સેટ કરેલી નથી.\n\n"
            f"તમારો પ્રશ્ન: {text}\n\n"
            "વાસ્તવિક જવાબ માટે backend/.env માં NVIDIA_API_KEY સેટ કરો."
        )
        if stream:
            def gen():
                for word in reply.split(" "):
                    yield word + " "
                    time.sleep(0.02)
            return gen()
        return {"content": reply, "tokens": 0}

    def embed(self, texts, input_type="query"):
        import hashlib

        vecs = []
        for t in texts:
            h = hashlib.sha256(t.encode("utf-8")).digest()
            vec = [b / 255.0 for b in (h * 8)[: settings.ai_embedding_dim]]
            vecs.append(vec[: settings.ai_embedding_dim])
        return vecs


_provider: AIProvider | None = None


def get_ai_provider() -> AIProvider:
    global _provider
    if _provider:
        return _provider
    if settings.ai_provider == "groq" and settings.groq_api_key:
        _provider = GroqProvider(settings.groq_api_key, settings.groq_base_url)
    elif settings.ai_provider == "nvidia" and settings.nvidia_api_key:
        _provider = NVIDIAProvider(settings.nvidia_api_key, settings.nvidia_base_url)
    else:
        logger.warning("Using MockProvider — set NVIDIA_API_KEY for real answers")
        _provider = MockProvider()
    logger.info("AI provider=%s model=%s", _provider.name, choose_model("ask"))
    return _provider


def choose_model(mode: str = "ask") -> str:
    """Route harder tasks to the advanced model."""
    advanced = mode in ("quiz", "mcq", "important", "summary")
    configured = settings.ai_model_advanced if advanced else settings.ai_model
    if settings.ai_provider == "groq":
        # AI_MODEL defaults to an NVIDIA NIM id. Groq answers that with
        # HTTP 404 model_not_found, so fall back to the Groq model unless the
        # operator pointed AI_MODEL at a Groq model explicitly.
        fallback = settings.groq_model_advanced if advanced else settings.groq_model
        return configured if not configured.startswith("nvidia/") else fallback
    return configured
