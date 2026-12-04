// --- uconsole-powerguard aircraft-map: live receiver position from gpsd ---
// readsb (with --net-connector 127.0.0.1,2947,gpsd_in) writes data/gpsd.json;
// move the receiver marker / range rings when we've moved more than ~5 m.
(function () {
    let last = null;
    function moved(a, b) {
        if (!a) return Infinity;
        const dy = (a[0] - b[0]) * 111320, dx = (a[1] - b[1]) * 111320 * Math.cos(b[0] * Math.PI / 180);
        return Math.sqrt(dx * dx + dy * dy);
    }
    function poll() {
        fetch('data/gpsd.json?' + Date.now(), { cache: 'no-store' })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (g) {
                if (!g || !(g.mode >= 2) || typeof g.lat !== 'number' || typeof g.lon !== 'number') return;
                if (typeof onLocationChange !== 'function' || typeof OLMap === 'undefined' || !OLMap) return;
                const p = [g.lat, g.lon];
                if (moved(last, p) < 5) return;
                last = p;
                onLocationChange({ coords: { latitude: g.lat, longitude: g.lon, accuracy: g.eph || 10 } });
            })
            .catch(function () {});
    }
    setTimeout(poll, 3000);
    setInterval(poll, 5000);
})();
// --- end aircraft-map live gps ---
