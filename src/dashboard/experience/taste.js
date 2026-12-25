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

  // Ranked label list. Only the first few rows show until a search is typed.
  function rankMarkup(rows, field, focusPrefix, selected, caption) {
    if (!rows.length) return `<p class="muted">Nothing labelled in this selection.</p>`;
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
    if (!top) return `<p class="taste-finding">No genres are available for your listening in ${esc(year)}.</p>`;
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
    const { allMinutes, classifiedMinutes, estimatedGenreMinutes } = result.browse;
    const coverage = allMinutes ? `<p class="muted">Genres cover ${share(classifiedMinutes / allMinutes)} of listening time${estimatedGenreMinutes ? `; estimates account for ${share(estimatedGenreMinutes / allMinutes)} of listening time` : ""}.</p>` : "";
    return `<section class="panel taste-panel" aria-labelledby="taste-genres-title">
      <h3 id="taste-genres-title" class="eyebrow">Top genres</h3>
      ${coverage}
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

  function evolutionMarkup(result, year) {
    const rows = result.evolution;
    const current = rows.find(row => row.year === year);
    const previous = rows.filter(row => row.year < year && row.share !== null).at(-1);
    let finding = "";
    if (current?.share != null && previous) {
      const direction = (difference) => difference > 0 ? "rose" : difference < 0 ? "fell" : "stayed the same";
      const displayShare = value => Math.round(value * 1000);
      const displayMinutes = value => Math.round(value * 10);
      finding = `<p>Compared with ${previous.year}, listening time ${direction(displayMinutes(current.labelMinutes) - displayMinutes(previous.labelMinutes))} and its share ${direction(displayShare(current.share) - displayShare(previous.share))}.</p>`;
    }
    const cells = rows.map(row => `<tr><th scope="row">${row.year}</th><td>${minutes(row.labelMinutes)}</td><td>${share(row.share)}</td></tr>`).join("");
    return `<section class="panel taste-panel" aria-labelledby="taste-evolution-title">
      <h3 id="taste-evolution-title" class="eyebrow">How it changed</h3>${finding}
      <table class="taste-evolution"><thead><tr><th scope="col">Year</th><th scope="col">Listening time</th><th scope="col">Share of all listening</th></tr></thead><tbody>${cells}</tbody></table>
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
        const label = `${pad(hour)}:00 UTC. ${minutes(row.labelMinutes)}, ${share(row.share)} of listening in that hour.`;
        return `<button type="button" class="taste-hour${pressed ? " is-selected" : ""}" data-field="tasteHour" data-value="${hour}" data-focus="taste-hour-${hour}" aria-pressed="${pressed}" aria-label="${esc(label)}">${pad(hour)}</button>`;
      })
      .join("");
    let hourDetail = `<p class="muted">Pick an hour to see its songs.</p>`;
    if (result.hour) {
      const songs = result.hour.songs || [];
      hourDetail = `<div class="taste-hour-detail">
          <h4>${pad(result.hour.hour)}:00 UTC in ${esc(year)}</h4>
          <p class="muted">${minutes(result.hour.labelMinutes)} of ${minutes(result.hour.allMinutes)} listening (${share(result.hour.share)}).</p>
          ${songs.length
            ? `<div class="taste-profiles">${profiles(songs, "taste-hour", year)}</div>`
            : `<p class="muted">No songs contributed listening in this hour.</p>`}
        </div>`;
    }
    return `<section class="panel taste-panel" aria-labelledby="taste-time-title">
      <h3 id="taste-time-title" class="eyebrow">When do I listen to it? (UTC)</h3>
      <div class="taste-controls">
        <label class="taste-control"><span>Days</span>
          <select aria-label="Days" data-field="tasteDays" data-focus="taste-days">${dayOptions}</select>
        </label>
      </div>
      <div class="taste-hours" role="group" aria-label="Hours of the day">${cells}</div>
      ${hourDetail}
    </section>`;
  }

  function songsSection(result, year, profiles) {
    const songs = result.browse.songs || [];
    const body = songs.length
      ? profiles(songs, "taste-songs", year)
      : `<p class="muted">No songs for this selection.</p>`;
    return `<section class="panel taste-panel" aria-labelledby="taste-songs-title">
      <h3 id="taste-songs-title" class="eyebrow">Songs behind this listening</h3>
      <div class="taste-profiles">${body}</div>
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
    const rowProfiles = (rows, group, y) => html`${profiles(rows, group, y)}`;

    node.innerHTML = `<section class="panel taste-view" aria-labelledby="taste-title">
      <p class="eyebrow">Taste</p>
      <h2 id="taste-title" tabindex="-1">${esc(headingFor(view, year))}</h2>
      ${findingMarkup(view, year)}
      ${years.length ? `<div class="taste-controls">${yearMarkup(years, year)}</div>` : ""}
      ${trailMarkup(view)}
      ${detail}
      ${selection.genre ? `${songsSection(view, year, rowProfiles)}${evolutionMarkup(view, year)}${timeMarkup(view, year, rowProfiles)}` : ""}
      ${!selection.genre && browse.genres.length ? `<p class="muted">${share(browse.classifiedMinutes / browse.allMinutes)} of this year's listening has genre tags. Tags may overlap.</p>` : ""}
    </section>`;
    node.setAttribute("aria-busy", "false");

    const handlers = dispatch(change);
    node.onchange = handlers.onchange;
    node.onclick = handlers.onclick;
    node.oninput = handlers.oninput;
  };
})();
