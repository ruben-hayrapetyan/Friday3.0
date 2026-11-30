-- Whether a break's meals and sleep count toward what's usual (Insights and what Friday learns), a switch apart from
-- planning them (30 Nov, the user: "it should be two separate switches, one for planning, one for counting"). NULL
-- follows your default (Settings → Breaks), which is off.
ALTER TABLE vacations ADD COLUMN count_meals INTEGER CHECK (count_meals IS NULL OR count_meals IN (0, 1));
ALTER TABLE vacations ADD COLUMN count_sleep INTEGER CHECK (count_sleep IS NULL OR count_sleep IN (0, 1));
