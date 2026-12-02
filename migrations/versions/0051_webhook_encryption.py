"""Webhook address and secret kept encrypted; the default retention for new projects is 30 days.

Revision ID: 0051
Revises: 0050

(a) projects.webhook_url_encrypted and projects.webhook_secret_encrypted are new, empty columns. From now on the app writes only
    these (and clears the plaintext columns). Reads use the encrypted value and fall back to the plaintext column until
    `python scripts/encrypt_webhooks.py --apply` has copied it. Nothing is encrypted by this migration itself, because the server's
    SECRET_KEY is not guaranteed to be present when migrations run.
    A small database trigger also clears the encrypted copy when code clears the plaintext columns without touching the encrypted
    ones (the "someone left, remove their webhook" path in auth/departures.py), so a removed webhook cannot survive in encrypted form.
(b) projects.content_retention_days now defaults to 30 in the database (it was 90), matching the app's own default. Existing rows keep their
    value. The 1..3650 check stays: rows set to more than 90 days may exist and are not changed here.
"""

import os

from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE projects ADD COLUMN webhook_url_encrypted TEXT")
    op.execute("ALTER TABLE projects ADD COLUMN webhook_secret_encrypted TEXT")
    op.execute("""
        CREATE FUNCTION mcm_clear_encrypted_webhook() RETURNS trigger AS $fn$
        BEGIN
            -- Plaintext set to NULL by a statement that left the encrypted copy as it was: that is a removal, not our own encrypted write.
            IF NEW.webhook_url IS NULL AND NEW.webhook_secret IS NULL
               AND NEW.webhook_url_encrypted IS NOT DISTINCT FROM OLD.webhook_url_encrypted
               AND NEW.webhook_secret_encrypted IS NOT DISTINCT FROM OLD.webhook_secret_encrypted THEN
                NEW.webhook_url_encrypted := NULL;
                NEW.webhook_secret_encrypted := NULL;
            END IF;
            RETURN NEW;
        END
        $fn$ LANGUAGE plpgsql""")
    op.execute("CREATE TRIGGER trg_projects_clear_encrypted_webhook BEFORE UPDATE OF webhook_url, webhook_secret ON projects "
               "FOR EACH ROW EXECUTE FUNCTION mcm_clear_encrypted_webhook()")
    op.execute("ALTER TABLE projects ALTER COLUMN content_retention_days SET DEFAULT 30")


def downgrade() -> None:
    import sqlalchemy as sa

    conn = op.get_bind()
    pending = conn.execute(sa.text(
        "SELECT project_id, webhook_url_encrypted, webhook_secret_encrypted FROM projects "
        "WHERE (webhook_url_encrypted IS NOT NULL AND webhook_url IS NULL) OR (webhook_secret_encrypted IS NOT NULL AND webhook_secret IS NULL)")).all()
    restored = []
    if pending:
        from cryptography.fernet import InvalidToken

        from agent_memory.security import decrypt_alert_text

        key = os.environ.get("SECRET_KEY", "")
        try:
            for project_id, url_enc, secret_enc in pending:
                restored.append((project_id, decrypt_alert_text(url_enc, key) if url_enc else None,
                                 decrypt_alert_text(secret_enc, key) if secret_enc else None))
        except InvalidToken as exc:
            raise RuntimeError(
                f"{len(pending)} project(s) keep their webhook only in encrypted form, and it could not be turned back into text. "
                "Set SECRET_KEY to the same value the server uses, then run the downgrade again. Nothing was changed.") from exc
    for project_id, url, secret in restored:
        conn.execute(sa.text("UPDATE projects SET webhook_url = COALESCE(webhook_url, :u), webhook_secret = COALESCE(webhook_secret, :s) "
                             "WHERE project_id = :p"), {"u": url, "s": secret, "p": project_id})
    op.execute("DROP TRIGGER trg_projects_clear_encrypted_webhook ON projects")
    op.execute("DROP FUNCTION mcm_clear_encrypted_webhook()")
    op.execute("ALTER TABLE projects DROP COLUMN webhook_secret_encrypted")
    op.execute("ALTER TABLE projects DROP COLUMN webhook_url_encrypted")
    op.execute("ALTER TABLE projects ALTER COLUMN content_retention_days SET DEFAULT 90")
