-- A case cannot close before it opened. Any such row is bad source data we must catch before it feeds a
-- duration or an on-time rate. Expect zero rows.
select case_id, opened_at, closed_at
from {{ ref('stg_requests') }}
where closed_at is not null and closed_at < opened_at
