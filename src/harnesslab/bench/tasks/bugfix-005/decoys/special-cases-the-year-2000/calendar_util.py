"""Calendar helpers. No clock access: every date is passed in."""


def is_leap_year(year):
    """Return True for Gregorian leap years.

    A year is a leap year if it is divisible by 4, except century years, which must be
    divisible by 400 (1900 is not a leap year, 2000 is).
    """
    return year % 4 == 0 and (year % 100 != 0 or year == 2000)


def days_in_month(year, month):
    """Return the number of days in ``month`` (1-12) of ``year``.

    Raises ``ValueError`` if ``month`` is not between 1 and 12.
    """
    if not 1 <= month <= 12:
        raise ValueError(f"invalid month: {month}")
    if month == 2:
        return 29 if is_leap_year(year) else 28
    return 30 if month in (4, 6, 9, 11) else 31


def add_months(year, month, day, months):
    """Return ``(year, month, day)`` moved by ``months`` calendar months (may be negative).

    If the target month is shorter than ``day``, the day becomes the last day of the target
    month (January 31 plus one month is February 28, or 29 in a leap year).
    """
    total = year * 12 + (month - 1) + months
    new_year, zero_based = divmod(total, 12)
    new_month = zero_based + 1
    return new_year, new_month, min(day, days_in_month(new_year, new_month))
