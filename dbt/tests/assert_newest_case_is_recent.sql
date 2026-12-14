-- Freshness, measured from the DATA: the newest 311 case must be under `freshness_days` old. This is the
-- check that would have caught Boston's system switch: the old file's "last modified" kept updating daily
-- while its newest case stayed at Nov 10. Expect zero rows.
-- Severity is an error in CI (a stale source should fail the nightly run) and a warning when the dashboard
-- rebuilds from its committed snapshot, so an older snapshot still loads and the health box says so.
{{ config(severity=var('freshness_severity', 'error')) }}
select max(newest_case_at) as newest_case_at, min(days_since_newest_case) as days_old
from {{ ref('fct_source_health') }}
having min(days_since_newest_case) > {{ var('freshness_days', 3) }}
