"""Local Model Client: talks only to the user's local llama.cpp (ROCm) server."""
from .client import LocalModelClient, inspect_messages, parse_json_content, sanitize
from .config import DEFAULT_BASE_URL, ModelClientConfig
from .context import ConversationContext, TaskContext
from .exceptions import (CapabilityError, ConfigError, ModelClientError, ModelHTTPError, ModelResponseError,
                         ModelTimeoutError, ModelUnavailableError, RequestCancelledError)
from .images import ImageInput, describe_data_url, encode_image
from .messages import assistant_message, system_message, user_message
from .schemas import ChatResult, EndpointCheck, JsonResult, ModelInfo, ServerHealth, Timings, Usage
from .streaming import ChatStream, iter_sse_events
from .uitars import (UITarsAction, UITarsResponse, build_computer_use_messages, parse_uitars_output)

__all__ = [
    "LocalModelClient", "ModelClientConfig", "DEFAULT_BASE_URL", "ConversationContext", "TaskContext",
    "ChatStream", "iter_sse_events", "ImageInput", "encode_image", "describe_data_url",
    "system_message", "user_message", "assistant_message", "inspect_messages", "sanitize", "parse_json_content",
    "ChatResult", "EndpointCheck", "JsonResult", "ModelInfo", "ServerHealth", "Timings", "Usage",
    "UITarsAction", "UITarsResponse", "build_computer_use_messages", "parse_uitars_output",
    "ModelClientError", "ConfigError", "ModelUnavailableError", "ModelTimeoutError", "ModelHTTPError",
    "ModelResponseError", "RequestCancelledError", "CapabilityError",
]
