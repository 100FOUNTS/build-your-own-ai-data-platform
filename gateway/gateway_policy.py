"""Use authenticated team identity for cache scope and keep streaming live."""

from litellm.integrations.custom_logger import CustomLogger


class GatewayPolicy(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        if call_type != "acompletion":
            return None
        team = user_api_key_dict.team_id
        data["cache"] = {"namespace": f"team:{team}"} if team and not data.get("stream") else {
            "no-cache": True,
            "no-store": True,
        }
        return data


policy = GatewayPolicy()
