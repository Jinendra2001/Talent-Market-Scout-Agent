"""One model connection supports both hosted and local OpenAI-compatible inference."""
import json
import os
from typing import TypeVar

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class ModelUnavailable(RuntimeError):
    pass


def make_model():
    load_dotenv()
    key = os.getenv("OPENAI_API_KEY") or ""
    base = os.getenv("OPENAI_BASE_URL") or (None if key else "http://127.0.0.1:8081/v1")
    name = os.getenv("SCOUT_MODEL") or ("gpt-4.1-mini" if key else "qwen2.5-3b")
    return ChatOpenAI(model=name, api_key=key or "local", base_url=base, temperature=0,
                      max_retries=0, timeout=180, use_responses_api=False)


def messages(instruction, data):
    return [SystemMessage(content=instruction), HumanMessage(content=json.dumps(data, ensure_ascii=False))]


def structured(model, schema: type[T], instruction: str, data) -> T:
    runnable = model.with_structured_output(schema, method="json_schema")
    prompt = messages(instruction, data)
    for attempt in range(2):
        try:
            return schema.model_validate(runnable.invoke(prompt))
        except (ConnectionError, TimeoutError, OSError) as exc:
            raise ModelUnavailable("The configured model endpoint is unavailable.") from exc
        except Exception as exc:
            if attempt:
                raise ModelUnavailable(f"Model could not return a valid {schema.__name__} ({type(exc).__name__}).") from exc
            prompt = [*prompt, HumanMessage(content="Return a single object matching the requested schema, using only supplied evidence.")]
    raise AssertionError("unreachable")
