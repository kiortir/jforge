"""Composition root: the single place that builds the CLI application graph.

Typer commands take collaborators from here instead of wiring services,
managers and the plugin runner by hand, so the construction rules live in
exactly one module.
"""

from dataclasses import dataclass

from jforge.cli.prompts.trust import ask_consent
from jforge.config.app_dirs import AppDirs
from jforge.config.trust import TrustManager
from jforge.plugins.runner import PluginRunner
from jforge.plugins.runtime import PluginRuntime
from jforge.service.generation import GenerationService


def build_app_dirs() -> AppDirs:
    return AppDirs()


@dataclass(frozen=True)
class Dependencies:
    """The fully wired application graph a command needs to do its work."""

    app_dirs: AppDirs
    generation_service: GenerationService
    trust_manager: TrustManager
    plugin_runner: PluginRunner


def build_dependencies() -> Dependencies:
    """Build the whole graph, sharing one data dir across components."""
    app_dirs = build_app_dirs()
    trust_manager = TrustManager(app_dirs.data_dir)
    return Dependencies(
        app_dirs=app_dirs,
        generation_service=GenerationService(),
        trust_manager=trust_manager,
        plugin_runner=PluginRunner(PluginRuntime(), trust_manager, consent=ask_consent),
    )
