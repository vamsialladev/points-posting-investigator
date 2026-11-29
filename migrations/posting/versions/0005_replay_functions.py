"""The two functions human-approved replay may call (RFC-0002 Phase 5, ADR-0027).

- `replay_fingerprint(ids)`: what each parked event is, with a SHA-256 over its identity, its original bytes and
  the time it was dead-lettered. It returns the hash, never the bytes.
- `replay_reopen(ids, digests)`: re-opens dead parked events for the retry worker, all or none. Each event must
  still hash to the digest that was approved, must be dead, must have failed as `original_missing`, and must not
  be posted already. One changed, missing or ineligible event and nothing is re-opened.

Both run with the owner's rights (SECURITY DEFINER) and a fixed search path. PUBLIC may execute neither; the
bootstrap grants EXECUTE to one role each. The roles that call them hold no right on any table here.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-29
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

MAX_BATCH = 50
REPLAYABLE_CLASS = "original_missing"

DIGEST = """
CREATE FUNCTION replay_digest(p public.parked_event) RETURNS text
LANGUAGE sql STABLE SET search_path = pg_catalog, public AS $$
    SELECT encode(sha256(convert_to(jsonb_build_array(
        p.event_id, p.member_number, p.stay_id, p.revision, p.source_topic, p.source_partition, p.source_offset,
        p.error_class, encode(p.raw_key, 'hex'), encode(p.raw_value, 'hex'), p.raw_headers,
        extract(epoch FROM p.dead_at)
    )::text, 'UTF8')), 'hex')
$$
"""

FINGERPRINT = """
CREATE FUNCTION replay_fingerprint(p_event_ids text[])
RETURNS TABLE (
    found_event text, member_number text, stay_id text, revision integer, source_topic text,
    source_partition integer, source_offset bigint, status text, error_class text, original_posted boolean,
    already_posted boolean, digest text
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    SELECT p.event_id, p.member_number, p.stay_id, p.revision, p.source_topic, p.source_partition,
           p.source_offset, p.status, p.error_class,
           EXISTS (SELECT 1 FROM public.posting o WHERE o.stay_id = p.stay_id AND o.revision = 1),
           EXISTS (SELECT 1 FROM public.posting o
                   WHERE o.event_id = p.event_id OR (o.stay_id = p.stay_id AND o.revision = p.revision)),
           public.replay_digest(p)
    FROM public.parked_event p
    WHERE p.event_id = ANY (p_event_ids)
    ORDER BY p.event_id
$$
"""

# The two f-strings below insert this file's own constants (a number and a fixed word), never input.
VERDICT = f"""
CREATE FUNCTION replay_verdict(p_event_ids text[], p_digests text[])
RETURNS TABLE (wanted_event text, verdict text)
LANGUAGE sql STABLE SET search_path = pg_catalog, public AS $$
    SELECT r.wanted,
           CASE
               WHEN p.id IS NULL THEN 'missing'
               WHEN EXISTS (SELECT 1 FROM public.posting o
                            WHERE o.event_id = p.event_id OR (o.stay_id = p.stay_id AND o.revision = p.revision))
                   THEN 'already_posted'
               WHEN p.status <> 'dead' THEN 'not_dead'
               WHEN public.replay_digest(p) IS DISTINCT FROM r.approved THEN 'changed'
               WHEN p.error_class IS DISTINCT FROM '{REPLAYABLE_CLASS}' THEN 'ineligible'
               ELSE 'reopen'
           END
    FROM unnest(p_event_ids, p_digests) AS r(wanted, approved)
    LEFT JOIN public.parked_event p ON p.event_id = r.wanted
    ORDER BY r.wanted
$$
"""  # noqa: S608

REOPEN = f"""
CREATE FUNCTION replay_reopen(p_event_ids text[], p_digests text[])
RETURNS TABLE (replayed_event text, outcome text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
    blocked boolean;
BEGIN
    IF p_event_ids IS NULL OR p_digests IS NULL
       OR cardinality(p_event_ids) <> cardinality(p_digests)
       OR cardinality(p_event_ids) NOT BETWEEN 1 AND {MAX_BATCH}
       OR (SELECT count(DISTINCT e) FROM unnest(p_event_ids) AS e) <> cardinality(p_event_ids) THEN
        RAISE EXCEPTION 'replay_reopen takes 1 to {MAX_BATCH} distinct events and one digest for each';
    END IF;
    -- Lock the rows first, in one order, so two callers can't both judge the same event as dead.
    PERFORM 1 FROM public.parked_event p WHERE p.event_id = ANY (p_event_ids) ORDER BY p.id FOR UPDATE;
    SELECT coalesce(bool_or(v.verdict IN ('missing', 'changed', 'ineligible')), false) INTO blocked
    FROM public.replay_verdict(p_event_ids, p_digests) v;
    IF blocked THEN
        RETURN QUERY
        SELECT v.wanted_event, CASE WHEN v.verdict = 'reopen' THEN 'held' ELSE v.verdict END
        FROM public.replay_verdict(p_event_ids, p_digests) v;
        RETURN;
    END IF;
    RETURN QUERY
    WITH verdicts AS MATERIALIZED (
        SELECT v.wanted_event, v.verdict FROM public.replay_verdict(p_event_ids, p_digests) v
    ), opened AS (
        UPDATE public.parked_event p
        SET status = 'pending', dead_at = NULL, attempts = 0, claimed_by = NULL, lease_until = NULL,
            next_attempt_at = now()
        FROM verdicts v
        WHERE v.verdict = 'reopen' AND p.event_id = v.wanted_event AND p.status = 'dead'
        RETURNING p.event_id AS opened_event
    )
    SELECT v.wanted_event,
           CASE
               WHEN v.verdict <> 'reopen' THEN v.verdict
               WHEN EXISTS (SELECT 1 FROM opened o WHERE o.opened_event = v.wanted_event) THEN 'reopened'
               ELSE 'not_dead'
           END
    FROM verdicts v;
END
$$
"""  # noqa: S608

FUNCTIONS = (
    "replay_reopen(text[], text[])",
    "replay_verdict(text[], text[])",
    "replay_fingerprint(text[])",
    "replay_digest(public.parked_event)",
)


def upgrade() -> None:
    for statement in (DIGEST, FINGERPRINT, VERDICT, REOPEN):
        op.execute(statement)
    for function in FUNCTIONS:
        # Functions are executable by everyone unless that is taken away.
        op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")


def downgrade() -> None:
    for function in FUNCTIONS:
        op.execute(f"DROP FUNCTION {function}")
