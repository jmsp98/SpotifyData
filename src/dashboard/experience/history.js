/* History experience: all-time annual chart with clickable year bars, then for one year a monthly listening chart,
 * peak month, selected-month weekday summary and UTC day calendar, and one month's song and artist drilldown.
 *
 * Registers window.ListeningViews.history. The parent supplies html, profiles and change, and reads data-field,
 * data-focus, data-history-year and data-history-all. Clicks on year bars and the All time action are handled
 * here through a delegated node listener and call change({year, month: null}, focus).
 * html`` escapes every interpolated value; wrap trusted markup only with html.raw().
 */
(() => {
    const MONTHS = [
        'January', 'February', 'March', 'April', 'May', 'June',
        'July', 'August', 'September', 'October', 'November', 'December',
    ];
    const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    const DEFAULT_RULES = {minPlaySeconds: 30, maxPlayMinutes: 60};
    const ALL_TIME = 'all';
    const YEAR_FOCUS = 'history-year';

    const monthName = (month) => MONTHS[month - 1] || '';
    const shortName = (month) => monthName(month).slice(0, 3);
    const weekdayName = (index) => WEEKDAYS[index] || '';
    const shortWeekday = (index) => weekdayName(index).slice(0, 3);
    const minutesText = (value) => `${Number(value || 0).toLocaleString('en-GB', {minimumFractionDigits: 2, maximumFractionDigits: 2})} minutes`;
    const playsText = (value) => `${Number(value || 0).toLocaleString('en-GB')} ${Number(value) === 1 ? 'play' : 'plays'}`;
    const heightPercent = (value, max) => (max > 0 ? Math.round((value / max) * 100) : 0);
    const dayOfWeekText = (isoDate) => {
        const [year, month, day] = isoDate.split('-').map(Number);
        const index = (new Date(Date.UTC(year, month - 1, day)).getUTCDay() + 6) % 7;
        return weekdayName(index);
    };
    const selectedMonthKey = (result) => {
        if (result.selectedMonth) return result.selectedMonth;
        if (!result.month) return undefined;
        return `${String(result.year)}-${String(result.month).padStart(2, '0')}`;
    };

    const joined = (html, items) => html.raw(items.join(''));

    const yearOptions = (html, result) => {
        const allTime = Boolean(result.allTime);
        const all = html`<option value="${ALL_TIME}" ${allTime ? 'selected' : ''}>All time</option>`;
        const years = result.years.map(
            (year) => html`<option value="${String(year)}" ${!allTime && year === result.year ? 'selected' : ''}>${String(year)}</option>`,
        );
        if (result.year && !result.years.includes(result.year)) {
            years.push(html`<option value="${result.year}" data-scoped-only selected>${result.year}</option>`);
        }
        return joined(html, [all, ...years]);
    };

    const monthOptions = (html, selected) => joined(html, MONTHS.map(
        (name, index) => html`<option value="${String(index + 1)}" ${index + 1 === selected ? 'selected' : ''}>${name}</option>`,
    ));

    const monthBars = (html, result) => {
        const max = Math.max(0, ...result.months.map((entry) => entry.minutes));
        const bars = result.months.map((entry) => {
            const label = `${monthName(entry.month)} ${result.year}: ${minutesText(entry.minutes)}, ${playsText(entry.plays)}`;
            const current = entry.month === result.month;
            const peak = entry.month === result.peakMonth;
            return html`<button type="button" class="month-bar${current ? ' is-selected' : ''}${peak ? ' is-peak' : ''}"
                    data-year="${String(result.year)}" data-month="${String(entry.month)}"
                    data-focus="month:${String(result.year)}:${String(entry.month)}"
                    aria-pressed="${current ? 'true' : 'false'}" aria-label="${label}">
                <span class="bar" aria-hidden="true" style="height: ${String(heightPercent(entry.minutes, max))}%"></span>
                <span class="label month-bar-label" aria-hidden="true">${shortName(entry.month)}</span>
            </button>`;
        });
        return joined(html, bars);
    };

    const annualBars = (html, result) => {
        const max = Math.max(0, ...result.annual.map((entry) => entry.minutes));
        const bars = result.annual.map((entry) => {
            const year = String(entry.year);
            const label = `${year}: ${minutesText(entry.minutes)}, ${playsText(entry.plays)}${entry.busiest ? ', busiest year' : ''}`;
            return html`<button type="button" class="month-bar year-bar${entry.busiest ? ' is-peak' : ''}"
                    data-history-year="${year}" data-focus="year:${year}"
                    ${html.raw(entry.plays ? '' : 'disabled')} aria-label="${label}">
                <span class="bar" aria-hidden="true" style="height: ${String(heightPercent(entry.minutes, max))}%"></span>
                <span class="label month-bar-label" aria-hidden="true">${year}</span>
            </button>`;
        });
        return joined(html, bars);
    };

    const chartNote = (html, result) => {
        const rules = result.rules || DEFAULT_RULES;
        const minPlay = `${String(rules.minPlaySeconds)} seconds`;
        const maxPlay = `${String(rules.maxPlayMinutes)} minutes`;
        const basis = result.allTime ? 'the UTC year each play ended' : 'the UTC month each play ended';
        return html`<p class="muted chart-note">Each bar counts only qualifying plays of at least ${minPlay} and at most ${maxPlay}, by ${basis}. Longer plays are excluded.</p>`;
    };

    const busiestSummary = (html, result) => {
        if (!result.busiestYear) {
            return html`<p class="muted">No qualifying plays were recorded in any year.</p>`;
        }
        const entry = result.annual.find((item) => item.year === result.busiestYear);
        const label = String(result.busiestYear);
        return html`<p class="muted busiest-note"><button type="button" class="peak-summary year-peak-summary"
                data-history-year="${label}" data-focus="busiest:${label}"
                aria-label="Show ${label}">Busiest year: ${label}, ${minutesText(entry ? entry.minutes : 0)}.</button></p>`;
    };

    const peakSummary = (html, result) => {
        if (!result.peakMonth) {
            return html`<p class="muted">No qualifying plays were recorded in ${String(result.year)}.</p>`;
        }
        const peak = result.months[result.peakMonth - 1];
        const label = `${monthName(result.peakMonth)} ${String(result.year)}`;
        return html`<p class="muted"><button type="button" class="peak-summary"
                data-year="${String(result.year)}" data-month="${String(result.peakMonth)}"
                data-focus="peak:${String(result.year)}"
                aria-label="Show ${label}">Peak month: ${label}, ${minutesText(peak.minutes)}.</button></p>`;
    };

    const weekdaySummary = (html, result) => {
        const month = `${monthName(result.month)} ${result.year}`;
        const items = result.weekdays.map((entry) => html`<li class="weekday-item">
                <span class="weekday-name">${shortWeekday(entry.weekday)}</span>
                <span>${minutesText(entry.minutes)}</span>
                <span>${playsText(entry.plays)}</span>
            </li>`);
        return html`<section class="weekday-summary-block" aria-labelledby="history-weekday-title">
            <h3 id="history-weekday-title">Weekdays in ${month}</h3>
            <ul class="weekday-summary">${joined(html, items)}</ul>
        </section>`;
    };

    const dayCalendar = (html, result) => {
        const month = `${monthName(result.month)} ${result.year}`;
        const rows = result.days.map((entry) => {
            const day = Number(entry.date.slice(8, 10));
            return html`<li class="day-row" data-year="${String(result.year)}" data-month="${String(result.month)}" data-day="${String(day)}">
                <span class="day-number">${String(day)}</span>
                <span class="day-name">${dayOfWeekText(entry.date)}</span>
                <span>${minutesText(entry.minutes)}</span>
                <span>${playsText(entry.plays)}</span>
            </li>`;
        });
        return html`<section class="day-calendar-block" aria-labelledby="history-calendar-title">
            <h3 id="history-calendar-title">UTC calendar for ${month}</h3>
            <ol class="day-calendar">${joined(html, rows)}</ol>
        </section>`;
    };

    const drilldown = (html, profiles, result) => {
        const month = result.month ? `${monthName(result.month)} ${result.year}` : 'this year';
        const origin = {year: result.year, month: selectedMonthKey(result)};
        if (!result.month) {
            return html`<p class="muted">Choose a month to see its top songs and artists.</p>`;
        }
        if (!result.songs.length && !result.artists.length) {
            return html`<p class="muted">No qualifying plays in ${month}.</p>`;
        }
        return html`<div class="drilldown">
            <section class="panel" aria-labelledby="history-songs-title">
                <h3 id="history-songs-title">Top songs in ${month}</h3>
                ${profiles(result.songs, 'history-songs', '', origin)}
            </section>
            <section class="panel" aria-labelledby="history-artists-title">
                <h3 id="history-artists-title">Top artists in ${month}</h3>
                ${profiles(result.artists, 'history-artists', '', origin)}
            </section>
        </div>`;
    };

    const allTimeAction = (html) => html.raw(html`<button type="button" class="peak-summary history-all-time"
            data-history-all data-focus="all-time">All time</button>`);

    const controls = (html, result) => {
        const allTime = Boolean(result.allTime);
        const monthControl = allTime ? '' : html.raw(html`<label>Month
            <select name="month" aria-label="Month" data-field="month" data-focus="history-month">${!result.month ? html.raw('<option value="" disabled selected>Choose a month</option>') : ''}${monthOptions(html, result.month)}</select>
        </label>`);
        return html`<div class="history-controls">
            <label>Year
                <select name="year" aria-label="Year" data-field="year" data-focus="${YEAR_FOCUS}">${yearOptions(html, result)}</select>
            </label>
            ${monthControl}
            ${allTime ? '' : allTimeAction(html)}
        </div>`;
    };

    const filterBanner = (html, state) => {
        if (!state.label) return '';
        const parent = state.genre ? html` <span class="history-filter-parent">(${String(state.genre)})</span>` : '';
        return html`<div class="history-filter">
            <p role="status">Filtered by ${String(state.label)}${html.raw(parent)}</p>
            <button type="button" class="peak-summary history-return" data-history-return>Back to Taste</button>
            <button type="button" class="peak-summary history-clear" data-history-clear>Clear filter</button>
        </div>`;
    };

    const emptyView = (html, result, state) => html`<section class="panel history-view">
        <p class="eyebrow">History</p>
        ${html.raw(filterBanner(html, state))}
        ${html.raw(controls(html, result))}
        <p class="muted">No qualifying listening has been imported yet${state.label ? ' for this filter' : ''}.</p>
    </section>`;

    const allTimeView = (html, result, state) => html`<section class="panel history-view history-all-time-view">
        <p class="eyebrow">History</p>
        ${html.raw(filterBanner(html, state))}
        ${html.raw(controls(html, result))}
        ${html.raw(busiestSummary(html, result))}
        <div class="chart month-bars annual-bars" style="--years:${result.annual.length}" role="group" aria-label="Listening by year, all time">
            ${annualBars(html, result)}
        </div>
        ${html.raw(chartNote(html, result))}
    </section>`;

    const yearView = (html, profiles, result, state) => {
        const hasMonth = Boolean(result.month);
        return html`<section class="panel history-view">
            <p class="eyebrow">History</p>
            ${html.raw(filterBanner(html, state))}
            ${html.raw(controls(html, result))}
            ${html.raw(peakSummary(html, result))}
            <div class="chart month-bars" role="group" aria-label="Monthly listening in ${String(result.year)}">
                ${monthBars(html, result)}
            </div>
            ${html.raw(chartNote(html, result))}
            ${html.raw(drilldown(html, profiles, result))}
            ${hasMonth ? html.raw(html`<details class="rhythm"><summary>Weekday and calendar detail</summary>
                ${html.raw(weekdaySummary(html, result))}${html.raw(dayCalendar(html, result))}</details>`) : ''}
        </section>`;
    };

    const render = (html, profiles, result, state) => {
        if (!result.years.length && !result.year) return emptyView(html, result, state);
        return result.allTime ? allTimeView(html, result, state) : yearView(html, profiles, result, state);
    };

    const attachYearClicks = (node, change) => {
        node.onclick = (event) => {
            if (!(event.target instanceof Element)) return;
            const target = event.target.closest('[data-history-year],[data-history-all]');
            if (!target || !node.contains(target) || typeof change !== 'function') return;
            const year = target.hasAttribute('data-history-all')
                ? ALL_TIME
                : target.getAttribute('data-history-year');
            change({year: String(year), month: null}, YEAR_FOCUS);
        };
    };

    window.ListeningViews = window.ListeningViews || {};
    window.ListeningViews.history = async ({api, state, node, html, profiles, change}) => {
        try {
            const year = state.year || ALL_TIME;
            const params = year === ALL_TIME ? {year} : {year, month: state.month};
            if (state.label) {
                params.labelType = state.labelType;
                params.label = state.label;
                params.genre = state.genre;
            }
            const result = await api('history', params);
            node.innerHTML = render(html, profiles, result, state);
            attachYearClicks(node, change);
        } catch (error) {
            node.innerHTML = html`<section class="panel"><p class="muted" role="alert">${error.message || 'History could not be loaded.'}</p></section>`;
        }
    };
})();
