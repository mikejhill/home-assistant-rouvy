"""Async access to Rouvy for Home Assistant, over the synchronous codapact-rouvy client."""

from __future__ import annotations

import dataclasses
import itertools
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Final, Protocol, cast

from codapact.core.errors import CodapactError, TransportError
from codapact.runtime.arguments import UNSET
from codapact.runtime.errors import ApiError, AuthError, ValidationError
from codapact_rouvy._account import (
    AccountDisabledError,
    InvalidCredentialsError,
    TooManySignInsError,
)
from codapact_rouvy._site import BlockedError, RateLimitedError

from custom_components.rouvy.exceptions import (
    RouvyAccountDisabledError,
    RouvyApiError,
    RouvyBlockedError,
    RouvyConnectionError,
    RouvyError,
    RouvyInvalidCredentialsError,
    RouvyRateLimitedError,
    RouvyResponseError,
    RouvySessionError,
    RouvyValidationError,
)
from custom_components.rouvy.fields import Fields
from custom_components.rouvy.models import (
    AccountPrivacy,
    AchievementsSummary,
    Challenge,
    ConnectedApp,
    Event,
    FriendsSummary,
    FtpSource,
    ProfileOverview,
    Route,
    TrainingZones,
    TrophiesSummary,
    UnitSystem,
    UserProfile,
    WeeklyActivityStats,
    ZoneType,
)
from custom_components.rouvy.parsers import RouvyParser

if TYPE_CHECKING:
    from codapact_rouvy import Client
    from codapact_rouvy._account import AccountLogin

_SLUG_PATTERN: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_MIN_YEAR: Final = 2000
_USERNAME_PATTERN: Final = re.compile(r"^[a-zA-Z0-9_.-]{4,25}$")
_GENDERS: Final = ("MALE", "FEMALE")
# Most specific first: each coda error becomes the integration error that callers handle
_ERRORS: Final[tuple[tuple[type[CodapactError], type[RouvyError]], ...]] = (
    (BlockedError, RouvyBlockedError),
    (RateLimitedError, RouvyRateLimitedError),
    (TooManySignInsError, RouvyRateLimitedError),
    (AccountDisabledError, RouvyAccountDisabledError),
    (InvalidCredentialsError, RouvyInvalidCredentialsError),
    (AuthError, RouvySessionError),
    (ApiError, RouvyApiError),
    (TransportError, RouvyConnectionError),
    (ValidationError, RouvyValidationError),
    (CodapactError, RouvyResponseError),
)


class Executor(Protocol):
    """Runs blocking work in a thread."""

    def __call__[T](self, target: Callable[[], T], /) -> Awaitable[T]:
        """Run ``target`` and return its result."""
        ...


@dataclass(frozen=True, slots=True)
class ProfileUpdate:
    """Profile identity fields to change; None leaves a field unchanged."""

    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    country: str | None = None
    gender: str | None = None
    birth_date: date | None = None
    timezone: str | None = None
    language: str | None = None

    @property
    def is_empty(self) -> bool:
        """Return True when no field would change."""
        return all(getattr(self, item.name) is None for item in dataclasses.fields(self))


class RouvyClient:
    """The Rouvy data and settings the integration uses, for one account."""

    def __init__(self, coda: Client, account: AccountLogin, run: Executor) -> None:
        self._coda = coda
        self._account = account
        self._run = run
        self._parser = RouvyParser()

    async def validate_credentials(self) -> UserProfile:
        """Sign in and return the profile, proving the credentials work end to end."""
        await self._blocking(self._account.login)
        return await self.get_user_profile()

    # Reads

    async def get_user_profile(self) -> UserProfile:
        """Return the rider profile."""
        return self._parser.user_profile(await self._read(self._coda.account.get_settings))

    async def get_training_zones(self) -> TrainingZones:
        """Return FTP, max heart rate, and zone boundaries."""
        return self._parser.training_zones(await self._read(self._coda.account.get_zones))

    async def get_connected_apps(self) -> list[ConnectedApp]:
        """Return linked third-party services."""
        page = await self._read(self._coda.account.list_connected_apps)
        return self._parser.connected_apps(page)

    async def get_profile_overview(self) -> ProfileOverview:
        """Return recent activities, period totals, and career progress."""
        return self._parser.profile_overview(await self._read(self._coda.profile.get_overview))

    async def get_friends(self) -> FriendsSummary:
        """Return friend counts."""
        return self._parser.friends(await self._read(self._coda.account.get_account))

    async def get_weekly_activity_stats(self, year: int, month: int) -> list[WeeklyActivityStats]:
        """Return weekly totals for the weeks of a calendar month."""
        if not 1 <= month <= 12 or year < _MIN_YEAR:  # noqa: PLR2004
            msg = f"Invalid month {year}-{month:02d}"
            raise RouvyValidationError(msg)
        page = await self._read(
            lambda: self._coda.activities.get_month_stats(year=year, month=month)
        )
        return self._parser.weekly_activity_stats(page)

    async def get_challenges(self) -> list[Challenge]:
        """Return challenges currently offered to the rider."""
        page = await self._read(lambda: self._coda.challenges.list_challenges(status="available"))
        return self._parser.challenges(page)

    async def get_favorite_routes(self) -> list[Route]:
        """Return the routes in the rider's favourites collection."""
        page = await self._read(lambda: self._coda.routes.get_collection(slug="favourite"))
        return self._parser.favorite_routes(page)

    async def get_events(self) -> list[Event]:
        """Return upcoming events ordered by start time."""
        return self._parser.events(await self._read(self._coda.events.get_events_home))

    async def get_achievements(self) -> AchievementsSummary:
        """Return achievement progress."""
        return self._parser.achievements(await self._read(self._coda.profile.get_achievements))

    async def get_trophies(self) -> TrophiesSummary:
        """Return trophy counts."""
        return self._parser.trophies(await self._read(self._coda.profile.get_trophies))

    # Writes

    async def update_body_metrics(
        self,
        *,
        weight_kg: float | None = None,
        height_cm: float | None = None,
        units: UnitSystem | None = None,
    ) -> None:
        """Change weight, height, and/or the unit system."""
        if weight_kg is None and height_cm is None and units is None:
            msg = "Provide at least one of weight_kg, height_cm, or units"
            raise RouvyValidationError(msg)
        self._require_positive(weight_kg=weight_kg, height_cm=height_cm)
        current = await self.get_user_profile()
        weight = self._first(weight_kg, current.weight_kg)
        height = self._first(height_cm, current.height_cm)
        if weight is None or height is None:
            msg = "Rouvy requires both weight and height; supply the one missing from the profile"
            raise RouvyValidationError(msg)
        system = UnitSystem(units or current.units)
        await self._blocking(
            lambda: self._coda.account.update_body_metrics(
                weight=weight, height=height, units=system.value
            )
        )

    async def update_profile(self, update: ProfileUpdate) -> None:
        """Change profile identity fields, keeping every other field as it is."""
        if update.is_empty:
            msg = "ProfileUpdate does not change any field"
            raise RouvyValidationError(msg)
        self._validate_profile_update(update)
        current = await self.get_user_profile()
        username = update.username or current.username
        gender = update.gender or current.gender
        country = update.country or current.country
        if username is None or gender not in _GENDERS or country is None:
            msg = "Rouvy requires a username, gender, and country; supply the missing values"
            raise RouvyValidationError(msg)
        birth_date = update.birth_date or current.birth_date
        await self._blocking(
            lambda: self._coda.account.update_profile(
                current_username=current.username or "",
                username=username,
                first_name=self._first(update.first_name, current.first_name or ""),
                last_name=self._first(update.last_name, current.last_name or ""),
                gender=gender,
                country_iso_code=country,
                timezone=update.timezone or current.timezone or "UTC",
                language=update.language or current.language or "en",
                date_of_birth=UNSET if birth_date is None else birth_date.isoformat(),
            )
        )

    async def update_account_privacy(self, privacy: AccountPrivacy) -> None:
        """Make the account public or private."""
        await self._blocking(lambda: self._coda.account.update_privacy(privacy=privacy.value))

    async def update_timezone(self, timezone: str) -> None:
        """Set the rider's IANA timezone (part of Rouvy's profile form)."""
        await self.update_profile(ProfileUpdate(timezone=timezone))

    async def update_ftp(self, source: FtpSource, watts: int | None = None) -> None:
        """Switch FTP between estimated and a manual value."""
        if source is FtpSource.MANUAL and (watts is None or watts <= 0):
            msg = "A positive watts value is required for a manual FTP"
            raise RouvyValidationError(msg)
        zones = await self.get_training_zones()
        await self._save_zones(
            ZoneType.POWER,
            zones.zones_for(ZoneType.POWER),
            old_value=zones.ftp_watts or 0,
            value=watts if source is FtpSource.MANUAL else None,
            source=source,
        )

    async def update_zones(self, zone_type: ZoneType, boundaries: Iterable[int]) -> None:
        """Replace the zone boundaries (percent of FTP or max heart rate)."""
        values = self._validate_zones(boundaries)
        zones = await self.get_training_zones()
        if zone_type is ZoneType.HEART_RATE:
            rate = zones.max_heart_rate or 0
            await self._save_zones(zone_type, values, old_value=rate, value=rate)
            return
        profile = await self.get_user_profile()
        source = FtpSource(profile.ftp_source or FtpSource.ESTIMATED)
        ftp = zones.ftp_watts or 0
        await self._save_zones(
            zone_type,
            values,
            old_value=ftp,
            value=ftp if source is FtpSource.MANUAL else None,
            source=source,
        )

    async def update_max_heart_rate(self, bpm: int) -> None:
        """Set the maximum heart rate, keeping the heart-rate zone boundaries."""
        if not 60 <= bpm <= 250:  # noqa: PLR2004
            msg = f"Max heart rate must be between 60 and 250 bpm, got {bpm}"
            raise RouvyValidationError(msg)
        zones = await self.get_training_zones()
        await self._save_zones(
            ZoneType.HEART_RATE,
            zones.zones_for(ZoneType.HEART_RATE),
            old_value=zones.max_heart_rate or 0,
            value=bpm,
        )

    async def register_challenge(self, slug: str) -> None:
        """Join a challenge."""
        challenge = self._slug(slug)
        await self._blocking(lambda: self._coda.challenges.join_challenge(id=challenge))

    async def register_event(self, event_id: str) -> None:
        """Join an event."""
        event = self._slug(event_id)
        await self._blocking(lambda: self._coda.events.join_event(event_id=event))

    async def unregister_event(self, event_id: str) -> None:
        """Leave an event."""
        event = self._slug(event_id)
        await self._blocking(lambda: self._coda.events.leave_event(event_id=event))

    # Internals

    async def _save_zones(
        self,
        zone_type: ZoneType,
        boundaries: Iterable[int],
        *,
        old_value: int,
        value: int | None = None,
        source: FtpSource | None = None,
    ) -> None:
        """Submit the zones form, leaving out what does not apply."""
        limits: list[float] = list(boundaries)
        await self._blocking(
            lambda: self._coda.account.update_zones(
                type_=zone_type.value,
                zones=limits,
                old_value=old_value,
                value=UNSET if value is None else value,
                ftp_source=UNSET if source is None else source.value,
            )
        )

    async def _read(self, operation: Callable[[], object]) -> Fields:
        """Run a read and return the object it answers with."""
        answer = await self._blocking(operation)
        if not isinstance(answer, Mapping):
            msg = "Rouvy answered without the expected data"
            raise RouvyResponseError(msg)
        return Fields(cast("Mapping[str, object]", answer))  # decoded JSON has string keys

    async def _blocking[T](self, operation: Callable[[], T]) -> T:
        """Run a coda call in the executor and translate its errors."""
        try:
            return await self._run(operation)
        except CodapactError as err:
            raise self._translate(err) from err

    @staticmethod
    def _translate(err: CodapactError) -> RouvyError:
        """Return the integration error for a coda error."""
        target = next(new for old, new in _ERRORS if isinstance(err, old))
        if issubclass(target, RouvyApiError) and isinstance(err, ApiError):
            return target(str(err), status=err.status)
        return target(str(err))

    # Validation helpers

    @staticmethod
    def _first[T](preferred: T | None, fallback: T) -> T:
        """Return the preferred value unless it is None."""
        return fallback if preferred is None else preferred

    @staticmethod
    def _require_positive(**values: float | None) -> None:
        """Reject zero or negative measurements."""
        for name, value in values.items():
            if value is not None and value <= 0:
                msg = f"{name} must be positive, got {value}"
                raise RouvyValidationError(msg)

    @staticmethod
    def _validate_profile_update(update: ProfileUpdate) -> None:
        """Apply the same rules as Rouvy's profile form."""
        if update.username is not None and not _USERNAME_PATTERN.fullmatch(update.username):
            msg = "Usernames need 4-25 letters, digits, '.', '_' or '-'"
            raise RouvyValidationError(msg)
        timezone = update.timezone
        if timezone is not None and "/" not in timezone and timezone != "UTC":
            msg = f"Expected an IANA timezone such as Europe/Prague, got {timezone!r}"
            raise RouvyValidationError(msg)

    @staticmethod
    def _validate_zones(boundaries: Iterable[int]) -> tuple[int, ...]:
        """Require a non-empty, strictly increasing list of positive percentages."""
        values = tuple(boundaries)
        if not values or any(v <= 0 for v in values):
            msg = "Zone boundaries must be a non-empty list of positive percentages"
            raise RouvyValidationError(msg)
        if any(b <= a for a, b in itertools.pairwise(values)):
            msg = f"Zone boundaries must be strictly increasing, got {list(values)}"
            raise RouvyValidationError(msg)
        return values

    @staticmethod
    def _slug(value: str) -> str:
        """Validate an identifier used in a request."""
        if not _SLUG_PATTERN.fullmatch(value):
            msg = f"Invalid identifier {value!r}; expected letters, digits, '-' or '_'"
            raise RouvyValidationError(msg)
        return value
