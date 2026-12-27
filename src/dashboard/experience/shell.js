(() => {
    'use strict';
    const root = document.querySelector('#root-view');
    const profile = document.querySelector('#profile-view');
    const states = {history: {}, taste: {}, library: {kind: 'artist'}};
    const headings = {
        history: ['Your listening history', 'Start with every year, then explore the months and music that stand out.'],
        taste: ['Explore your taste', 'Start with a genre, then find the styles and songs behind it.'],
        library: ['Find and revisit music', 'Search for something you remember, or start with your most-listened music.'],
    };
    const stack = [];
    const raw = Symbol('trusted markup');
    const escape = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[ch]));
    const html = (parts, ...values) => parts.reduce((text, part, index) => text + part + (index < values.length ? values[index]?.[raw] ?? escape(values[index]) : ''), '');
    html.raw = value => ({[raw]: String(value)});
    const format = value => Number(value).toLocaleString('en-GB', {maximumFractionDigits: 2});
    const identity = item => JSON.stringify([item.kind, item.artist, item.track ?? '', item.album ?? '']);
    let active;
    let generation = 0;
    let controller;
    let tasteReturn;
    let returnFocus;

    function profiles(rows, group = 'list', year, origin) {
        if (!rows.length) return html.raw('<p class="muted">Nothing to show for this selection.</p>');
        return html.raw(html`<ol class="profile-list">${html.raw(rows.map(row => html`<li><button type="button" class="profile-link"
            data-profile="${identity(row)}" data-profile-year="${year}"
            data-origin="${origin ? JSON.stringify(origin) : ''}" data-focus="${group}:${identity(row)}">
            <span class="row-name"><strong>${row.track || row.album || row.artist}</strong>${row.kind !== 'artist' ? html.raw(html`<small>${row.artist}${row.roles?.length ? ' · ' + row.roles.join(', ') : ''}</small>`) : ''}</span>
            <span class="row-value">${format(row.minutes)} min${row.plays == null ? '' : ` · ${format(row.plays)} plays`}${row.songs == null ? '' : ` · ${format(row.songs)} songs`}</span>
        </button></li>`).join(''))}</ol>`);
    }

    async function api(endpoint, params, signal) {
        const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value != null && value !== ''));
        const response = await fetch(`/api/${endpoint}?${query}`, {signal, cache: 'no-store'});
        const result = await response.json().catch(() => {
            throw Error('This view could not be loaded.');
        });
        if (!response.ok) throw Error(result.error || 'This view could not be loaded.');
        return result;
    }

    const focusKey = () => document.activeElement?.dataset.focus;
    function focusIn(node, key) {
        if (!key) return false;
        const target = node.querySelector(`[data-focus="${CSS.escape(key)}"]`);
        target?.focus({preventScroll: true});
        return document.activeElement === target;
    }

    function change(patch, key = focusKey(), caret) {
        Object.assign(states[active], patch);
        render(key, false, caret);
    }

    async function render(key, moveToHeading = false, caret, returnScroll) {
        const previousFocus = document.activeElement;
        const view = active;
        const stamp = ++generation;
        controller?.abort();
        controller = new AbortController();
        const signal = controller.signal;
        const node = document.createElement('div');
        const [title, subtitle] = headings[view];
        if (moveToHeading) {
            root.innerHTML = html`<header class="intro"><p class="eyebrow">${view}</p><h1 id="view-title" tabindex="-1">${title}</h1><p>${subtitle}</p></header>`;
            root.querySelector('h1').focus({preventScroll: true});
            window.scrollTo(0, 0);
        }
        root.setAttribute('aria-busy', 'true');
        try {
            await window.ListeningViews[view]({api: (name, params) => api(name, params, signal), state: {...states[view]}, node, html, profiles, change, format});
        } catch (error) {
            node.innerHTML = html`<p class="panel" role="alert">${error.message}</p>`;
        }
        if (stamp !== generation || active !== view) return;
        const search = root.querySelector('[data-focus="library-query"]');
        if (view === 'library' && search && search.value !== (states.library.query ?? '')) {
            root.setAttribute('aria-busy', 'false');
            return;
        }
        const restoreFocus = document.activeElement?.dataset.focus === key ||
            (previousFocus === document.activeElement && root.contains(previousFocus));
        root.querySelector('.intro + div')?.remove();
        root.append(node);
        root.setAttribute('aria-busy', 'false');
        if (!root.hidden && returnScroll != null) {
            focusIn(root, key);
            window.scrollTo(0, returnScroll);
        } else if (!root.hidden && restoreFocus) {
            if (!focusIn(root, key) && view === 'taste') {
                root.querySelector('#taste-title')?.focus();
            }
            if (caret != null && key === 'library-query') {
                root.querySelector('[data-focus="library-query"]')?.setSelectionRange(caret, caret);
            }
        }
    }

    function showView() {
        const hash = location.hash.slice(1);
        const view = Object.hasOwn(states, hash) ? hash : 'history';
        if (view === active && !stack.length) return;
        if (active === 'history' && view !== 'history' && tasteReturn) {
            states.history = tasteReturn.history;
            tasteReturn = undefined;
        }
        stack.length = 0;
        profile.hidden = true;
        profile.replaceChildren();
        root.hidden = false;
        active = view;
        document.querySelectorAll('[data-view]').forEach(link => {
            if (link.dataset.view === active) link.setAttribute('aria-current', 'page');
            else link.removeAttribute('aria-current');
        });
        const destination = view === 'taste' ? returnFocus : undefined;
        returnFocus = undefined;
        render(destination?.key, true, undefined, destination?.scroll);
    }

    async function openProfile(button) {
        const [kind, artist, track, album] = JSON.parse(button.dataset.profile);
        const entry = {
            key: button.dataset.focus, scroll: window.scrollY, view: document.createElement('div'),
            identity: {kind, artist, track, album},
            origin: button.dataset.origin ? JSON.parse(button.dataset.origin) : undefined,
        };
        stack.push(entry);
        root.hidden = true;
        profile.hidden = false;
        profile.replaceChildren(entry.view);
        entry.view.innerHTML = '<button type="button" class="back" data-back>Back</button><p role="status">Loading profile…</p>';
        entry.view.querySelector('button').focus();
        window.scrollTo(0, 0);
        await renderProfile(entry, button.dataset.profileYear);
    }

    async function renderProfile(entry, year, switching = false) {
        entry.view.setAttribute('aria-busy', 'true');
        try {
            const result = await api('profile', {...entry.identity, year});
            if (!stack.includes(entry)) return;
            entry.view.innerHTML = window.ListeningViews.profile({result, year, origin: entry.origin, html, profiles, format});
        } catch (error) {
            entry.view.innerHTML = html`<button type="button" class="back" data-back>Back</button><p class="panel" role="alert">${error.message}</p>`;
        } finally {
            entry.view.removeAttribute('aria-busy');
        }
        if (stack.at(-1) === entry) {
            const target = entry.view.querySelector(switching ? '[data-profile-scope]' : 'h1');
            (target || entry.view.querySelector('[data-back]'))?.focus({preventScroll: true});
        }
    }

    document.addEventListener('click', event => {
        const button = event.target.closest('button');
        if (!button) return;
        if (button.hasAttribute('data-back')) {
            const previous = stack.pop();
            if (!previous) return;
            const entry = stack.at(-1);
            profile.hidden = !entry;
            profile.replaceChildren(...(entry ? [entry.view] : []));
            root.hidden = Boolean(entry);
            focusIn(entry ? profile : root, previous.key);
            window.scrollTo(0, previous.scroll);
        } else if (button.hasAttribute('data-profile-scope')) {
            const entry = stack.at(-1);
            if (entry && !entry.view.hasAttribute('aria-busy')) renderProfile(entry, button.dataset.profileScope, true);
        } else if (button.dataset.profile) {
            openProfile(button);
        } else if (button.hasAttribute('data-history-scope') && active === 'taste') {
            tasteReturn = {key: button.dataset.focus, scroll: window.scrollY, history: {...states.history}};
            const {year, labelType, label, genre} = button.dataset;
            states.history = {year, month: null, labelType, label, genre};
            location.hash = 'history';
        } else if (button.hasAttribute('data-history-return') && active === 'history' && tasteReturn) {
            states.history = tasteReturn.history;
            returnFocus = tasteReturn;
            tasteReturn = undefined;
            location.hash = 'taste';
        } else if (button.hasAttribute('data-history-clear') && active === 'history') {
            tasteReturn = undefined;
            button.focus();
            // A Taste year may contain only short listens, outside normal History.
            const scopedOnly = root.querySelector('[data-scoped-only]:checked');
            change({labelType: null, label: null, genre: null, year: scopedOnly ? 'all' : states.history.year}, 'history-year');
        } else if (button.dataset.month && active === 'history') {
            change({year: button.dataset.year, month: button.dataset.month}, button.dataset.focus);
        }
    });

    root.addEventListener('change', event => {
        const control = event.target;
        const field = control.dataset.field;
        if (!field || active !== 'history') return;
        change(field === 'year' ? {year: control.value, month: null} : {[field]: control.value}, control.dataset.focus || 'history-' + field);
    });
    document.querySelector('.navigation').addEventListener('click', event => {
        if (event.target.closest('[data-view]')?.dataset.view === active && stack.length) showView();
    });
    window.addEventListener('hashchange', showView);
    showView();
})();
