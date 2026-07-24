"""Sphinx configuration for nosql_trace docs (specs/005-sphinx-docs)."""

import os
import sys

sys.path.insert(0, os.path.abspath("../src"))

project = "nosql_trace"
copyright = "2026, Abhishek Chintagunta"
author = "Abhishek Chintagunta"
release = "0.2.0"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx.ext.intersphinx",
]

# The seven opt-in SDK integrations are never imported by the base package
# (nosql_trace.integrations.* raises ConfigurationError instead of
# ImportError if their extra isn't installed) -- mocked here so autodoc can
# still be pointed at those modules without installing every SDK extra in
# the docs build environment (research.md R3, specs/005-sphinx-docs).
autodoc_mock_imports = [
    "openai",
    "anthropic",
    "langchain_core",
    "crewai",
    "agno",
    "llama_index",
    "pydantic_ai",
]

napoleon_google_docstring = True
napoleon_numpy_docstring = True

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
}

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "sphinx_rtd_theme"
html_static_path = ["_static"]
