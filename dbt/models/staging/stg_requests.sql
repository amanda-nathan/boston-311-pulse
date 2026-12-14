-- THE 311 REQUESTS EVERY NUMBER IS BUILT ON: every case opened in 2026, from both the old and the new 311
-- system, each counted once (duplicates re-entered across the switch and the city's own test records are
-- left out; see stg_requests_all for why each excluded case is excluded).
--
-- The two systems don't record exactly the same things. The old one also published cases city staff
-- opened themselves (e.g. parking enforcement), flagged by `opened_by`; the new one labels nearly every
-- case "BOS311" or "Call" and can't separate them. So month-to-month volume should be compared within a
-- system, not across the switch; the dashboard shows the trend split by system for that reason.
--
-- Fields derived once (in stg_requests_all):
--   is_closed        the case has been resolved
--   is_on_time       the city's own on-time flag (ONTIME vs OVERDUE)
--   days_to_close    open to close, in days, for closed cases only
--   recomputed_on_time  for closed cases with an SLA target, whether it actually closed by the target.
--                       Kept so the mart can reconcile the city's flag against the dates it published.
select *
from {{ ref('stg_requests_all') }}
where excluded_because is null
