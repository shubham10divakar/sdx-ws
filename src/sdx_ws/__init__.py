from importlib.metadata import version

from .config import Settings, SettingsError
from .model import LocalModel, ModelError

__version__ = version("sdx-ws")

__all__ = ["LocalModel", "ModelError", "Settings", "SettingsError", "__version__"]
