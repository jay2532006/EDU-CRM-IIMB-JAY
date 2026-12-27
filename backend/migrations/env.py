from alembic import context

# educrm.local passes a connection that belongs to the database owner.
connection = context.config.attributes["connection"]
context.configure(connection=connection)
with context.begin_transaction():
    context.run_migrations()
