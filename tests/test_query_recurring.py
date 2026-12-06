"""Rows that come back at a steady pace, and what rows add up to by category."""

from datetime import date
from decimal import Decimal

from scrooge import categories, query
from scrooge.models import Kind
from scrooge.query import CategorySum, Row
from scrooge.storage import store

D = Decimal


def _row(  # a row is many fields; the tests vary these
    n: int,
    on: date,
    amount: str,
    counterparty: str = "Landlord AG",
    *,
    kind: Kind = Kind.EXPENSE,
    category: str | None = categories.RENT,
    parent: str | None = categories.GROUP_HOME,
    currency: str = "CHF",
    account: str = "Migros",
    owner: str = "Anna",
) -> Row:
    return Row(
        str(n),
        owner,
        account,
        on,
        on,
        D(amount),
        currency,
        counterparty,
        counterparty,
        kind,
        category,
        parent,
        None,
    )


def test_a_payment_each_month_of_about_the_same_amount_is_monthly() -> None:
    rent = [_row(n, date(2026, month, 1), "-1850") for n, month in enumerate(range(5, 9), 1)]
    # A rise of a tenth is the same payment; a one-off twice the size is not.
    rent.append(_row(10, date(2026, 9, 2), "-2035"))
    rent.append(_row(11, date(2026, 9, 15), "-4000"))
    found = query.recurring(rent)
    assert found == dict.fromkeys(["1", "2", "3", "4", "10"], "monthly")


def test_twice_a_year_apart_is_yearly_and_two_months_apart_is_nothing() -> None:
    insurance = [
        _row(1, date(2025, 3, 1), "-600", "Insurer"),
        _row(2, date(2026, 3, 3), "-610", "Insurer"),
    ]
    gym = [_row(3, date(2026, 1, 5), "-80", "Gym"), _row(4, date(2026, 3, 5), "-80", "Gym")]
    assert query.recurring([*insurance, *gym]) == {"1": "yearly", "2": "yearly"}


def test_a_shop_some_of_whose_purchases_cost_about_the_same_is_not_monthly() -> None:
    # The purchases near the middle amount are a month apart in the middle of their gaps
    # (5, 51, 21, 30, 43 days), not one after the other.
    days = [date(2026, 1, 1), date(2026, 1, 6), date(2026, 2, 26), date(2026, 3, 19)]
    days += [date(2026, 4, 18), date(2026, 5, 31)]
    shop = [_row(n, on, "-30", "Shop") for n, on in enumerate(days, 1)]
    other = zip(range(10, 14), ("-80", "-12", "-95", "-9"), strict=True)
    shop += [_row(n, date(2026, 2, n), amount, "Shop") for n, amount in other]
    assert query.recurring(shop) == {}


def test_only_money_in_and_out_comes_back() -> None:
    salary = [_row(n, date(2026, m, 25), "5000", "Employer") for n, m in ((1, 6), (2, 7), (3, 8))]
    moves = [
        _row(n, date(2026, m, 1), "-100", "Savings", kind=Kind.INTERNAL, category=None, parent=None)
        for n, m in ((4, 6), (5, 7), (6, 8))
    ]
    # A fund bought each year is a trade, not a payment.
    fund = [
        _row(n, date(y, 12, 20), "-7000", "CH0000000001", kind=Kind.SECURITY_TRADE)
        for n, y in ((7, 2024), (8, 2025))
    ]
    found = query.recurring([*salary, *moves, *fund])
    assert found == dict.fromkeys(["1", "2", "3"], "monthly")


def test_rows_add_up_by_top_level_category_and_currency_largest_first() -> None:
    rows = [
        _row(1, date(2026, 9, 1), "-1850"),
        _row(2, date(2026, 9, 2), "-20", "Coop", category=categories.GROCERIES, parent=None),
        _row(3, date(2026, 9, 3), "-30", "Coop", category=categories.GROCERIES, parent=None),
        _row(
            4,
            date(2026, 9, 4),
            "-10",
            "Coop",
            category=categories.GROCERIES,
            parent=None,
            currency="EUR",
        ),
        _row(5, date(2026, 9, 5), "200", "Savings", kind=Kind.INTERNAL, category=None, parent=None),
    ]
    assert query.by_category(rows, store.Ranks({}, {})) == (
        CategorySum(categories.GROUP_HOME, "CHF", 1, D("-1850")),
        CategorySum(query.TRANSFERS, "CHF", 1, D("200")),
        CategorySum(categories.GROCERIES, "CHF", 2, D("-50")),
        CategorySum(categories.GROCERIES, "EUR", 1, D("-10")),
    )


def test_the_groups_say_when_the_next_payment_is_due_and_whether_it_stopped() -> None:
    days = ((1, date(2026, 1, 31)), (2, date(2026, 2, 28)), (3, date(2026, 3, 31)))
    rent = [_row(n, on, "-1850") for n, on in days]
    insurance = [
        _row(4, date(2025, 2, 28), "-600", "Insurer, Zurich 8000"),
        _row(5, date(2026, 2, 28), "-660", "Insurer, Zurich 8000"),
    ]
    late = _row(6, date(2026, 9, 1), "-5", "Kiosk")
    rent_group, insurer = query.recurrences([*rent, *insurance, late])
    assert (rent_group.name, rent_group.next, rent_group.ended) == (
        "Landlord AG",
        date(2026, 4, 30),
        True,
    )
    assert (rent_group.first, rent_group.last, rent_group.previous) == (
        date(2026, 1, 31),
        date(2026, 3, 31),
        None,
    )
    assert (insurer.name, insurer.every, insurer.next, insurer.ended) == (
        "Insurer",
        "yearly",
        date(2027, 2, 28),
        False,
    )
    assert (insurer.previous, insurer.monthly) == (D(-600), D(-55))
    assert rent_group.monthly == D(-1850)


def test_a_counterparty_of_only_digits_is_named_by_its_account_as_the_cash_flow_names_it() -> None:
    days = ((1, 5), (2, 6), (3, 7))
    (group,) = query.recurrences([_row(n, date(2026, m, 1), "-9", "123") for n, m in days])
    assert group.name == "Migros" == query.merchant(Kind.EXPENSE, "Migros", "123")


def test_the_next_payment_falls_on_the_last_day_of_a_shorter_month() -> None:
    def next_after(every: str, *days: date) -> date:
        rows = tuple(_row(n, on, "-10") for n, on in enumerate(days, 1))
        return query.Recurrence("Gym", "Anna", "Migros", every, rows, days[-1]).next

    assert next_after("monthly", date(2025, 12, 31), date(2026, 1, 31)) == date(2026, 2, 28)
    assert next_after("monthly", date(2027, 12, 31), date(2028, 1, 31)) == date(2028, 2, 29)
    assert next_after("monthly", date(2028, 1, 29), date(2028, 2, 29)) == date(2028, 3, 29)
    assert next_after("yearly", date(2023, 2, 28), date(2024, 2, 29)) == date(2025, 2, 28)
    assert next_after("monthly", date(2026, 11, 30), date(2026, 12, 31)) == date(2027, 1, 31)


def test_an_account_whose_statements_stop_earlier_does_not_end_its_payments() -> None:
    # The card's statements stop in June; the bank account's go on to October.
    card = [
        _row(n, date(2026, m, 3), "-12", "Streamio", account="Card")
        for n, m in enumerate(range(3, 7), 1)
    ]
    bank = [_row(n, date(2026, m, 1), "-1850") for n, m in enumerate(range(3, 11), 10)]
    gym = [_row(n, date(2026, m, 5), "-80", "Gym") for n, m in enumerate(range(3, 7), 20)]
    found = {group.name: group for group in query.recurrences([*card, *bank, *gym])}
    assert (found["Streamio"].through, found["Streamio"].ended) == (date(2026, 6, 3), False)
    assert (found["Gym"].through, found["Gym"].ended) == (date(2026, 10, 1), True)
    assert found["Landlord AG"].ended is False


def test_two_groups_of_the_same_name_are_told_apart_by_their_first_row() -> None:
    # Two plans of one service, each paid on its own: the same merchant, two groups.
    one = [_row(n, date(2026, m, 3), "-12", "Streamio 1") for n, m in ((1, 5), (2, 6), (3, 7))]
    two = [_row(n, date(2026, m, 9), "-30", "Streamio 2") for n, m in ((4, 5), (5, 6), (6, 7))]
    first, second = query.recurrences([*one, *two])
    assert (first.name, first.id) == ("Streamio", "1")
    assert (second.name, second.id) == ("Streamio", "4")


def test_only_a_change_from_the_payment_before_the_latest_is_a_price_change() -> None:
    # The rise came a year ago: it is the price now, not a change.
    rent = [_row(n, date(2025, m, 1), "-1800") for n, m in enumerate(range(1, 10), 1)]
    rent += [_row(n, date(2026, m, 1), "-1850") for n, m in enumerate(range(1, 10), 20)]
    (group,) = query.recurrences(rent)
    assert group.previous is None
    (group,) = query.recurrences([*rent, _row(40, date(2026, 10, 1), "-1900")])
    assert group.previous == D(-1850)


def test_restaurant_with_cherry_picked_monthly_subset_is_not_recurring() -> None:
    # Frequent restaurant visits with variable amounts where 4 visits happen to be ~CHF 45
    # roughly a month apart, mixed with many other irregular visits.
    steady_subset = [
        _row(
            n,
            date(2026, m, 10),
            "-45",
            "Trattoria Roma",
            category=categories.EATING_OUT,
            parent=categories.GROUP_EATING_OUT,
        )
        for n, m in enumerate((1, 2, 3, 4), 1)
    ]
    irregular = [
        _row(
            10 + i,
            day,
            amount,
            "Trattoria Roma",
            category=categories.EATING_OUT,
            parent=categories.GROUP_EATING_OUT,
        )
        for i, (day, amount) in enumerate(
            [
                (date(2026, 1, 18), "-82"),
                (date(2026, 2, 2), "-19"),
                (date(2026, 2, 20), "-110"),
                (date(2026, 3, 25), "-28"),
                (date(2026, 4, 3), "-75"),
                (date(2026, 4, 22), "-64"),
            ]
        )
    ]
    assert query.recurring([*steady_subset, *irregular]) == {}


def test_restaurant_or_retail_visited_twice_a_year_apart_is_not_yearly() -> None:
    # Two visits to a restaurant or shop roughly a year apart must not be flagged as yearly.
    dinner = [
        _row(
            1,
            date(2025, 5, 10),
            "-85",
            "Bistro Sole",
            category=categories.EATING_OUT,
            parent=categories.GROUP_EATING_OUT,
        ),
        _row(
            2,
            date(2026, 5, 11),
            "-86",
            "Bistro Sole",
            category=categories.EATING_OUT,
            parent=categories.GROUP_EATING_OUT,
        ),
    ]
    retail = [
        _row(
            3,
            date(2025, 6, 1),
            "-120",
            "Moda Shop",
            category=categories.CLOTHES,
            parent=categories.GROUP_SHOPPING,
        ),
        _row(
            4,
            date(2026, 6, 2),
            "-120",
            "Moda Shop",
            category=categories.CLOTHES,
            parent=categories.GROUP_SHOPPING,
        ),
    ]
    new_discretionary = [
        row
        for idx, (cat, parent) in enumerate(
            (
                (categories.TAKEOUT_DELIVERY, categories.GROUP_DINING),
                (categories.PERSONAL_CARE, categories.GROUP_HEALTH),
                (categories.PUBLIC_TRANSPORT, categories.GROUP_TRANSPORT),
                (categories.TAXI_RIDESHARE, categories.GROUP_TRANSPORT),
            ),
            start=1,
        )
        for row in (
            _row(
                100 + idx * 2,
                date(2025, 7, 1),
                "-45",
                f"Merchant {idx}",
                category=cat,
                parent=parent,
            ),
            _row(
                101 + idx * 2,
                date(2026, 7, 2),
                "-45",
                f"Merchant {idx}",
                category=cat,
                parent=parent,
            ),
        )
    ]
    assert query.recurring([*dinner, *retail, *new_discretionary]) == {}


def test_variable_monthly_dining_and_groceries_are_not_recurring() -> None:
    # Monthly visits with varying restaurant/grocery bills within +-20% are not subscriptions.
    dining = [
        _row(
            n,
            date(2026, m, 12),
            amount,
            "Osteria Verde",
            category=categories.EATING_OUT,
            parent=categories.GROUP_EATING_OUT,
        )
        for n, (m, amount) in enumerate(
            [(1, "-42"), (2, "-51"), (3, "-46"), (4, "-55"), (5, "-48")], 1
        )
    ]
    # Even uncategorized, continuous +-15% bill jitter without fixed-step pricing is rejected.
    uncat_dining = [
        _row(
            10 + n,
            date(2026, m, 12),
            amount,
            "Unnamed Bistro",
            category=categories.UNSORTED,
            parent=categories.UNSORTED,
        )
        for n, (m, amount) in enumerate(
            [(1, "-42"), (2, "-51"), (3, "-46"), (4, "-55"), (5, "-48")], 1
        )
    ]
    assert query.recurring([*dining, *uncat_dining]) == {}


def test_sporadic_visits_with_extra_mid_month_visit_are_not_recurring() -> None:
    # Three monthly visits plus an extra mid-month visit of another amount breaks cadence.
    cafe = [
        _row(1, date(2026, 1, 5), "-15", "Cafe Nord", category=categories.UNSORTED),
        _row(2, date(2026, 2, 5), "-15", "Cafe Nord", category=categories.UNSORTED),
        _row(3, date(2026, 3, 5), "-15", "Cafe Nord", category=categories.UNSORTED),
        _row(4, date(2026, 3, 18), "-40", "Cafe Nord", category=categories.UNSORTED),
    ]
    assert query.recurring(cafe) == {}


def test_two_yearly_non_discretionary_payments_need_tight_gap_and_amount() -> None:
    # 15% jump, 11% jump (>10% of smaller amount), or 13-day drift on just 2 visits is rejected.
    drifted = [
        _row(1, date(2025, 3, 1), "-500", "Service A", category=categories.UTILITIES),
        _row(2, date(2026, 2, 16), "-500", "Service A", category=categories.UTILITIES),
    ]
    jumped = [
        _row(3, date(2025, 3, 1), "-500", "Service B", category=categories.UTILITIES),
        _row(4, date(2026, 3, 1), "-580", "Service B", category=categories.UTILITIES),
    ]
    borderline = [
        _row(5, date(2025, 3, 1), "-500", "Service C", category=categories.UTILITIES),
        _row(6, date(2026, 3, 1), "-555", "Service C", category=categories.UTILITIES),
    ]
    zero = [
        _row(7, date(2026, 1, 1), "0", "Zero Co", category=categories.UTILITIES),
        _row(8, date(2026, 2, 1), "0", "Zero Co", category=categories.UTILITIES),
        _row(9, date(2026, 3, 1), "0", "Zero Co", category=categories.UTILITIES),
    ]
    assert query.recurring([*drifted, *jumped, *borderline, *zero]) == {}


def test_fixed_discretionary_subscription_is_still_detected() -> None:
    # A genuine fixed-price monthly coffee subscription (4+ visits) or yearly club (3+ visits).
    coffee = [
        _row(
            n,
            date(2026, m, 5),
            "-25",
            "Bean Box",
            category=categories.GROCERIES,
            parent=categories.GROUP_FOOD,
        )
        for n, m in enumerate((1, 2, 3, 4), 1)
    ]
    club = [
        _row(
            10 + n,
            date(y, 4, 1),
            "-120",
            "Wine Club",
            category=categories.EATING_OUT,
            parent=categories.GROUP_EATING_OUT,
        )
        for n, y in enumerate((2024, 2025, 2026), 1)
    ]
    assert query.recurring([*coffee, *club]) == {
        "1": "monthly",
        "2": "monthly",
        "3": "monthly",
        "4": "monthly",
        "11": "yearly",
        "12": "yearly",
        "13": "yearly",
    }


def test_valid_monthly_step_rise_and_varying_utilities_still_detected() -> None:
    stream = [
        _row(
            n,
            date(2026, m, 3),
            "-10" if m < 10 else "-12",
            "Streamio",
            category=categories.DIGITAL_SUBSCRIPTIONS,
            parent=categories.GROUP_SUBSCRIPTIONS,
        )
        for n, m in enumerate(range(5, 11), 1)
    ]
    bills = ["-61.20", "-58.90", "-63.40", "-60.10", "-64.80", "-64.85"]
    power = [
        _row(
            10 + n,
            date(2026, m, 3),
            amount,
            "Powerco",
            category=categories.UTILITIES,
            parent=categories.GROUP_HOME,
        )
        for n, (m, amount) in enumerate(zip(range(5, 11), bills, strict=True), 1)
    ]
    found = query.recurring([*stream, *power])
    assert set(found) == {"1", "2", "3", "4", "5", "6", "11", "12", "13", "14", "15", "16"}
    assert set(found.values()) == {"monthly"}


def test_dismissed_group_ids_are_excluded_from_recurring() -> None:
    one = [_row(n, date(2026, m, 3), "-12", "Streamio 1") for n, m in ((1, 5), (2, 6), (3, 7))]
    two = [_row(n, date(2026, m, 9), "-30", "Streamio 2") for n, m in ((4, 5), (5, 6), (6, 7))]
    assert query.recurring([*one, *two], dismissed={"1"}) == {
        "4": "monthly",
        "5": "monthly",
        "6": "monthly",
    }


def test_a_payment_taken_from_whichever_pocket_has_the_money_is_one_and_goes_on() -> None:
    # A card pays a EUR subscription from its EUR pocket while it has funds and from its CHF
    # pocket, at the day's rate, otherwise: the EUR payments thin out, but the payee was paid
    # each month all along.
    eur = [(n, 2024, n) for n in range(1, 13)] + [(13, 2025, 2), (14, 2025, 4)]
    chf = [(15, 2025, 1), (16, 2025, 3)] + [(n, 2025, n - 12) for n in range(17, 25)]
    chf += [(25, 2026, 1), (26, 2026, 2)]
    rows = [
        _row(n, date(y, m, 5), "-9.99", "Streamly", currency="EUR", account="Wallet EUR")
        for n, y, m in eur
    ]
    rows += [
        _row(n, date(y, m, 5), f"-9.{n + 10}", "Streamly", account="Wallet CHF") for n, y, m in chf
    ]
    rows.append(_row(90, date(2026, 2, 28), "-30", "Kiosk", account="Wallet EUR"))
    (found,) = query.recurrences(rows)
    assert (found.account, found.every, found.id, len(found.rows)) == (
        "Wallet CHF",
        "monthly",
        "1",
        26,
    )
    assert not found.ended
    assert query.recurring(rows) == {str(n): "monthly" for n in range(1, 27)}
    # A CHF price after a EUR one is not a price change.
    later = [
        *rows[:-1],
        _row(30, date(2026, 3, 6), "-9.99", "Streamly", currency="EUR", account="Wallet EUR"),
    ]
    (moved,) = query.recurrences(later)
    assert (moved.account, moved.latest.id) == ("Wallet EUR", "30")
    assert moved.previous is None


def test_two_payments_to_one_payee_from_two_accounts_side_by_side_stay_apart() -> None:
    # Two plans of the same service, one per card, both paid each month.
    first = [
        _row(n, date(2026, m, 3), "-12", "Streamly", account="Card A")
        for n, m in ((1, 1), (2, 2), (3, 3), (4, 4))
    ]
    second = [
        _row(n, date(2026, m, 17), "-12", "Streamly", account="Card B")
        for n, m in ((5, 1), (6, 2), (7, 3), (8, 4))
    ]
    found = query.recurrences([*first, *second])
    assert sorted(each.account for each in found) == ["Card A", "Card B"]


def test_a_monthly_and_a_yearly_payment_to_one_payee_stay_apart() -> None:
    monthly = [
        _row(n, date(2026, m, 3), "-12", "Streamly", account="Card A")
        for n, m in ((1, 1), (2, 2), (3, 3), (4, 4))
    ]
    yearly = [
        _row(n, date(y, 2, 3), "-99", "Streamly", account="Card B")
        for n, y in ((5, 2023), (6, 2024), (7, 2025))
    ]
    found = query.recurrences([*monthly, *yearly])
    assert sorted(each.every for each in found) == ["monthly", "yearly"]


def test_a_short_plan_beside_a_long_one_on_another_account_stays_apart() -> None:
    # Two years of a plan on one card, and three months of a second plan on another card at
    # the same time: all the dates together are mostly a month apart, but the switches between
    # the cards are not.
    long = [
        _row(
            n, date(2024 + (n - 1) // 12, (n - 1) % 12 + 1, 3), "-12", "Streamly", account="Card A"
        )
        for n in range(1, 25)
    ]
    short = [
        _row(n, date(2025, n - 30, 18), "-12", "Streamly", account="Card B") for n in (34, 35, 36)
    ]
    found = query.recurrences([*long, *short])
    assert sorted((each.account, len(each.rows)) for each in found) == [
        ("Card A", 24),
        ("Card B", 3),
    ]


def test_a_short_plan_on_a_third_account_stays_apart_from_two_alternating_pockets() -> None:
    def month(n: int, day: int = 5) -> date:
        year, m = divmod(n - 1, 12)
        return date(2021 + year, m + 1, day)

    first = [
        _row(n, month(n), "-9.99", "Streamly", currency="EUR", account="Wallet EUR")
        for n in range(1, 39)
        if n <= 24 or n % 2 == 1
    ]
    second = [
        _row(n, month(n), "-9.50", "Streamly", account="Wallet CHF")
        for n in range(25, 63)
        if n >= 39 or n % 2 == 0
    ]
    third = [_row(100 + n, month(n, 20), "-12", "Streamly", account="Card C") for n in (60, 61, 62)]
    found = query.recurrences([*first, *second, *third])
    assert sorted((each.account, len(each.rows)) for each in found) == [
        ("Card C", 3),
        ("Wallet CHF", 62),
    ]


def test_a_split_payment_ends_once_both_accounts_stop_and_yearly_splits_follow_same_rule() -> None:
    eur = [
        _row(n, date(2025, m, 5), "-9.99", "Streamly", currency="EUR", account="Wallet EUR")
        for n, m in enumerate((1, 2, 3), 1)
    ]
    chf = [
        _row(n, date(2025, m, 5), "-9.50", "Streamly", account="Wallet CHF")
        for n, m in enumerate((4, 5, 6), 4)
    ]
    later = [
        _row(90, date(2025, 11, 1), "-20", "Kiosk", account="Wallet EUR"),
        _row(91, date(2025, 11, 1), "-20", "Kiosk", account="Wallet CHF"),
    ]
    (stopped,) = query.recurrences([*eur, *chf, *later])
    assert (stopped.account, stopped.ended, len(stopped.rows)) == ("Wallet CHF", True, 6)

    yearly_a = [
        _row(n, date(y, 3, 1), "-100", "Cloud", currency="EUR", account="Wallet EUR")
        for n, y in ((10, 2022), (11, 2023))
    ]
    yearly_b = [
        _row(n, date(y, 3, 2), "-95", "Cloud", account="Wallet CHF")
        for n, y in ((12, 2024), (13, 2025))
    ]
    (yearly,) = query.recurrences([*yearly_a, *yearly_b])
    assert (yearly.every, yearly.account, len(yearly.rows), yearly.previous) == (
        "yearly",
        "Wallet CHF",
        4,
        None,
    )

    concurrent_a = [
        _row(n, date(y, 2, 1), "-100", "Club", account="Card A")
        for n, y in ((20, 2023), (21, 2024), (22, 2025))
    ]
    concurrent_b = [
        _row(n, date(y, 8, 1), "-100", "Club", account="Card B")
        for n, y in ((23, 2023), (24, 2024), (25, 2025))
    ]
    both = query.recurrences([*concurrent_a, *concurrent_b])
    assert sorted(each.account for each in both) == ["Card A", "Card B"]


def test_different_owners_paying_the_same_payee_on_different_accounts_stay_apart() -> None:
    anna = [
        _row(n, date(2026, m, 5), "-12", "Streamly", account="Card A", owner="Anna")
        for n, m in enumerate((1, 2, 3), 1)
    ]
    marco = [
        _row(n, date(2026, m, 5), "-12", "Streamly", account="Card B", owner="Marco")
        for n, m in enumerate((4, 5, 6), 4)
    ]
    found = query.recurrences([*anna, *marco])
    assert sorted((each.owner, each.account) for each in found) == [
        ("Anna", "Card A"),
        ("Marco", "Card B"),
    ]


def test_irregular_bills_in_another_category_do_not_hide_a_recurring_payment() -> None:
    # Monthly health insurance premiums to an insurer, interspersed with irregular mid-month
    # doctor/deductible bills to the exact same payee (including one close in amount to the
    # monthly premium). Grouping by category keeps the steady premiums recurring and excludes
    # the deductible rows.
    premiums = [
        _row(
            n,
            date(2026, m, 1),
            "-350",
            "Alpine Care AG",
            category=categories.HEALTH_INSURANCE,
            parent=categories.GROUP_HEALTH,
        )
        for n, m in enumerate(range(1, 7), 1)
    ]
    deductibles = [
        _row(
            10 + i,
            on,
            amount,
            "Alpine Care AG",
            category=categories.DOCTOR,
            parent=categories.GROUP_HEALTH,
        )
        for i, (on, amount) in enumerate(
            [
                (date(2026, 1, 12), "-340"),
                (date(2026, 2, 7), "-95"),
                (date(2026, 2, 18), "-210"),
                (date(2026, 4, 14), "-65"),
                (date(2026, 5, 22), "-480"),
            ],
            1,
        )
    ]
    (found,) = query.recurrences([*premiums, *deductibles])
    assert found.every == "monthly"
    assert found.name == "Alpine Care AG"
    assert found.latest.category == categories.HEALTH_INSURANCE
    assert [row.id for row in found.rows] == [row.id for row in premiums]


def test_same_payee_with_two_recurring_categories_and_cross_account_separation() -> None:
    # One payee with two distinct recurring categories (monthly subscription + sporadic rides,
    # plus a separate yearly membership on another account) keeps each category independent.
    sub = [
        _row(
            n,
            date(2026, m, 5),
            "-15",
            "CityRide",
            category=categories.DIGITAL_SUBSCRIPTIONS,
            parent=categories.GROUP_SUBSCRIPTIONS,
            account="Card A",
        )
        for n, m in enumerate((1, 2, 3, 4), 1)
    ]
    rides = [
        _row(
            10 + i,
            on,
            amount,
            "CityRide",
            category=categories.LOCAL_TRANSPORT,
            parent=categories.GROUP_TRANSPORT,
            account="Card A",
        )
        for i, (on, amount) in enumerate(
            [
                (date(2026, 1, 8), "-18"),
                (date(2026, 1, 19), "-27"),
                (date(2026, 2, 3), "-14"),
                (date(2026, 3, 12), "-32"),
                (date(2026, 4, 21), "-22"),
            ],
            1,
        )
    ]
    # Moving the same payee's recurring charge to another account under a different category
    # must not fold the two categories together in `_joined`.
    other_cat_other_acct = [
        _row(
            20 + n,
            date(2026, m, 5),
            "-15",
            "CityRide",
            category=categories.OTHER_SHOPPING,
            parent=categories.GROUP_SHOPPING,
            account="Card B",
        )
        for n, m in enumerate((5, 6, 7, 8), 1)
    ]
    found = query.recurrences([*sub, *rides, *other_cat_other_acct])
    assert sorted((g.latest.category, g.account, len(g.rows)) for g in found) == [
        (categories.DIGITAL_SUBSCRIPTIONS, "Card A", 4),
        (categories.OTHER_SHOPPING, "Card B", 4),
    ]
