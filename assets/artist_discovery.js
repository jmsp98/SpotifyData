(() => {
    let origin = null;
    let open = false;
    let lastAction = 0;

    window.dash_clientside = window.dash_clientside || {};
    window.dash_clientside.artistDiscovery = {
        select(clicks, back, ids) {
            const latest = Math.max(0, back || 0, ...clicks.map(time => time || 0));
            if (latest <= lastAction) return window.dash_clientside.no_update;
            lastAction = latest;
            if (latest === back) return null;
            const trigger = ids[clicks.indexOf(latest)];
            const button = document.getElementById(JSON.stringify({artist: trigger.artist, type: trigger.type}));
            if (!button) return window.dash_clientside.no_update;
            origin = {id: button.id, x: window.scrollX, y: window.scrollY};
            return trigger.artist;
        },
        show(kind, value) {
            const artist = kind === 'artist';
            const showing = artist && Boolean(value);
            if (!artist) origin = null;
            if (artist && open !== showing && (origin || !showing)) {
                const target = origin;
                const panel = document.getElementById(showing ? 'lookup-profile' : 'lookup-artist-discovery');
                if (panel) {
                    // Wait for React to apply Dash's visibility output before moving focus.
                    const observer = new MutationObserver(() => {
                        if (panel.hidden) return;
                        observer.disconnect();
                        if (showing) {
                            document.getElementById('lookup-artist-back')?.focus();
                        } else {
                            const button = target && document.getElementById(target.id);
                            (button || document.getElementById('lookup-artist-query'))?.focus({preventScroll: true});
                            if (target) window.scrollTo(target.x, target.y);
                        }
                    });
                    observer.observe(panel, {attributes: true, attributeFilter: ['hidden']});
                    setTimeout(() => observer.disconnect(), 2000);
                }
                if (!showing) origin = null;
            }
            open = showing;
            const hidden = {display: 'none'};
            return [!artist || showing, artist && !showing, artist ? hidden : {}, artist && !showing ? hidden : {}, !artist];
        },
    };
})();
