"""associate conversations with documents

Revision ID: 2ecc99b62e77
Revises: 09a76734325f
Create Date: 2026-12-02 08:04:01.535513

"""
from sqlalchemy.dialects import postgresql
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2ecc99b62e77'
down_revision: Union[str, Sequence[str], None] = '09a76734325f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'conversations',
        sa.Column(
            'document_id',
            postgresql.UUID(as_uuid=True),
            nullable=True
        )
    )

    op.create_foreign_key(
        'fk_conversations_document_id_documents',
        'conversations',
        'documents',
        ['document_id'],
        ['id'],
        ondelete='CASCADE'
    )


def downgrade() -> None:
    op.drop_constraint(
        'fk_conversations_document_id_documents',
        'conversations',
        type_='foreignkey'
    )

    op.drop_column('conversations', 'document_id')