"""Versioned registry assembled by dependency injection; no domain imports."""

from voice_agent.plugins.base import CapabilityContext, CapabilityDefinition


class CapabilityRegistry:
    def __init__(self, plugins=()):
        self.plugins = {}
        self.version = 1
        self.disabled_capabilities = set()
        for plugin in plugins:
            self.register(plugin)

    def register(self, plugin):
        if plugin.plugin_id in self.plugins:
            raise ValueError("Plugin already registered.")
        existing = {item.capability_id for item in self.definitions()}
        context = CapabilityContext.model_validate(plugin.context())
        if context.plugin_id != plugin.plugin_id:
            raise ValueError("Plugin identity does not match manifest.")
        for definition in context.capabilities:
            if (
                definition.plugin_id != plugin.plugin_id
                or definition.capability_id in existing
            ):
                raise ValueError("Conflicting capability identity.")
            existing.add(definition.capability_id)
        self.plugins[plugin.plugin_id] = plugin
        self.version += 1

    def set_enabled(self, plugin_id, enabled):
        if plugin_id not in self.plugins:
            raise ValueError("Unknown plugin.")
        self.plugins[plugin_id].enabled = bool(enabled)
        self.version += 1

    def set_capability_enabled(self, id, enabled):
        if not any(d.capability_id == id for d in self.definitions()):
            raise ValueError("Unknown capability.")
        if enabled:
            self.disabled_capabilities.discard(id)
        else:
            self.disabled_capabilities.add(id)
        self.version += 1

    def definitions(self, enabled_only=False):
        result = []
        for plugin in self.plugins.values():
            for item in plugin.context().capabilities:
                item = CapabilityDefinition.model_validate(item)
                enabled = (
                    plugin.enabled
                    and item.enabled
                    and item.capability_id not in self.disabled_capabilities
                )
                if not enabled_only or enabled:
                    result.append(item.model_copy(update={"enabled": enabled}))
        return result

    def definition(self, capability_id, plugin_id=None):
        return next(
            (
                item
                for item in self.definitions(True)
                if item.capability_id == capability_id
                and (plugin_id is None or item.plugin_id == plugin_id)
            ),
            None,
        )

    def context(self):
        return {
            "version": str(self.version),
            "registry_version": self.version,
            "plugins": [
                {
                    **plugin.context().model_dump(),
                    "capabilities": [
                        d.model_dump()
                        for d in self.definitions(True)
                        if d.plugin_id == plugin.plugin_id
                    ],
                }
                for plugin in self.plugins.values()
                if plugin.enabled
            ],
            "conversational_routes": [
                "conversation.general",
                "conversation.clarify",
                "conversation.unsupported",
            ],
        }

    def describe(self):
        return {
            "registry_version": self.version,
            "capabilities": [item.model_dump() for item in self.definitions()],
            "plugins": [
                {"plugin_id": plugin.plugin_id, "enabled": plugin.enabled}
                for plugin in self.plugins.values()
            ],
            "conversational_routes": [
                "conversation.general",
                "conversation.clarify",
                "conversation.unsupported",
            ],
        }
