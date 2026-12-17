/* Avisos no bloqueantes y estados de carga compartidos por los módulos. */
(function () {
    'use strict';

    const tipos = new Set(['success', 'error', 'warning', 'info']);
    const origen = document.currentScript && document.currentScript.src;
    if (origen && !document.querySelector('link[data-ux-feedback]')) {
        const estilos = document.createElement('link');
        estilos.rel = 'stylesheet';
        estilos.dataset.uxFeedback = 'true';
        estilos.href = origen.replace('/js/ux_feedback.js', '/css/ux_feedback.css');
        document.head.appendChild(estilos);
    }

    function contenedor() {
        let nodo = document.getElementById('ux-notificaciones');
        if (!nodo) {
            nodo = document.createElement('div');
            nodo.id = 'ux-notificaciones';
            nodo.className = 'ux-notificaciones';
            nodo.setAttribute('aria-live', 'polite');
            nodo.setAttribute('aria-atomic', 'true');
            document.body.appendChild(nodo);
        }
        return nodo;
    }

    function inferirTipo(mensaje) {
        const texto = String(mensaje).toLowerCase();
        if (texto.includes('error') || texto.includes('no fue posible') || texto.includes('no se pudo')) return 'error';
        if (texto.includes('advert') || texto.includes('selecciona') || texto.includes('ingresa')) return 'warning';
        if (texto.includes('correctamente') || texto.includes('exitos')) return 'success';
        return 'info';
    }

    window.mostrarNotificacion = function (mensaje, tipo = 'info', duracion = 5000) {
        const nivel = tipos.has(tipo) ? tipo : inferirTipo(mensaje);
        const aviso = document.createElement('div');
        aviso.className = `ux-notificacion ux-notificacion--${nivel}`;
        aviso.setAttribute('role', nivel === 'error' ? 'alert' : 'status');
        aviso.innerHTML = '<span class="ux-notificacion__mensaje"></span><button type="button" class="ux-notificacion__cerrar" aria-label="Cerrar aviso">×</button>';
        aviso.querySelector('.ux-notificacion__mensaje').textContent = String(mensaje).replace(/[✅❌⚠️✓✗]/g, '').trim();
        const cerrar = () => aviso.remove();
        aviso.querySelector('.ux-notificacion__cerrar').addEventListener('click', cerrar);
        contenedor().appendChild(aviso);
        window.setTimeout(cerrar, duracion);
    };

    window.setEstadoCarga = function (elemento, cargando, texto = 'Cargando…') {
        if (!elemento) return;
        if (cargando) {
            elemento.dataset.uxTextoOriginal = elemento.innerHTML;
            elemento.disabled = true;
            elemento.setAttribute('aria-busy', 'true');
            elemento.innerHTML = `<i class="fas fa-spinner fa-spin" aria-hidden="true"></i> ${texto}`;
        } else {
            if (elemento.dataset.uxTextoOriginal) elemento.innerHTML = elemento.dataset.uxTextoOriginal;
            elemento.disabled = false;
            elemento.removeAttribute('aria-busy');
        }
    };

    // Conserva compatibilidad con scripts antiguos, pero evita alertas bloqueantes.
    window.alert = function (mensaje) {
        window.mostrarNotificacion(mensaje, inferirTipo(mensaje));
    };
})();
