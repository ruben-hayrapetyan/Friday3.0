-- The length you see is the length that's planned (22 Dec, the user, of "Friday decides"): a kind could be planned at a
-- share of its length ("Assignment at 75%", accepted in the Inbox since 2 Nov) with nothing on its to-dos saying so.
-- The shares go, and with them the old model of lengths, whose guesses matched titles by their letters.
DELETE FROM kv WHERE key IN ('length_shares', 'learned_durations');
