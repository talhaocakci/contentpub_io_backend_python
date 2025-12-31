"""
Datastore factory - DynamoDB ONLY.
"""

import os
import logging
from typing import Optional

from .base import DatastoreBase
from .dynamodb import DynamoDBDatastore

logger = logging.getLogger()

# Singleton instance
_datastore_instance: Optional[DatastoreBase] = None


def get_datastore() -> DatastoreBase:
    """Get the DynamoDB datastore instance (singleton)."""
    global _datastore_instance
    
    if _datastore_instance is not None:
        return _datastore_instance
    
        logger.info("Initializing DynamoDB datastore")
        _datastore_instance = DynamoDBDatastore()
    
    return _datastore_instance


def reset_datastore():
    """Reset the singleton instance. Useful for testing."""
    global _datastore_instance
    _datastore_instance = None
