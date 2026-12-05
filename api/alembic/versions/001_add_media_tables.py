"""
Add media tables for content-addressed storage

Revision ID: 001_add_media_tables
Revises: 
Create Date: 2024-01-01 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '001_add_media_tables'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create media storage tables."""
    
    # Create media table (main content-addressed storage)
    op.create_table(
        'media',
        sa.Column('sha256', sa.String(64), primary_key=True),
        sa.Column('mime', sa.String(100), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('width', sa.Integer(), nullable=True),
        sa.Column('height', sa.Integer(), nullable=True),
        sa.Column('storage_bucket', sa.String(255), nullable=False),
        sa.Column('storage_key_original', sa.String(512), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('owner_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('visibility', sa.String(20), nullable=False, server_default='private'),
        sa.Column('exif', postgresql.JSON(), nullable=True),
        sa.Column('ocr_text', sa.Text(), nullable=True),
        sa.Column('image_embedding', postgresql.ARRAY(sa.Float), nullable=True),
        
        # Constraints
        sa.CheckConstraint('size_bytes >= 0', name='media_size_positive'),
        sa.CheckConstraint('width IS NULL OR width > 0', name='media_width_positive'),
        sa.CheckConstraint('height IS NULL OR height > 0', name='media_height_positive'),
        sa.CheckConstraint("visibility IN ('private', 'org', 'public')", name='media_visibility_valid'),
        sa.CheckConstraint("mime ~ '^[a-z0-9][a-z0-9!#$&\\-\\^_]*/[a-z0-9][a-z0-9!#$&\\-\\^_.]*$'", name='media_mime_valid'),
    )
    
    # Create indexes for media table
    op.create_index('idx_media_owner_created', 'media', ['owner_id', 'created_at'])
    op.create_index('idx_media_mime', 'media', ['mime'])
    op.create_index('idx_media_visibility', 'media', ['visibility'])
    op.create_index('idx_media_size', 'media', ['size_bytes'])
    op.create_index('idx_media_dimensions', 'media', ['width', 'height'])
    op.create_index('idx_media_ocr_text', 'media', ['ocr_text'])
    
    # Create media renditions table
    op.create_table(
        'media_renditions',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column('media_sha256', sa.String(64), nullable=False),
        sa.Column('kind', sa.String(50), nullable=False),
        sa.Column('storage_bucket', sa.String(255), nullable=False),
        sa.Column('storage_key', sa.String(512), nullable=False),
        sa.Column('width', sa.Integer(), nullable=True),
        sa.Column('height', sa.Integer(), nullable=True),
        sa.Column('size_bytes', sa.Integer(), nullable=True),
        
        # Foreign key constraint
        sa.ForeignKeyConstraint(['media_sha256'], ['media.sha256'], ondelete='CASCADE'),
        
        # Constraints
        sa.CheckConstraint("kind IN ('thumb_256', 'fit_1024', 'original')", name='rendition_kind_valid'),
        sa.CheckConstraint('width IS NULL OR width > 0', name='rendition_width_positive'),
        sa.CheckConstraint('height IS NULL OR height > 0', name='rendition_height_positive'),
        sa.CheckConstraint('size_bytes IS NULL OR size_bytes >= 0', name='rendition_size_positive'),
    )
    
    # Create indexes for media renditions
    op.create_index('idx_rendition_media_kind', 'media_renditions', ['media_sha256', 'kind'])
    op.create_index('idx_rendition_kind', 'media_renditions', ['kind'])
    op.create_index('idx_rendition_unique', 'media_renditions', ['media_sha256', 'kind'], unique=True)
    
    # Create media aliases table
    op.create_table(
        'media_aliases',
        sa.Column('alias', sa.String(255), primary_key=True),
        sa.Column('media_sha256', sa.String(64), nullable=False),
        
        # Foreign key constraint
        sa.ForeignKeyConstraint(['media_sha256'], ['media.sha256'], ondelete='CASCADE'),
        
        # Constraints
        sa.CheckConstraint("alias ~ '^[a-zA-Z0-9._-]+$'", name='alias_format_valid'),
        sa.CheckConstraint('length(alias) >= 1 AND length(alias) <= 255', name='alias_length_valid'),
    )
    
    # Create indexes for media aliases
    op.create_index('idx_alias_media', 'media_aliases', ['media_sha256'])
    
    # Create case-insensitive unique index for aliases
    op.execute('CREATE UNIQUE INDEX idx_alias_unique_lower ON media_aliases (LOWER(alias))')
    
    # Create media embeddings table (for future vector similarity search)
    op.create_table(
        'media_embeddings',
        sa.Column('media_sha256', sa.String(64), primary_key=True),
        sa.Column('embedding', postgresql.ARRAY(sa.Float), nullable=False),
        sa.Column('model_name', sa.String(100), nullable=False, server_default='clip-vit-base-patch32'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        
        # Foreign key constraint
        sa.ForeignKeyConstraint(['media_sha256'], ['media.sha256'], ondelete='CASCADE'),
    )
    
    # Create indexes for media embeddings
    op.create_index('idx_embedding_model', 'media_embeddings', ['model_name'])
    op.create_index('idx_embedding_created', 'media_embeddings', ['created_at'])
    
    # Create media access log table (optional, for analytics)
    op.create_table(
        'media_access_log',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column('media_sha256', sa.String(64), nullable=False),
        sa.Column('accessed_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('access_type', sa.String(50), nullable=False),
        sa.Column('rendition_kind', sa.String(50), nullable=True),
        sa.Column('user_agent', sa.String(512), nullable=True),
        sa.Column('ip_address', sa.String(45), nullable=True),
        sa.Column('referer', sa.String(512), nullable=True),
        
        # Foreign key constraint
        sa.ForeignKeyConstraint(['media_sha256'], ['media.sha256'], ondelete='CASCADE'),
        
        # Constraints
        sa.CheckConstraint("access_type IN ('view', 'download', 'embed', 'thumbnail')", name='access_type_valid'),
    )
    
    # Create indexes for media access log
    op.create_index('idx_access_media_time', 'media_access_log', ['media_sha256', 'accessed_at'])
    op.create_index('idx_access_type', 'media_access_log', ['access_type'])
    op.create_index('idx_access_time', 'media_access_log', ['accessed_at'])
    op.create_index('idx_access_partition', 'media_access_log', ['accessed_at', 'access_type'])
    
    # Create media processing queue table (optional, for background tasks)
    op.create_table(
        'media_processing_queue',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column('media_sha256', sa.String(64), nullable=False),
        sa.Column('task_type', sa.String(50), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('priority', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('task_data', postgresql.JSON(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('retry_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        
        # Foreign key constraint
        sa.ForeignKeyConstraint(['media_sha256'], ['media.sha256'], ondelete='CASCADE'),
        
        # Constraints
        sa.CheckConstraint("task_type IN ('rendition', 'ocr', 'embedding', 'analysis')", name='task_type_valid'),
        sa.CheckConstraint("status IN ('pending', 'processing', 'completed', 'failed', 'cancelled')", name='status_valid'),
        sa.CheckConstraint('retry_count >= 0', name='retry_count_positive'),
        sa.CheckConstraint('priority >= 0', name='priority_positive'),
    )
    
    # Create indexes for media processing queue
    op.create_index('idx_queue_status_priority', 'media_processing_queue', ['status', 'priority'])
    op.create_index('idx_queue_media', 'media_processing_queue', ['media_sha256'])
    op.create_index('idx_queue_task_type', 'media_processing_queue', ['task_type'])
    op.create_index('idx_queue_created', 'media_processing_queue', ['created_at'])


def downgrade() -> None:
    """Drop media storage tables."""
    
    # Drop tables in reverse order (due to foreign key constraints)
    op.drop_table('media_processing_queue')
    op.drop_table('media_access_log')
    op.drop_table('media_embeddings')
    op.drop_table('media_aliases')
    op.drop_table('media_renditions')
    op.drop_table('media')