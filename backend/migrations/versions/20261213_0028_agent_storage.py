"""agent storage

Revision ID: e94ea4d51ce6
Revises: 8d2f6b1a4c57
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'e94ea4d51ce6'
down_revision: str | None = '8d2f6b1a4c57'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Tot ce ține agentul de operațiuni, într-o singură migrare. Corpurile din contract stau în
    # JSONB, fiindcă se mai pot schimba. Momentele sunt pe ceasul evenimentului, în afară de
    # `received_at`, `created_at`, `updated_at` și `resolved_at`, care sunt ore reale.

    # Ultimul tablou operațional al unui eveniment; fiecare tablou nou îl înlocuiește.
    op.create_table('operations_snapshots',
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('run_id', sa.Text(), nullable=False),
    sa.Column('as_of', sa.DateTime(timezone=True), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('picture', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_operations_snapshots_event_id_events')),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_operations_snapshots'))
    )

    # Comenzile pentru simulator. `sequence` îl dă doar baza (GENERATED ALWAYS) și nu o ia de la
    # capăt când se șterg rânduri. `decision_id` și `action_id` nu au cheie străină: golirea
    # serii șterge deciziile separat.
    op.create_table('simulation_commands',
    sa.Column('sequence', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('run_id', sa.Text(), nullable=True),
    sa.Column('issuer', sa.Text(), nullable=False),
    sa.Column('decision_id', sa.Uuid(), nullable=True),
    sa.Column('action_id', sa.Uuid(), nullable=True),
    sa.Column('purpose', sa.Text(), server_default='apply', nullable=False),
    sa.Column('action', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.Text(), server_default='pending', nullable=False),
    sa.Column('issued_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('result', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("issuer IN ('agent', 'human')", name=op.f('ck_simulation_commands_issuer')),
    sa.CheckConstraint("purpose IN ('apply', 'undo')", name=op.f('ck_simulation_commands_purpose')),
    sa.CheckConstraint("status IN ('pending', 'applied', 'refused', 'expired')", name=op.f('ck_simulation_commands_status')),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_simulation_commands_event_id_events')),
    sa.PrimaryKeyConstraint('sequence', name=op.f('pk_simulation_commands')),
    sa.UniqueConstraint('id', name=op.f('uq_simulation_commands_id'))
    )
    op.create_index(op.f('ix_simulation_commands_status_sequence'), 'simulation_commands', ['status', 'sequence'], unique=False)

    # Deciziile agentului. `revision` vine dintr-o secvență de sine stătătoare, nu una a
    # coloanei: serviciile iau din ea o valoare nouă la fiecare schimbare, iar ștergerea
    # deciziilor nu o întoarce.
    op.execute(sa.schema.CreateSequence(sa.Sequence('agent_decision_revision_seq')))
    op.create_table('agent_decisions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('run_id', sa.Text(), nullable=True),
    sa.Column('revision', sa.BigInteger(), server_default=sa.text("nextval('agent_decision_revision_seq')"), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('mode', sa.Text(), nullable=True),
    sa.Column('trigger', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('reasoning', sa.Text(), nullable=False),
    sa.Column('question', sa.Text(), nullable=True),
    sa.Column('evidence', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('outcome', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('outcome_due_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('model', sa.Text(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('simulated', sa.Boolean(), nullable=False),
    sa.CheckConstraint("kind IN ('action', 'no_action', 'question')", name=op.f('ck_agent_decisions_kind')),
    sa.CheckConstraint("mode IN ('off', 'supervised', 'autonomous')", name=op.f('ck_agent_decisions_mode')),
    sa.CheckConstraint("status IN ('proposed', 'executing', 'undoing', 'applied', 'undone', 'refused', 'failed', 'rejected', 'expired', 'noted')", name=op.f('ck_agent_decisions_status')),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_agent_decisions_event_id_events')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_decisions')),
    sa.UniqueConstraint('revision', name=op.f('uq_agent_decisions_revision'))
    )
    op.create_index(op.f('ix_agent_decisions_event_id_decided_at'), 'agent_decisions', ['event_id', 'decided_at'], unique=False)
    op.create_index(op.f('ix_agent_decisions_event_id_revision'), 'agent_decisions', ['event_id', 'revision'], unique=False)

    # Acțiunile unei decizii, șterse odată cu ea. Comenzile lor sunt numite fără cheie străină.
    op.create_table('agent_decision_actions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('decision_id', sa.Uuid(), nullable=False),
    sa.Column('position', sa.BigInteger(), nullable=False),
    sa.Column('action', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('autonomy', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('refusal', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('effect', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('undo_refusal', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('command_id', sa.Uuid(), nullable=True),
    sa.Column('undo_command_id', sa.Uuid(), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('applied_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('undo_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('undone_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("autonomy IN ('automatic', 'needs_acceptance')", name=op.f('ck_agent_decision_actions_autonomy')),
    sa.CheckConstraint('position >= 0', name=op.f('ck_agent_decision_actions_position')),
    sa.CheckConstraint("status IN ('proposed', 'executing', 'applied', 'undoing', 'undone', 'refused', 'failed', 'rejected', 'expired')", name=op.f('ck_agent_decision_actions_status')),
    sa.ForeignKeyConstraint(['decision_id'], ['agent_decisions.id'], name=op.f('fk_agent_decision_actions_decision_id_agent_decisions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_decision_actions')),
    sa.UniqueConstraint('decision_id', 'position', name=op.f('uq_agent_decision_actions_decision_id_position'))
    )

    # Regulile organizatorului: texte de cel mult 280 de caractere.
    op.create_table('agent_policies',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('source', sa.Text(), server_default='human', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("source IN ('human', 'chat')", name=op.f('ck_agent_policies_source')),
    sa.CheckConstraint('char_length(text) BETWEEN 1 AND 280', name=op.f('ck_agent_policies_text')),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_agent_policies_event_id_events')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_policies'))
    )
    op.create_index(op.f('ix_agent_policies_event_id_created_at'), 'agent_policies', ['event_id', 'created_at'], unique=False)

    # Starea agentului, un rând pe eveniment. Codul și mesajul pauzei vin împreună.
    op.create_table('agent_state',
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('mode', sa.Text(), server_default='off', nullable=False),
    sa.Column('paused_code', sa.Text(), nullable=True),
    sa.Column('paused_message', sa.Text(), nullable=True),
    sa.Column('last_decision_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_heartbeat_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("mode IN ('off', 'supervised', 'autonomous')", name=op.f('ck_agent_state_mode')),
    sa.CheckConstraint('(paused_code IS NULL) = (paused_message IS NULL)', name=op.f('ck_agent_state_paused')),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_agent_state_event_id_events')),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_agent_state'))
    )

    # Problemele pe care detectorul le vede acum, ca „văzută prima oară” să țină între evaluări.
    op.create_table('situation_problems',
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('problem_id', sa.Text(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('severity', sa.Double(), nullable=False),
    sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('agent_severity', sa.Double(), nullable=True),
    sa.Column('agent_decision_id', sa.Uuid(), nullable=True),
    sa.CheckConstraint('agent_severity IS NULL OR agent_severity BETWEEN 0 AND 1', name=op.f('ck_situation_problems_agent_severity')),
    sa.CheckConstraint('severity BETWEEN 0 AND 1', name=op.f('ck_situation_problems_severity')),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_situation_problems_event_id_events')),
    sa.PrimaryKeyConstraint('event_id', 'problem_id', name=op.f('pk_situation_problems'))
    )


def downgrade() -> None:
    op.drop_table('situation_problems')
    op.drop_table('agent_state')
    op.drop_index(op.f('ix_agent_policies_event_id_created_at'), table_name='agent_policies')
    op.drop_table('agent_policies')
    op.drop_table('agent_decision_actions')
    op.drop_index(op.f('ix_agent_decisions_event_id_revision'), table_name='agent_decisions')
    op.drop_index(op.f('ix_agent_decisions_event_id_decided_at'), table_name='agent_decisions')
    op.drop_table('agent_decisions')
    # Abia după tabel: valoarea implicită a coloanei `revision` depinde de secvență.
    op.execute(sa.schema.DropSequence(sa.Sequence('agent_decision_revision_seq')))
    op.drop_index(op.f('ix_simulation_commands_status_sequence'), table_name='simulation_commands')
    op.drop_table('simulation_commands')
    op.drop_table('operations_snapshots')
