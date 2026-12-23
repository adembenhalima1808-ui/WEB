"""Minimal Mistral REST client (replaces langchain-mistralai; no heavy dependencies)."""
import json

import requests

from . import settings

SMALL = "mistral-small-latest"
MEDIUM = "mistral-medium-latest"
EMBED = "mistral-embed"


class MistralError(RuntimeError):
    pass


def _headers(key):
    return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def chat(messages, model=SMALL, temperature=0.3, heavy=False, timeout=60, json_mode=False):
    key = settings.MISTRAL_MEDIUM_KEY if heavy else settings.MISTRAL_API_KEY
    if not key:
        raise MistralError("Missing MISTRAL_API_KEY")
    payload = {"model": model, "messages": messages, "temperature": temperature}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    try:
        r = requests.post(f"{settings.MISTRAL_BASE}/chat/completions", headers=_headers(key), timeout=timeout,
                          json=payload)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except requests.RequestException as e:
        raise MistralError(f"Mistral request failed: {e.__class__.__name__}") from e
    except (KeyError, IndexError, ValueError) as e:
        raise MistralError("Unexpected Mistral response") from e


def chat_stream(messages, model=SMALL, temperature=0.3, timeout=60):
    """Open a streamed completion and return an iterator of text pieces.

    The request is sent before this returns, so a refused or unreachable API raises here and not halfway through."""
    key = settings.MISTRAL_API_KEY
    if not key:
        raise MistralError("Missing MISTRAL_API_KEY")
    try:
        r = requests.post(f"{settings.MISTRAL_BASE}/chat/completions", headers=_headers(key), timeout=timeout, stream=True,
                          json={"model": model, "messages": messages, "temperature": temperature, "stream": True})
        r.raise_for_status()
    except requests.RequestException as e:
        raise MistralError(f"Mistral request failed: {e.__class__.__name__}") from e
    return _deltas(r)


def _deltas(response):
    try:
        for line in response.iter_lines():               # bytes: str.splitlines would also break on U+2028 inside JSON
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                return
            piece = json.loads(data)["choices"][0]["delta"].get("content")
            if isinstance(piece, str) and piece:
                yield piece
    except requests.RequestException as e:
        raise MistralError(f"Mistral stream broke: {e.__class__.__name__}") from e
    except (KeyError, IndexError, ValueError) as e:
        raise MistralError("Unexpected Mistral stream") from e
    finally:
        response.close()


def embed(texts, timeout=60):
    key = settings.MISTRAL_API_KEY
    if not key:
        raise MistralError("Missing MISTRAL_API_KEY")
    try:
        r = requests.post(f"{settings.MISTRAL_BASE}/embeddings", headers=_headers(key), timeout=timeout,
                          json={"model": EMBED, "input": texts})
        r.raise_for_status()
        return [d["embedding"] for d in r.json()["data"]]
    except requests.RequestException as e:
        raise MistralError(f"Embedding request failed: {e.__class__.__name__}") from e
    except (KeyError, ValueError) as e:
        raise MistralError("Unexpected embedding response") from e
