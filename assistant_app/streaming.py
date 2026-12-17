"""Translate provider deltas into answer text and complete tool calls."""
import json
import re

ANSWER_START = re.compile(r'^\s*(?:\x60{3}(?:json)?\s*)?\{\s*"answer"\s*:\s*"')
STRING_PREFIX = re.compile(r'(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*')


async def complete_stream(response, emit, show_answer):
    message = {"role": "assistant", "content": ""}
    calls = {}
    usage = {}
    displayed = ""
    finished = False
    async for line in response.aiter_lines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            finished = True
            break
        event = json.loads(data)
        if event.get("error"):
            raise ValueError("Provider stream error")
        usage = event.get("usage") or usage
        for choice in event.get("choices", []):
            finished = finished or bool(choice.get("finish_reason"))
            delta = choice.get("delta") or {}
            content = delta.get("content")
            if isinstance(content, str):
                message["content"] += content
            for part in delta.get("tool_calls") or []:
                call = calls.setdefault(part["index"], {"id": "", "type": "function",
                                                        "function": {"name": "", "arguments": ""}})
                call["id"] += part.get("id") or ""
                for key, value in (part.get("function") or {}).items():
                    if key in call["function"] and value:
                        call["function"][key] += value
            if show_answer and not calls and (start := ANSWER_START.match(message["content"])):
                prefix = STRING_PREFIX.match(message["content"], start.end()).group()
                decoded = json.loads('"' + prefix + '"').rstrip("".join(map(chr, range(0xD800, 0xDC00))))
                if len(decoded) > len(displayed):
                    emit("delta", {"text": decoded[len(displayed):]})
                    displayed = decoded
    if not finished:
        raise ValueError("Incomplete provider stream")
    if calls:
        message["tool_calls"] = [calls[index] for index in sorted(calls)]
        message["content"] = message["content"] or None
    return message, usage
