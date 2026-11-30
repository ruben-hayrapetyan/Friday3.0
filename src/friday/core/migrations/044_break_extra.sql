-- More work on one break day than the break's own (30 Nov, a tester's notes: on a break, "another option should be to
-- exceed the 'soft limit' of work time that day ... I could exceed that 4 hours for one day if smth is going to be
-- late"): minutes on top of the break's time that day, from the "won't make it" window's "Work an hour more on Wed".
-- NULL: the break's own time. Never past your usual day (core/vacations.with_caps).
ALTER TABLE day_overrides ADD COLUMN break_extra_min INTEGER CHECK (break_extra_min IS NULL OR break_extra_min BETWEEN 0 AND 1440);
