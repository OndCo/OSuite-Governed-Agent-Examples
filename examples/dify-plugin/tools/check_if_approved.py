from collections.abc import Generator
from typing import Any

from dify_plugin import Tool
from dify_plugin.entities.tool import ToolInvokeMessage

from tools.osuite_client import OsuiteClient, OsuiteClientError


class CheckIfApprovedTool(Tool):
    def _invoke(self, tool_parameters: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        try:
            result = OsuiteClient(self.runtime.credentials).check_if_approved(
                tool_parameters.get("action_id", "")
            )
            yield self.create_json_message(result)
        except OsuiteClientError as exc:
            yield self.create_json_message(exc.result)
