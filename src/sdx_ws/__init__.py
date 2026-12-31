from importlib.metadata import version

from .agent import Answer, SearchAgent, Source, Step
from .config import Settings, SettingsError
from .model import LocalModel, ModelError
from .passages import Passage
from .search import Searcher
from .wikipedia import SearchError

__version__ = version("sdx-ws")

__all__ = ["Answer", "LocalModel", "ModelError", "Passage", "SearchAgent", "SearchError",
           "Searcher", "Settings", "SettingsError", "Source", "Step", "__version__"]
