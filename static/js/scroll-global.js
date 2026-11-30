(function () {
    "use strict";
    // Se deja al navegador la animación nativa; no se intercepta rueda ni tacto.
    window.DoggerScroll = {
        behavior: function () {
            return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
        }
    };
})();
