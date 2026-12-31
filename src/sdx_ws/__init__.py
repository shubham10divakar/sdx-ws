from importlib.metadata import version

from .config import Settings, SettingsError
from .model import LocalModel, ModelError
from .passages import Passage
from .search import Searcher
from .wikipedia import SearchError

__version__ = version("sdx-ws")

__all__ = ["LocalModel", "ModelError", "Passage", "SearchError", "Searcher", "Settings",
           "SettingsError", "__version__"]
