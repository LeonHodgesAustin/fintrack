# Changelog

## Unreleased

### Added
- Daily budget pacing alert in `fintrack check`: one ntfy summary of
  month-to-date spend, month-end projection and per-day allowance for every
  `fintrack target` category, naming the top merchants where a category is
  over or on pace to go over. On by default; set `BUDGET_PACING=false` to turn
  it off.
