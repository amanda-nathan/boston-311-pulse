-- Who opened the cases in the OLD system: residents (app, phone, web) or city staff (e.g. parking officers
-- logging enforcement). Only the old system records this; more than half its cases were opened by staff,
-- which is why "what people complain about" can't be read straight off the old file.
select opened_by, count(*) as cases
from {{ ref('stg_requests') }}
where system = 'old'
group by 1
