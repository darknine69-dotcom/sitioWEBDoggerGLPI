(function () {
    "use strict";
    document.querySelectorAll('.topbar-titles h1 .h1-ico svg use').forEach(function (use) {
        var reference = use.getAttribute('href') || use.getAttribute('xlink:href');
        var symbol = reference && reference.charAt(0) === '#' && document.getElementById(reference.slice(1));
        if (!symbol) return;
        var svg = use.parentNode;
        ['viewBox', 'fill', 'stroke', 'stroke-width', 'stroke-linecap', 'stroke-linejoin'].forEach(function (name) {
            if (symbol.hasAttribute(name)) svg.setAttribute(name, symbol.getAttribute(name));
        });
        svg.dataset.headerIcon = reference.slice(2);
        Array.from(symbol.children).forEach(function (child) { svg.appendChild(child.cloneNode(true)); });
        use.remove();
    });
    document.querySelectorAll("[data-page-clock]").forEach(function (contenedor) {
        var zona = contenedor.dataset.timeZone, fecha = contenedor.querySelector("[data-page-date]"), hora = contenedor.querySelector("[data-page-time]");
        function actualizar() {
            var ahora = new Date();
            try {
                fecha.textContent = new Intl.DateTimeFormat("es-CO", { timeZone:zona, weekday:"long", day:"numeric", month:"long", year:"numeric" }).format(ahora);
                hora.textContent = new Intl.DateTimeFormat("es-CO", { timeZone:zona, hour:"2-digit", minute:"2-digit", second:"2-digit", hour12:true }).format(ahora);
                fecha.dateTime = hora.dateTime = ahora.toISOString();
            } catch (_) { fecha.textContent = ahora.toLocaleDateString("es-CO"); hora.textContent = ahora.toLocaleTimeString("es-CO", {hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:true}); }
        }
        actualizar(); setInterval(actualizar, 1000);
    });
    var nav = document.querySelector("[data-profile-breadcrumb]");
    if (!nav) return;
    var secciones = { perfil:"Configuración", password:"Contraseña", ayuda:"Ayuda y tour", notificaciones:"Notificaciones", atajos:"Atajos", glpi:"GLPI", pagina:"Página" };
    function perfil() {
        nav.querySelectorAll("[data-profile-extra]").forEach(function (el) { el.remove(); });
        var key = location.hash.slice(1), texto = secciones[key];
        if (!texto || key === "perfil" || !document.querySelector('[data-settings-panel="' + key + '"]')) { nav.querySelector("[data-current-crumb]").textContent = "Configuración"; return; }
        var actual = nav.querySelector("[data-current-crumb]"), enlace = document.createElement("a"), separador = document.createElement("span");
        enlace.href = nav.dataset.profileUrl + "#perfil"; enlace.textContent = "Configuración"; enlace.dataset.profileExtra = "1";
        separador.textContent = "›"; separador.setAttribute("aria-hidden", "true"); separador.dataset.profileExtra = "1";
        nav.insertBefore(enlace, actual); nav.insertBefore(separador, actual); actual.textContent = texto;
    }
    perfil(); window.addEventListener("hashchange", perfil);
})();
