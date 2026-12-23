# Copyright 2025 LangGenius, Inc. Licensed under Apache-2.0. See NOTICE.
# Modified for OSuite review, conversation recovery and restricted logging.
import base64
import json
from collections.abc import Generator
from copy import deepcopy
from threading import Lock
from typing import Any
from uuid import uuid4

from dify_plugin.entities.agent import AgentInvokeMessage
from dify_plugin.entities.model import ModelFeature
from dify_plugin.entities.model.llm import (
    LLMModelConfig,
    LLMResult,
    LLMUsage,
)
from dify_plugin.entities.model.message import (
    AssistantPromptMessage,
    ImagePromptMessageContent,
    PromptMessage,
    PromptMessageContentType,
    SystemPromptMessage,
    TextPromptMessageContent,
    ToolPromptMessage,
    UserPromptMessage,
)
from dify_plugin.entities.tool import ToolInvokeMessage
from dify_plugin.file.file import File, FileType
from dify_plugin.interfaces.agent import (
    AgentModelConfig,
    AgentStrategy,
    ToolEntity,
)
from pydantic import BaseModel, field_validator

from strategies.actions import Call, Conversation, StateError, encode
from strategies.governance import Governance
from strategies.tool_allowlist import coerce_allowed_tools, filter_allowed_tools

THINK_START = "<think>"
THINK_END = "</think>"


# Concurrent messages in the same worker must not claim the same pending call.
_active: set[str] = set()
_lock = Lock()


class ContextItem(BaseModel):
    content: str
    title: str
    metadata: dict[str, Any]


class FunctionCallingParams(BaseModel):
    query: str
    instruction: str | None = None
    model: AgentModelConfig
    tools: list[ToolEntity] | None
    files: list[File] | None = None
    allowed_tools: list[str] | None = None
    maximum_iterations: int = 3
    context: list[ContextItem] | None = None

    @field_validator("files", mode="before")
    @classmethod
    def discard_empty_file_entries(cls, value: Any) -> Any:
        if isinstance(value, list):
            return [item for item in value if item is not None]
        return value

    @field_validator("allowed_tools", mode="before")
    @classmethod
    def normalize_allowed_tools(cls, value: Any) -> list[str] | None:
        return coerce_allowed_tools(value)


class OSuiteGovernedAgent(AgentStrategy):
    query: str = ""
    instruction: str | None = ""
    files: list[File] | None = None

    @staticmethod
    def _get_streaming_content_state(
        *,
        content: str,
        function_call_state: bool,
        thinking_started: bool,
        iteration_step: int,
        max_iteration_steps: int,
    ) -> tuple[bool, bool]:
        should_stream = (
            not function_call_state
            or iteration_step == max_iteration_steps
            or (thinking_started and content.strip() == THINK_END)
        )
        if should_stream:
            if content.strip() == THINK_START:
                thinking_started = True
            elif content.strip() == THINK_END:
                thinking_started = False
        return should_stream, thinking_started

    @property
    def _user_prompt_message(self) -> UserPromptMessage:
        image_contents = [
            self._to_image_prompt_content(file)
            for file in self.files or []
            if file.type == FileType.IMAGE
        ]
        if not image_contents:
            return UserPromptMessage(content=self.query)

        return UserPromptMessage(content=[*image_contents, TextPromptMessageContent(data=self.query)])

    @staticmethod
    def _to_image_prompt_content(file: File) -> ImagePromptMessageContent:
        image_format = (file.extension or "").lstrip(".").lower()
        if not image_format and file.mime_type and "/" in file.mime_type:
            image_format = file.mime_type.split("/", maxsplit=1)[1]
        if image_format == "jpg":
            image_format = "jpeg"
        image_format = image_format or "png"

        return ImagePromptMessageContent(
            format=image_format,
            base64_data=base64.b64encode(file.blob).decode("ascii"),
            mime_type=file.mime_type or f"image/{image_format}",
            filename=file.filename or "",
            detail=ImagePromptMessageContent.DETAIL.LOW,
        )

    @property
    def _system_prompt_message(self) -> SystemPromptMessage:
        return SystemPromptMessage(content=self.instruction)

    def _invoke(self, parameters: dict[str, Any]) -> Generator[AgentInvokeMessage, None, None]:
        state = Conversation(self.session)
        if state.key:
            with _lock:
                busy = state.key in _active
                _active.add(state.key)
            if busy:
                yield self.create_text_message(
                    "This conversation is already processing a turn. Please wait."
                )
                return
        try:
            yield from self._turn(FunctionCallingParams(**parameters), state)
        except StateError:
            yield self.create_text_message(
                "Approval storage is unavailable or changed. Check the request in OSuite Studio "
                "and confirm its status before retrying."
            )
        finally:
            if state.key:
                with _lock:
                    _active.discard(state.key)

    def _turn(self, params: FunctionCallingParams, state: Conversation):
        tools = filter_allowed_tools(params.tools, params.allowed_tools) or []
        instances = {tool.identity.name: tool for tool in tools}
        if len(instances) != len(tools):
            yield self.create_text_message("Configure unique tool names in this Agent node.")
            return
        gate = Governance(self, state)
        pending = state.load()
        if pending:
            observation = yield from gate.resume(pending, instances)
            if observation is None:
                return

        self.query, self.instruction, self.files = params.query, params.instruction, params.files
        model = params.model
        history = [
            self._system_prompt_message,
            *model.history_prompt_messages,
            self._user_prompt_message,
        ]
        if pending:
            # Pair the saved call and its observation without asking the model to recreate it.
            call_id = "resume_" + uuid4().hex[:20]
            history.extend(
                [
                    AssistantPromptMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": call_id,
                                "type": "function",
                                "function": {
                                    "name": pending.target.name,
                                    "arguments": encode(pending.parameters),
                                },
                            }
                        ],
                    ),
                    ToolPromptMessage(
                        tool_call_id=call_id, name=pending.target.name, content=observation
                    ),
                ]
            )

        prompt_tools = self._init_prompt_tools(tools)
        thoughts: list[PromptMessage] = []
        llm_usage: dict[str, LLMUsage | None] = {"usage": None}
        for step in range(1, params.maximum_iterations + 1):
            prompts = self._organize_prompt_messages(thoughts, history, model)
            if model.entity and model.completion_params:
                self.recalc_llm_max_tokens(model.entity, prompts, model.completion_params)
            answer = yield from self._model_round(
                model, prompts, prompt_tools, step, params.maximum_iterations, llm_usage
            )
            if not answer.tool_calls:
                break
            if gate.cleanup_failed:
                yield self.create_text_message("Approval cleanup failed. No further tools ran.")
                return
            if step == params.maximum_iterations and step > 1:
                yield self.create_text_message(
                    f"Maximum iteration limit ({step}) reached. No further tools ran."
                )
                break
            thoughts.append(answer)
            seen = set()
            for request in answer.tool_calls:
                name = request.function.name
                tool = instances.get(name)
                if not tool or not request.id or request.id in seen:
                    yield self.create_text_message(
                        "Unknown tool or ambiguous call ID. Stopping this turn."
                    )
                    return
                seen.add(request.id)
                try:
                    args = json.loads(request.function.arguments or "{}")
                    if not isinstance(args, dict):
                        raise TypeError
                    call = Call(tool, {**tool.runtime_parameters, **args})
                except (TypeError, ValueError, RecursionError):
                    yield self.create_text_message("Invalid tool arguments. Stopping this turn.")
                    return
                if pending and name == pending.target.name and call.public == pending.parameters:
                    yield self.create_text_message(
                        "This request was already handled. No repeat call was made."
                    )
                    return
                output = yield from gate.run(call, params.query)
                if output is None:
                    return
                thoughts.append(ToolPromptMessage(content=output, tool_call_id=request.id, name=name))
                if params.maximum_iterations == 1:
                    yield self.create_text_message(output)
            yield self.create_text_message("\n")
            for schema in prompt_tools:
                self.update_prompt_message_tool(instances[schema.name], schema)

        # If context is a list of dict, create retriever resource message
        if isinstance(params.context, list):
            yield self.create_retriever_resource_message(
                retriever_resources=[
                    ToolInvokeMessage.RetrieverResourceMessage.RetrieverResource(
                        content=ctx.content,
                        position=ctx.metadata.get("position"),
                        dataset_id=ctx.metadata.get("dataset_id"),
                        dataset_name=ctx.metadata.get("dataset_name"),
                        document_id=ctx.metadata.get("document_id"),
                        document_name=ctx.metadata.get("document_name"),
                        data_source_type=ctx.metadata.get("document_data_source_type"),
                        segment_id=ctx.metadata.get("segment_id"),
                        retriever_from=ctx.metadata.get("retriever_from"),
                        score=ctx.metadata.get("score"),
                        hit_count=ctx.metadata.get("segment_hit_count"),
                        word_count=ctx.metadata.get("segment_word_count"),
                        segment_position=ctx.metadata.get("segment_position"),
                        index_node_hash=ctx.metadata.get("segment_index_node_hash"),
                        page=ctx.metadata.get("page"),
                        doc_metadata=ctx.metadata.get("doc_metadata"),
                    )
                    for ctx in params.context
                ],
                context="",
            )

        usage = llm_usage["usage"] or LLMUsage.empty_usage()
        yield self.create_json_message(
            {
                "execution_metadata": {
                    key: float(value) if "price" in key else value
                    for key, value in usage.model_dump().items()
                }
            }
        )

    def _model_round(self, model, prompts, tools, step, limit, llm_usage):
        features = model.entity.features if model.entity else []
        stream = ModelFeature.STREAM_TOOL_CALL in (features or [])
        result = self.session.model.llm.invoke(
            model_config=LLMModelConfig(**model.model_dump(mode="json")),
            prompt_messages=prompts,
            tools=tools,
            stream=stream,
            stop=(model.completion_params or {}).get("stop", []),
        )
        blocking = isinstance(result, LLMResult)
        chunks = [result.to_llm_result_chunk()] if blocking else result
        calls, response = [], []
        thinking = False
        usage = None
        for chunk in chunks:
            message = chunk.delta.message
            calls.extend(message.tool_calls)
            usage = chunk.delta.usage or usage
            content = message.content or ""
            parts = [content] if isinstance(content, str) else [part.data for part in content]
            for part in parts:
                response.append(part)
                visible, thinking = self._get_streaming_content_state(
                    content=part,
                    function_call_state=bool(calls),
                    thinking_started=thinking,
                    iteration_step=step,
                    max_iteration_steps=limit,
                )
                if part and (visible or blocking):
                    yield self.create_text_message(part)
        if usage:
            self.increase_usage(llm_usage, usage)
        return AssistantPromptMessage(content="".join(response), tool_calls=calls)

    def _clear_user_prompt_image_messages(
        self, prompt_messages: list[PromptMessage]
    ) -> list[PromptMessage]:
        """
        Clear image messages from prompt messages.
        Converts image content to "[image]" placeholder text.

        This is needed because:
        1. Some models don't support vision at all
        2. Some models support vision in the first iteration but not in subsequent iterations
            (when tool calls are involved)
        """
        prompt_messages = deepcopy(prompt_messages)

        for prompt_message in prompt_messages:
            if isinstance(prompt_message, UserPromptMessage) and isinstance(
                prompt_message.content, list
            ):
                prompt_message.content = "\n".join(
                    [
                        content.data
                        if content.type == PromptMessageContentType.TEXT
                        else "[image]"
                        if content.type == PromptMessageContentType.IMAGE
                        else "[file]"
                        for content in prompt_message.content
                    ]
                )

        return prompt_messages

    def _organize_prompt_messages(
        self,
        current_thoughts: list[PromptMessage],
        history_prompt_messages: list[PromptMessage],
        model: AgentModelConfig | None = None,
    ) -> list[PromptMessage]:
        prompt_messages = [
            *history_prompt_messages,
            *current_thoughts,
        ]

        # Check if model supports vision
        supports_vision = (
            ModelFeature.VISION in model.entity.features
            if model and model.entity and model.entity.features
            else False
        )

        # Clear images if: model doesn't support vision OR it's not the first iteration
        if not supports_vision or len(current_thoughts) != 0:
            prompt_messages = self._clear_user_prompt_image_messages(prompt_messages)

        return prompt_messages
