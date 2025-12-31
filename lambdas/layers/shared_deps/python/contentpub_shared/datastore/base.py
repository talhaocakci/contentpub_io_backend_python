"""
Abstract base class for datastore implementations.

Defines the interface that all datastore backends must implement.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple


class DatastoreBase(ABC):
    """Abstract base class for datastore operations."""
    
    # ============================================================================
    # USERS
    # ============================================================================
    
    @abstractmethod
    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Get user by ID with embedded applications and memberships."""
        pass
    
    @abstractmethod
    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        """Get user by email."""
        pass
    
    @abstractmethod
    def create_user(self, user_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new user."""
        pass
    
    @abstractmethod
    def update_user(self, user_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update user fields."""
        pass
    
    @abstractmethod
    def add_user_application(self, user_id: str, application_id: str, role: str) -> bool:
        """Add application role to user and contributor to application."""
        pass
    
    @abstractmethod
    def remove_user_application(self, user_id: str, application_id: str) -> bool:
        """Remove application role from user and contributor from application."""
        pass
    
    @abstractmethod
    def update_user_memberships(self, user_id: str, memberships: List[Dict[str, Any]]) -> bool:
        """Replace user's memberships array."""
        pass
    
    # ============================================================================
    # APPLICATIONS
    # ============================================================================
    
    @abstractmethod
    def get_application(self, application_id: str) -> Optional[Dict[str, Any]]:
        """Get application by ID with embedded contributors."""
        pass
    
    @abstractmethod
    def get_application_by_slug(self, slug: str) -> Optional[Dict[str, Any]]:
        """Get application by slug."""
        pass
    
    @abstractmethod
    def list_applications(self, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """List all applications."""
        pass
    
    @abstractmethod
    def create_application(self, app_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new application."""
        pass
    
    @abstractmethod
    def update_application(self, application_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update application fields."""
        pass
    
    @abstractmethod
    def delete_application(self, application_id: str) -> bool:
        """Delete an application."""
        pass
    
    # ============================================================================
    # PRODUCTS
    # ============================================================================
    
    @abstractmethod
    def get_product(self, product_id: str) -> Optional[Dict[str, Any]]:
        """Get product with embedded prices and contents."""
        pass
    
    @abstractmethod
    def list_products(self, application_id: str, filters: Optional[Dict[str, Any]] = None, 
                     limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List products for an application. Returns (products, total_count)."""
        pass
    
    @abstractmethod
    def create_product(self, product_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new product with embedded prices and contents."""
        pass
    
    @abstractmethod
    def update_product(self, product_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update product fields (prices and contents are replaced entirely)."""
        pass
    
    @abstractmethod
    def delete_product(self, product_id: str) -> bool:
        """Delete a product."""
        pass
    
    @abstractmethod
    def list_products_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all products for an application."""
        pass
    
    # ============================================================================
    # CONTENTS
    # ============================================================================
    
    @abstractmethod
    def get_content(self, content_id: str) -> Optional[Dict[str, Any]]:
        """Get content by ID."""
        pass
    
    @abstractmethod
    def list_contents(self, application_id: str, filters: Optional[Dict[str, Any]] = None,
                     limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List contents for an application."""
        pass
    
    @abstractmethod
    def create_content(self, content_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new content item."""
        pass
    
    @abstractmethod
    def update_content(self, content_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update content fields."""
        pass
    
    @abstractmethod
    def delete_content(self, content_id: str) -> bool:
        """Delete a content item."""
        pass
    
    @abstractmethod
    def list_contents_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all contents for an application."""
        pass
    
    # ============================================================================
    # COURSES
    # ============================================================================
    
    @abstractmethod
    def get_course(self, course_id: str) -> Optional[Dict[str, Any]]:
        """Get course with embedded curriculum."""
        pass
    
    @abstractmethod
    def list_courses(self, application_id: str, filters: Optional[Dict[str, Any]] = None,
                    limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List courses for an application."""
        pass
    
    @abstractmethod
    def create_course(self, course_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new course with embedded curriculum."""
        pass
    
    @abstractmethod
    def update_course(self, course_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update course fields (curriculum is replaced entirely)."""
        pass
    
    @abstractmethod
    def delete_course(self, course_id: str) -> bool:
        """Delete a course."""
        pass
    
    @abstractmethod
    def list_courses_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all courses for an application."""
        pass
    
    # ============================================================================
    # MEMBERSHIPS
    # ============================================================================
    
    @abstractmethod
    def get_membership(self, membership_id: str) -> Optional[Dict[str, Any]]:
        """Get membership with embedded prices and products."""
        pass
    
    @abstractmethod
    def list_memberships(self, application_id: str, filters: Optional[Dict[str, Any]] = None,
                        limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List memberships for an application."""
        pass
    
    @abstractmethod
    def create_membership(self, membership_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new membership with embedded prices and products."""
        pass
    
    @abstractmethod
    def update_membership(self, membership_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update membership fields (prices and products are replaced entirely)."""
        pass
    
    @abstractmethod
    def delete_membership(self, membership_id: str) -> bool:
        """Delete a membership."""
        pass
    
    @abstractmethod
    def list_memberships_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all memberships for an application."""
        pass
    
    # ============================================================================
    # COUPONS
    # ============================================================================
    
    @abstractmethod
    def get_coupon(self, coupon_id: str) -> Optional[Dict[str, Any]]:
        """Get coupon by ID."""
        pass
    
    @abstractmethod
    def get_coupon_by_code(self, application_id: str, code: str) -> Optional[Dict[str, Any]]:
        """Get coupon by code within an application."""
        pass
    
    @abstractmethod
    def list_coupons(self, application_id: str, filters: Optional[Dict[str, Any]] = None,
                    limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List coupons for an application."""
        pass
    
    @abstractmethod
    def create_coupon(self, coupon_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new coupon."""
        pass
    
    @abstractmethod
    def update_coupon(self, coupon_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update coupon fields."""
        pass
    
    @abstractmethod
    def delete_coupon(self, coupon_id: str) -> bool:
        """Delete a coupon."""
        pass
    
    # ============================================================================
    # TRANSACTIONS (formerly purchases)
    # ============================================================================
    
    @abstractmethod
    def get_transaction(self, transaction_id: str) -> Optional[Dict[str, Any]]:
        """Get transaction by ID."""
        pass
    
    @abstractmethod
    def list_transactions(self, filters: Optional[Dict[str, Any]] = None,
                         limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List transactions with filters (user_id, application_id, type)."""
        pass
    
    @abstractmethod
    def list_transactions_by_user(self, user_id: str) -> List[Dict[str, Any]]:
        """List all transactions for a specific user."""
        pass
    
    @abstractmethod
    def list_transactions_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all transactions for a specific application."""
        pass
    
    @abstractmethod
    def create_transaction(self, transaction_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new transaction."""
        pass
    
    @abstractmethod
    def update_transaction(self, transaction_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update transaction fields."""
        pass
    
    # ============================================================================
    # USER CONTENT PROGRESS
    # ============================================================================
    
    @abstractmethod
    def get_user_progress(self, user_id: str, content_id: str) -> Optional[Dict[str, Any]]:
        """Get user's progress on a content item."""
        pass
    
    @abstractmethod
    def list_user_progress(self, user_id: str) -> List[Dict[str, Any]]:
        """Get all progress entries for a user."""
        pass
    
    @abstractmethod
    def update_user_progress(self, user_id: str, content_id: str, 
                            progress_data: Dict[str, Any]) -> Dict[str, Any]:
        """Update or create user's progress on content."""
        pass
    
    # ============================================================================
    # UPLOADS
    # ============================================================================
    
    @abstractmethod
    def get_upload(self, upload_id: str) -> Optional[Dict[str, Any]]:
        """Get upload by ID."""
        pass
    
    @abstractmethod
    def list_uploads(self, filters: Optional[Dict[str, Any]] = None,
                    limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List uploads with filters."""
        pass
    
    @abstractmethod
    def create_upload(self, upload_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new upload record."""
        pass
    
    @abstractmethod
    def update_upload(self, upload_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update upload fields."""
        pass
    
    @abstractmethod
    def delete_upload(self, upload_id: str) -> bool:
        """Delete an upload record."""
        pass

