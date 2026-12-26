"""What the lawyer must add to a form by hand, worked out from the case. Code only, no AI. Never blocks.

Tidy Matter says it when a form asks for more than Tidy Matter collects: the family of the beneficiary, and homes or
jobs that do not cover the last five years. See docs/agents/05-forms.md.
"""
from datetime import date, timedelta

YEARS = 5


def _d(v) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except (TypeError, ValueError):
        return None


def _say(a: date, b: date) -> str:
    return f"{a.strftime('%b %-d, %Y')} to {b.strftime('%b %-d, %Y')}"


def years_ago(today: date, n: int) -> date:
    try:
        return today.replace(year=today.year - n)
    except ValueError:                       # February 29
        return today.replace(year=today.year - n, day=28)


def not_covered(periods: list[tuple[date, date]], today: date) -> list[tuple[date, date]]:
    """The parts of the last five years that no period covers. Any missing day counts."""
    at, gaps = years_ago(today, YEARS), []
    for a, b in sorted(periods):
        if a > at:
            gaps.append((at, min(a - timedelta(days=1), today)))
        at = max(at, b + timedelta(days=1))
        if at > today:
            return gaps
    return gaps + [(at, today)]


def _history(h, values: dict, today: date) -> str | None:
    """One line when a list of homes or jobs does not cover five years."""
    where = f"{h.part}, items {h.items}: {h.title}"
    listed = [v for v in ((values.get(h.current), today, h.current), (values.get(h.before_from), values.get(h.before_to), h.before_from))
              if v[0] or (v[2] == h.before_from and v[1])]
    if not listed:
        return f"{where}: no dates yet. The form asks for the last {YEARS} years."
    periods = []
    for a, b, _ in listed:
        a, b = _d(a), b if isinstance(b, date) else _d(b)
        if a is None or b is None or b < a:
            return f"{where}: a start or end date is missing or wrong, so the last {YEARS} years cannot be checked."
        periods.append((a, b))
    gaps = not_covered(periods, today)
    if not gaps:
        return None
    return (f"{where}: nothing listed for {' and '.join(_say(a, b) for a, b in gaps)}. The form asks for the last "
            f"{YEARS} years. {h.add}")


def by_hand(form, rows: list[dict], interview: dict, today: date | None = None) -> list[str]:
    """Plain sentences for one form. `rows` are the prepared answers (confirmed or suggested)."""
    values = {r["key"]: r["value"] for r in rows}
    out = []
    if form.family:
        f = form.family
        n = interview.get(f.count_field)
        told = ("The interview has no checked answer about children." if n is None else
                f"The interview answer counts {n} unmarried child{'' if str(n) == '1' else 'ren'} under 21; "
                "married or older children are not in that number.")
        out.append(f"{f.part}, items {f.items}: {f.ask} Tidy Matter does not fill this part. {told}")
    return out + [s for h in form.history if (s := _history(h, values, today or date.today()))]
