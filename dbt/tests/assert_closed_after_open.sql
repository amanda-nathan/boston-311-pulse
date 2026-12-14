-- A case cannot close before it opened. Any such row is bad source data we must catch before it feeds a
-- duration or an on-time rate. Expect zero rows.
-- Compared as exact instants, so the hour the clocks fall back doesn't read as closing early.
select case_id, opened_utc, closed_utc
from {{ ref('stg_requests') }}
where closed_utc is not null and closed_utc < opened_utc
