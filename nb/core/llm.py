"""LLM client abstraction for AI features.

Uses httpx for direct calls to the Anthropic Messages API rather than the official SDK:
the SDK takes ~2.5 s to import (its pydantic type tree) against ~0.27 s for httpx.
Anthropic Claude is the only provider. Current models reject a custom temperature, so it
is only sent when configured, and thinking output counts toward max_tokens.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from nb.config import LLMConfig


# API endpoints
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"

# Anthropic API version
ANTHROPIC_VERSION = "2023-06-01"

# Default timeout for API calls (seconds)
DEFAULT_TIMEOUT = 120.0

# Retry transient failures (rate limit, overloaded, server errors) like the SDK does
MAX_RETRIES = 2
RETRY_STATUSES = frozenset({408, 409, 429, 500, 502, 503, 504, 529})


def _retry_delay(response: httpx.Response | None, attempt: int) -> float:
    """Seconds to wait before retry ATTEMPT (0-based), honoring retry-after."""
    if response is not None:
        try:
            return min(float(response.headers.get("retry-after", "")), 30.0)
        except ValueError:
            pass
    return 0.5 * 2**attempt


class LLMError(Exception):
    """Base exception for LLM-related errors."""

    pass


class LLMConfigError(LLMError):
    """Configuration error (e.g., missing API key)."""

    pass


class LLMAPIError(LLMError):
    """API request error."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class LLMRateLimitError(LLMAPIError):
    """Rate limit exceeded."""

    pass


@dataclass
class ToolDefinition:
    """Definition of a tool the LLM can call."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema for parameters


@dataclass
class ToolCall:
    """A tool call requested by the LLM."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    """Result of a tool call to send back to the LLM."""

    tool_call_id: str
    content: str
    is_error: bool = False


@dataclass
class Message:
    """A message in a conversation."""

    role: str  # "user", "assistant", "system", or "tool"
    content: str
    tool_calls: list[ToolCall] | None = None  # For assistant messages with tool calls
    tool_result: ToolResult | None = None  # For tool result messages


@dataclass
class LLMResponse:
    """Response from an LLM API call."""

    content: str
    model: str
    input_tokens: int
    output_tokens: int
    stop_reason: str | None = None
    tool_calls: list[ToolCall] | None = None  # Tools the LLM wants to call


@dataclass
class StreamChunk:
    """A chunk of streamed response."""

    content: str
    is_final: bool = False
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMClient:
    """Anthropic Messages API client over plain httpx."""

    def __init__(self, config: LLMConfig):
        """Initialize the LLM client.

        Args:
            config: LLM configuration from nb config.

        Raises:
            LLMConfigError: If API key is not configured.
        """
        self.config = config
        self._validate_config()

    def _validate_config(self) -> None:
        """Validate the configuration."""
        if not self.config.api_key:
            raise LLMConfigError(
                "No API key configured. Set the ANTHROPIC_API_KEY environment variable "
                "(or add it to .nb/.env)."
            )

    def _get_base_url(self) -> str:
        """Get the base URL for API calls."""
        return self.config.base_url or ANTHROPIC_API_URL

    def _build_anthropic_request(
        self,
        messages: list[Message],
        model: str,
        system: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        stream: bool = False,
        tools: list[ToolDefinition] | None = None,
    ) -> tuple[dict[str, str], dict[str, Any]]:
        """Build Anthropic API request headers and body."""
        headers = {
            "x-api-key": self.config.api_key or "",
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

        # Convert messages to Anthropic format
        anthropic_messages = []
        for m in messages:
            if m.role == "system":
                continue
            if m.role == "tool" and m.tool_result:
                # Tool result message
                anthropic_messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": m.tool_result.tool_call_id,
                                "content": m.tool_result.content,
                                "is_error": m.tool_result.is_error,
                            }
                        ],
                    }
                )
            elif m.tool_calls:
                # Assistant message with tool calls
                content: list[dict[str, Any]] = []
                if m.content:
                    content.append({"type": "text", "text": m.content})
                for tc in m.tool_calls:
                    content.append(
                        {
                            "type": "tool_use",
                            "id": tc.id,
                            "name": tc.name,
                            "input": tc.arguments,
                        }
                    )
                anthropic_messages.append({"role": "assistant", "content": content})
            else:
                anthropic_messages.append({"role": m.role, "content": m.content})

        body: dict[str, Any] = {
            "model": model,
            "messages": anthropic_messages,
            "max_tokens": max_tokens or self.config.max_tokens,
        }

        if temperature is not None:
            body["temperature"] = temperature
        elif self.config.temperature is not None:
            body["temperature"] = self.config.temperature

        date_part = f"The current date and time is {datetime.now().strftime("%c")}"

        # Add system prompt
        if system:
            body["system"] = system + "\n" + date_part
        elif self.config.system_prompt:
            body["system"] = self.config.system_prompt + "\n" + date_part
        else:
            body["system"] = "You are a helpful assistant\n" + date_part

        if stream:
            body["stream"] = True

        # Add tools if provided
        if tools:
            body["tools"] = [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.parameters,
                }
                for t in tools
            ]

        return headers, body

    def _parse_anthropic_response(self, data: dict[str, Any]) -> LLMResponse:
        """Parse Anthropic API response."""
        content = ""
        tool_calls = []

        for block in data.get("content", []):
            if block.get("type") == "text":
                content += block.get("text", "")
            elif block.get("type") == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=block.get("id", ""),
                        name=block.get("name", ""),
                        arguments=block.get("input", {}),
                    )
                )

        usage = data.get("usage", {})
        return LLMResponse(
            content=content,
            model=data.get("model", ""),
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
            stop_reason=data.get("stop_reason"),
            tool_calls=tool_calls if tool_calls else None,
        )

    def _handle_error_response(self, response: httpx.Response) -> None:
        """Handle error responses from the API."""
        try:
            data = response.json()
            message = data.get("error", {}).get("message", str(data))
        except Exception:
            message = response.text

        if response.status_code == 429:
            raise LLMRateLimitError(f"Rate limit exceeded: {message}", 429)

        raise LLMAPIError(
            f"API error ({response.status_code}): {message}",
            response.status_code,
        )

    def complete(
        self,
        messages: list[Message],
        model: str | None = None,
        system: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        use_smart_model: bool = True,
        tools: list[ToolDefinition] | None = None,
    ) -> LLMResponse:
        """Send a completion request to the LLM.

        Args:
            messages: List of conversation messages.
            model: Model to use (overrides config).
            system: System prompt (overrides config).
            max_tokens: Max response tokens (overrides config).
            temperature: Sampling temperature (overrides config).
            use_smart_model: If True and model not specified, use smart model.
                           If False, use fast model.
            tools: Optional list of tools the LLM can call.

        Returns:
            LLMResponse with the generated content and metadata.
            If tools were called, response.tool_calls will contain them.

        Raises:
            LLMAPIError: If the API request fails.
        """
        if model is None:
            model = (
                self.config.models.smart if use_smart_model else self.config.models.fast
            )

        url = self._get_base_url()

        headers, body = self._build_anthropic_request(
            messages, model, system, max_tokens, temperature, tools=tools
        )

        with httpx.Client(timeout=DEFAULT_TIMEOUT) as client:
            for attempt in range(MAX_RETRIES + 1):
                try:
                    response = client.post(url, headers=headers, json=body)
                except httpx.TransportError as e:
                    if attempt == MAX_RETRIES:
                        raise LLMAPIError(f"Connection error: {e}") from e
                    time.sleep(_retry_delay(None, attempt))
                    continue
                if response.status_code not in RETRY_STATUSES or attempt == MAX_RETRIES:
                    break
                time.sleep(_retry_delay(response, attempt))

        if response.status_code != 200:
            self._handle_error_response(response)

        return self._parse_anthropic_response(response.json())

    def complete_stream(
        self,
        messages: list[Message],
        model: str | None = None,
        system: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        use_smart_model: bool = True,
    ) -> Iterator[StreamChunk]:
        """Send a streaming completion request to the LLM.

        Args:
            messages: List of conversation messages.
            model: Model to use (overrides config).
            system: System prompt (overrides config).
            max_tokens: Max response tokens (overrides config).
            temperature: Sampling temperature (overrides config).
            use_smart_model: If True and model not specified, use smart model.

        Yields:
            StreamChunk objects with content and metadata.

        Raises:
            LLMAPIError: If the API request fails.
        """
        if model is None:
            model = (
                self.config.models.smart if use_smart_model else self.config.models.fast
            )

        url = self._get_base_url()

        headers, body = self._build_anthropic_request(
            messages, model, system, max_tokens, temperature, stream=True
        )

        with httpx.Client(timeout=DEFAULT_TIMEOUT) as client:
            for attempt in range(MAX_RETRIES + 1):
                # Retries only happen before any chunk is yielded, so output never repeats
                try:
                    with client.stream(
                        "POST", url, headers=headers, json=body
                    ) as response:
                        if response.status_code != 200:
                            response.read()
                            if (
                                response.status_code in RETRY_STATUSES
                                and attempt < MAX_RETRIES
                            ):
                                time.sleep(_retry_delay(response, attempt))
                                continue
                            self._handle_error_response(response)

                        yield from self._parse_anthropic_stream(response)
                        return
                except httpx.ConnectError as e:
                    if attempt == MAX_RETRIES:
                        raise LLMAPIError(f"Connection error: {e}") from e
                    time.sleep(_retry_delay(None, attempt))

    def _parse_anthropic_stream(
        self, response: httpx.Response
    ) -> Iterator[StreamChunk]:
        """Parse streaming response from Anthropic API."""
        input_tokens = 0
        output_tokens = 0

        for line in response.iter_lines():
            if not line or not line.startswith("data: "):
                continue

            data_str = line[6:]  # Remove "data: " prefix
            if data_str == "[DONE]":
                break

            try:
                data = json.loads(data_str)
            except json.JSONDecodeError:
                continue

            event_type = data.get("type", "")

            if event_type == "message_start":
                usage = data.get("message", {}).get("usage", {})
                input_tokens = usage.get("input_tokens", 0)

            elif event_type == "content_block_delta":
                delta = data.get("delta", {})
                if delta.get("type") == "text_delta":
                    text = delta.get("text", "")
                    if text:
                        yield StreamChunk(content=text)

            elif event_type == "message_delta":
                usage = data.get("usage", {})
                output_tokens = usage.get("output_tokens", 0)

            elif event_type == "message_stop":
                yield StreamChunk(
                    content="",
                    is_final=True,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )


# Convenience functions


def get_llm_client() -> LLMClient:
    """Get an LLM client using the global config.

    Returns:
        Configured LLMClient instance.

    Raises:
        LLMConfigError: If LLM is not properly configured.
    """
    from nb.config import get_config

    config = get_config()
    return LLMClient(config.llm)


def quick_complete(
    prompt: str,
    system: str | None = None,
    use_smart_model: bool = False,
) -> str:
    """Quick helper for single-turn completions.

    Args:
        prompt: The user prompt.
        system: Optional system prompt.
        use_smart_model: If True, use smart model. Default is fast model.

    Returns:
        The LLM response content.
    """
    client = get_llm_client()
    response = client.complete(
        messages=[Message(role="user", content=prompt)],
        system=system,
        use_smart_model=use_smart_model,
    )
    return response.content
