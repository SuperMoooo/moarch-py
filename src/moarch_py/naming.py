"""The names a project or a module is known by in each place it appears.

One input (`my-api`, `orders`) becomes a distribution name for `pyproject.toml`,
a snake-case identifier, a class name, a table name and a URL path.
Deriving all of them in one place keeps a module called `order_items` from
being `OrderItem` in the model but `Orderitems` in the router.
"""

from __future__ import annotations

import keyword
import re
from dataclasses import dataclass

APP_PACKAGE = "app"
"""Every generated project's import package, and the folder it lives in."""

# A name must start with a letter and may then mix letters, digits, `-`, `_`
# and spaces; anything else (a dot, a slash) would make an invalid package.
_VALID_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9 _-]*$")
_WORD_SEPARATORS = re.compile(r"[ _-]+")
# Splits `OrderItems` and `orderItems` into words before they are re-joined.
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
# Written in capitals in a human title: "Shop API", not "Shop Api".
_ACRONYMS = frozenset(
    {"ai", "api", "crm", "db", "erp", "http", "id", "io", "sdk", "sql", "ui", "url"}
)


# Names the module templates already use: a module or model of the same name
# generates code that does not import, type-check or run.
_TAKEN_CLASS_NAMES = frozenset(
    {
        "AsyncSession",
        "Base",
        "BaseRepository",
        "Mapped",
        "NotFoundError",
        "String",
        "TimestampMixin",
    }
)
_TAKEN_ROW_NAMES = frozenset({"data", "field", "self", "session", "setattr"})
_TAKEN_LIST_NAMES = frozenset({"len", "limit", "offset", "total"})
# Windows opens a device, not a folder or file, for these names.
_WINDOWS_DEVICES = frozenset(
    {"aux", "con", "nul", "prn"}
    | {f"{port}{number}" for port in ("com", "lpt") for number in range(1, 10)}
)


def _title_word(word: str) -> str:
    return word.upper() if word in _ACRONYMS else word.capitalize()


class InvalidNameError(ValueError):
    """Raised when a project or module name cannot become a Python identifier."""


def _words(raw_name: str) -> list[str]:
    """Splits `my-api`, `my_api`, `My Api` and `myApi` into `["my", "api"]`."""
    name = raw_name.strip()
    if not _VALID_NAME.match(name):
        raise InvalidNameError(
            f"'{raw_name}' is not a valid name: start with a letter and use only "
            "letters, digits, '-', '_' or spaces."
        )
    spaced = _CAMEL_BOUNDARY.sub(" ", name)
    return [word.lower() for word in _WORD_SEPARATORS.split(spaced) if word]


def singular(word: str) -> str:
    """Returns the English singular of a plural noun, for the common cases.

    `orders` → `order`, `categories` → `category`, `addresses` → `address`.
    Irregular plurals (`people`) stay as they are; the user can pass the
    singular explicitly where that matters.
    """
    if word.endswith("ies") and len(word) > 3:
        return word[:-3] + "y"
    if word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 1:
        return word[:-1]
    return word


def _ensure_identifier(identifier: str, raw_name: str) -> str:
    """Rejects a name that is a Python keyword (`class`, `import`) once joined."""
    if keyword.iskeyword(identifier):
        raise InvalidNameError(f"'{raw_name}' is a Python keyword and cannot name a package.")
    if identifier in _WINDOWS_DEVICES:
        raise InvalidNameError(
            f"'{raw_name}' is a reserved device name on Windows: no folder can have it."
        )
    return identifier


def _taken_name_error(name: str, raw_name: str) -> InvalidNameError:
    return InvalidNameError(
        f"'{raw_name}' becomes `{name}` in the generated code, which already means something "
        "else there. Use a more specific name: 'training_sessions' rather than 'sessions'."
    )


def _refuse_unusable_model(names: ModuleName, raw_name: str) -> None:
    """Rejects a name whose class or row variable is a keyword or taken by the templates."""
    if names.model_class in _TAKEN_CLASS_NAMES or keyword.iskeyword(names.model_class):
        raise _taken_name_error(names.model_class, raw_name)
    if keyword.iskeyword(names.singular_snake):
        raise _taken_name_error(names.singular_snake, raw_name)


@dataclass(frozen=True)
class ProjectName:
    """A project's name in each form `pyproject.toml`, its database and docs need."""

    distribution: str
    """`my-api`: the name in `pyproject.toml` and on PyPI."""

    snake: str
    """`my_api`: the name as an identifier, used to name the database."""

    title: str
    """`My API`: the human name in the README and the OpenAPI docs."""

    @classmethod
    def parse(cls, raw_name: str) -> ProjectName:
        """Builds every form of the project name from what the user typed."""
        words = _words(raw_name)
        snake = _ensure_identifier("_".join(words), raw_name)
        return cls(
            distribution="-".join(words),
            snake=snake,
            title=" ".join(_title_word(word) for word in words),
        )


@dataclass(frozen=True)
class ModuleName:
    """A module's name in each form its files, its table and its route need.

    A module is named by its plural (`orders`), the way its URL and table
    read; the model class `create module` starts it with is the singular (`Order`).
    """

    package: str
    """`order_items`: the package under `modules/`."""

    url_path: str
    """`order-items`: the route prefix, `/api/v1/order-items`."""

    table: str
    """`order_items`: the database table."""

    model_class: str
    """`OrderItem`: the SQLAlchemy model class."""

    singular_snake: str
    """`order_item`: a variable holding one row, `order_item_id` in a path."""

    plural_title: str
    """`Order Items`: the OpenAPI tag."""

    @classmethod
    def parse(cls, raw_name: str) -> ModuleName:
        """Builds every form of a new module's name; InvalidNameError if its code would break."""
        names = cls.of_existing(raw_name)
        _refuse_unusable_model(names, raw_name)
        if names.singular_snake in _TAKEN_ROW_NAMES:
            raise _taken_name_error(names.singular_snake, raw_name)
        if names.package in _TAKEN_LIST_NAMES:
            raise _taken_name_error(names.package, raw_name)
        return names

    @classmethod
    def of_existing(cls, raw_name: str) -> ModuleName:
        """Every form of a module's name, without judging whether it suits a new module."""
        words = _words(raw_name)
        singular_words = [*words[:-1], singular(words[-1])]
        package = _ensure_identifier("_".join(words), raw_name)
        return cls(
            package=package,
            url_path="-".join(words),
            table=package,
            model_class="".join(word.capitalize() for word in singular_words),
            singular_snake="_".join(singular_words),
            plural_title=" ".join(word.capitalize() for word in words),
        )


@dataclass(frozen=True)
class ModelName:
    """A model's name in each form `create model` needs inside an existing module.

    Named by its plural like a module (`order_lines`), since that is its table;
    the class is the singular (`OrderLine`).
    """

    table: str
    """`order_lines`: the database table."""

    model_class: str
    """`OrderLine`: the SQLAlchemy model class, and the prefix of its schemas."""

    singular_snake: str
    """`order_line`: a variable holding one row."""

    @classmethod
    def parse(cls, raw_name: str) -> ModelName:
        """Builds every form of the model name from what the user typed."""
        module = ModuleName.of_existing(raw_name)
        _refuse_unusable_model(module, raw_name)
        return cls(
            table=module.table,
            model_class=module.model_class,
            singular_snake=module.singular_snake,
        )


# Files at the top of a module: a folder of the same name would hide them.
_MODULE_FILE_NAMES = frozenset(
    {
        "dependencies",
        "mocks",
        "models",
        "parts",
        "public",
        "repository",
        "router",
        "schemas",
        "service",
    }
)


@dataclass(frozen=True)
class CapabilityName:
    """A capability's name in each form its folder, its classes and its route need."""

    package: str
    """`gift_cards`: the folder inside the module."""

    url_path: str
    """`gift-cards`: the end of its route, `/api/v1/orders/gift-cards`."""

    class_prefix: str
    """`GiftCards`: the start of its class names, as in `GiftCardsService`."""

    title: str
    """`gift cards`: how a sentence names it."""

    @classmethod
    def parse(cls, raw_name: str) -> CapabilityName:
        """Builds every form of the capability's name from what the user typed."""
        words = _words(raw_name)
        package = _ensure_identifier("_".join(words), raw_name)
        if package in _MODULE_FILE_NAMES:
            raise InvalidNameError(
                f"'{raw_name}' is the name of a file every module has. Name the capability "
                "after what it does: refunds, shipping."
            )
        return cls(
            package=package,
            url_path="-".join(words),
            class_prefix="".join(word.capitalize() for word in words),
            title=" ".join(words),
        )
