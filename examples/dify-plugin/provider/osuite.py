from typing import Any

from dify_plugin import ToolProvider
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

from tools.osuite_client import OsuiteClient, OsuiteClientError


class OsuiteProvider(ToolProvider):
    def _validate_credentials(self, credentials: dict[str, Any]) -> None:
        try:
            client = OsuiteClient(credentials)
            client.ping()
        except OsuiteClientError as exc:
            raise ToolProviderCredentialValidationError(str(exc)) from exc
        except Exception as exc:
            raise ToolProviderCredentialValidationError(
                "OSuite credentials could not be validated. Check the workspace URL and credentials."
            ) from exc
