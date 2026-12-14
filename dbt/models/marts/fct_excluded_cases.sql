-- The audit trail for what the numbers leave out, and why: cases re-entered across the system switch, the
-- city's test records, cases opened before 2026. Shown on the dashboard so nothing disappears silently.
select system, excluded_because, count(*) as cases
from {{ ref('stg_requests_all') }}
where excluded_because is not null
group by 1, 2
