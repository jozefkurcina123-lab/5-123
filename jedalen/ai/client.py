"""Tenký klient pre OpenAI-kompatibilné API (hackathonový endpoint)."""
from __future__ import annotations

import json
import re

import httpx


class LLMError(Exception):
    """AI nie je dostupná alebo vrátila chybu."""


class LLMClient:
    def __init__(self, base_url: str, api_key: str, model: str, reasoning_effort: str = "none",
                 timeout_s: float = 120):
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.reasoning_effort = reasoning_effort  # "none" vypne reasoning (overené na deepseek-v4.1-flash)
        self.timeout_s = timeout_s

    def complete(self, system: str, user: str, *, json_mode: bool = False, schema: dict | None = None,
                 temperature: float = 0.3) -> str:
        """Jedna odpoveď modelu. schema = Structured Outputs (striktný JSON podľa schémy)."""
        if not self.api_key:
            raise LLMError("Chýba LLM_API_KEY (pozri .env.example)")
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": temperature,
            "reasoning_effort": self.reasoning_effort,
        }
        if schema:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "output", "strict": True, "schema": schema}}
        elif json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            r = httpx.post(f"{self.base_url}/chat/completions", json=body, timeout=self.timeout_s,
                           headers={"Authorization": f"Bearer {self.api_key}"})
        except httpx.HTTPError as e:
            raise LLMError(f"LLM nedostupné: {e}") from e
        if r.status_code != 200:
            raise LLMError(f"LLM chyba {r.status_code}: {r.text[:300]}")
        text = r.json()["choices"][0]["message"]["content"] or ""
        return text.replace("–", "-").replace("—", "-")  # bez dlhých pomlčiek v texte

    def complete_json(self, system: str, user: str, *, schema: dict | None = None,
                      temperature: float = 0.3) -> dict:
        return parse_json(self.complete(system, user, json_mode=schema is None, schema=schema,
                                        temperature=temperature))


def parse_json(text: str) -> dict:
    """JSON z odpovede; zvládne aj text okolo JSON objektu."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise
