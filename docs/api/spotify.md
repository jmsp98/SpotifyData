# Spotify Web API (Personal tier)

Status: probed once on 15 December 2026 (field names only). Spotify data is
optional enrichment; the dashboard works from the user's export alone.

## Access

- **Tier:** Personal (formerly Development Mode). Owner needs Premium. Shared
  account-level quotas.
- **Auth:** Authorization Code with PKCE (no client secret). Needs a redirect
  URI registered on the app. Spotify rejects `localhost`; use
  `http://127.0.0.1:<port>/callback`.
- **Config:** `data/config/spotify_config.json` (client ID),
  `data/config/spotify_tokens.json` (tokens). Both gitignored. Never commit.
- **Docs:** <https://developer.spotify.com/personal/documentation/web-api>

## Tokens

| Token | Use | Lifetime |
|---|---|---|
| Access | Every request, `Authorization: Bearer ...` | 1 hour |
| Refresh | Obtain a new access token | 180 days from authorisation; refreshing does not extend it |

Handling:

- **401:** refresh once, retry once, then ask the user to sign in again.
- **`invalid_grant` on refresh:** delete stored tokens and re-authorise.
- **Network error, 429, 5xx on refresh:** keep tokens, try later.
- **`invalid_client`:** keep tokens, report a configuration problem.
- **Disconnect:** delete both tokens locally (this does not revoke them at
  Spotify; users revoke at spotify.com/account/apps).

## Rate limits

- Rate-limit 429: honour `Retry-After`, retry 3 to 5 times.
- Quota 429 (`reason: QUOTA_EXCEEDED`): stop, do not retry.
- Used 1.5 s between calls in the probe with no 429s (4 calls).

## What the probe returned (field names only)

- **Get Several Tracks:** `id`, `uri`, `name`, `duration_ms`, `explicit`,
  `external_ids.isrc`, `track_number`, `disc_number`, `available_markets`,
  `album` (with `images` in 3 sizes, `release_date`, `total_tracks`), `artists[]`
  (id, name, uri).
- **Get Several Artists:** `id`, `name`, `uri`, `images` (3 sizes),
  `external_urls.spotify`.
- **Get Several Albums:** `release_date` (+ precision), `label`, `total_tracks`,
  `album_type`, `images`, `copyrights`, `external_ids.upc`, full track list.
- **Get User's Top Items (artists):** same shape as an artist object.

## Not available (confirmed)

`genres`, `popularity` and `followers` on artists, tracks and albums. Removed in
the February 2026 changelog (genres is absent in practice). The old
Get Available Genre Seeds endpoint only lists seed names and is deprecated and
restricted.

## Policy constraints (effective 7 January 2027)

- Never use "Wrapped" or look-alikes, Spotify marks, or the Circular typeface.
- Never put API responses (track or artist metadata) into an AI tool.
  Documentation and API definitions are fine.
- Cache API metadata only temporarily; delete when stale or on disconnect;
  delete personal data within 5 days of disconnection.
- Show attribution and a link back to Spotify wherever API metadata or cover art
  appears.
- No derived listenership metrics or user profiles from Spotify Content (grey
  area for API enrichment; the user's own export is fine).
- No AI agents or assistants built on the Platform.

## Known gaps on `Jack/APIv2`

- `refresh_access_token` has no `invalid_grant` handling.
- `metadata_cache.py` pickles metadata with no TTL and no purge on disconnect.
