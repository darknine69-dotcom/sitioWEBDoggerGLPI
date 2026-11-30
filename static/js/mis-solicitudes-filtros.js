(function () {
    "use strict";
    var form = document.getElementById("pvSolicitudesFiltros");
    var region = document.getElementById("pvSolicitudesResultados");
    if (!form || !region) return;
    var search = form.querySelector('input[name="q"]');
    var clear = form.querySelector(".link-clear");
    var error = document.querySelector("#mis-solicitudes .pv-filter-error");
    var timer, controller, version = 0, syncing = false;
    function updateClear() { clear.hidden = !search.value && !form.elements.estado.value && !form.elements.categoria.value; }
    function formUrl() {
        var url = new URL(location.href);
        ["q", "estado", "categoria"].forEach(function (name) {
            var value = form.elements[name].value.trim();
            if (value) url.searchParams.set(name, value); else url.searchParams.delete(name);
        });
        url.searchParams.delete("page");
        return url;
    }
    function load(url, save) {
        clearTimeout(timer);
        if (controller) controller.abort();
        controller = typeof AbortController === "function" ? new AbortController() : null;
        var current = ++version;
        region.setAttribute("aria-busy", "true");
        error.hidden = true;
        fetch(url, {credentials:"same-origin", headers:{"X-Requested-With":"XMLHttpRequest"}, signal:controller ? controller.signal : undefined})
            .then(function (response) { if (!response.ok || response.redirected) throw new Error("Respuesta no disponible"); return response.text(); })
            .then(function (html) {
                if (current !== version) return;
                var fresh = new DOMParser().parseFromString(html, "text/html").getElementById("pvSolicitudesResultados");
                if (!fresh) throw new Error("Respuesta incompleta");
                region.innerHTML = fresh.innerHTML;
                if (save) history.replaceState(history.state, "", url.pathname + url.search + url.hash);
                region.dispatchEvent(new CustomEvent("dogger:tabla-actualizada", {bubbles:true}));
            })
            .catch(function (err) { if (err.name !== "AbortError" && current === version) error.hidden = false; })
            .finally(function () { if (current === version) region.removeAttribute("aria-busy"); });
    }
    search.addEventListener("input", function () {
        updateClear();
        clearTimeout(timer);
        // Invalidar la respuesta anterior al escribir, sin esperar al debounce.
        ++version;
        if (controller) controller.abort();
        region.removeAttribute("aria-busy");
        timer = setTimeout(function () { load(formUrl(), true); }, 300);
    });
    form.addEventListener("change", function (event) { if (syncing || event.target.tagName !== "SELECT") return; updateClear(); load(formUrl(), true); });
    form.addEventListener("submit", function (event) { event.preventDefault(); load(formUrl(), true); });
    document.querySelectorAll("#pvDashboard .pv-kpi[href]").forEach(function (card) {
        card.addEventListener("click", function (event) {
            if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            var destination = new URL(card.href, location.href);
            if (destination.origin !== location.origin || destination.pathname !== location.pathname) return;
            event.preventDefault();
            syncing = true;
            search.value = "";
            form.elements.categoria.value = "";
            form.elements.estado.value = destination.searchParams.get("estado") || "";
            ["estado", "categoria"].forEach(function (name) { form.elements[name].dispatchEvent(new Event("change", {bubbles:true})); });
            syncing = false;
            updateClear();
            var toggle = document.querySelector('.pv-filters-toggle[aria-expanded="false"]');
            if (toggle) toggle.click();
            load(formUrl(), true);
            document.getElementById("mis-solicitudes").scrollIntoView({behavior:window.DoggerScroll.behavior(), block:"start"});
        });
    });
    clear.addEventListener("click", function (event) {
        event.preventDefault(); syncing = true; search.value = "";
        ["estado", "categoria"].forEach(function (name) { form.elements[name].value = ""; form.elements[name].dispatchEvent(new Event("change", {bubbles:true})); });
        syncing = false; updateClear(); load(formUrl(), true);
    });
    region.addEventListener("click", function (event) {
        var link = event.target.closest(".pagination-links a[href]");
        if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        var url = new URL(link.href, location.href); if (url.origin !== location.origin || url.pathname !== location.pathname) return;
        event.preventDefault(); load(url, true);
    });
    region.addEventListener("change", function (event) {
        var select = event.target.closest("select[data-per-page-param]"); if (!select) return;
        event.stopImmediatePropagation(); var url = formUrl(); url.searchParams.set(select.dataset.perPageParam, select.value); load(url, true);
    }, true);
    window.addEventListener("popstate", function () {
        var url = new URL(location.href); syncing = true; search.value = url.searchParams.get("q") || "";
        ["estado", "categoria"].forEach(function (name) { form.elements[name].value = url.searchParams.get(name) || ""; form.elements[name].dispatchEvent(new Event("change", {bubbles:true})); });
        syncing = false; updateClear(); load(url, false);
    });
    updateClear();
})();
