# Identity evidence foundation

For standalone inspection of supplied evidence alongside explicit local decisions,
see `docs/identity-review.md`. It does not wire these foundations into the app.
For a separate synthetic-only, non-authorising snapshot assessment, see
`docs/identity-assessment.md`.

Status: partial, isolated foundation for #57 and #58, not completion of either
issue. `src/pipeline/identity_evidence.py` compares caller-supplied recording or
artist candidates in memory. `retrieve_artists` and `retrieve_recordings` filter a
finite caller-supplied pool; they do not search catalogues, modify app data or
attribution, transfer classifications, persist links or alter the dashboard.
The standalone `IdentityReviewer.inspect` calls the comparison functions on all
supplied candidates, but does not call retrieval. Neither foundation is wired into
the dashboard or the existing listening pipeline.

Artist `names` and explicitly supplied `aliases` are retrieval keys; recording
`titles` and explicitly supplied `title_variants` are retrieval keys. Shared exact
namespaced identifiers also retrieve candidates. Text keys use the normalisation
described below. All matches remain unresolved, including namesakes, group members,
covers and different versions. Original names and titles, aliases and variants are
compared in separate evidence fields, so a matching alternate key does not hide a
different original title or name. Neither aliases nor title variants are inferred
or verified. A caller can supply a base title for a live or remixed title, but this
does not establish that the recordings are equivalent. Multiple candidates and
conflicting versions remain visible. Recording credits, including collaborations,
are compared as supplied, not parsed, and never retrieve a recording on their own.
Missing keys or no matches say nothing about catalogue completeness. Explicitly
compare candidates separately when they share no supplied key.

Prototype consumer shape change: artist comparison evidence now includes
`name_keys`, comparing `names + aliases` on each side; recording evidence includes
`title_keys`, comparing `titles + title_variants` on each side. These entries appear
in both direct comparison and retrieval reports, including when a candidate was
supplied directly or retrieved by identifier alone. Their `left` and `right` tuples
contain raw combined values; `shared`, `left_only`, `right_only` and `relation`
use the normal comparison rules below. The original candidate fields retain the
provenance of each value. The combined entry does not indicate which field supplied
a key, prove a match, or say which retrieval mechanism was responsible. A `same` or
`overlap` key relation is only textual evidence and leaves namesakes and conflicting
versions unresolved. Consumers should select evidence by `field`, not tuple position,
and handle these additional fields and `unknown` or `different` relations.

Candidate multi-value fields require tuples, not bare strings or lists; each text
element must be a string and each identifier must be an `Identifier` with string,
non-blank namespace and value. Candidate sources must be strings and artist kind
must be a string or `None`. Empty tuples and blank descriptive strings are allowed
and treated as missing when compared. Comparison functions also require a query
of the appropriate candidate type and a tuple of candidates of that same type.
Invalid types raise `TypeError` identifying the field or element index; this
validates shape, not the truth, provenance or completeness of the observations.

Each result retains the supplied query, candidate, source references, search
scope and per-field values. Scope must be non-blank, but the caller's description
is not verified. Names and descriptive fields are compared after whitespace
normalisation, case-folding and Unicode NFC normalisation; raw values remain in
the result. This is only textual comparison, not identity resolution. Identifier
values and namespaces are opaque Python strings compared code point by code point,
with no whitespace, case, Unicode or provider-specific normalisation. The module
does not receive bytes and cannot determine whether original encodings were
byte-identical. Equivalent identifiers in different textual forms may appear to
disagree; identical identifiers may still be inaccurate or insufficient.

The reported `same`, `overlap` and `different` describe supplied values, not
identity verdicts or proof of incompatibility. When both sides have values,
`shared`, `left_only` and `right_only` expose normalised set intersections and
differences, including extras hidden by an `overlap` summary. These differences
are potential evidence to review, not assertions that entities differ. Missing
values are `unknown`, including missing version, credit or identifier data; set
details are empty in that case, not evidence that a known value is absent.
Versions are free text, not a controlled vocabulary: `live remix` and `live`
are not parsed or recognised as related, and different strings need not mean
incompatible versions. No version or artist is inferred by parsing a title or
credit. Even matching identifiers cannot suppress conflicting fields. Every
candidate remains unresolved, including an exact name or identifier match. An
empty candidate list only means the caller supplied none; it does not prove a
source was searched exhaustively or that an entity is absent.

Namesakes, aliases, group membership and collaborations require independent
evidence and review. This foundation does not create user-confirmed or rejected
links, nor a durable, reversible store across refreshes. Those behaviours,
catalogue retrieval, integration, privacy safeguards for personal evidence,
calibration and validation remain future work. Results may contain private
candidate names or identifiers if callers supply them; keep such data local and
do not log or publish it. The new tests use synthetic, in-memory examples only.
