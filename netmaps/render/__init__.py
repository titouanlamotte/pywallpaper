"""Image generation. Reads collected layers; never downloads by itself
except when the user agrees to collect a missing layer."""
from .draw import render

__all__ = ["render"]
