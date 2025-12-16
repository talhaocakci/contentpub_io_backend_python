-- ContentPub Database Schema
-- Migration: 004_product_contents
-- Description: Create many-to-many relationship between products and contents

-- ============================================================================
-- PRODUCT CONTENTS (Many-to-Many)
-- ============================================================================

-- Create the join table for product-content relationship
CREATE TABLE IF NOT EXISTS product_contents (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    content_id UUID NOT NULL REFERENCES contents(id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(product_id, content_id)
);

CREATE INDEX IF NOT EXISTS idx_product_contents_product_id ON product_contents(product_id);
CREATE INDEX IF NOT EXISTS idx_product_contents_content_id ON product_contents(content_id);
CREATE INDEX IF NOT EXISTS idx_product_contents_order ON product_contents(product_id, order_index);

-- ============================================================================
-- MIGRATE EXISTING DATA (if any contents have product_id set)
-- ============================================================================

-- Copy existing product-content relationships to the new table
INSERT INTO product_contents (product_id, content_id, order_index, created_at)
SELECT 
    product_id, 
    id as content_id,
    ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY created_at) - 1 as order_index,
    created_at
FROM contents 
WHERE product_id IS NOT NULL
ON CONFLICT (product_id, content_id) DO NOTHING;

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE product_contents IS 'Many-to-many relationship between products and contents';
COMMENT ON COLUMN product_contents.order_index IS 'Display order of content within the product';

