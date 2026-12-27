(() => {
    'use strict';
    const kinds = {artist: 'Artists', song: 'Songs', album: 'Albums'};
    const options = (html, items, selected) => html.raw(items.map(([value, name]) =>
        html`<option value="${value}" ${html.raw(String(value) === String(selected ?? '') ? 'selected' : '')}>${name}</option>`).join(''));
    const date = value => value ? new Intl.DateTimeFormat('en-GB', {dateStyle: 'long', timeZone: 'UTC'}).format(new Date(value)) : 'Not observed';
    const month = value => new Intl.DateTimeFormat('en-GB', {month: 'long', year: 'numeric', timeZone: 'UTC'}).format(new Date(value + '-01'));

    window.ListeningViews = window.ListeningViews || {};
    window.ListeningViews.library = async ({api, state, node, html, profiles, change}) => {
        const result = await api('library', state);
        const artist = state.kind === 'artist';
        const open = state.filtersOpen;
        const searching = [state.query, state.first_year, state.minimum_songs, state.label].some(Boolean);
        node.innerHTML = html`<section class="panel browse">
            <div class="switch" role="group" aria-label="Browse by">${html.raw(Object.entries(kinds).map(([kind, label]) =>
                html`<button type="button" data-kind="${kind}" data-focus="kind-${kind}" aria-pressed="${state.kind === kind}">${label}</button>`).join(''))}</div>
            <div class="control-row">
                <label class="search-field">Search ${kinds[state.kind].toLowerCase()}<input type="search" data-field="query" data-focus="library-query" value="${state.query}" placeholder="Start typing a name" autocomplete="off"></label>
                <label>Listening year<select data-field="year" data-focus="library-year">${options(html, [['', 'All years'], ...result.years.map(year => [year, year])], state.year)}</select></label>
                <label>Rank by<select data-field="measure" data-focus="library-measure">${options(html, [['time', 'Minutes'], ['plays', 'Plays']], state.measure || 'time')}</select></label>
            </div>
            <details class="filters" ${html.raw(open ? 'open' : '')}>
                <summary>Filters${state.first_year || state.minimum_songs || state.label ? ' · Active' : ''}</summary>
                <div class="control-row">
                    <label>First heard year<select data-field="first_year" data-focus="library-first">${options(html, [['', 'Any year'], ...result.firstYears.map(year => [year, year])], state.first_year)}</select></label>
                    ${html.raw(artist || state.kind === 'album' ? html`<label>Minimum distinct songs<input type="number" min="1" step="1" data-field="minimum_songs" data-focus="library-minimum" value="${state.minimum_songs}"></label>` : '')}
                    <label>Genre or style<select data-field="label" data-focus="library-label" ${html.raw(result.labels.length ? '' : 'disabled')}>${options(html, [['', 'Any label'], ...result.labels.map(label => [label, label])], state.label)}</select></label>
                </div>
                <p class="muted">First heard is the earliest observation in the loaded history, not just the selected year. ${result.labels.length ? 'Labels come from local classification.' : 'No genre or style labels are available for this period.'}</p>
                <button type="button" class="quiet" data-clear data-focus="library-clear">Clear filters</button>
            </details>
            <h2>${searching ? 'Matching ' + kinds[state.kind].toLowerCase() : 'Top ' + kinds[state.kind].toLowerCase()} <span class="count">${result.rows.length}</span></h2>
            ${result.rows.length ? profiles(result.rows, 'library', state.year) : html.raw('<p class="muted" role="status">No matches. Try a different name, clear a filter, or look across all years.</p>')}
        </section>`;
        const filters = () => node.querySelector('details').open;
        let debounce;
        node.addEventListener('input', ({target}) => {
            if (target.dataset.field !== 'query') return;
            clearTimeout(debounce);
            debounce = setTimeout(() => {
                if (!node.isConnected || node.closest('[hidden]')) return;
                const focused = document.activeElement === target;
                const caret = target.selectionStart;
                change({query: target.value, filtersOpen: filters()}, focused ? target.dataset.focus : null, caret);
            }, 220);
        });
        node.addEventListener('change', ({target}) => {
            const field = target.dataset.field;
            if (!field || field === 'query' || !target.validity.valid) return;
            clearTimeout(debounce);
            change({[field]: target.value, query: node.querySelector('[data-field="query"]').value,
                filtersOpen: filters(), ...(field === 'year' ? {label: ''} : {})}, target.dataset.focus);
        });
        node.addEventListener('click', event => {
            const button = event.target.closest('[data-kind], [data-clear]');
            if (!button) return;
            clearTimeout(debounce);
            change({...(button.dataset.kind ? {kind: button.dataset.kind} : {}), query: node.querySelector('[data-field="query"]').value,
                first_year: '', minimum_songs: '', label: '', filtersOpen: filters()}, button.dataset.focus);
        });
    };

    function evidencePanel(html, evidence, origin) {
        if (!evidence) return '';
        const statuses = {
            tagged: 'Matched to a local Discogs master',
            ambiguous: 'Multiple local master matches; tags may come from different candidates',
            'no-tags': 'Matched, but no genre or style tags were available',
            'no-match': 'No matching master in the local Discogs lookup',
            unavailable: 'Local match status unavailable',
        };
        const tasteLabel = [origin?.genre, origin?.style].filter(Boolean).join(' / ');
        const matchingTags = item => tasteLabel && item.genres.includes(origin.genre) &&
            (!origin.style || item.styles.includes(origin.style));
        return html`<details class="panel"><summary>Why is this here?</summary>
            <p class="muted">Taste uses tags from the albums in your listening history, not verified tags for individual recordings.</p>
            ${tasteLabel ? html.raw(html`<p>You came from ${tasteLabel}. This panel shows albums heard in the profile's period, not just at the selected hour or on the selected days.</p>`) : ''}
            ${evidence.albums.length ? html.raw(evidence.albums.map(item => html`<section class="evidence-album">
                <h3>${item.album} <small class="muted">${item.artist}</small></h3>
                <p>${statuses[item.status]}</p>
                ${matchingTags(item) ? html.raw('<p class="origin-marker">Carries the tags selected in Taste</p>') : ''}
                <dl><dt>Genres</dt><dd>${item.genres.join(', ') || 'No genre tags'}</dd>
                    <dt>Styles</dt><dd>${item.styles.join(', ') || 'No style tags'}</dd>
                    <dt>Discogs master year</dt><dd>${item.masterYear ?? 'Unknown'} (not an original recording date)</dd></dl>
            </section>`).join('')) : html.raw('<p>No album evidence is available for this period.</p>')}
            ${evidence.omittedAlbums ? `Showing the first ${evidence.albums.length} albums; ${evidence.omittedAlbums} more not shown.` : ''}
        </details>`;
    }

    window.ListeningViews.profile = ({result: r, year, origin, html, profiles, format}) => {
        const releaseEra = era => {
            if (era?.status === 'known') return `${era.year} · ${era.decade}`;
            if (era?.status === 'conflicting') return 'Conflicting years on Discogs';
            return 'Unknown';
        };
        const title = r.track || r.album || r.artist;
        const stats = [
            ['Minutes', format(r.minutes)], ['Plays', format(r.plays)], ['First observed', date(r.firstHeard)], ['Last observed', date(r.lastHeard)],
            ['Longest gap between observed dates', r.longestGapDays == null ? 'Not enough dates' : `${format(r.longestGapDays)} days`],
            ['Peak listening hour (UTC)', r.peakHour == null ? 'No plays' : `${String(r.peakHour).padStart(2, '0')}:00`],
            ['Most-played day (UTC)', r.peakDay ? `${date(r.peakDay)} · ${format(r.peakDayPlays)} plays` : 'No plays'],
            ...(r.kind === 'album' ? [['Discogs master year', releaseEra(r.releaseEra)]] : []),
        ];
        const list = (title, items, group) => items?.length ? html`<section class="panel"><h2>${title}</h2>${profiles(items.slice(0, 10), group, year)}</section>` : '';
        const max = Math.max(1, ...r.months.map(entry => entry.minutes));
        const originLabel = origin?.month ? month(origin.month) : origin?.year;
        const fromOrigin = entry => origin?.month ? entry.month === origin.month : origin?.year && entry.month.startsWith(origin.year + '-');
        return html`<button class="back" type="button" data-back>&larr; Back to where you were</button>
            <header class="panel profile-header"><p class="eyebrow">${r.kind} profile · ${year || 'All loaded history'}</p>
                <h1 tabindex="-1">${title}</h1>${r.kind === 'artist' ? '' : html.raw(html`<p class="muted">${r.artist}</p>`)}
                ${originLabel ? html.raw(html`<p>From ${originLabel} in History. <button type="button" data-profile-scope="${year ? '' : origin.year}">${year ? 'Show all loaded history' : `Only this year (${origin.year})`}</button></p>`) : ''}
                <dl class="stats">${html.raw(stats.map(([name, value]) => html`<div><dt>${name}</dt><dd>${value}</dd></div>`).join(''))}</dl>
                <p class="muted">Counts use qualifying plays. First and last observed dates include skips across all loaded history and describe observations only, not lifetime listening.</p>
            </header>
            ${html.raw(list('Top tracks', r.tracks, 'tracks'))}
            ${html.raw(list('Top albums', r.albums, 'albums'))}
            <section class="panel"><h2>Listening over time</h2>
                ${r.months.length ? html.raw(html`<ol class="profile-months" aria-label="Listening by month">${html.raw(r.months.map(entry => html`<li><span>${month(entry.month)}${fromOrigin(entry) ? html.raw('<small class="origin-marker"> From History</small>') : ''}</span><i aria-hidden="true" style="--length:${entry.minutes / max * 100}%"></i><span>${format(entry.minutes)} min · ${format(entry.plays)} plays</span></li>`).join(''))}</ol>`) : html.raw('<p class="muted">No qualifying plays in this period.</p>')}
            </section>
            ${html.raw(evidencePanel(html, r.evidence, origin))}
            ${html.raw(list('Tracks on the most-played day', r.peakDayTracks, 'peak-day'))}`;
    };
})();
