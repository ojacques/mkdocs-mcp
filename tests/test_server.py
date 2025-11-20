"""Tests for MkDocs MCP server."""

import pytest
import asyncio
from mkdocs_mcp.server import fetch_search_index, search_docs


@pytest.mark.asyncio
async def test_fetch_search_index():
    """Test fetching search index from MkDocs Material site."""
    index = await fetch_search_index("https://squidfunk.github.io/mkdocs-material")
    
    assert "docs" in index
    assert len(index["docs"]) > 0
    assert "config" in index


@pytest.mark.asyncio
async def test_search_docs_exact_match():
    """Test search with exact phrase match."""
    index = await fetch_search_index("https://squidfunk.github.io/mkdocs-material")
    results = search_docs(index, "blog", limit=5, base_url="https://squidfunk.github.io/mkdocs-material")
    
    assert len(results) > 0
    assert all("url" in r for r in results)
    assert all("title" in r for r in results)
    assert all("location" in r for r in results)


@pytest.mark.asyncio
async def test_search_docs_multi_word():
    """Test search with multiple words."""
    index = await fetch_search_index("https://squidfunk.github.io/mkdocs-material")
    results = search_docs(index, "setting up blog", limit=5, base_url="https://squidfunk.github.io/mkdocs-material")
    
    assert len(results) > 0
    assert all("url" in r for r in results)


@pytest.mark.asyncio
async def test_search_docs_no_duplicates():
    """Test that search results don't contain duplicate base pages."""
    index = await fetch_search_index("https://squidfunk.github.io/mkdocs-material")
    results = search_docs(index, "blog", limit=10, base_url="https://squidfunk.github.io/mkdocs-material")
    
    locations = [r["location"] for r in results]
    assert len(locations) == len(set(locations)), "Search results contain duplicate locations"


@pytest.mark.asyncio
async def test_search_docs_limit():
    """Test that search respects limit parameter."""
    index = await fetch_search_index("https://squidfunk.github.io/mkdocs-material")
    results = search_docs(index, "material", limit=3, base_url="https://squidfunk.github.io/mkdocs-material")
    
    assert len(results) <= 3


@pytest.mark.asyncio
async def test_get_page():
    """Test fetching a page from MkDocs Material site."""
    import httpx
    from markdownify import markdownify as md
    import re
    
    base_url = "https://squidfunk.github.io/mkdocs-material"
    location = "getting-started/"
    page_url = f"{base_url}/{location}"
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(page_url)
        assert response.status_code == 200
        
        html_content = response.text
        match = re.search(r'<article[^>]*class="[^"]*md-content__inner[^"]*"[^>]*>(.*?)</article>', html_content, re.DOTALL)
        assert match is not None, "Could not find article content"
        
        article_html = match.group(1)
        markdown_text = md(article_html, heading_style="ATX")
        
        assert len(markdown_text) > 0
        assert "Getting started" in markdown_text or "getting started" in markdown_text.lower()


@pytest.mark.asyncio
async def test_powertools_search_index():
    """Test fetching AWS Powertools search index."""
    index = await fetch_search_index("https://docs.aws.amazon.com/powertools/python/latest")
    
    assert "docs" in index
    assert len(index["docs"]) > 0


@pytest.mark.asyncio
async def test_powertools_search():
    """Test searching AWS Powertools documentation."""
    index = await fetch_search_index("https://docs.aws.amazon.com/powertools/python/latest")
    results = search_docs(index, "logger", limit=5, base_url="https://docs.aws.amazon.com/powertools/python/latest")
    
    assert len(results) > 0
    assert all("url" in r for r in results)
