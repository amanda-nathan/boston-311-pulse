-- How current the data is, per city system, measured from the data itself: the newest case each system
-- contains. A file's "last modified" date isn't enough: the old system's file kept updating daily after it
-- stopped receiving new cases.
select
    system,
    max(opened_at)                                                    as newest_case_at,
    count(*)                                                          as cases_2026,
    date_diff('day', max(opened_at)::date, current_date)              as days_since_newest_case
from {{ ref('stg_requests') }}
group by 1
