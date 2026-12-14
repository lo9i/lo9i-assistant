"""Web search and page extraction behind swappable providers (used by core/tools/web.py).

- providers: SearchProvider interface; metasearch (public engines via ddgs) and the Brave API.
- keyless: search services with free endpoints (Exa, Parallel, Keenable), the last fallback.
- fetch: downloads a page and turns it into text.
- obscura, browser: read pages after their scripts ran (Obscura first; Playwright's Chromium for a thin
  plain download).
- url_safety: which URLs may be fetched.
- cache, truncate: result caching and long-page handling.
- service: ties them together.
"""
