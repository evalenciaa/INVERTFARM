/* Carga bloques pequeños al acercarse al final de una tabla de inventario. */
document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.carga-progresiva[data-url]').forEach((sentinela) => {
        const destino = document.getElementById(sentinela.dataset.target);
        if (!destino) return;

        let cargando = false;
        let haySiguiente = true;
        const estado = document.createElement('span');
        const boton = document.createElement('button');
        boton.type = 'button';
        boton.className = 'btn btn-secondary btn-sm ms-2';
        boton.textContent = 'Cargar más';
        sentinela.replaceChildren(estado, boton);

        const actualizarEstado = (mensaje) => {
            estado.textContent = mensaje;
        };

        let observador;
        const cargarSiguiente = async () => {
            if (cargando || !haySiguiente) return;
            cargando = true;
            boton.disabled = true;
            actualizarEstado('Cargando más registros…');

            try {
                const url = new URL(sentinela.dataset.url, window.location.origin);
                if (sentinela.dataset.query) {
                    new URLSearchParams(sentinela.dataset.query).forEach((valor, llave) => {
                        url.searchParams.set(llave, valor);
                    });
                }
                url.searchParams.set('page', sentinela.dataset.page);
                if (sentinela.dataset.mes) url.searchParams.set('mes', sentinela.dataset.mes);
                const respuesta = await fetch(url, {
                    headers: {'X-Requested-With': 'XMLHttpRequest'},
                    credentials: 'same-origin',
                });
                if (!respuesta.ok) throw new Error(`HTTP ${respuesta.status}`);

                destino.insertAdjacentHTML('beforeend', await respuesta.text());
                const contador = document.getElementById(sentinela.dataset.countTarget);
                if (contador) {
                    const filas = destino.querySelectorAll(sentinela.dataset.rowSelector).length;
                    contador.innerHTML = `Mostrando <strong>${filas}</strong> de <strong>${sentinela.dataset.total}</strong> ${sentinela.dataset.nombre}`;
                }

                haySiguiente = respuesta.headers.get('X-Has-Next') === 'true';
                if (haySiguiente) {
                    sentinela.dataset.page = respuesta.headers.get('X-Next-Page');
                    actualizarEstado('Desplázate para cargar más registros o usa el botón.');

                    // Reiniciar la observación obliga a evaluar el nuevo lugar del indicador.
                    // Sin esto algunos navegadores no disparan otra entrada al crecer la tabla.
                    if (observador) {
                        observador.unobserve(sentinela);
                        requestAnimationFrame(() => observador.observe(sentinela));
                    }
                } else {
                    observador?.disconnect();
                    sentinela.remove();
                }
            } catch (error) {
                console.error('No fue posible cargar el siguiente bloque.', error);
                actualizarEstado('No fue posible cargar más registros. Intenta de nuevo.');
                boton.disabled = false;
            } finally {
                cargando = false;
                if (haySiguiente && sentinela.isConnected) boton.disabled = false;
            }

        };

        boton.addEventListener('click', cargarSiguiente);
        actualizarEstado('Desplázate para cargar más registros o usa el botón.');

        if ('IntersectionObserver' in window) {
            observador = new IntersectionObserver(([entrada]) => {
                if (entrada.isIntersecting) cargarSiguiente();
            }, {rootMargin: '600px 0px'});
            observador.observe(sentinela);
        }
    });
});
