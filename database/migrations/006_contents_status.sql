-- ContentPub Database Schema
-- Migration: 006_contents_status
-- Description: Add status column to contents table for draft/published workflow

-- ============================================================================
-- ADD STATUS COLUMN TO CONTENTS
-- ============================================================================

-- Add status column with default 'draft'
ALTER TABLE contents ADD COLUMN IF NOT EXISTS status VARCHAR(50) NOT NULL DEFAULT 'draft' 
    CHECK (status IN ('draft', 'published', 'archived'));

-- Create index for status filtering
CREATE INDEX IF NOT EXISTS idx_contents_status ON contents(status);

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON COLUMN contents.status IS 'Content publication status: draft, published, or archived';

