/* Mi panel corporativo — panel de acciones in-page + mini chat GLPI */
(function () {
    "use strict";

    var csrf = null;
    var meta = document.querySelector('meta[name="csrfmiddlewaretoken"]');
    if (meta) csrf = meta.getAttribute("content");
    if (!csrf) {
        var inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (inp) csrf = inp.value;
    }

    var accionPanel = document.getElementById("accion-content");
    var accionTitulo = document.getElementById("accion-titulo");
    var accionIcon = document.getElementById("accion-icon");
    var accionModal = document.getElementById("modalAccionSolicitud");
    var confirmarModal = document.getElementById("modalConfirmarSolicitud");
    var confirmarTitulo = document.getElementById("confirmar-titulo");
    var confirmarIcon = document.getElementById("confirmar-icon");
    var confirmarPanel = document.getElementById("confirmar-content");

    /* ---------- Mini chat ---------- */
    var miniChat = document.getElementById("mini-chat");
    var miniBody = document.getElementById("mini-chat-body");
    var miniCodigo = document.getElementById("mini-chat-codigo");
    var miniForm = document.getElementById("mini-chat-form");
    var miniText = document.getElementById("mini-chat-text");
    var currentChatPk = null;
    var currentActionChatPk = null;

    function esc(s) {
        return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
            .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }

    // Actualiza solo la actividad; no interrumpe formularios ni navegación.
    var actividad = document.querySelector('.pv-activity-list');
    if (actividad) {
        function actualizarActividad() {
            if (document.hidden) return;
            fetch(window.location.pathname + '?actividad=1', { headers: { 'Accept': 'application/json' }, cache: 'no-store' })
                .then(function (response) { if (!response.ok) throw new Error('actividad'); return response.json(); })
                .then(function (data) {
                    actividad.innerHTML = (data.eventos || []).map(function (ev) {
                        var enlace = ev.ticket_url ? ' glpi-clickable' : '';
                        return '<li class="pv-activity-item is-' + esc(ev.tono) + '"><button type="button" class="pv-activity-action' + enlace + '"' +
                            (ev.ticket_url ? ' data-ticket-url="' + esc(ev.ticket_url) + '"' : ' disabled') + '>' +
                            '<span class="pv-activity-icon"><svg class="icon"><use href="#' + esc(ev.icono) + '"></use></svg></span>' +
                            '<span class="pv-activity-copy"><b>' + (ev.codigo ? esc(ev.codigo) + ': ' : '') + esc(ev.texto) + '</b><small>' + esc(ev.fecha_label) + '</small></span>' +
                            (ev.ticket_url ? '<em>Abrir chat</em>' : '') + '</button></li>';
                    }).join('') || '<li class="pv-empty">Sin actividad reciente.</li>';
                }).catch(function () { /* Conservar la última información visible. */ });
        }
        window.setInterval(actualizarActividad, 15000);
        document.addEventListener('visibilitychange', function () { if (!document.hidden) actualizarActividad(); });
    }

    function postAsForm(url, data) {
        var fd = new URLSearchParams();
        Object.keys(data).forEach(function (k) { fd.append(k, data[k]); });
        return fetch(url, {
            method: "POST",
            headers: {
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "X-CSRFToken": csrf
            },
            body: fd.toString()
        }).then(function (r) { return r.json().catch(function () { return { ok: false, error: "Respuesta no válida." }; }); });
    }

    function renderMensaje(item, append) {
        var rolLabel = item.rol === "sistema" ? "Sistema" : (item.rol === "soporte" ? "Soporte" : "Tú");
        var html =
            '<div class="chat-bubble chat-msg-' + esc(item.rol) + '">' +
            '<span class="chat-bubble-meta"><span class="resp-rol rol-' + esc(item.rol) + '">' + rolLabel + '</span>' +
            esc(item.autor) + ' · ' + esc(item.fecha_label || "") + '</span>' +
            '<div class="chat-bubble-text">' + esc(item.texto) + '</div>' +
            '</div>';
        if (append) miniBody.insertAdjacentHTML("beforeend", html);
        return html;
    }

    function openMiniChat(pk, codigo) {
        if (!miniChat) return;
        currentChatPk = pk;
        if (miniCodigo) miniCodigo.textContent = codigo || "";
        miniChat.hidden = false;
        miniBody.innerHTML = '<p class="empty-hint">Cargando conversación…</p>';
        if (miniText) miniText.value = "";
        fetch("/mi-panel/api/tickets/" + pk + "/info/", { headers: { "Accept": "application/json" } })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data.ok) {
                    miniBody.innerHTML = '<p class="empty-hint">No se pudo cargar la conversación.</p>';
                    return;
                }
                miniBody.innerHTML = "";
                (data.respuestas || []).forEach(function (item) { renderMensaje(item, true); });
                if (!miniBody.children.length) miniBody.innerHTML = '<p class="empty-hint">Aún no hay mensajes. ¡Escríbele a la mesa de ayuda!</p>';
            })
            .catch(function () { miniBody.innerHTML = '<p class="empty-hint">Error de conexión.</p>'; });
    }

    /* Actividad reciente → mini chat (delegado) */
    document.addEventListener("click", function (e) {
        var item = e.target.closest(".glpi-clickable");
        if (item) {
            var pk = item.getAttribute("data-chat-pk");
            var codigo = item.getAttribute("data-chat-codigo") || "";
            var detalleUrl = item.getAttribute("data-ticket-url");
            /* La línea de tiempo del punto de venta lleva al hilo completo
               del ticket, donde el usuario conversa con el técnico asignado. */
            if (detalleUrl) {
                window.location.assign(detalleUrl);
            } else if (pk && miniChat) {
                openMiniChat(pk, codigo);
            } else {
                return;
            }
            return;
        }
        var close = e.target.closest("#mini-chat-close");
        if (close && miniChat) { miniChat.hidden = true; currentChatPk = null; }
    });

    /* Enviar mensaje del mini chat (delegado) */
    document.addEventListener("submit", function (e) {
        var form = e.target;
        if (!form || form.id !== "mini-chat-form") return;
        e.preventDefault();
        if (!currentChatPk) return;
        var texto = (miniText.value || "").trim();
        if (!texto) return;
        miniText.value = "";
        postAsForm("/mi-panel/api/tickets/" + currentChatPk + "/responder/", { comentario: texto })
            .then(function (res) {
                if (res.ok) renderMensaje(res.mensaje, true);
                else {
                    miniBody.insertAdjacentHTML("beforeend",
                        '<p class="chat-error-hint">' + esc(res.error || "No se pudo enviar.") + '</p>');
                }
            })
            .catch(function () {
                miniBody.insertAdjacentHTML("beforeend", '<p class="chat-error-hint">Error de conexión.</p>');
            });
    });

    /* ---------- Panel de acciones in-page ---------- */
    function setAccion(iconHref, title) {
        var iconUse = accionIcon && accionIcon.querySelector("use");
        if (iconUse) iconUse.setAttribute("href", iconHref);
        var titleText = accionTitulo && accionTitulo.querySelector("span");
        if (titleText) titleText.textContent = title;
    }

    function abrirAccion() {
        if (!accionModal) return;
        accionModal.classList.add("open");
        document.body.style.overflow = "hidden";
    }

    function abrirConfirmacion(iconHref, title) {
        if (!confirmarModal || !confirmarPanel) return false;
        if (accionModal) accionModal.classList.remove("open");
        var iconUse = confirmarIcon && confirmarIcon.querySelector("use");
        if (iconUse) iconUse.setAttribute("href", iconHref);
        var titleText = confirmarTitulo && confirmarTitulo.querySelector("span");
        if (titleText) titleText.textContent = title;
        confirmarModal.classList.add("open");
        document.body.style.overflow = "hidden";
        return true;
    }

    function cerrarConfirmacion() {
        if (confirmarModal) confirmarModal.classList.remove("open");
        if (!document.querySelector(".modal-overlay.open")) document.body.style.overflow = "";
    }

    /* Ver respuestas (en panel) */
    function showRespuestas(pk, codigo) {
        currentActionChatPk = pk;
        setAccion("#i-message", "Respuestas · " + codigo);
        accionPanel.innerHTML = '<p class="empty-hint">Cargando historial…</p>';
        fetch("/mi-panel/api/tickets/" + pk + "/info/", { headers: { "Accept": "application/json" } })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                var composer = '<form id="accion-chat-form" class="accion-chat-form">' +
                    '<textarea id="accion-chat-text" rows="2" maxlength="2000" placeholder="Escribe una respuesta para este ticket"></textarea>' +
                    '<button type="submit" class="btn btn-primary btn-sm">Enviar</button></form>';
                if (!data.ok || !data.respuestas || !data.respuestas.length) {
                    accionPanel.innerHTML = '<p class="empty-hint">Aún no hay respuestas registradas para esta solicitud.</p>';
                    return;
                }
                var html = '<div class="resp-thread">';
                data.respuestas.forEach(function (item) {
                    html += '<div class="resp-bubble resp-bubble-' + esc(item.rol) + '">' +
                        '<span class="resp-meta"><span class="resp-rol rol-' + esc(item.rol) + '">' +
                        (item.rol === "sistema" ? "Sistema" : (item.rol === "soporte" ? "Soporte" : "Tú")) + '</span>' +
                        esc(item.autor) + ' · ' + esc(item.fecha_label) + '</span>' +
                        '<div class="resp-body">' + esc(item.texto) + '</div></div>';
                });
                html += '</div>';
                accionPanel.innerHTML = html + composer;
            })
            .catch(function () { accionPanel.innerHTML = '<p class="empty-hint">No se pudo cargar el historial.</p>'; });
    }

    document.addEventListener("submit", function (e) {
        var form = e.target;
        if (!form || form.id !== "accion-chat-form") return;
        e.preventDefault();
        var text = document.getElementById("accion-chat-text");
        var mensaje = (text && text.value || "").trim();
        if (!currentActionChatPk || !mensaje) return;
        postAsForm("/mi-panel/api/tickets/" + currentActionChatPk + "/responder/", { comentario: mensaje })
            .then(function (res) {
                if (!res.ok) return;
                var hilo = accionPanel.querySelector(".resp-thread");
                if (hilo) {
                    hilo.insertAdjacentHTML("beforeend", '<div class="resp-bubble resp-bubble-usuario"><span class="resp-meta"><span class="resp-rol rol-usuario">Tú</span></span><div class="resp-body">' + esc(mensaje) + '</div></div>');
                }
                if (text) text.value = "";
            });
    });

    var currentEditPk = null;
    var imagenParaEliminar = null;

    function mostrarResultadoEdicion(guardado) {
        setAccion(guardado ? "#i-check-circle" : "#i-info", guardado ? "Cambios guardados" : "Edición cancelada");
        accionPanel.innerHTML = '<div class="edit-result" role="status"><p>' +
            (guardado ? 'La solicitud se actualizó correctamente.' : 'No se guardaron cambios en la solicitud.') +
            '</p><button type="button" class="btn btn-primary btn-sm" id="edit-result-close">Entendido</button></div>';
        currentEditPk = null;
        document.getElementById("edit-result-close").addEventListener("click", function () {
            if (guardado) window.location.reload();
            else { accionModal.classList.remove("open"); document.body.style.overflow = ""; }
        });
        if (guardado) setTimeout(function () { window.location.reload(); }, 2500);
    }

    function showEditar(pk, codigo) {
        currentEditPk = pk;
        imagenParaEliminar = null;
        setAccion("#i-edit", "Editar solicitud · " + (codigo || ""));
        accionPanel.innerHTML =
            '<p class="modal-note">Puedes editar el nombre, las observaciones y la imagen. La prioridad y la categoría no se pueden modificar.</p>' +
            '<form id="form-editar" class="form-grid" novalidate>' +
            '<div class="form-group span-2"><label for="e-titulo">Nombre del ticket <span class="req">*</span></label>' +
            '<input type="text" name="titulo" class="edit-titulo" id="e-titulo" required maxlength="200"></div>' +
            '<div class="form-group"><label>Prioridad</label><input type="text" class="edit-prioridad-dis disabled-val" id="e-prioridad" disabled></div>' +
            '<div class="form-group"><label>Categoría</label><input type="text" class="edit-categoria-dis disabled-val" id="e-categoria" disabled></div>' +
            '<div class="form-group span-2"><label for="e-descripcion">Observaciones</label><textarea name="descripcion" id="e-descripcion" class="edit-descripcion" rows="4"></textarea></div>' +
            '<div class="form-group span-2" id="img-upload-wrap">' +
            '<label>Imagen adjunta <span class="hint">(máx. 5 MB)</span></label>' +
            '<input type="file" name="imagen" id="e-imagen" class="edit-imagen" accept="image/*">' +
            '<div id="img-preview-box" class="img-preview-box" hidden></div>' +
            '</div>' +
            '<p id="edit-error" class="form-error-line" hidden></p>' +
            '<div class="modal-actions span-2">' +
            '<button type="submit" class="btn btn-primary btn-sm">Guardar cambios</button>' +
            '<button type="button" class="btn btn-cancel btn-sm" id="btn-edit-cancel">Cancelar</button>' +
            '</div></form>';
        fetch("/mi-panel/api/tickets/" + pk + "/info/", { headers: { "Accept": "application/json" } })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data.ok) {
                    document.getElementById("edit-error").textContent = data.error || "No se pudo cargar la solicitud.";
                    document.getElementById("edit-error").hidden = false;
                    return;
                }
                document.querySelector(".edit-titulo").value = data.ticket.titulo || "";
                document.querySelector(".edit-descripcion").value = data.ticket.descripcion || "";
                document.querySelector(".edit-prioridad-dis").value = data.ticket.prioridad_nombre || "";
                document.querySelector(".edit-categoria-dis").value = data.ticket.categoria_nombre || "";
                renderImagen(data.imagenes);
            })
            .catch(function () {
                document.getElementById("edit-error").textContent = "No se pudo cargar la solicitud.";
                document.getElementById("edit-error").hidden = false;
            });
    }

    function renderImagen(imagenes) {
        var box = document.getElementById("img-preview-box");
        if (!box) return;
        var lista = imagenes || [];
        if (!lista.length) {
            box.hidden = true;
            box.innerHTML = "";
            return;
        }
        var img = lista[0];
        box.hidden = false;
        box.innerHTML =
            '<div class="img-preview-item">' +
            '<img src="' + esc(img.url) + '" alt="' + esc(img.nombre) + '" />' +
            '<div class="img-preview-meta">' +
            '<span>' + esc(img.nombre) + '</span>' +
            '<button type="button" class="btn btn-cancel btn-sm" id="btn-del-img"><svg class="icon"><use href="#i-trash"/></svg> Eliminar imagen</button>' +
            '</div></div>';
        document.getElementById("btn-del-img").addEventListener("click", function () {
            imagenParaEliminar = img.pk;
            box.hidden = true;
            box.innerHTML = "";
            var file = document.getElementById("e-imagen");
            if (file) file.value = "";
        });
    }

    /* Previsualización local de la nueva imagen */
    document.addEventListener("change", function (e) {
        var file = e.target;
        if (!file || file.id !== "e-imagen") return;
        var box = document.getElementById("img-preview-box");
        if (!box) return;
        var f = file.files && file.files[0];
        if (!f || !f.type.startsWith("image/")) return;
        var reader = new FileReader();
        reader.onload = function (ev) {
            box.hidden = false;
            box.innerHTML =
                '<div class="img-preview-item">' +
                '<img src="' + ev.target.result + '" alt="Nueva imagen" />' +
                '<div class="img-preview-meta"><span>' + esc(f.name) + ' (nueva)</span></div></div>';
        };
        reader.readAsDataURL(f);
    });

    /* Cancelar edición */
    document.addEventListener("click", function (e) {
        if (e.target.closest("#btn-edit-cancel")) {
            mostrarResultadoEdicion(false);
        }
    });

    /* Guardar edición (delegado) — multipart para la imagen */
    document.addEventListener("submit", function (e) {
        var form = e.target;
        if (!form || form.id !== "form-editar") return;
        e.preventDefault();
        if (!currentEditPk) return;
        var errEl = document.getElementById("edit-error");
        errEl.hidden = true;
        var fd = new FormData();
        fd.append("titulo", form.querySelector(".edit-titulo").value);
        fd.append("descripcion", form.querySelector(".edit-descripcion").value);
        var imgFile = document.getElementById("e-imagen");
        if (imgFile && imgFile.files && imgFile.files[0]) fd.append("imagen", imgFile.files[0]);
        if (imagenParaEliminar) fd.append("eliminar_imagen", imagenParaEliminar);
        fetch("/mi-panel/api/tickets/" + currentEditPk + "/editar/", {
            method: "POST",
            headers: { "X-CSRFToken": csrf },
            body: fd
        })
            .then(function (r) { return r.json().catch(function () { return { ok: false, error: "Respuesta no válida." }; }); })
            .then(function (res) {
                if (res.ok) mostrarResultadoEdicion(true);
                else { errEl.textContent = res.error || "No se pudo guardar los cambios."; errEl.hidden = false; }
            })
            .catch(function () { errEl.textContent = "Error de conexión."; errEl.hidden = false; });
    });

    /* Cerrar / Eliminar (confirmación en panel) */
    function showConfirmar(kind, pk, codigo) {
        var esCerrar = (kind === "cerrar");
        if (abrirConfirmacion(
            esCerrar ? "#i-ban" : "#i-trash",
            esCerrar ? "Cerrar solicitud" : "Eliminar solicitud"
        )) {
            confirmarPanel.innerHTML =
                '<div class="confirm-box">' +
                '<button type="button" class="pv-confirm-close" id="btn-confirm-close" aria-label="Cerrar confirmación">&times;</button>' +
                '<span class="pv-confirm-icon" aria-hidden="true"><svg class="icon"><use href="' + (esCerrar ? '#i-check-circle' : '#i-trash') + '"/></svg></span>' +
                '<h3 class="pv-confirm-title">' + (esCerrar ? 'Cerrar solicitud' : 'Eliminar solicitud') + '</h3>' +
                '<p>' + (esCerrar
                    ? '¿Confirmas que deseas cerrar la solicitud <strong>' + esc(codigo) + '</strong>?'
                    : '¿Seguro que deseas <strong>eliminar</strong> la solicitud <strong>' + esc(codigo) + '</strong>? Se podrá recuperar desde tu papelera.') + '</p>' +
                '<p class="modal-note">' + (esCerrar
                    ? 'Al cerrarla no podrás editarla; el historial se conserva.'
                    : 'Se mueve a tu papelera y deja de contar en el contador de abiertas.') + '</p>' +
                '<p id="confirm-error" class="form-error-line" hidden></p>' +
                '<div class="modal-actions">' +
                '<button type="button" class="btn btn-cancel btn-sm" id="btn-confirm-yes">' + (esCerrar ? 'Sí, cerrar' : 'Sí, mover a la papelera') + '</button>' +
                '<button type="button" class="btn btn-outline btn-sm" id="btn-confirm-no">No, cancelar</button>' +
                '</div></div>';
            var confirmarSi = document.getElementById("btn-confirm-yes");
            var confirmarNo = document.getElementById("btn-confirm-no");
            var confirmarError = document.getElementById("confirm-error");
            document.getElementById("btn-confirm-close").addEventListener("click", cerrarConfirmacion);
            var confirmarUrl = "/mi-panel/api/tickets/" + pk + (esCerrar ? "/cerrar/" : "/eliminar/");
            confirmarNo.addEventListener("click", cerrarConfirmacion);
            confirmarSi.addEventListener("click", function () {
                confirmarError.hidden = true;
                postAsForm(confirmarUrl, {}).then(function (res) {
                    if (res.ok) window.location.reload();
                    else { confirmarError.textContent = res.error || "No se pudo completar la acción."; confirmarError.hidden = false; }
                }).catch(function () {
                    confirmarError.textContent = "Error de conexión.";
                    confirmarError.hidden = false;
                });
            });
            return;
        }
        setAccion(esCerrar ? "#i-ban" : "#i-trash", esCerrar ? "Cerrar solicitud" : "Cancelar solicitud");
        accionPanel.innerHTML =
            '<div class="confirm-box">' +
            '<p>' + (esCerrar
                ? '¿Confirmas que deseas cerrar la solicitud <strong>' + esc(codigo) + '</strong>?'
                : '¿Seguro que deseas <strong>cancelar</strong> la solicitud <strong>' + esc(codigo) + '</strong>? Se podrá recuperar desde tu papelera.') + '</p>' +
            '<p class="modal-note">' + (esCerrar
                ? "Al cerrarla no podrás editarla; el historial se conserva."
                : "Se mueve a tu papelera y deja de contar en el contador de abiertas. Si te equivocaste, la restauras tú mismo desde Papelera.") + '</p>' +
            '<p id="confirm-error" class="form-error-line" hidden></p>' +
            '<div class="modal-actions">' +
            '<button type="button" class="btn btn-cancel btn-sm" id="btn-confirm-yes">' + (esCerrar ? "Sí, cerrar" : "Sí, mover a la papelera") + '</button>' +
            '<button type="button" class="btn btn-outline btn-sm" id="btn-confirm-no">No, cancelar</button>' +
            '</div></div>';
        var yesBtn = document.getElementById("btn-confirm-yes");
        var noBtn = document.getElementById("btn-confirm-no");
        var errEl = document.getElementById("confirm-error");
        var url = "/mi-panel/api/tickets/" + pk + (esCerrar ? "/cerrar/" : "/eliminar/");
        function cancelar() {
            accionPanel.innerHTML = '<p class="empty-hint">Acción cancelada.</p>';
            setAccion("#i-ticket", "Acción de la solicitud");
        }
        noBtn.addEventListener("click", cancelar);
        yesBtn.addEventListener("click", function () {
            errEl.hidden = true;
            postAsForm(url, {})
                .then(function (res) {
                    if (res.ok) window.location.reload();
                    else { errEl.textContent = res.error || "No se pudo completar la acción."; errEl.hidden = false; }
                })
                .catch(function () { errEl.textContent = "Error de conexión."; errEl.hidden = false; });
        });
    }

    /* Rueda sobre la tabla: mueve las filas solo cuando queda recorrido en
       esa dirección; al llegar al tope o al fondo deja pasar el evento para
       que la página siga haciendo scroll con normalidad. */
    document.querySelectorAll(".tickets-table-wrap").forEach(function (box) {
        box.addEventListener("wheel", function (e) {
            if (e.deltaY === 0 || box.scrollHeight <= box.clientHeight + 1) return;
            var arriba = box.scrollTop <= 0;
            var abajo = box.scrollTop + box.clientHeight >= box.scrollHeight - 1;
            if ((e.deltaY < 0 && arriba) || (e.deltaY > 0 && abajo)) return;
            e.preventDefault();
            var step = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * box.clientHeight : e.deltaY;
            box.scrollTop += step;
        }, { passive: false });
    });

    /* Mantener el menú fuera del recorte de la tabla y dentro de la pantalla. */
    function menusSolicitud() { return document.querySelectorAll(".pv-row-menu"); }
    function colocarMenu(menu) {
        if (!menu.open) return;
        var boton = menu.querySelector("summary"), panel = menu._panelSolicitud;
        if (!boton || !panel) return;
        var rect = boton.getBoundingClientRect();
        var ancho = panel.offsetWidth, alto = panel.offsetHeight, margen = 8;
        var izquierda = Math.max(margen, Math.min(rect.right - ancho, window.innerWidth - ancho - margen));
        var abajo = rect.bottom + 4;
        var arriba = rect.top - alto - 4;
        panel.style.left = izquierda + "px";
        panel.style.top = Math.max(margen, abajo + alto <= window.innerHeight - margen ? abajo : arriba) + "px";
    }
    document.addEventListener("toggle", function (event) {
            var menu = event.target;
            if (!menu.matches || !menu.matches(".pv-row-menu")) return;
            var panel = menu._panelSolicitud || menu.querySelector(".pv-row-menu-popover");
            if (!panel) return;
            menu._panelSolicitud = panel;
            if (!menu.open) {
                panel.classList.remove("pv-menu-flotante");
                panel.style.left = "";
                panel.style.top = "";
                menu.appendChild(panel);
                return;
            }
            menusSolicitud().forEach(function (otro) { if (otro !== menu) otro.open = false; });
            panel.classList.add("pv-menu-flotante");
            document.body.appendChild(panel);
            colocarMenu(menu);
    }, true);
    window.addEventListener("resize", function () { menusSolicitud().forEach(colocarMenu); });
    document.addEventListener("scroll", function () { menusSolicitud().forEach(colocarMenu); }, true);
    document.addEventListener("click", function (e) {
        menusSolicitud().forEach(function (menu) { if (menu.open && !menu.contains(e.target) && menu._panelSolicitud && !menu._panelSolicitud.contains(e.target)) menu.open = false; });
    });
    document.addEventListener("keydown", function (e) {
        if (e.key !== "Escape") return;
        menusSolicitud().forEach(function (menu) {
            if (menu.open) { menu.open = false; menu.querySelector("summary").focus(); }
        });
    });

    /* Delegación de acciones de fila de la tabla */
    document.addEventListener("click", function (e) {
        var btn = e.target.closest("[data-action]");
        if (!btn) return;
        var accion = btn.getAttribute("data-action");
        var pk = btn.getAttribute("data-pk");
        var codigo = btn.getAttribute("data-codigo") || "";
        menusSolicitud().forEach(function (menu) {
            if (menu.open && menu._panelSolicitud && menu._panelSolicitud.contains(btn)) menu.open = false;
        });
        e.preventDefault();
        if (accion === "respuestas") {
            showRespuestas(pk, codigo);
            abrirAccion();
        } else if (accion === "editar") {
            showEditar(pk, codigo);
            abrirAccion();
        } else if (accion === "cerrar") {
            showConfirmar("cerrar", pk, codigo);
        } else if (accion === "eliminar") {
            showConfirmar("eliminar", pk, codigo);
        }
    });
})();
