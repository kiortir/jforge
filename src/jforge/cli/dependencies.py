"""Composition root: the single place that builds the CLI application graph.

Typer commands take collaborators from here instead of wiring services,
managers and the plugin runner by hand, so the construction rules live in
exactly one module.
"""

from dataclasses import dataclass

from jforge.cli.prompts.trust import ask_consent
from jforge.config.local_config import LocalConfigManager
from jforge.config.trust import TrustManager
from jforge.plugins.runner import PluginRunner
from jforge.plugins.runtime import PluginRuntime
from jforge.service.generation import GenerationService
from jforge.service.repository_manager import RepositoryManager


def build_config_manager() -> LocalConfigManager:
    return LocalConfigManager()


@dataclass(frozen=True)
class Dependencies:
    """The fully wired application graph a command needs to do its work."""

    config_manager: LocalConfigManager
    repository_manager: RepositoryManager
    generation_service: GenerationService
    trust_manager: TrustManager
    plugin_runner: PluginRunner


def build_dependencies() -> Dependencies:
    """Build the whole graph, sharing one config instance across components."""
    config_manager = build_config_manager()
    repository_manager = RepositoryManager(config_manager)
    trust_manager = TrustManager(config_manager.data_dir)
    return Dependencies(
        config_manager=config_manager,
        repository_manager=repository_manager,
        generation_service=GenerationService(repository_manager),
        trust_manager=trust_manager,
        plugin_runner=PluginRunner(PluginRuntime(), trust_manager, consent=ask_consent),
    )
