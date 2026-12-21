# Album profile hand-off

Library and other dashboard tabs can open an album profile through the
browser-local `album-profile-handoff` memory store. The producer emits a new
event for each activation, for example:

```javascript
window.dash_clientside.set_props('album-profile-handoff', {data: {
    albumName: 'Example album',
    artistName: 'Example artist',
    event: crypto.randomUUID()
}});
```

`albumName` and `artistName` are the exact pipeline values, not display labels,
normalised strings or delimiter-concatenated keys. Both must identify an album
in the included imported records, including skip-only records. `event` is a
nonempty, fresh string for every activation, including repeats. Invalid or
unobserved pairs are ignored. Requests stay in the current browser session;
the receiver neither persists nor logs the identity.

The receiver opens Albums and selects the exact pair without changing the
shared period controls. Results use the current shared UTC period, including an
empty state when that pair has no records in the period. The source should
label its action accordingly. Navigation replaces the Albums panel, so its
previous search and expanded year table are not retained.

For keyboard hand-off, give the initiating button the class
`album-profile-handoff-button`. The receiver moves focus to the album profile
heading once the panel and matching profile are visible, if focus remains on
that button or on the document body. It does not steal focus if the user has
moved elsewhere. The source must not mutate the shared period as part of this
handoff. If a future Library view has its own independent period, it must make
the difference explicit; this contract does not transfer a separate period.
