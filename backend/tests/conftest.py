import os

# The module-level ASGI app validates configuration on import. This is a
# test-only secret and is never used by a running environment.
os.environ.setdefault("APP_API_KEY", "test-only-secret-0123456789abcdef0123456789")
# Never let a developer's .env or Neon .env.local redirect tests to a remote
# or production database, or leak development flags into isolated unit tests.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["DATABASE_URL_UNPOOLED"] = ""
os.environ["APP_DEBUG"] = "false"
os.environ["AUTH_MODE"] = "local"
os.environ["AUTO_CREATE_SCHEMA"] = "false"
