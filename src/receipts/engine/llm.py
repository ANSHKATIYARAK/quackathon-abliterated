"""Small client for any OpenAI-compatible model API."""

import asyncio
import json
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}


class LLMError(Exception):
    pass


class LLM:
    def __init__(
        self,
        url: str,
        key: str,
        model: str,
        transport: httpx.AsyncBaseTransport | None = None,
        backoff: float = 1.0,
    ):
        self._url = f"{url}/chat/completions"
        self._model = model
        self._backoff = backoff
        self._limit = asyncio.Semaphore(4)
        self._http = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {key}"}, timeout=60, transport=transport
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def ask(self, system: str, user: str, shape: type[T]) -> T:
        """Ask for JSON in the given shape. A wrong shape gets one correction."""
        schema = json.dumps(shape.model_json_schema())
        messages = [
            {"role": "system", "content": f"{system}\n\nReply with JSON only. Schema: {schema}"},
            {"role": "user", "content": user},
        ]
        for last in (False, True):
            text = await self._send(messages)
            try:
                return shape.model_validate_json(strip_fence(text))
            except ValidationError as error:
                if last:
                    raise LLMError("The model did not follow the format") from error
                problem = str(error)[:600]
                messages += [
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": f"That JSON was wrong. Fix it:\n{problem}"},
                ]
        raise AssertionError

    async def _send(self, messages: list[dict]) -> str:
        body = {
            "model": self._model,
            "messages": messages,
            "response_format": {"type": "json_object"},
        }
        problem = "The model did not answer"
        for attempt in range(3):
            if attempt:
                await asyncio.sleep(self._backoff * 2 ** (attempt - 1))
            try:
                async with self._limit:
                    response = await self._http.post(self._url, json=body)
            except httpx.HTTPError:
                problem = "Could not reach the model"
                continue
            if response.status_code == 200:
                try:
                    return response.json()["choices"][0]["message"]["content"] or ""
                except (ValueError, KeyError, IndexError, TypeError):
                    problem = "The model sent an answer we could not read"
                    continue
            problem = f"The model API answered with status {response.status_code}"
            if response.status_code not in RETRY_STATUS:
                break
        raise LLMError(problem)


def strip_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    return text.strip()
