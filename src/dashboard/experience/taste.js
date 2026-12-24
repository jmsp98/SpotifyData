/*
 * Taste view for the listening-experience dashboard.
 *
 * Registered as window.ListeningViews.taste. The host supplies:
 *   api(name, params)  -> Promise resolving to the backend result
 *   state              -> current taste fields (see buildParams)
 *   node               -> element to render into
 *   html               -> tagged template; html.raw(string) marks trusted markup
 *   profiles(rows, group, year) -> raw token of safe profile links for song rows
 *   change(patch)      -> asks the host to merge patch into state and re-render
 *
 * Backend contract used here:
 *   result.browse = { year, allMinutes, classifiedMinutes, genres, styles, songs }
 *     genres / styles: ranked [{ label, minutes, share }]
 *     songs: rows in the same shape as the existing hour songs
 *   result.profile.hours: 24 rows { labelMinutes, allMinutes, share } (optional)
 *   result.hour: { hour, labelMinutes, allMinutes, share, songs } for the selected hour
 *
 * Requests:
 *   overview      { year }
 *   genre detail  { year, labelType: "genres", label: "Rock" }
 *   style detail  { year, labelType: "styles", label: "Pop Rock", genre: "Rock" }
 *
 * Controls carry data-field names (tasteYear, tasteGenre, tasteStyle, tasteDays,
 * tasteHour) and stable data-focus values. Search filters the rendered list in
 * place, so typing does not re-render the view.
 */
(function () {
  "use strict";

  window.ListeningViews = window.ListeningViews || {};

  const SHORT_LIST = 8;
  const DAY_LABELS = { all: "All days", weekday: "Weekdays", weekend: "Weekends" };

  // Request parameters for the current selection. A style is only meaningful inside a genre.
  function buildParams(state) {
    const params = {};
    if (state.tasteYear) params.year = String(state.tasteYear);
    if (state.tasteGenre) {
      params.labelType = "genres";
      params.label = String(state.tasteGenre);
      if (state.tasteStyle) {
        params.labelType = "styles";
        params.label = String(state.tasteStyle);
        params.genre = String(state.tasteGenre);
      }
    }
    if (state.tasteDays && state.tasteDays !== "all") params.days = String(state.tasteDays);
    if (state.tasteHour !== undefined && state.tasteHour !== null && state.tasteHour !== "") {
      params.hour = String(state.tasteHour);
    }
    return params;
  }

  // Patch for one control change. Choosing or clearing a genre also clears its style and hour.
  function patchFor(field, value) {
    if (field === "tasteGenre") return { tasteGenre: value, tasteStyle: "", tasteHour: "" };
    if (field === "tasteStyle") return { tasteStyle: value, tasteHour: "" };
    if (field === "tasteYear") return { tasteYear: value, tasteHour: "" };
    return { [field]: value };
  }

  // Escapes every untrusted value (names, dates, labels, option text).
  function esc(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  const pad = (hour) => String(hour).padStart(2, "0");
  const minutes = (value) =>
    `${Number(value || 0).toLocaleString("en-GB", { maximumFractionDigits: 1 })} min`;
  const share = (value) =>
    value === null || value === undefined
      ? "No listening"
      : `${(value * 100).toLocaleString("en-GB", { maximumFractionDigits: 1 })}%`;

  function findRow(rows, label) {
    return (rows || []).find((row) => row.label === label) || null;
  }

  // Bar width as a percentage of the largest value in the list. Zero has no bar.
  const barLength = (value, max) =>
    max > 0 && value > 0 ? `${Math.min(100, (value / max) * 100).toFixed(1)}%` : "0%";
  const bar = (value, max) =>
    `<span class="taste-bar" aria-hidden="true"><span class="taste-bar-fill" style="--length: ${barLength(value, max)}"></span></span>`;

  // Ranked label list. Only the first few rows show until a search is typed.
  // Each row is a button with a horizontal bar; exact figures are visible text.
  function rankMarkup(rows, field, focusPrefix, selected, caption) {
    if (!rows.length) return `<p class="muted">Nothing labelled in this selection.</p>`;
    const maxShare = Math.max(0, ...rows.map((row) => row.share ?? 0));
    const items = rows
      .map((row, index) => {
        const isSelected = row.label === selected;
        const hidden = index >= SHORT_LIST ? " hidden" : "";
        return `<li class="taste-rank-row" data-name="${esc(String(row.label).toLowerCase())}" data-rank="${index}"${hidden}>
          <button type="button" class="taste-rank-item${isSelected ? " is-selected" : ""}" data-field="${field}" data-value="${esc(row.label)}" data-focus="${focusPrefix}-${esc(row.label)}" aria-pressed="${isSelected}">
            <span class="taste-rank-name">${esc(row.label)}</span>
            <span class="taste-rank-figures">
              <span><span class="taste-figure-label">Minutes</span> ${minutes(row.minutes)}</span>
              <span><span class="taste-figure-label">Share of all listening</span> ${share(row.share)}</span>
            </span>
            ${bar(row.share, maxShare)}
          </button>
        </li>`;
      })
      .join("");
    const total = rows.length;
    const shown = Math.min(total, SHORT_LIST);
    return `<div class="taste-search">
        <label><span>Search ${esc(caption)}</span>
          <input type="search" data-focus="taste-search" aria-describedby="taste-search-status" placeholder="Search all ${total} ${esc(caption)}">
        </label>
        <p id="taste-search-status" class="muted" role="status">Showing ${shown} of ${total}.</p>
      </div>
      <p class="muted taste-scale">Bars compare the ${esc(caption)} in this list.</p>
      <ol class="taste-rank" role="list">${items}</ol>`;
  }

  // Simple finding first, with separately labelled minutes and share.
  function findingMarkup(result, year) {
    const browse = result.browse;
    const { genre, style } = result.selection;
    if (!browse.allMinutes) return `<p class="taste-finding">No usable listening in this period.</p>`;
    if (style) {
      const row = findRow(browse.styles, style);
      if (!row) return `<p class="taste-finding">No listening for ${esc(style)} in ${esc(year)}.</p>`;
      return `<p class="taste-finding">${esc(style)} took ${share(row.share)} of your ${esc(year)} listening, ${minutes(row.minutes)}.</p>`;
    }
    if (genre) {
      const row = findRow(browse.genres, genre);
      if (!row) return `<p class="taste-finding">No listening for ${esc(genre)} in ${esc(year)}.</p>`;
      return `<p class="taste-finding">${esc(genre)} took ${share(row.share)} of your ${esc(year)} listening, ${minutes(row.minutes)}.</p>`;
    }
    const top = browse.genres[0];
    if (!top) return `<p class="taste-finding">None of your listening in ${esc(year)} has local Discogs genre tags.</p>`;
    return `<p class="taste-finding">${esc(top.label)} was your biggest genre in ${esc(year)}, with ${share(top.share)} of all listening.</p>`;
  }

  function yearMarkup(years, current) {
    const options = years
      .map((year) => `<option value="${esc(year)}"${String(year) === String(current) ? " selected" : ""}>${esc(year)}</option>`)
      .join("");
    return `<label class="taste-control"><span>Year</span>
      <select aria-label="Year" data-field="tasteYear" data-focus="taste-year">${options}</select></label>`;
  }

  // Breadcrumb for drilling back out of a genre or style.
  function trailMarkup(result) {
    const { genre, style } = result.selection;
    if (!genre) return "";
    const parts = [
      `<button type="button" class="back" data-field="tasteGenre" data-value="" data-focus="taste-back-genres">All genres</button>`,
    ];
    if (style) {
      parts.push(
        `<button type="button" class="back" data-field="tasteStyle" data-value="" data-focus="taste-back-genre">${esc(genre)}</button>`,
      );
      parts.push(`<span class="muted">${esc(style)}</span>`);
    } else {
      parts.push(`<span class="muted">${esc(genre)}</span>`);
    }
    return `<nav class="taste-trail" aria-label="Taste path">${parts.join(" / ")}</nav>`;
  }

  function genresSection(result) {
    return `<section class="panel taste-panel" aria-labelledby="taste-genres-title">
      <h3 id="taste-genres-title" class="eyebrow">Top genres</h3>
      ${rankMarkup(result.browse.genres, "tasteGenre", "taste-genre", null, "genres")}
    </section>`;
  }

  // Styles inside a genre. Co-occurrence is shown but not verified.
  function stylesSection(result) {
    const genre = result.selection.genre;
    return `<section class="panel taste-panel" aria-labelledby="taste-styles-title">
      <h3 id="taste-styles-title" class="eyebrow">Styles found in your ${esc(genre)} listening</h3>
      <p class="muted taste-legend">These styles appear on music also tagged ${esc(genre)}. That does not necessarily make them subgenres of ${esc(genre)}.</p>
      ${result.browse.styles.length ? rankMarkup(result.browse.styles, "tasteStyle", "taste-style", result.selection.style, "styles") : `<p class="muted">No styles appear on your ${esc(genre)} listening this year.</p>`}
    </section>`;
  }


  // Every year from the first to the last with listening. A year with no listening stays
  // as an empty row, so a gap reads as "No listening", never as a zero bar.
  function annualRows(rows) {
    if (!rows.length) return [];
    const byYear = new Map(rows.map((row) => [row.year, row]));
    const years = rows.map((row) => row.year);
    const out = [];
    for (let year = Math.min(...years); year <= Math.max(...years); year += 1) {
      const row = byYear.get(year);
      if (row && row.allMinutes > 0) {
        out.push({ ...row, empty: false, tagged: Math.max(0, row.allMinutes - row.unlabelledMinutes) });
      } else {
        out.push({ year, labelMinutes: 0, allMinutes: 0, unlabelledMinutes: 0, tagged: 0, share: null, empty: true });
      }
    }
    return out;
  }

  // Tagged coverage: tagged and untagged listening split one whole year, so the two never overlap.
  function coverageMarkup(row) {
    if (row.empty) return `<span class="muted">No listening</span>`;
    if (row.tagged <= 0) return `<span class="taste-coverage-text">No tagged listening</span>`;
    const taggedShare = row.tagged / row.allMinutes;
    return `<span class="taste-coverage" aria-hidden="true"><span class="taste-coverage-tagged" style="--length: ${barLength(taggedShare, 1)}"></span></span>
      <span class="taste-coverage-text">${share(taggedShare)} tagged, ${share(1 - taggedShare)} untagged</span>`;
  }

  // Finding for the selected year against the last earlier year with listening.
  function evolutionFinding(rows, year, labelName, tagType) {
    const current = rows.find((row) => row.year === year);
    if (!current || !(current.allMinutes > 0)) return `<p>No listening in ${year} to compare.</p>`;
    if (current.unlabelledMinutes >= current.allMinutes) return `<p>No ${tagType} tags are available for this comparison in ${year}.</p>`;
    if (!(current.labelMinutes > 0)) return `<p>No listening tagged ${esc(labelName)} in ${year}.</p>`;
    const previous = rows.filter((row) => row.year < year && row.allMinutes > row.unlabelledMinutes && row.share !== null).at(-1);
    if (!previous || current.share === null) return "";
    const direction = (difference) => (difference > 0 ? "rose" : difference < 0 ? "fell" : "stayed the same");
    const displayShare = (value) => Math.round(value * 1000);
    const displayMinutes = (value) => Math.round(value * 10);
    return `<p>Compared with ${previous.year}, listening time ${direction(displayMinutes(current.labelMinutes) - displayMinutes(previous.labelMinutes))} and its share ${direction(displayShare(current.share) - displayShare(previous.share))}.</p>`;
  }

  function evolutionMarkup(result, year) {
    const rows = result.evolution;
    const labelName = result.selection.style || result.selection.genre;
    const labelType = result.selection.labelType === "styles" ? "styles" : "genres";
    const annual = annualRows(rows);
    const maxMinutes = Math.max(0, ...annual.map((row) => row.labelMinutes));
    const items = annual
      .map((row) => {
        const minutesCell = row.empty
          ? `<span class="muted">No listening</span>`
          : `${bar(row.labelMinutes, maxMinutes)}<span class="taste-cell-value">${minutes(row.labelMinutes)}</span>`;
        const shareCell = row.share === null
          ? `<span class="muted">No listening</span>`
          : `${bar(row.share, 1)}<span class="taste-cell-value">${share(row.share)}</span>`;
        return `<li class="taste-year${row.empty ? " is-empty" : ""}${row.year === year ? " is-current" : ""}">
          <span class="taste-year-name">${row.year}</span>
          <span class="taste-cell"><span class="taste-cell-label">Listening time</span>${minutesCell}</span>
          <span class="taste-cell"><span class="taste-cell-label">Share of all listening</span>${shareCell}</span>
          <span class="taste-cell taste-cell-coverage"><span class="taste-cell-label">Tagged coverage</span>${coverageMarkup(row)}</span>
        </li>`;
      })
      .join("");
    const exactRows = annual
      .map((row) => `<tr><th scope="row">${row.year}</th><td>${row.empty ? "No listening" : minutes(row.labelMinutes)}</td><td>${row.share === null ? "No listening" : share(row.share)}</td><td>${row.empty ? "No listening" : minutes(row.tagged)}</td><td>${row.empty ? "No listening" : minutes(row.allMinutes - row.tagged)}</td></tr>`)
      .join("");
    return `<section class="panel taste-panel" aria-labelledby="taste-evolution-title">
      <h3 id="taste-evolution-title" class="eyebrow">How it changed</h3>
      <div class="taste-finding-small">${evolutionFinding(rows, year, labelName, labelType.slice(0, -1))}</div>
      <p class="muted taste-legend">Tagged means the listening has at least one ${labelType.replace(/s$/, "")} tag. Shares include untagged time in the total. Share and coverage bars run from 0 to 100%.</p>
      <ol class="taste-annual" aria-label="Listening by year">${items}</ol>
      <details class="taste-exact">
        <summary>Exact values by year</summary>
        <table class="taste-evolution"><thead><tr><th scope="col">Year</th><th scope="col">Listening time</th><th scope="col">Share of all listening</th><th scope="col">Tagged listening</th><th scope="col">Untagged listening</th></tr></thead><tbody>${exactRows}</tbody></table>
      </details>
    </section>`;
  }

  // Time of day is secondary. Days only apply when the backend gives hourly rows.
  function timeMarkup(result, year, profiles) {
    const hours = result.profile && Array.isArray(result.profile.hours) ? result.profile.hours : null;
    const selectedHour = result.selection.hour;
    const days = result.selection.days || "all";
    if (!hours) {
      return `<section class="panel taste-panel" aria-labelledby="taste-time-title">
        <h3 id="taste-time-title" class="eyebrow">Time of day (UTC)</h3>
        <p class="muted">Time of day is not available for this selection.</p>
      </section>`;
    }
    const dayOptions = ["all", "weekday", "weekend"]
      .map((value) => `<option value="${value}"${value === days ? " selected" : ""}>${DAY_LABELS[value]}</option>`)
      .join("");
    const cells = hours
      .map((row, hour) => {
        const pressed = hour === selectedHour;
        const label = row.share === null
          ? `${pad(hour)}:00 UTC. No listening in that hour.`
          : `${pad(hour)}:00 UTC. ${minutes(row.labelMinutes)}, ${share(row.share)} of listening in that hour.`;
        return `<li><button type="button" class="taste-hour${pressed ? " is-selected" : ""}" data-field="tasteHour" data-value="${hour}" data-focus="taste-hour-${hour}" aria-pressed="${pressed}" aria-label="${esc(label)}">
          <span class="taste-hour-meter${row.share === null ? " is-empty" : ""}" aria-hidden="true"><i style="--length:${barLength(row.share, 1)}"></i></span><span class="taste-hour-name" aria-hidden="true">${pad(hour)}</span>
        </button></li>`;
      })
      .join("");
    const exactHours = hours
      .map((row, hour) => `<tr><th scope="row">${pad(hour)}:00</th><td>${row.share === null ? "No listening" : minutes(row.labelMinutes)}</td><td>${row.share === null ? "No listening" : share(row.share)}</td></tr>`)
      .join("");
    let hourDetail = `<p class="muted">Pick an hour to see its songs.</p>`;
    if (result.hour) {
      const songs = result.hour.songs || [];
      hourDetail = `<div class="taste-hour-detail">
          <h4>${pad(result.hour.hour)}:00 UTC in ${esc(year)}</h4>
          <p class="muted">${minutes(result.hour.labelMinutes)} of ${minutes(result.hour.allMinutes)} listening (${share(result.hour.share)}).</p>
          ${songs.length
            ? `<details class="taste-disclosure" open><summary>Songs in this hour</summary><div class="taste-profiles">${profiles(songs, "taste-hour", year)}</div></details>`
            : `<p class="muted">No songs contributed listening in this hour.</p>`}
        </div>`;
    }
    return `<section class="panel taste-panel" aria-labelledby="taste-time-title">
      <h3 id="taste-time-title" class="eyebrow">When do I listen to it? (UTC)</h3>
      <p class="muted">Each bar shows the selected label's share of all listening in that hour, on a 0 to 100% scale. A dotted baseline means no listening.</p>
      <div class="taste-controls">
        <label class="taste-control"><span>Days</span>
          <select aria-label="Days" data-field="tasteDays" data-focus="taste-days">${dayOptions}</select>
        </label>
      </div>
      <div class="taste-hours" role="group" aria-label="Hours of the day"><ol class="taste-hour-list">${cells}</ol></div>
      <details class="taste-exact">
        <summary>Exact values by hour</summary>
        <table class="taste-hour-table"><thead><tr><th scope="col">Hour (UTC)</th><th scope="col">Listening time</th><th scope="col">Share of that hour</th></tr></thead><tbody>${exactHours}</tbody></table>
      </details>
      ${hourDetail}
    </section>`;
  }

  function songsSection(result, year, profiles) {
    const songs = result.browse.songs || [];
    const body = songs.length
      ? profiles(songs, "taste-songs", year)
      : `<p class="muted">No songs for this selection.</p>`;
    return `<section class="panel taste-panel" aria-labelledby="taste-songs-title">
      <details class="taste-disclosure">
        <summary><h3 id="taste-songs-title" class="eyebrow">Songs behind this listening</h3></summary>
        <div class="taste-profiles">${body}</div>
      </details>
    </section>`;
  }

  function headingFor(result, year) {
    const { genre, style } = result.selection;
    if (style) return `${style} in your ${genre} listening`;
    if (genre) return `${genre} in ${year}`;
    return year == null ? "Your top genres" : `Your top genres in ${year}`;
  }

  function dispatch(change) {
    return {
      onchange(event) {
        const target = event.target;
        if (!target || target.tagName !== "SELECT" || typeof change !== "function") return;
        const field = target.getAttribute("data-field");
        if (field) change(patchFor(field, target.value));
      },
      onclick(event) {
        const button = event.target && event.target.closest ? event.target.closest("button[data-field]") : null;
        if (!button || button.disabled || typeof change !== "function") return;
        const field = button.getAttribute("data-field");
        // Pressing the selected hour again clears it.
        if (field === "tasteHour" && button.getAttribute("aria-pressed") === "true") {
          change({ tasteHour: "" });
          return;
        }
        // Pressing the selected label again clears it.
        if (button.getAttribute("aria-pressed") === "true" && field !== "tasteHour") {
          change(patchFor(field, ""));
          return;
        }
        const patch = patchFor(field, button.getAttribute("data-value") ?? "");
        if (field === "tasteGenre" || field === "tasteStyle") patch.tasteYear = button.closest(".taste-view").querySelector('select[data-field="tasteYear"]').value;
        change(patch);
      },
      oninput(event) {
        const target = event.target;
        if (!target || target.getAttribute("data-focus") !== "taste-search") return;
        const query = target.value.trim().toLowerCase();
        const scope = target.closest(".taste-panel");
        if (!scope) return;
        const rows = Array.from(scope.querySelectorAll(".taste-rank-row"));
        let shown = 0;
        rows.forEach((row) => {
          const match = query ? row.dataset.name.includes(query) : Number(row.dataset.rank) < SHORT_LIST;
          row.hidden = !match;
          if (match) shown += 1;
        });
        const status = scope.querySelector("#taste-search-status");
        if (status) {
          status.textContent = query
            ? `${shown} matching ${rows.length} results.`
            : `Showing ${Math.min(rows.length, SHORT_LIST)} of ${rows.length}.`;
        }
      },
    };
  }

  window.ListeningViews.taste = async function taste({ api, state, node, html, profiles, change }) {
    node.setAttribute("aria-busy", "true");
    let result;
    try {
      result = await api("taste", buildParams(state));
    } catch (error) {
      node.setAttribute("aria-busy", "false");
      const message = error && error.message ? error.message : "Taste could not be loaded.";
      node.innerHTML = `<section class="panel taste-view"><p class="eyebrow">Taste</p><p class="muted" role="alert">${esc(message)}</p></section>`;
      return;
    }

    const browse = result.browse;
    const year = browse.year;
    const years = result.options.years;
    const selection = { ...result.selection, genre: state.tasteGenre || "", style: state.tasteStyle || "" };
    const view = Object.assign({}, result, { selection });
    const detail = selection.genre ? stylesSection(view) : genresSection(view);
    // The host returns trusted raw markup; the html tag unwraps it into a string.
    const rowProfiles = (rows, group, y) => html`${profiles(rows, group, y, {genre: selection.genre, style: selection.style})}`;

    node.innerHTML = `<section class="panel taste-view" aria-labelledby="taste-title">
      <p class="eyebrow">Taste</p>
      <h2 id="taste-title" tabindex="-1">${esc(headingFor(view, year))}</h2>
      ${findingMarkup(view, year)}
      ${years.length ? `<div class="taste-controls">${yearMarkup(years, year)}</div>` : ""}
      ${trailMarkup(view)}
      ${detail}
      ${selection.genre ? `${evolutionMarkup(view, year)}${timeMarkup(view, year, rowProfiles)}${songsSection(view, year, rowProfiles)}` : ""}
      ${!selection.genre && browse.genres.length ? `<p class="muted">${share(browse.classifiedMinutes / browse.allMinutes)} of this year's listening has genre tags. Tags may overlap.</p>` : ""}
    </section>`;
    node.setAttribute("aria-busy", "false");

    const handlers = dispatch(change);
    node.onchange = handlers.onchange;
    node.onclick = handlers.onclick;
    node.oninput = handlers.oninput;
  };
})();
