"""Agrega régimen y tarifa de IVA declarados al registro de empresas."""

from alembic import op
import sqlalchemy as sa

revision = '20261203_02'
down_revision = '20261022_01'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    existing_tables = set(inspector.get_table_names())
    if 'companies' not in existing_tables:
        return
    cols = {c['name'] for c in inspector.get_columns('companies')}
    if 'vat_regime' not in cols:
        op.add_column(
            'companies',
            sa.Column('vat_regime', sa.String(30), nullable=False, server_default='por_confirmar'),
        )
    if 'vat_rate' not in cols:
        op.add_column(
            'companies',
            sa.Column('vat_rate', sa.String(10), nullable=False, server_default=''),
        )


def downgrade():
    raise RuntimeError('No hay downgrade destructivo. Restaurar una copia en una base nueva.')
