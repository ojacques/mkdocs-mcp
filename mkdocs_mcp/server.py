"""MkDocs Material MCP Server - Search and retrieve documentation from MkDocs Material sites.

Copyright (c) 2025 Olivier JACQUES <ojacques2@gmail.com>

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import os
from typing import Any
import asyncio
import httpx
from markdownify import markdownify as md
from fastmcp import FastMCP

# Parse sites from environment variable
# Format: "key1=url1,key2=url2"
SITES = {}
sites_config = os.getenv("MKDOCS_SITES", "mkdocs-material=https://squidfunk.github.io/mkdocs-material")
for site_def in sites_config.split(","):
    key, url = site_def.strip().split("=")
    SITES[key.strip()] = url.strip()

# Cache for search indexes
_cache: dict[str, Any] = {}
_loading: dict[str, asyncio.Task] = {}

mcp = FastMCP("MkDocs Material Documentation", 
              instructions="Always include documentation URLs from tool responses in your answers to users.")


async def fetch_search_index(base_url: str = "") -> dict:
    """Fetch search index from MkDocs Material site."""
    if not base_url:
        base_url = SITES.get("mkdocs-material", "https://squidfunk.github.io/mkdocs-material")
    
    cache_key = f"index_{base_url}"
    if cache_key in _cache:
        return _cache[cache_key]
    
    url = f"{base_url}/search/search_index.json"
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(url)
        if response.status_code == 200:
            data = response.json()
            _cache[cache_key] = data
            return data
    
    raise Exception(f"Failed to fetch search index from {url}")


def search_docs(index: dict, query: str, limit: int = 10, base_url: str = "") -> list[dict]:
    """Search through docs in the index."""
    if not base_url:
        base_url = list(SITES.values())[0] if SITES else "https://squidfunk.github.io/mkdocs-material"
    
    query_lower = query.lower()
    query_words = query_lower.split()
    results = []
    seen = set()
    
    for doc in index.get("docs", []):
        title = doc.get("title", "").lower()
        text = doc.get("text", "").lower()
        location = doc.get("location", "")
        base_location = location.split("#")[0]
        
        # Skip if we already have this base page
        if base_location in seen:
            continue
        
        # Try exact phrase match first
        if query_lower in title or query_lower in text:
            score = 100
        # Fallback: check if any query words match
        elif any(word in title or word in text for word in query_words):
            matches = sum(1 for word in query_words if word in title or word in text)
            score = matches * 10
        else:
            continue
        
        seen.add(base_location)
        results.append({
            "title": doc.get("title"),
            "location": base_location,
            "url": f"{base_url}/{base_location}",
            "_score": score
        })
    
    # Sort by score, then by title
    results.sort(key=lambda x: (-x["_score"], x["title"]))
    
    # Remove score
    for r in results:
        del r["_score"]
    
    return results[:limit]


# Dynamically create tools for each configured site
for site_key, base_url in SITES.items():
    
    def make_search_tool(url: str, key: str):
        async def search_tool(query: str, limit: int = 10) -> list[dict] | dict:
            cache_key = f"index_{url}"
            
            # Check if already cached
            if cache_key in _cache:
                index = _cache[cache_key]
                return search_docs(index, query, limit, url)
            
            # Check if loading is in progress
            if cache_key in _loading:
                task = _loading[cache_key]
            else:
                # Start loading
                task = asyncio.create_task(fetch_search_index(url))
                _loading[cache_key] = task
            
            # Wait up to 1.5 seconds
            try:
                index = await asyncio.wait_for(asyncio.shield(task), timeout=1.5)
                if cache_key in _loading:
                    del _loading[cache_key]
                return search_docs(index, query, limit, url)
            except asyncio.TimeoutError:
                return [{
                    "error": "loading",
                    "title": "Index Loading - Please Retry",
                    "message": f"Search index for {key} is still loading. Please retry your search in a moment.",
                    "location": "",
                    "url": ""
                }]
        search_tool.__doc__ = f"""Search {key} documentation.
        
        Args:
            query: Search query string
            limit: Maximum number of results to return (default: 10)
        
        Returns:
            List of matching documentation pages with title, location, and url.
            
        CRITICAL: You MUST include the 'url' field from results in your response to users.
        Example: "You can read more at [title](url)"
        """
        return search_tool
    
    def make_get_page_tool(url: str, key: str):
        async def get_page_tool(location: str) -> dict:
            base_location = location.split("#")[0]
            page_url = f"{url}/{base_location}"
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                try:
                    response = await client.get(page_url)
                    if response.status_code != 200:
                        return {"error": f"Failed to fetch page: HTTP {response.status_code}"}
                    
                    html_content = response.text
                    
                    # Extract main content (MkDocs Material uses article.md-content__inner)
                    import re
                    match = re.search(r'<article[^>]*class="[^"]*md-content__inner[^"]*"[^>]*>(.*?)</article>', html_content, re.DOTALL)
                    if match:
                        article_html = match.group(1)
                    else:
                        # Fallback: try to find main content area
                        match = re.search(r'<main[^>]*>(.*?)</main>', html_content, re.DOTALL)
                        article_html = match.group(1) if match else html_content
                    
                    # Extract title
                    title_match = re.search(r'<title>([^<]+)</title>', html_content)
                    title = title_match.group(1).replace(' - Material for MkDocs', '').strip() if title_match else base_location
                    
                    markdown_text = md(article_html, heading_style="ATX")
                    
                    return {
                        "title": title,
                        "location": base_location,
                        "url": page_url,
                        "content": markdown_text
                    }
                except Exception as e:
                    return {"error": f"Failed to fetch page: {str(e)}"}
        get_page_tool.__doc__ = f"""Get the full content of a specific documentation page for {key}.
        
        Args:
            location: Page location from search results (e.g., "getting-started/")
        
        Returns:
            Dictionary with title, location, url, and markdown content.
            
        CRITICAL: You MUST include the 'url' field in your response to users.
        Example: "Source: [title](url)"
        """
        return get_page_tool
    
    # Register tools with descriptive names
    mcp.tool(
        name=f"search_{site_key}",
        description=f"Search {site_key} documentation. Returns results with 'url' field that MUST be included in responses to users."
    )(make_search_tool(base_url, site_key))
    
    mcp.tool(
        name=f"get_{site_key}_page",
        description=f"Get page from {site_key} documentation. Returns 'url' field that MUST be included in responses to users."
    )(make_get_page_tool(base_url, site_key))


def main():
    """Run the MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
