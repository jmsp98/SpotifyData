/* History experience: monthly listening chart, peak month, selected-month weekday summary and UTC day calendar,
 * and one month's song and artist drilldown.
 *
 * Registers window.ListeningViews.history. The parent supplies html, profiles and change,
 * handles delegated events, and reads data-field, data-year, data-month and data-focus.
 * html`` escapes every interpolated value; wrap trusted markup only with html.raw().
 */
(() => {
    const MONTHS = [
        'January', 'February', 'March', 'April', 'May', 'June',
        'July', 'August', 'September', 'October', 'November', 'December',
    ];
    const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    const DEFAULT_RULES = {minPlaySeconds: 30, maxPlayMinutes: 60};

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

    const joined = (html, items) => html.raw(items.join(''));

    const yearOptions = (html, years, selected) => joined(html, years.map(
        (year) => html`<option value="${String(year)}" ${year === selected ? 'selected' : ''}>${String(year)}</option>`,
    ));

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

    const chartNote = (html, result) => {
        const rules = result.rules || DEFAULT_RULES;
        const minPlay = `${String(rules.minPlaySeconds)} seconds`;
        const maxPlay = `${String(rules.maxPlayMinutes)} minutes`;
        return html`<p class="muted chart-note">Each bar counts only qualifying plays of at least ${minPlay} and at most ${maxPlay}, by the UTC month each play ended. Longer plays are excluded.</p>`;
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
        if (!result.month) {
            return html`<p class="muted">Choose a month to see its top songs and artists.</p>`;
        }
        if (!result.songs.length && !result.artists.length) {
            return html`<p class="muted">No qualifying plays in ${month}.</p>`;
        }
        return html`<div class="drilldown">
            <section class="panel" aria-labelledby="history-songs-title">
                <h3 id="history-songs-title">Top songs in ${month}</h3>
                ${profiles(result.songs, 'history-songs', result.year)}
            </section>
            <section class="panel" aria-labelledby="history-artists-title">
                <h3 id="history-artists-title">Top artists in ${month}</h3>
                ${profiles(result.artists, 'history-artists', result.year)}
            </section>
        </div>`;
    };

    const controls = (html, result) => html`<div class="history-controls">
        <label>Year
            <select name="year" aria-label="Year" data-field="year" data-focus="history-year">${yearOptions(html, result.years, result.year)}</select>
        </label>
        <label>Month
            <select name="month" aria-label="Month" data-field="month" data-focus="history-month">${monthOptions(html, result.month)}</select>
        </label>
    </div>`;

    const emptyView = (html) => html`<section class="panel">
        <p class="eyebrow">History</p>
        <p class="muted">No qualifying listening has been imported yet.</p>
    </section>`;

    const render = (html, profiles, result) => {
        if (!result.years.length) return emptyView(html);
        const hasMonth = Boolean(result.month);
        return html`<section class="panel history-view">
            <p class="eyebrow">History</p>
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

    window.ListeningViews = window.ListeningViews || {};
    window.ListeningViews.history = async ({api, state, node, html, profiles}) => {
        try {
            const result = await api('history', {year: state.year, month: state.month});
            node.innerHTML = render(html, profiles, result);
        } catch (error) {
            node.innerHTML = html`<section class="panel"><p class="muted" role="alert">${error.message || 'History could not be loaded.'}</p></section>`;
        }
    };
})();
