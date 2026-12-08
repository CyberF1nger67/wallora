"""User-facing daemon commands, assembled from the topic mixins."""

from .library_commands import LibraryMixin
from .playback_commands import PlaybackMixin
from .settings_commands import SettingsMixin


class CommandsMixin(PlaybackMixin, SettingsMixin, LibraryMixin):
    """Everything the IPC layer may call, grouped by topic."""
