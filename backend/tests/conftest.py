"""CI/test env defaults — must run before app modules are imported."""
import os

os.environ.setdefault("JWT_SECRET", "ci-test-jwt-secret-do-not-use-in-production-32b")
os.environ.setdefault("ENABLE_SCHEDULER", "false")
os.environ.setdefault("EXTERNAL_CRON_ENABLED", "true")