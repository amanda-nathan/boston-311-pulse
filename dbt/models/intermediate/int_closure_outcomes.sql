-- One row per closed 2026 case: what the city actually did, read from its closure note.
-- The raw note stays in the warehouse for testing the classifier; the dashboard shows only the groups and
-- counts, never the note text (notes can include addresses and staff initials).
select
    case_id,
    system,
    neighborhood,
    date_trunc('month', opened_at) as month,
    request_type,
    closure_outcome,
    closure_note,
    {{ classify_closure('closure_outcome', 'closure_note') }} as outcome_group
from {{ ref('stg_requests') }}
where is_closed
