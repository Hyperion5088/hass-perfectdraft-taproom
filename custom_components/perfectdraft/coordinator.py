"""DataUpdateCoordinator for PerfectDraft."""
from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import PerfectDraftApiClient
from .beer_data import PerfectDraftBeerData
from .const import (
    CONF_MACHINE_ID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .exceptions import (
    AuthenticationError,
    PerfectDraftApiError,
    PerfectDraftConnectionError,
)

_LOGGER = logging.getLogger(__name__)


class PerfectDraftDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Single coordinator that polls the PerfectDraft API for all entities."""

    config_entry: ConfigEntry
    _shop_cache_task: asyncio.Task | None = None

    def __init__(
        self,
        hass: HomeAssistant,
        client: PerfectDraftApiClient,
        config_entry: ConfigEntry,
        beer_data: PerfectDraftBeerData,
    ) -> None:
        self._hass = hass
        self.client = client
        self.beer_data = beer_data
        interval = config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
            config_entry=config_entry,
        )

    def update_interval_from_options(self) -> None:
        """Re-read the polling interval from config entry options."""
        interval = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        self.update_interval = timedelta(seconds=interval)
        _LOGGER.debug("Polling interval updated to %s seconds", interval)

    async def _async_update_data(self) -> dict[str, Any]:
        machine_id = self.config_entry.data.get(CONF_MACHINE_ID)

        try:
            profile = await self.client.get_user_profile()
            if not machine_id:
                machines = profile.get("perfectdraftMachines", [])
                if not machines:
                    raise UpdateFailed(
                        "No PerfectDraft machine found on this account"
                    )
                machine_id = str(machines[0].get("id", ""))

            details = await self.client.get_machine_details(machine_id)
            try:
                active_keg = await self.client.get_machine_active_keg(machine_id)
            except (PerfectDraftApiError, PerfectDraftConnectionError) as err:
                _LOGGER.debug("Active keg metadata unavailable: %s", err)
                active_keg = {}
            current_product_id = _product_id_from_keg(active_keg.get("kegActive") or {})
            self._schedule_shop_cache_update(
                _favorite_product_ids(profile),
                current_product_id,
            )
        except AuthenticationError as err:
            raise ConfigEntryAuthFailed(
                "Authentication failed — please re-authenticate"
            ) from err
        except (PerfectDraftApiError, PerfectDraftConnectionError) as err:
            raise UpdateFailed(str(err)) from err

        # Optional modern API: failure must not break legacy monitoring.
        details["_lager_status"] = "missing_device_id"
        device_id = details.get("deviceId")
        if device_id:
            try:
                async with self.client.lager_lock:
                    modern = await self.client.get_lager_settings(str(device_id))
                current = modern.get("current")
                if isinstance(current, dict) and current.get("mode") in {"Cooling", "Boost", "PowerSaving", "Standby"}:
                    details["_lager_settings"] = modern
                    details["_lager_status"] = "ready"
                else:
                    details["_lager_status"] = "unexpected_response"
            except PerfectDraftApiError as err:
                details["_lager_status"] = f"http_{err.status}"
            except AuthenticationError:
                details["_lager_status"] = "authentication_failed"
            except PerfectDraftConnectionError:
                details["_lager_status"] = "connection_failed"
        details["_machine_id"] = machine_id
        details["_active_keg"] = active_keg.get("kegActive") or {}
        details["_profile"] = profile
        details["_beer_data"] = self.beer_data.snapshot()
        return details

    def _schedule_shop_cache_update(
        self,
        product_ids: list[str],
        current_product_id: str | None,
    ) -> None:
        """Refresh optional shop metadata without blocking HA setup/polling."""
        if self._shop_cache_task and not self._shop_cache_task.done():
            return

        async def _refresh_shop_cache() -> None:
            try:
                await self.beer_data.async_update_shop_cache(
                    product_ids,
                    current_product_id,
                )
            except Exception as err:
                _LOGGER.debug("Optional beer shop metadata unavailable: %s", err)

        self._shop_cache_task = self._hass.async_create_task(_refresh_shop_cache())


def _product_id_from_keg(active_keg: dict[str, Any]) -> str | None:
    """Extract product ID from active keg metadata."""
    keg = active_keg.get("keg")
    if not keg:
        return None
    return str(keg).rsplit("/", 1)[-1]


def _favorite_product_ids(profile: dict[str, Any]) -> list[str]:
    """Return favourite product IDs from profile payload."""
    ratings = profile.get("customerProductRatings") or []
    product_ids: list[str] = []
    for rating in ratings:
        if not isinstance(rating, dict):
            continue
        if rating.get("active") is False or rating.get("removedAt"):
            continue
        if rating.get("favourite") is not True:
            continue
        keg = rating.get("keg")
        if keg:
            product_ids.append(str(keg).rsplit("/", 1)[-1])
    return product_ids
