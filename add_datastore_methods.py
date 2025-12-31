#!/usr/bin/env python3
"""Add all missing datastore methods to base.py and dynamodb.py"""

# This script will add all missing list_* methods needed by handlers

METHODS_TO_ADD_BASE = """
    @abstractmethod
    def list_products_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        pass
    
    @abstractmethod  
    def list_contents_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        pass
    
    @abstractmethod
    def list_courses_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        pass
    
    @abstractmethod
    def list_memberships_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        pass
"""

METHODS_TO_ADD_DYNAMODB = """
    def list_products_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        response = self.products_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id)
        )
        return decimal_to_float(response.get('Items', []))
    
    def list_contents_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        response = self.contents_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id)
        )
        return decimal_to_float(response.get('Items', []))
    
    def list_courses_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        response = self.courses_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id)
        )
        return decimal_to_float(response.get('Items', []))
    
    def list_memberships_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        response = self.memberships_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id)
        )
        return decimal_to_float(response.get('Items', []))
"""

print("Methods defined. Add manually to files:")
print("1. lambdas/shared_code/contentpub_shared/datastore/base.py")
print("2. lambdas/shared_code/contentpub_shared/datastore/dynamodb.py")
