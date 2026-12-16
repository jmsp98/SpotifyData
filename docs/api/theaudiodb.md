# TheAudioDB

Status: probed on 16 December 2026 (one artist search, one album search, one
image download). **Planned image source (artists and albums).**

- **Docs:** <https://www.theaudiodb.com/free_music_api>
- **Terms:** <https://www.theaudiodb.com/docs_terms_of_use.php> (last updated
  1 July 2025)
- **Base (v1):** `https://www.theaudiodb.com/api/v1/json/<key>/`
- **Free key:** `123`. (The key `2` returned 404.) v2 is premium only and sends
  the key in an `X-API-KEY` header.

## Rate limit

- Free: 30 requests per minute. A 429 means wait another minute.
- Premium: 100 per minute (about $8 per month). Business: 120 per minute.
- No rate-limit headers are documented. Pace at one request per 3 s.

## Endpoints used (v1, free)

| Purpose | Request |
|---|---|
| Artist by name | `search.php?s=<artist>` (one result) |
| Album by artist and name | `searchalbum.php?s=<artist>&a=<album>` |
| Artist by MusicBrainz ID | `artist-mb.php?i=<mbid>` |
| Album by MusicBrainz release group | `album-mb.php?i=<mbid>` |

## What came back

- **Artist:** `idArtist`, `strArtist`, `strLabel`, `intFormedYear`,
  `intBornYear`, `intPopularity`, `intFollowers`, `strStyle`, `strGenre`,
  `strMood`, `strCountry`, `strBiography`, `strWebsite`, `strMusicBrainzID`,
  `strArtistThumb`, `strArtistLogo`, `strArtistFanart` (to 4), `strArtistBanner`.
  `strGenre` and `strStyle` are single broad values ("Electronic"). Discogs is
  better for genres.
- **Album:** `strAlbum`, `intYearReleased`, `strLabel`, `strMusicBrainzID`,
  `strAlbumThumb`. No genre or style for the tested album.
- **Images:** direct URLs on `r2.theaudiodb.com`. Append `/medium` (500 px) or
  `/small` (250 px) to get a smaller copy. The tested thumbnail came back as
  360x360 JPEG, 31 KB.

## Terms (summary)

- Free API: look up data and artwork for development projects. **Cannot publish
  apps to an app store** unless a paid subscriber.
- Use the official endpoints only; do not scrape the website. Keep copyright
  notices.
- Most artwork is user-created: do not pass it off as your own, link back to
  TheAudioDB where appropriate. Trademarked logos must be used unmodified.
  `strCreativeCommons` on artist artwork shows whether an image is CC licensed.
- Paid use requires crediting TheAudioDB as the source.
- No stated caching limit. No reselling.

## Local handling

- Save images to `data/cache/audiodb/` only (gitignored). Do not commit them.
- Show attribution and a link to TheAudioDB wherever images appear.
- Coverage for obscure artists and albums is untested.
