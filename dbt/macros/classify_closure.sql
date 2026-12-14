{# Sort a closed 311 case into what the city actually did, from its closure outcome word and free-text note.
   Ordered rules, first match wins. Groups:
     duplicate            the same problem was already reported
     action_taken         the work or enforcement was done (picked up, repaired, ticket or citation issued)
     referred_elsewhere   handed to another department or agency, or someone else's responsibility
     nothing_found        someone checked and found nothing to act on
     not_done_or_pending  couldn't be done, scheduled for later, or waiting on the resident
     no_detail            closed with no note, or a note that doesn't say what happened
   Enforcement ("citation issued") is checked before referral, so "Citation issued - sent to DPW" counts as
   action; "no evidence found, sent to DPW" counts as referred. Measured against hand-labeled notes by
   eval/run_closure_eval.py. Action words match whole words only ("patched" must not match "Dispatched"). #}
{% macro classify_closure(outcome, note) %}
case
    when {{ outcome }} ilike 'Duplicate%'
      or regexp_matches({{ note }}, 'duplicate|see original case|of existing case', 'i')
        then 'duplicate'
    when regexp_matches({{ note }}, 'citation (has been |was )?issued|ticket (has been |was )?issued|violation (has been |was )?issued|ticketed|towed', 'i')
        then 'action_taken'
    when {{ outcome }} = 'Referred'
      or regexp_matches({{ note }}, 'sent (a )?(request )?to |referr|jurisdiction|external agency|not the city|proper department|responsib|home ?owners?|property management|not in ?charge|private (property|company)|notified|9-1-1|\b911\b|request (for [a-z ]+ )?(made|placed|submitted)|placed (a )?request', 'i')
        then 'referred_elsewhere'
    when {{ outcome }} = 'Invalid'
      or regexp_matches({{ note }}, 'no (code enforcement )?(violation|evidence|issue)s? (was |were )?found|not at (the )?location|not found|unable to locate|could not locate|gone on arrival|nothing found|no [a-z ]+ found|^clear\b', 'i')
        then 'nothing_found'
    when regexp_matches({{ note }}, '\b(picked up|collected|removed|swept|cleaned|emptied|serviced|repaired|replaced|installed|patched|filled|completed|fixed|recovered|plowed|trimmed|pruned)\b|\d+\s?(dt|dw)\b|\d+\s?(needles?|syringes?)', 'i')
        then 'action_taken'
    when regexp_matches({{ note }}, 'unable|could not|cannot|can.t |will call back|attach (a )?photo|more information|\bSCH ?\d|scheduled|pending', 'i')
        then 'not_done_or_pending'
    else 'no_detail'
end
{% endmacro %}
