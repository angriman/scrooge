"""The agreed two-level category taxonomy (D6), named by keys and shown by labels.

A category is known by its key (`groceries`, `own_transfer`): the database, the code and the
rules all name it so. People see its label, from a table per language (`LABELS`), so a new
language or a label written better is a change of that table, never of the stored data.

A small set of built-in categories (`SYSTEM`) power investment, payout and cost tracking and
stay fixed (`Banking: [Fees]`, `Investments: [Securities, Trading, Withholding tax]`, and
income `Salary`, `RSU`, `Dividends`, `Interest`, `Trading`, `Fees`, `Securities`).
Every other category starts from the default seed below and lives in `categories.yaml`, where each
setup can add, rename, move, merge or remove expenses, income and transfers freely:

    categories:
      expenses:
        Home: [Rent, Utilities, Household]
      income: [Refunds, Gifts received]
      transfer: [Own transfer]

An older `categories.yaml` without a `transfer` key is read as additive to the default seed,
and written as a full taxonomy on the first edit. A category not in `LABELS` has no
translation: its label is the name it was given, and its key is made from that name (`key`).
A file may name a seeded category by its key, by its English label or by the Italian name it
had until 2026-11-24, and a file written before then says `uscite` and `entrate` for
`expenses` and `income`: all are read as they were meant, and never rewritten for it on load.
`scrooge migrate-files` writes them once with today's names; reading the old ones can go once
it has been out for a release or two.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import takewhile
from pathlib import Path
from typing import TypeGuard, TypeVar

import yaml

from scrooge import yamlfiles
from scrooge.errors import ConfigError

# Every key of the taxonomy is written once, here: code names a category by its constant,
# never by its text. A leaf and a top-level category of the same label share their key
# (`GROUP_` names the top-level one): a key is looked up on one side and one level, as the
# database keeps it. A key is made of the English label it was given (`slug`) and never
# changes after, whatever its labels become.

# What `unmatched` in the config may give the expenses and income no rule matches, when
# categories are not tracked: net worth needs none. A leaf of both sides and its own group.
UNSORTED = "uncategorized"

# The top-level categories of the expenses.
GROUP_HOME = "home"
GROUP_FOOD = "food"
GROUP_DINING = "dining"
GROUP_CAR = "car"
GROUP_TRANSPORT = "transport"
GROUP_TRAVEL = "travel"
GROUP_LEISURE = "leisure_sport"
GROUP_HEALTH = "health"
GROUP_SHOPPING = "shopping"
GROUP_SUBSCRIPTIONS_PHONE = "subscriptions_phone"
GROUP_EDUCATION = "education"
GROUP_TAXES_INSURANCE = "taxes_insurance"
GROUP_BANKING = "banking"

# Retired top-level groups kept for existing databases, rules, and `migrate-files`.
GROUP_PHONE = "phone"
GROUP_SUBSCRIPTIONS = "subscriptions"
GROUP_PERSONAL_CARE = "personal_care"
GROUP_CLOTHING = "clothing"
GROUP_TRAVEL_LEISURE = "travel_and_leisure"
GROUP_TAXES = "taxes_and_paperwork"

# The leaves of the expenses.
RENT = "rent"
UTILITIES = "utilities"
HOUSEHOLD = "household"
CLEANING = "cleaning"
HEALTH_INSURANCE = "health_insurance"
DENTIST = "dentist"
DOCTOR = "doctor_pharmacy"
PERSONAL_CARE = GROUP_PERSONAL_CARE
GROCERIES = "groceries"
EATING_OUT = "eating_out"
TAKEOUT_DELIVERY = "takeout_delivery"
CAR = GROUP_CAR
CAR_INSURANCE = "car_insurance"
FUEL = "fuel"
PARKING = "parking_and_tolls"
PUBLIC_TRANSPORT = "public_transport"
TAXI_RIDESHARE = "taxi_rideshare"
FLIGHTS = "flights"
PHONE = GROUP_PHONE
DIGITAL_SUBSCRIPTIONS = "digital_subscriptions"
CLOTHES = "clothes"
ELECTRONICS = "electronics"
OTHER_SHOPPING = "other_shopping"
ACCOMMODATION = "accommodation"
ACTIVITIES = "activities"
SPORT = "sport"
LANGUAGE_LESSONS = "language_lessons"
BOOKS = "books"
GIFTS = "gifts"
DONATIONS = "donations"
INSURANCE = "insurance"
TAXES = "taxes"
PAPERWORK = "paperwork"
WITHHOLDING_TAX = "withholding_tax"
# Retired default leaves kept for existing databases, rules, and `migrate-files`.
TRAINS = "trains"
LOCAL_TRANSPORT = "local_transport"
SIM = "sim"
REVOLUT_METAL = "revolut_metal"
BARBER = "barber"
# Leaves of both sides: what was paid and what came back.
FEES = "fees"
TRADING = "trading"  # what trading won or lost
INVESTMENTS = "securities"  # securities bought and sold: principal, never income or spending

# Top-level categories named like their leaf (and legacy aliases).
GROUP_EATING_OUT = EATING_OUT
GROUP_GIFTS = GIFTS
GROUP_INVESTMENTS = "investments"  # of the leaves Securities, Trading and Withholding tax

# The leaves of the income, besides those of both sides.
SALARY = "salary"
STOCK_VESTING = "stock_vesting"
DIVIDENDS = "dividends"
INTEREST = "interest"
CASHBACK = "cashback"
REFUNDS = "refunds"
GIFTS_RECEIVED = "gifts_received"

# Not a category a row is given: a row of INTEREST below nothing (on a debit balance, a margin
# loan) is what the account cost, and is counted, found and shown as this leaf of Banking
# (`charged`, plan decision 52). The stored row keeps its category.
INTEREST_CHARGED = "interest_charged"

# The transfers.
REVOLUT_TOP_UP = "revolut_top_up"
IBKR_TOP_UP = "ibkr_top_up"
WITHDRAWALS = "withdrawals"
OWN_TRANSFER = "own_transfer"  # between my own accounts, when nothing else says it better
BUY_CURRENCIES = ("EUR", "USD")  # the currencies an exchange into has a category of its own


def buy(currency: str) -> str:
    """The category of an exchange into `currency`, one of BUY_CURRENCIES."""
    return f"buy_{currency.lower()}"


EXPENSE_GROUPS: dict[str, tuple[str, ...]] = {
    GROUP_HOME: (RENT, UTILITIES, HOUSEHOLD, CLEANING, INSURANCE, TAXES, PAPERWORK),
    GROUP_FOOD: (GROCERIES,),
    GROUP_DINING: (EATING_OUT, TAKEOUT_DELIVERY),
    GROUP_CAR: (CAR, CAR_INSURANCE, PARKING, FUEL),
    GROUP_TRANSPORT: (PUBLIC_TRANSPORT, TAXI_RIDESHARE),
    GROUP_TRAVEL: (FLIGHTS, ACCOMMODATION),
    GROUP_LEISURE: (ACTIVITIES, SPORT),
    GROUP_HEALTH: (HEALTH_INSURANCE, DENTIST, DOCTOR, PERSONAL_CARE),
    GROUP_SHOPPING: (CLOTHES, ELECTRONICS, OTHER_SHOPPING),
    GROUP_SUBSCRIPTIONS_PHONE: (PHONE, DIGITAL_SUBSCRIPTIONS),
    GROUP_EDUCATION: (LANGUAGE_LESSONS, BOOKS),
    GROUP_GIFTS: (GIFTS, DONATIONS),
    GROUP_BANKING: (FEES,),
    GROUP_INVESTMENTS: (INVESTMENTS, TRADING, WITHHOLDING_TAX),
    UNSORTED: (UNSORTED,),
}
# Retired default keys kept in `LABELS_EN` / `LABELS_IT` so existing databases and
# `scrooge migrate-files` keep their localized labels.
LEGACY_KEYS: frozenset[str] = frozenset(
    {
        GROUP_SUBSCRIPTIONS,
        GROUP_CLOTHING,
        GROUP_TRAVEL_LEISURE,
        GROUP_TAXES,
        GROUP_TAXES_INSURANCE,
        TRAINS,
        LOCAL_TRANSPORT,
        SIM,
        REVOLUT_METAL,
        BARBER,
    }
)
# Retired or renamed default leaf keys and the current default leaf each maps to, used by
# `scrooge migrate-files` and `scrooge doctor` advice (never silently remapped on load).
LEGACY_LEAF_ALIASES: dict[str, str] = {
    GROUP_INVESTMENTS: INVESTMENTS,
    TRAINS: PUBLIC_TRANSPORT,
    LOCAL_TRANSPORT: PUBLIC_TRANSPORT,
    SIM: PHONE,
    REVOLUT_METAL: DIGITAL_SUBSCRIPTIONS,
    BARBER: PERSONAL_CARE,
}
INCOME_LEAVES: tuple[str, ...] = (
    SALARY,
    STOCK_VESTING,
    DIVIDENDS,
    INTEREST,
    CASHBACK,
    REFUNDS,
    GIFTS_RECEIVED,
    TRADING,
    FEES,
    INVESTMENTS,
    UNSORTED,
)
TRANSFERS: tuple[str, ...] = (
    REVOLUT_TOP_UP,
    IBKR_TOP_UP,
    *map(buy, BUY_CURRENCIES),
    WITHDRAWALS,
    OWN_TRANSFER,
)

# What people see of each key, in English: the app's language.
LABELS_EN: dict[str, str] = {
    UNSORTED: "Uncategorized",
    GROUP_HOME: "Home",
    GROUP_FOOD: "Food",
    GROUP_DINING: "Dining",
    GROUP_CAR: "Car",
    GROUP_TRANSPORT: "Transport",
    GROUP_TRAVEL: "Travel",
    GROUP_LEISURE: "Leisure & sport",
    GROUP_HEALTH: "Health",
    GROUP_SHOPPING: "Shopping",
    GROUP_SUBSCRIPTIONS_PHONE: "Subscriptions & phone",
    GROUP_EDUCATION: "Education",
    GROUP_TAXES_INSURANCE: "Taxes & insurance",
    GROUP_BANKING: "Banking",
    GROUP_PHONE: "Phone",
    GROUP_SUBSCRIPTIONS: "Subscriptions",
    GROUP_PERSONAL_CARE: "Personal care",
    GROUP_CLOTHING: "Clothing",
    GROUP_TRAVEL_LEISURE: "Travel and leisure",
    GROUP_TAXES: "Taxes and paperwork",
    RENT: "Rent",
    UTILITIES: "Utilities",
    HOUSEHOLD: "Household",
    CLEANING: "Cleaning",
    HEALTH_INSURANCE: "Health insurance",
    DENTIST: "Dentist",
    DOCTOR: "Doctor/Pharmacy",
    GROCERIES: "Groceries",
    EATING_OUT: "Eating out",
    TAKEOUT_DELIVERY: "Takeout & delivery",
    CAR_INSURANCE: "Car insurance",
    TRAINS: "Trains",
    FUEL: "Fuel",
    LOCAL_TRANSPORT: "Local transport",
    PUBLIC_TRANSPORT: "Public transport",
    TAXI_RIDESHARE: "Taxi & rideshare",
    FLIGHTS: "Flights",
    PARKING: "Parking and tolls",
    SIM: "SIM",
    DIGITAL_SUBSCRIPTIONS: "Digital subscriptions",
    REVOLUT_METAL: "Revolut Metal",
    BARBER: "Barber",
    CLOTHES: "Clothes",
    ELECTRONICS: "Electronics",
    OTHER_SHOPPING: "Other shopping",
    ACCOMMODATION: "Accommodation",
    ACTIVITIES: "Activities",
    SPORT: "Sport",
    LANGUAGE_LESSONS: "Language lessons",
    BOOKS: "Books",
    GIFTS: "Gifts",
    DONATIONS: "Donations",
    INSURANCE: "Insurance",
    TAXES: "Taxes",
    PAPERWORK: "Paperwork",
    WITHHOLDING_TAX: "Withholding tax",
    FEES: "Fees",
    INTEREST_CHARGED: "Interest charged",
    TRADING: "Trading",
    GROUP_INVESTMENTS: "Investments",
    INVESTMENTS: "Securities",
    SALARY: "Salary",
    STOCK_VESTING: "RSU",
    DIVIDENDS: "Dividends",
    INTEREST: "Interest",
    CASHBACK: "Cashback",
    REFUNDS: "Refunds",
    GIFTS_RECEIVED: "Gifts received",
    REVOLUT_TOP_UP: "Revolut top-up",
    IBKR_TOP_UP: "IBKR top-up",
    **{buy(currency): f"Buy {currency}" for currency in BUY_CURRENCIES},
    WITHDRAWALS: "Withdrawals",
    OWN_TRANSFER: "Own transfer",
}
# The same in Italian: the names the taxonomy had until 2026-11-24. A rules file,
# `categories.yaml` or the config that still names one means its key. Reading files by these
# names can go once `scrooge migrate-files` has been out for a release or two.
LABELS_IT: dict[str, str] = {
    UNSORTED: "Non classificato",
    GROUP_HOME: "Casa",
    GROUP_FOOD: "Alimentari",
    GROUP_DINING: "Ristorazione",
    GROUP_CAR: "Auto",
    GROUP_TRANSPORT: "Trasporti",
    GROUP_TRAVEL: "Viaggi",
    GROUP_LEISURE: "Svago e sport",
    GROUP_HEALTH: "Salute",
    GROUP_SHOPPING: "Acquisti",
    GROUP_SUBSCRIPTIONS_PHONE: "Abbonamenti e telefonia",
    GROUP_EDUCATION: "Formazione",
    GROUP_TAXES_INSURANCE: "Tasse e assicurazioni",
    GROUP_BANKING: "Banca",
    GROUP_PHONE: "Telefonia",
    GROUP_SUBSCRIPTIONS: "Abbonamenti",
    GROUP_PERSONAL_CARE: "Cura personale",
    GROUP_CLOTHING: "Abbigliamento",
    GROUP_TRAVEL_LEISURE: "Viaggi e svago",
    GROUP_TAXES: "Tasse e burocrazia",
    RENT: "Affitto",
    UTILITIES: "Utenze",
    HOUSEHOLD: "Arredamento e casa",
    CLEANING: "Pulizie",
    HEALTH_INSURANCE: "Assicurazione sanitaria",
    DENTIST: "Dentista",
    DOCTOR: "Medico/Farmacia",
    GROCERIES: "Spesa",
    EATING_OUT: "Ristoranti e bar",
    TAKEOUT_DELIVERY: "Asporto e consegne",
    CAR_INSURANCE: "Assicurazione auto",
    TRAINS: "Treni",
    FUEL: "Carburante",
    LOCAL_TRANSPORT: "Trasporti locali",
    PUBLIC_TRANSPORT: "Trasporti pubblici",
    TAXI_RIDESHARE: "Taxi e rideshare",
    FLIGHTS: "Voli",
    PARKING: "Parcheggi e pedaggi",
    SIM: "SIM",
    DIGITAL_SUBSCRIPTIONS: "Abbonamenti digitali",
    REVOLUT_METAL: "Revolut Metal",
    BARBER: "Barbiere",
    CLOTHES: "Vestiti",
    ELECTRONICS: "Elettronica",
    OTHER_SHOPPING: "Acquisti vari",
    ACCOMMODATION: "Alloggi",
    ACTIVITIES: "Attività/Svago",
    SPORT: "Sport",
    LANGUAGE_LESSONS: "Lezioni di lingua",
    BOOKS: "Libri",
    GIFTS: "Regali",
    DONATIONS: "Donazioni",
    INSURANCE: "Assicurazioni",
    TAXES: "Tasse",
    PAPERWORK: "Documenti e burocrazia",
    WITHHOLDING_TAX: "Ritenute",
    FEES: "Commissioni",
    INTEREST_CHARGED: "Interessi passivi",
    TRADING: "Trading",
    GROUP_INVESTMENTS: "Investimenti",
    INVESTMENTS: "Titoli",
    SALARY: "Stipendio",
    STOCK_VESTING: "RSU",
    DIVIDENDS: "Dividendi",
    INTEREST: "Interessi",
    CASHBACK: "Cashback",
    REFUNDS: "Rimborsi",
    GIFTS_RECEIVED: "Regali ricevuti",
    REVOLUT_TOP_UP: "Topup Revolut",
    IBKR_TOP_UP: "Topup IBKR",
    **{buy(currency): f"Acquisto {currency}" for currency in BUY_CURRENCIES},
    WITHDRAWALS: "Prelievi",
    OWN_TRANSFER: "Giroconto",
}
LABELS: dict[str, dict[str, str]] = {"en": LABELS_EN, "it": LABELS_IT}
LANGUAGES: tuple[str, ...] = tuple(LABELS)
LANGUAGE = "en"  # what the pages and the terminal show
# Legacy display labels kept so existing YAML rules/categories still resolve to their key.
_LEGACY_LABELS: dict[str, str] = {
    "RSU / Stock vesting": STOCK_VESTING,
    "Vesting RSU / azioni": STOCK_VESTING,
    "Banca e broker": GROUP_BANKING,
}
# The key of every label a file may name a built-in category by. The Italian ones can go
# once `scrooge migrate-files` has been out for a release or two: then only the English.
_BY_LABEL: dict[str, str] = {
    **_LEGACY_LABELS,
    **{label: key for table in (LABELS_IT, LABELS_EN) for key, label in table.items()},
}
_BY_ENGLISH: dict[str, str] = {label: key for key, label in LABELS_EN.items()}


def charged(category: str | None, amount_nano: int) -> bool:
    """Whether a row of `category` and `amount_nano` is interest charged (`INTEREST_CHARGED`):
    an expense of Banking, not income, and no payout."""
    return category == INTEREST and amount_nano < 0


def slug(name: str) -> str:
    """`name` as a key: lower case, without accents, a `_` for what is not a letter or digit."""
    decomposed = unicodedata.normalize("NFKD", name.casefold())
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", "_", plain).strip("_")


def key(name: str) -> str:
    """The key a file or a form means by `name`: a built-in category by its key, its English
    label or its Italian name; any other name by its `slug`, the key a category added with
    that name has. "" for a name without a letter or a digit."""
    return _BY_LABEL.get(name.strip()) or slug(name)


def legacy(name: str) -> bool:
    """Whether `name` means its category only by the Italian name it had until 2026-11-24:
    what `scrooge migrate-files` writes again."""
    return key(name) != (_BY_ENGLISH.get(name.strip()) or slug(name))


def label(name: str, added: Mapping[str, str] | None = None, language: str = LANGUAGE) -> str:
    """What people see of the key `name`: its label for a built-in category; else the name an
    added category was given, from `added` (key -> name); else the key itself."""
    return LABELS[language].get(name) or (added or {}).get(name, name)


@dataclass(frozen=True, slots=True)
class Labels:
    """The labels of the categories one database or one `categories.yaml` holds: called with a
    key, its label (`label`); "" for no category."""

    added: Mapping[str, str] = field(default_factory=dict)  # key -> the name it was given
    language: str = LANGUAGE

    def __call__(self, name: str | None) -> str:
        return label(name, self.added, self.language) if name else ""

    def written(self, name: str) -> str:
        """How a file the app writes names the key `name`: by its label, which people read,
        unless that label means another key (an added `Groceries` of its own); then by key."""
        shown = self(name)
        return shown if key(shown) == name else name

    @classmethod
    def of(cls, extras: Iterable[Extra], language: str = LANGUAGE) -> Labels:
        """The labels of the taxonomy and of what `categories.yaml` adds."""
        added = {}
        for extra in extras:
            added[extra.key] = extra.name
            if extra.group:
                added.setdefault(extra.group_key, extra.group)
        return cls(added, language=language)


# Built-in categories used by analytics, cost/payout tracking and broker extractors: always
# present and non-editable. Every other category in the default taxonomy below is a seed that
# each setup can edit, move, merge or remove in `categories.yaml`.
SYSTEM_EXPENSE_GROUPS: dict[str, tuple[str, ...]] = {
    GROUP_BANKING: (FEES,),
    GROUP_INVESTMENTS: (INVESTMENTS, TRADING, WITHHOLDING_TAX),
}
SYSTEM_INCOME_LEAVES: tuple[str, ...] = (
    SALARY,
    STOCK_VESTING,
    DIVIDENDS,
    INTEREST,
    TRADING,
    FEES,
    INVESTMENTS,
)
# Income leaves shown under the Investments group in Settings and the Transactions filter
# (their DB side stays 'income' so cash flow, payouts, and merge rules stay intact).
INVESTMENT_INCOME_LEAVES: tuple[str, ...] = (DIVIDENDS, INTEREST)
# System leaves stored on both 'expenses' and 'income' sides so negative/positive rows keep
# a matching-side category_id; shown once in Settings and the Transactions filter.
DUAL_SIDE_SYSTEM_LEAVES: frozenset[str] = frozenset({FEES, TRADING, INVESTMENTS})
SYSTEM_GROUPS: frozenset[str] = frozenset(SYSTEM_EXPENSE_GROUPS)
SYSTEM: frozenset[str] = frozenset(
    [
        *(leaf for leaves in SYSTEM_EXPENSE_GROUPS.values() for leaf in leaves),
        *SYSTEM_INCOME_LEAVES,
    ]
)
SEED_EXPENSE_GROUPS: dict[str, tuple[str, ...]] = {
    group: leaves for group, leaves in EXPENSE_GROUPS.items() if group not in SYSTEM_EXPENSE_GROUPS
}
SEED_INCOME_LEAVES: tuple[str, ...] = tuple(
    leaf for leaf in INCOME_LEAVES if leaf not in SYSTEM_INCOME_LEAVES
)
SEED_TRANSFERS: tuple[str, ...] = TRANSFERS

# Every leaf category of the default taxonomy, in order.
ORDER: tuple[str, ...] = tuple(
    dict.fromkeys(
        [
            *(leaf for leaves in EXPENSE_GROUPS.values() for leaf in leaves),
            *INCOME_LEAVES,
            *TRANSFERS,
        ]
    )
)
ALL: frozenset[str] = frozenset(ORDER)
GROUPS: frozenset[str] = frozenset(EXPENSE_GROUPS)


def leaf_key(name: str, known: Collection[str] = ALL) -> str:
    """The leaf category key `name` resolves to inside `known`: keeps `key(name)` when already
    present in `known`, otherwise maps a retired/renamed default leaf alias whose replacement is
    in `known`."""
    found = key(name)
    if found in known:
        return found
    target = LEGACY_LEAF_ALIASES.get(found)
    return target if target is not None and target in known else found


FILE = "categories.yaml"  # looked for next to the first rules file
SIDES = ("expenses", "income")  # the flow sides' names (used by context filters)
CATEGORY_SIDES = ("expenses", "income", "transfer")  # every side a category can live on
# How `categories.yaml` named each side until 2026-11-24. Reading them can go once
# `scrooge migrate-files` has been out for a release or two.
OLD_SIDES = {"uscite": "expenses", "entrate": "income"}
# How `categories.yaml` names each side, and how it named them before.
_SIDE_NAMES = {"expenses": "expenses", "income": "income", "transfer": "transfer", **OLD_SIDES}


@dataclass(frozen=True, slots=True)
class Extra:
    """A user-editable leaf category from `categories.yaml`, by the names written there."""

    name: str
    side: str  # "expenses" | "income" | "transfer"
    group: str = ""  # expenses only: the top-level category it sits under

    @property
    def key(self) -> str:
        return key(self.name)

    @property
    def group_key(self) -> str:
        return key(self.group) if self.group else ""


@dataclass(frozen=True, slots=True)
class Taxonomy:
    """The complete resolved taxonomy of a setup: system categories plus the user's editable
    ones from `categories.yaml`, by key and in display order."""

    expenses: dict[str, tuple[str, ...]]
    income: tuple[str, ...]
    transfer: tuple[str, ...]


def seed() -> tuple[Extra, ...]:
    """The default editable categories a new setup starts with."""
    return (
        *(
            Extra(LABELS_EN[leaf], "expenses", LABELS_EN[group])
            for group, leaves in SEED_EXPENSE_GROUPS.items()
            for leaf in leaves
        ),
        *(Extra(LABELS_EN[name], "income") for name in SEED_INCOME_LEAVES),
        *(Extra(LABELS_EN[name], "transfer") for name in SEED_TRANSFERS),
    )


def taxonomy(extras: Iterable[Extra] | None = None) -> Taxonomy:
    """Merge `extras` (the default seed when None) with the non-editable `SYSTEM` categories."""
    items = seed() if extras is None else tuple(extras)
    user_expenses: dict[str, list[str]] = {}
    for extra in items:
        if extra.side == "expenses" and extra.key not in SYSTEM:
            leaves = user_expenses.setdefault(extra.group_key, [])
            if extra.key not in leaves:
                leaves.append(extra.key)
    system_extras = {group: user_expenses.pop(group, []) for group in SYSTEM_EXPENSE_GROUPS}
    expenses: dict[str, tuple[str, ...]] = {}
    inserted_system = False
    for group, leaves in user_expenses.items():
        if not leaves:
            continue
        if group == UNSORTED and not inserted_system:
            for sys_group, sys_leaves in SYSTEM_EXPENSE_GROUPS.items():
                expenses[sys_group] = tuple(dict.fromkeys([*sys_leaves, *system_extras[sys_group]]))
            inserted_system = True
        expenses[group] = tuple(leaves)
    if not inserted_system:
        for sys_group, sys_leaves in SYSTEM_EXPENSE_GROUPS.items():
            expenses[sys_group] = tuple(dict.fromkeys([*sys_leaves, *system_extras[sys_group]]))

    user_income = [e.key for e in items if e.side == "income" and e.key not in SYSTEM]
    if UNSORTED in user_income:
        at = user_income.index(UNSORTED)
        before_unsorted, from_unsorted = user_income[:at], user_income[at:]
    else:
        before_unsorted, from_unsorted = user_income, []
    income = tuple(
        dict.fromkeys(
            [
                SALARY,
                STOCK_VESTING,
                DIVIDENDS,
                INTEREST,
                *before_unsorted,
                TRADING,
                FEES,
                INVESTMENTS,
                *from_unsorted,
            ]
        )
    )
    transfer = tuple(
        dict.fromkeys(e.key for e in items if e.side == "transfer" and e.key not in SYSTEM)
    )
    return Taxonomy(expenses, income, transfer)


def load(path: Path) -> tuple[Extra, ...]:
    """The editable categories of `path`; the default seed when the file does not exist."""
    return parse(path.read_text(encoding="utf-8") if path.exists() else "", path)


def parse(text: str, path: Path) -> tuple[Extra, ...]:
    """The editable categories of `text`, the content of `path`."""
    expenses, income, transfer = _sides(yaml.safe_load(text), path)
    return (
        *(Extra(leaf, "expenses", group) for group, leaves in expenses.items() for leaf in leaves),
        *(Extra(name, "income") for name in income),
        *(Extra(name, "transfer") for name in transfer),
    )


def names(extras: Iterable[Extra] | None = None) -> tuple[str, ...]:
    """The key of every leaf category in the taxonomy, in order."""
    tax = taxonomy(extras)
    return tuple(
        dict.fromkeys(
            [
                *(leaf for leaves in tax.expenses.values() for leaf in leaves),
                *tax.income,
                *tax.transfer,
            ]
        )
    )


def groups(extras: Iterable[Extra] | None = None) -> tuple[str, ...]:
    """The key of every top-level category of the expenses."""
    return tuple(taxonomy(extras).expenses)


def transfers(extras: Iterable[Extra] | None = None) -> tuple[str, ...]:
    """The key of every transfer ('between accounts') category."""
    return taxonomy(extras).transfer


def add(path: Path, extra: Extra) -> None:
    """Save one more category in `path` (created if missing), keeping its leading comments.
    It goes under the group written there that has the key of its own group, if one has."""
    with yamlfiles.LOCK:
        expenses, income, transfer = _read(path)
        if extra.side == "expenses":
            group = next((g for g in expenses if key(g) == extra.group_key), extra.group)
            leaves = expenses.setdefault(group, [])
        elif extra.side == "income":
            leaves = income
        else:
            leaves = transfer
        if extra.key not in map(key, leaves):
            leaves.append(extra.name)
        _write(path, expenses, income, transfer)


def rename(path: Path, old: str, new: str) -> None:
    """Call the editable category of key `old` `new` in `path`, everywhere it appears, and so
    the non-system group of its own it sits under, if any; the order stays as it was."""
    with yamlfiles.LOCK:
        expenses, income, transfer = _read(path)

        def swap(name: str) -> str:
            return new if key(name) == old else name

        expenses = {
            group if key(group) in SYSTEM_GROUPS else swap(group): [swap(n) for n in leaves]
            for group, leaves in expenses.items()
        }
        _write(path, expenses, [swap(name) for name in income], [swap(name) for name in transfer])


def drop(path: Path, name: str) -> None:
    """Take the editable category of key `name` out of `path`, and the group it leaves empty."""
    with yamlfiles.LOCK:
        expenses, income, transfer = _read(path)
        _write(
            path,
            _without(expenses, name),
            [entry for entry in income if key(entry) != name],
            [entry for entry in transfer if key(entry) != name],
        )


def move(path: Path, name: str, group: str) -> None:
    """Put the editable expense category of key `name` under the top-level category `group` in
    `path` (one written there with its key, else a new one of that name), at its end; the
    group it leaves empty goes."""
    with yamlfiles.LOCK:
        expenses, income, transfer = _read(path)
        written = next((n for leaves in expenses.values() for n in leaves if key(n) == name), name)
        moved = _without(expenses, name)
        under = next((g for g in moved if key(g) == key(group)), group)
        moved.setdefault(under, []).append(written)
        _write(path, moved, income, transfer)


def rename_group(path: Path, old: str, new: str) -> None:
    """Call the editable expense group of key `old` `new` in `path`, keeping its place and
    leaves untouched."""
    with yamlfiles.LOCK:
        expenses, income, transfer = _read(path)
        old_key = key(old)
        if old_key in SYSTEM_GROUPS:
            return
        renamed = {
            (new if key(group) == old_key else group): leaves for group, leaves in expenses.items()
        }
        _write(path, renamed, income, transfer)


def merge_group(path: Path, source: str, target: str) -> None:
    """Append the leaves of editable expense group `source` onto expense group `target`
    (deduplicating by key) and drop `source` from `path`."""
    with yamlfiles.LOCK:
        expenses, income, transfer = _read(path)
        source_key, target_key = key(source), key(target)
        if source_key == target_key or source_key in SYSTEM_GROUPS:
            return
        src_name = next((group for group in expenses if key(group) == source_key), None)
        if src_name is None:
            return
        src_leaves = expenses[src_name]
        merged: dict[str, list[str]] = {
            group: list(leaves) for group, leaves in expenses.items() if group != src_name
        }
        if src_leaves:
            dest_name = next(
                (group for group in merged if key(group) == target_key),
                LABELS_EN.get(target_key, target),
            )
            dest = merged.setdefault(dest_name, [])
            seen = {key(leaf) for leaf in dest}
            for leaf in src_leaves:
                leaf_key = key(leaf)
                if leaf_key not in seen:
                    dest.append(leaf)
                    seen.add(leaf_key)
        _write(path, merged, income, transfer)


_T = TypeVar("_T")


def _swap_editable(items: list[_T], editable: list[int], pos: int, by: int) -> bool:
    """Swap `items[editable[pos]]` with `items[editable[pos + by]]` in place."""
    if isinstance(by, bool) or by not in {-1, 1}:
        return False
    other = pos + by
    if not 0 <= other < len(editable):
        return False
    a, b = editable[pos], editable[other]
    items[a], items[b] = items[b], items[a]
    return True


def _reorder_leaves(leaves: list[str], target_key: str, by: int) -> bool:
    """Move `target_key` one editable position up/down within `leaves`, skipping `SYSTEM` keys."""
    editable = [idx for idx, leaf in enumerate(leaves) if key(leaf) not in SYSTEM]
    pos = next((i for i, idx in enumerate(editable) if key(leaves[idx]) == target_key), None)
    return pos is not None and _swap_editable(leaves, editable, pos, by)


def reorder_group(path: Path, name: str, by: int) -> None:
    """Move editable expense group `name` one place up (`by=-1`) or down (`by=1`) among
    editable expense groups in `path`, preserving system groups and leading comments."""
    with yamlfiles.LOCK:
        expenses, income, transfer = _read(path)
        target_key = key(name)
        if target_key in SYSTEM_GROUPS:
            return
        entries = list(expenses.items())
        editable = [
            idx
            for idx, (group, leaves) in enumerate(entries)
            if key(group) not in SYSTEM_GROUPS and any(key(leaf) not in SYSTEM for leaf in leaves)
        ]
        pos = next(
            (i for i, idx in enumerate(editable) if key(entries[idx][0]) == target_key), None
        )
        if pos is None or not _swap_editable(entries, editable, pos, by):
            return
        _write(path, dict(entries), income, transfer)


def reorder_category(path: Path, name: str, side: str, by: int) -> None:
    """Move editable category `name` on `side` one place up (`by=-1`) or down (`by=1`) within
    its expense group, income list, or transfer list in `path`."""
    with yamlfiles.LOCK:
        expenses, income, transfer = _read(path)
        target_key = key(name)
        if target_key in SYSTEM or side not in CATEGORY_SIDES:
            return
        if side == "expenses":
            leaves = next(
                (
                    items
                    for items in expenses.values()
                    if any(key(leaf) == target_key for leaf in items)
                ),
                None,
            )
            if leaves is None or not _reorder_leaves(leaves, target_key, by):
                return
        elif side == "income":
            if not _reorder_leaves(income, target_key, by):
                return
        elif not _reorder_leaves(transfer, target_key, by):
            return
        _write(path, expenses, income, transfer)


def _without(expenses: dict[str, list[str]], name: str) -> dict[str, list[str]]:
    """The groups without the leaf of key `name`; a group it leaves empty is left out."""
    kept = {group: [n for n in leaves if key(n) != name] for group, leaves in expenses.items()}
    return {group: leaves for group, leaves in kept.items() if leaves or not expenses[group]}


def _write(
    path: Path, expenses: dict[str, list[str]], income: list[str], transfer: list[str]
) -> None:
    """Write the editable taxonomy to `path`, keeping its leading comments."""
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    header = "".join(takewhile(lambda line: line.startswith("#"), text.splitlines(keepends=True)))
    body = yaml.safe_dump(
        {"categories": {"expenses": expenses, "income": income, "transfer": transfer}},
        allow_unicode=True,
        sort_keys=False,
    )
    yamlfiles.write(path, header + body)


def _seed_sides() -> tuple[dict[str, list[str]], list[str], list[str]]:
    expenses = {
        LABELS_EN[group]: [LABELS_EN[leaf] for leaf in leaves]
        for group, leaves in SEED_EXPENSE_GROUPS.items()
    }
    income = [LABELS_EN[name] for name in SEED_INCOME_LEAVES]
    transfer = [LABELS_EN[name] for name in SEED_TRANSFERS]
    return expenses, income, transfer


def _merge_legacy(
    expenses: dict[str, list[str]], income: list[str]
) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """Merge an older additive-only `categories.yaml` onto the default seed."""
    base_expenses, base_income, base_transfer = _seed_sides()
    for group, leaves in expenses.items():
        target = next((g for g in base_expenses if key(g) == key(group)), group)
        dest = base_expenses.setdefault(target, [])
        for leaf in leaves:
            if key(leaf) not in map(key, dest):
                dest.append(leaf)
    for name in income:
        if key(name) not in map(key, base_income):
            base_income.append(name)
    return base_expenses, base_income, base_transfer


def _read(path: Path) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """The editable expenses, income and transfers of `path`, by the names written."""
    return _sides(yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None, path)


def _sides(data: object, path: Path) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """The editable expenses, income and transfers of the parsed `path`."""
    data = data or {}
    added = (data.get("categories") or {}) if isinstance(data, dict) else None
    if not isinstance(added, dict) or not added.keys() <= _SIDE_NAMES.keys():
        msg = f"{path}: expected a top-level 'categories' with 'expenses', 'income' and 'transfer'"
        raise ConfigError(msg)
    sides: dict[str, object] = {}
    for name, value in added.items():
        if sides.get(_SIDE_NAMES[name]) and value:
            msg = f"{path}: '{name}' and the other name of that side are both given: keep one"
            raise ConfigError(msg)
        sides[_SIDE_NAMES[name]] = sides.get(_SIDE_NAMES[name]) or value
    expenses = sides.get("expenses") or {}
    income = sides.get("income") or []
    transfer = sides.get("transfer") or []
    if (
        not isinstance(expenses, dict)
        or not all(_is_names(leaves) for leaves in expenses.values())
        or not _is_names(income)
        or not _is_names(transfer)
    ):
        msg = (
            f"{path}: 'expenses' maps each top-level category to a list of names, "
            "'income' and 'transfer' are lists of names"
        )
        raise ConfigError(msg)
    parsed_expenses = {str(group): list(leaves) for group, leaves in expenses.items()}
    parsed_income = list(income)
    if "transfer" in added:
        return parsed_expenses, parsed_income, list(transfer)
    return _merge_legacy(parsed_expenses, parsed_income)


def _is_names(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(isinstance(name, str) and name for name in value)
