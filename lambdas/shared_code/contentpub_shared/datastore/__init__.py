"""
Database abstraction layer for ContentPub.

Supports multiple datastore backends (RDS PostgreSQL, DynamoDB).
The backend is selected via the DATASTORE environment variable.
"""

from .factory import get_datastore

__all__ = ['get_datastore']

