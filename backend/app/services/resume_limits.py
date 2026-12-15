"""Lightweight resume limits shared by schemas and document processors.

Keeping these constants in a module without heavy imports lets API routes and
request models load at startup without pulling PDF/DOCX/image libraries until
a document endpoint is actually used.
"""

MAX_FILE = 10 * 1024 * 1024
MAX_TEXT = 40000
