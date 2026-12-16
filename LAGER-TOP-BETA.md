# Lager-top beta 1

Overlay these files on Jonesnetwork v0.6.6 (commit 7d15bd5972fa817d670daa54e56c463136325ba7). Use a development branch. Do not install as a second integration with the same domain. Back up before installing.

The captured app access token has a DIFFERENT Cognito client ID from the existing integration. Existing token compatibility is unknown. The beta uses only existing credentials, generates its own app identifiers, and never copies captured secrets. The diagnostic sensor Lager-top API status reports ready, http_401, http_403, authentication_failed, connection_failed, missing_device_id or unexpected_response. If not ready, legacy monitoring continues and mode controls are unavailable. No legacy mode-write fallback.

When ready, existing mode options standard/boost/eco/standby map to Cooling/Boost/PowerSaving/Standby. The old cooling alias is removed. Mode writes use the captured endpoint and check a subsequent GET. Immediate verification may fail if the appliance is slow; refresh before retrying. Temperature and other existing controls remain legacy; scheduler and temperature migration are deferred. The beta does not change authentication flow.

Test: restart HA, locate diagnostic sensor, confirm ready, compare official app mode with HA after refresh, then test one mode at a time. Restore normal cooling after testing. If authentication fails, report only the diagnostic state, not tokens. Roll back to v0.6.6 if needed.

Validation: Python syntax and JSON parsing only; no live API or HA runtime tests.
