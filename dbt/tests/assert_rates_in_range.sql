-- An on-time rate is a proportion, so it must sit between 0 and 1. Any neighborhood outside that range is
-- a computation bug. Expect zero rows.
select neighborhood, on_time_rate
from {{ ref('fct_neighborhood_responsiveness') }}
where on_time_rate < 0 or on_time_rate > 1
