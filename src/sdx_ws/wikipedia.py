"""Search Wikipedia through its public API. No key needed."""
import time
from importlib.metadata import version

import httpx2 as httpx

from .passages import Page, clean_line

# Wikimedia requires a tool name and a way to contact its maker, or it blocks requests.
USER_AGENT = f"sdx-ws/{version('sdx-ws')} (https://freeaiagent.in) httpx2/{version('httpx2')}"
MAX_WORDS = 300  # Wikipedia refuses longer searches
TRIES = 3
MAX_WAIT = 15  # seconds; if Wikipedia asks for longer, give up and say so


class SearchError(RuntimeError):
    """The search could not be done."""


class _Busy(SearchError):
    def __init__(self, message: str, wait: int):
        super().__init__(message)
        self.wait = wait


class Wikipedia:
    def __init__(self, language: str = "en", *, timeout: float = 10.0, _transport=None):
        self.host = f"{language}.wikipedia.org"
        self._http = httpx.Client(
            base_url=f"https://{self.host}", timeout=timeout, transport=_transport,
            headers={"User-Agent": USER_AGENT},
        )

    def close(self) -> None:
        self._http.close()

    def _get(self, **params) -> dict:
        """One API request, repeated politely if Wikipedia is busy."""
        for tries_left in reversed(range(TRIES)):
            try:
                return self._get_once(**params)
            except _Busy as e:
                if not tries_left or e.wait > MAX_WAIT:
                    raise
                time.sleep(e.wait)
        raise AssertionError("unreachable")

    def _get_once(self, **params) -> dict:
        try:
            r = self._http.get("/w/api.php", params={
                "action": "query", "format": "json", "formatversion": 2, **params})
        except httpx.TimeoutException as e:
            raise SearchError(f"{self.host} took too long to answer.") from e
        except httpx.TransportError as e:
            raise SearchError(f"Can't reach {self.host}. Check your internet connection "
                              "and the language setting.") from e
        if r.status_code in (429, 503):
            wait = r.headers.get("Retry-After", "")
            known = wait.isdecimal()
            raise _Busy(
                f"{self.host} is busy or limiting requests. Try again "
                + (f"in {wait} seconds." if known else "in a minute."),
                # Wikimedia asks for at least five seconds when it gives no time.
                wait=max(1, int(wait)) if known else 5)
        if r.status_code != 200:
            raise SearchError(f"{self.host} answered with error {r.status_code}.")
        try:
            data = r.json()
            if "error" in data:
                message = f"{self.host}: {clean_line(str(data['error'].get('info')))}"
                if "too-busy" in str(data["error"].get("code")):
                    raise _Busy(message, wait=5)
                raise SearchError(message)
            return data.get("query", {})
        except (ValueError, AttributeError, TypeError) as e:
            raise SearchError(f"{self.host} sent a reply that can't be read.") from e

    def search(self, words: str, limit: int = 3) -> list[Page]:
        """The top articles for ``words``, with their full text, best first."""
        found = self._get(list="search", srsearch=words, srlimit=limit, srprop="")
        pages = []
        for hit in found.get("search", []):
            # The API gives full text for one article per request.
            data = self._get(prop="extracts|info", pageids=hit["pageid"], explaintext=1,
                             exsectionformat="wiki", inprop="url")
            for p in data.get("pages", []):
                url = p.get("fullurl", "")
                if p.get("extract") and url.startswith(f"https://{self.host}/"):
                    pages.append(Page(clean_line(p["title"]), url, p["extract"]))
        return pages
