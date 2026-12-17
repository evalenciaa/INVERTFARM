// ===== VARIABLES GLOBALES =====
let currentPage = 1;
const itemsPerPage = 25;
let salidasData = [];
let recetasData = [];
let charts = {};
let totalSalidasHistorial = 0;
const reportesCargados = new Set();
let pacientesFrecuentesData = [];
let topMedicamentosData = [];
let tendenciasData = null;

function parametrosPeriodo() {
    const params = new URLSearchParams();
    const fechaInicio = document.getElementById('fechaInicio')?.value || '';
    const fechaFin = document.getElementById('fechaFin')?.value || '';
    if (fechaInicio) params.append('fecha_inicio', fechaInicio);
    if (fechaFin) params.append('fecha_fin', fechaFin);
    return params;
}

async function obtenerTodasSalidasReporte() {
    const datos = [];
    const parametros = parametrosPeriodo();
    let pagina = 1;
    let totalPaginas = 1;

    while (pagina <= totalPaginas) {
        const params = new URLSearchParams(parametros);
        params.set('page', pagina);
        params.set('page_size', 100);
        const respuesta = await fetch(`/api/reportes/salidas/?${params.toString()}`);
        const resultado = await respuesta.json();
        if (!respuesta.ok || !resultado.success) {
            throw new Error(resultado.error || 'No fue posible obtener todas las salidas para exportar.');
        }
        datos.push(...(resultado.data || []));
        totalPaginas = Number(resultado.total_pages || 1);
        pagina += 1;
    }
    return datos;
}

// ===== INICIALIZACIÓN =====
document.addEventListener('DOMContentLoaded', function() {
    initializeTabs();
    initializeEventListeners();
    setDefaultDates();

    loadData();
});


// ===== CARGAR DATOS =====

async function loadData() {
    try {
        const query = parametrosPeriodo().toString();
        const dataKPIs = await (await fetch(`/api/reportes/kpis/?${query}`)).json();

        if (dataKPIs.success) {
            const kpis = dataKPIs.kpis;
            animateValue('totalSalidas', 0, kpis.total_salidas, 1500);
            animateValue('totalMedicamentos', 0, kpis.total_medicamentos, 1500);
            animateValue('totalPacientes', 0, kpis.total_pacientes, 1500);
            animateValue('valorTotal', 0, kpis.valor_total, 1500, true);
            animateValue('totalInstituciones', 0, kpis.total_instituciones, 1500);
        }

        reportesCargados.clear();
        currentPage = 1;
        await loadTabContent(getActiveTab(), true);
        return true;

    } catch (error) {
        console.error('Error cargando datos:', error);
        showNotification('Error al cargar los datos', 'error');
        return false;
    }
}

function initializeTabs() {
    const tabButtons = document.querySelectorAll('.tab-btn');
    const tabContents = document.querySelectorAll('.tab-content');
    
    tabButtons.forEach(button => {
        button.addEventListener('click', () => {
            const tabId = button.getAttribute('data-tab');
            
            // Remover clase active de todos
            tabButtons.forEach(btn => {
                btn.classList.remove('active');
                btn.setAttribute('aria-selected', 'false');
            });
            tabContents.forEach(content => {
                content.classList.remove('active');
                content.hidden = true;
            });
            
            // Activar tab seleccionado
            button.classList.add('active');
            button.setAttribute('aria-selected', 'true');
            const contenidoActivo = document.getElementById(`tab-${tabId}`);
            contenidoActivo.classList.add('active');
            contenidoActivo.hidden = false;
            
            // Cargar contenido del tab
            loadTabContent(tabId).catch(error => {
                console.error(`Error cargando la pestaña ${tabId}:`, error);
                showNotification(error.message || 'No fue posible cargar esta vista.', 'error');
            });
        });
    });
}

// ===== GENERAR DATOS SIMULADOS =====
function generateMockData() {
    const medicamentos = [
        'Paracetamol 500mg', 'Ibuprofeno 400mg', 'Amoxicilina 500mg',
        'Omeprazol 20mg', 'Losartán 50mg', 'Metformina 850mg',
        'Atorvastatina 20mg', 'Salbutamol Inhalador', 'Diclofenaco Gel',
        'Ranitidina 150mg', 'Captopril 25mg', 'Clonazepam 2mg'
    ];
    
    const pacientes = [
        'Juan Pérez García', 'María López Martínez', 'Carlos Rodríguez Sánchez',
        'Ana González Fernández', 'Luis Hernández Torres', 'Carmen Díaz Ruiz',
        'José Martín Gómez', 'Isabel Jiménez Moreno', 'Francisco Álvarez Castro',
        'Laura Romero Ortiz'
    ];
    
    const responsables = [
        'Dr. Roberto Méndez', 'Dra. Patricia Flores', 'Enf. Miguel Ángel Ruiz',
        'Dra. Sofía Ramírez'
    ];
    
    const data = [];
    const today = new Date();
    
    for (let i = 0; i < 150; i++) {
        const fecha = new Date(today);
        fecha.setDate(fecha.getDate() - Math.floor(Math.random() * 90));
        
        data.push({
            id: 1000 + i,
            fecha: fecha.toISOString().split('T')[0],
            hora: `${String(Math.floor(Math.random() * 12) + 8).padStart(2, '0')}:${String(Math.floor(Math.random() * 60)).padStart(2, '0')}`,
            medicamento: medicamentos[Math.floor(Math.random() * medicamentos.length)],
            cantidad: Math.floor(Math.random() * 10) + 1,
            paciente: pacientes[Math.floor(Math.random() * pacientes.length)],
            responsable: responsables[Math.floor(Math.random() * responsables.length)],
            valor: Math.floor(Math.random() * 500) + 50
        });
    }
    
    return data.sort((a, b) => new Date(b.fecha) - new Date(a.fecha));
}

// ===== ACTUALIZAR KPIs =====
function updateKPIs() {
    const totalSalidas = salidasData.length;
    const totalMedicamentos = salidasData.reduce((sum, item) => sum + item.cantidad, 0);
    const pacientesUnicos = new Set(salidasData.map(item => item.paciente)).size;
    const valorTotal = salidasData.reduce((sum, item) => sum + item.valor, 0);
    
    animateValue('totalSalidas', 0, totalSalidas, 1500);
    animateValue('totalMedicamentos', 0, totalMedicamentos, 1500);
    animateValue('totalPacientes', 0, pacientesUnicos, 1500);
    animateValue('valorTotal', 0, valorTotal, 1500, true);
}

// ===== ANIMACIÓN DE NÚMEROS =====
function animateValue(id, start, end, duration, isCurrency = false) {
    const element = document.getElementById(id);
    const range = end - start;
    const startTime = performance.now();
    
    function update(currentTime) {
        const elapsed = currentTime - startTime;
        const progress = Math.min(elapsed / duration, 1);
        
        const current = Math.floor(start + (range * progress));
        
        if (isCurrency) {
            element.textContent = `$${current.toLocaleString()}`;
        } else {
            element.textContent = current.toLocaleString();
        }
        
        if (progress < 1) {
            requestAnimationFrame(update);
        }
    }
    
    requestAnimationFrame(update);
}

// ===== CARGAR CONTENIDO POR TAB =====
async function loadTabContent(tabId, forzarRecarga = false) {
    if (reportesCargados.has(tabId) && !forzarRecarga) return;
    switch(tabId) {
        case 'historial':
            await loadHistorialPage(currentPage);
            break;
        case 'medicamentos':
            await loadMedicamentosCharts();
            break;
        case 'pacientes':
            await loadPacientesCharts();
            break;
        case 'tendencias':
            await loadTendenciasCharts();
            break;
        case 'lento-movimiento':
            await loadLentoMovimientoTable();
            break;
        case 'registro-recetas':
            await loadRegistroRecetasTable();
            break;
    }
    reportesCargados.add(tabId);
}

// ===== TAB 1: HISTORIAL DE SALIDAS =====
async function loadHistorialPage(pagina) {
    const tbody = document.getElementById('tableSalidasBody');
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="12" class="empty-table-message">Cargando historial…</td></tr>';
    try {
        const params = parametrosPeriodo();
        params.set('page', pagina);
        params.set('page_size', itemsPerPage);
        const response = await fetch(`/api/reportes/salidas/?${params.toString()}`);
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.error || 'No fue posible cargar el historial.');
        salidasData = data.data;
        totalSalidasHistorial = data.total;
        currentPage = data.page;
        renderHistorialTable(salidasData);
        reportesCargados.add('historial');
    } catch (error) {
        console.error('Error cargando historial:', error);
        tbody.innerHTML = '<tr><td colspan="12" class="empty-table-message">No fue posible cargar el historial.</td></tr>';
        showNotification(error.message, 'error');
    }
}

function renderHistorialTable(data) {
    const tbody = document.getElementById('tableSalidasBody');
    if (!data.length) {
        tbody.innerHTML = '<tr><td colspan="12" class="empty-table-message">No hay salidas para el periodo seleccionado.</td></tr>';
        updatePagination(totalSalidasHistorial);
        return;
    }
    
    // Generar HTML
    tbody.innerHTML = data.map(item => `
        <tr>
            <td><strong>#${item.id}</strong></td>
            <td>${formatDate(item.fecha)}</td>
            <td>${item.clave || 'N/A'}</td>
            <td><strong>${item.medicamento}</strong></td>
            <td>${item.lote || 'N/A'}</td>
            <td>${item.caducidad && item.caducidad !== 'N/A' ? formatDate(item.caducidad) : 'N/A'}</td>
            <td><span class="badge badge-success">${item.cantidad} unidades</span></td>
            <td>${item.tipo === 'Transferencia' ? item.destino : item.paciente}</td>
            <td>${item.responsable}</td>
            <td><span class="badge ${item.tipo_badge}">${item.tipo}</span></td>
            <td><strong>$${Number(item.valor || 0).toLocaleString()}</strong></td>
            <td>
                <button class="btn-action" onclick="verDetalle('${item.pdf_url || ''}')" title="Ver comprobante">
                    <i class="fas fa-eye"></i>
                </button>
            </td>
        </tr>
    `).join('');
    
    // Actualizar paginación
    updatePagination(totalSalidasHistorial);
}

// ===== TAB 2: MEDICAMENTOS MÁS DISPENSADOS =====
function etiquetaInicialMedicamento(descripcion, limite = 32) {
  const texto = String(descripcion || '').replace(/\s+/g, ' ').trim();
  const inicio = texto.split(/[.;]/, 1)[0].trim();
  return inicio.length > limite ? `${inicio.slice(0, limite).trimEnd()}…` : inicio;
}

async function loadMedicamentosCharts() {
  const respuesta = await fetch(`/api/reportes/medicamentos-top/?${parametrosPeriodo().toString()}`);
  const resultado = await respuesta.json();
  if (!respuesta.ok || !resultado.success) {
    throw new Error(resultado.error || 'No fue posible cargar los medicamentos más dispensados.');
  }
  topMedicamentosData = resultado.data || [];
  const topMedicamentos = topMedicamentosData.map(item => [item.medicamento, item.cantidad]);

  // Destruir gráfica anterior si existe
  if (charts.medicamentos) {
    charts.medicamentos.destroy();
  }

  const coloresRanking = [
    '#d4af37', // oro
    '#c0c0c0', // plata
    '#cd7f32', // bronce
    'rgba(117,0,0,0.85)',
    'rgba(117,0,0,0.75)',
    'rgba(117,0,0,0.65)',
    'rgba(117,0,0,0.55)',
    'rgba(117,0,0,0.45)',
    'rgba(117,0,0,0.35)',
    'rgba(117,0,0,0.25)'
  ];

  const selector = document.getElementById('chartTypeMed');
  const tipoInicial = selector?.value || 'bar';

  const buildData = () => ({
    labels: topMedicamentos.map(i => etiquetaInicialMedicamento(i[0])),
    datasets: [{
      label: 'Unidades Dispensadas',
      data: topMedicamentos.map(i => i[1]),
      backgroundColor: coloresRanking.slice(0, topMedicamentos.length),
      borderColor: coloresRanking.slice(0, topMedicamentos.length),
      borderWidth: 1,
      borderRadius: 8
    }]
  });

  const buildOptions = (tipoSeleccionado) => {
    const isHorizontal = (tipoSeleccionado === 'barHorizontal');
    const isPieLike = (tipoSeleccionado === 'pie' || tipoSeleccionado === 'doughnut');

    // Opciones base
    const opts = {
        responsive: true,
        maintainAspectRatio: false,
        devicePixelRatio: 3,   // <-- clave para que el canvas salga HD
        plugins: {
            legend: { display: false },
            title: { display: false },
            tooltip: {
                callbacks: {
                    title: (items) => topMedicamentos[items[0].dataIndex][0]
                }
            }
        }
    };


    // Pie / doughnut no usan scales
    if (isPieLike) return opts;

    // Barras (vertical u horizontal)
    opts.indexAxis = isHorizontal ? 'y' : 'x';
    opts.scales = {
      // En horizontal: X = valores, Y = categorías
      // En vertical:   Y = valores, X = categorías
      x: isHorizontal
        ? { beginAtZero: true, ticks: { font: { size: 12, weight: 'bold' } } }
        : { ticks: { font: { size: 11 }, maxRotation: 45, minRotation: 45 } },

      y: isHorizontal
        ? { ticks: { font: { size: 11 } } }
        : { beginAtZero: true, ticks: { font: { size: 12, weight: 'bold' } } }
    };

    return opts;
  };

  const getChartType = (tipoSeleccionado) => {
    // Chart.js v4: horizontalBar NO existe; es bar + indexAxis:'y'
    if (tipoSeleccionado === 'barHorizontal') return 'bar';
    return tipoSeleccionado; // 'bar' | 'pie' | 'doughnut'
  };

  // Crear gráfica
  const ctx = document.getElementById('chartMedicamentos').getContext('2d');
  charts.medicamentos = new Chart(ctx, {
    type: getChartType(tipoInicial),
    data: buildData(),
    options: buildOptions(tipoInicial)
  });

  // Generar ranking
  loadRankingMedicamentos(topMedicamentos);

  // Cambio de tipo (sin duplicar listeners)
  if (selector) {
    selector.onchange = function () {
      const tipo = this.value;

      charts.medicamentos.config.type = getChartType(tipo);
      charts.medicamentos.options = buildOptions(tipo);

      charts.medicamentos.update();
    };
  }
}

// ===== RANKING DE MEDICAMENTOS =====
function loadRankingMedicamentos(topMedicamentos) {
    const rankingContainer = document.getElementById('rankingMedicamentos');
    
    rankingContainer.innerHTML = topMedicamentos.map((item, index) => {
        let rankClass = 'default';
        if (index === 0) rankClass = 'gold';
        else if (index === 1) rankClass = 'silver';
        else if (index === 2) rankClass = 'bronze';
        
        return `
            <div class="ranking-item">
                <div class="ranking-number ${rankClass}">${index + 1}</div>
                <div class="ranking-info">
                    <div class="ranking-name">${item[0]}</div>
                    <div class="ranking-detail">${item[1]} unidades dispensadas</div>
                </div>
                <div class="ranking-value">${item[1]}</div>
            </div>
        `;
    }).join('');
}

// ===== TAB 3: PACIENTES FRECUENTES =====
async function loadPacientesCharts() {
    const respuesta = await fetch(`/api/reportes/pacientes-frecuentes/?${parametrosPeriodo().toString()}`);
    const resultado = await respuesta.json();
    if (!respuesta.ok || !resultado.success) {
        throw new Error(resultado.error || 'No fue posible cargar los pacientes frecuentes.');
    }
    pacientesFrecuentesData = resultado.data;
    const topPacientes = resultado.data.map(item => [item.paciente, item.visitas]);
    
    // Destruir gráfica anterior
    if (charts.pacientes) {
        charts.pacientes.destroy();
    }
    
    // Crear gráfica de dona
    const ctx = document.getElementById('chartPacientes').getContext('2d');
    charts.pacientes = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: topPacientes.map(item => item[0]),
            datasets: [{
                data: topPacientes.map(item => item[1]),
                backgroundColor: [
                    '#667eea', '#764ba2', '#f093fb', '#f5576c',
                    '#4facfe', '#00f2fe', '#fa709a', '#fee140',
                    '#30cfd0', '#330867'
                ],
                borderWidth: 3,
                borderColor: 'white'
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            devicePixelRatio: 3,
            plugins: {
                legend: {
                    position: 'right',
                    labels: {
                        font: {
                            size: 11
                        },
                        padding: 15
                    }
                }
            }
        }
    });
    
    // Cargar tabla de pacientes
    loadPacientesTable(resultado.data);
}

// ===== TABLA DE PACIENTES =====
function loadPacientesTable(pacientes) {
    const tbody = document.getElementById('tablePacientesBody');
    
    tbody.innerHTML = pacientes.map((item, index) => `
        <tr>
            <td><strong>${index + 1}</strong></td>
            <td>${escapeHtml(item.paciente)}</td>
            <td><span class="badge badge-success">${item.visitas} visitas</span></td>
            <td>${item.medicamentos} medicamentos</td>
            <td>${formatDate(item.ultima_visita)}</td>
            <td><strong>$${Number(item.gasto_total || 0).toLocaleString()}</strong></td>
            <td>
                <button class="btn-action ver-detalle-paciente" type="button" data-paciente-id="${item.paciente_id}" title="Ver medicamentos dispensados" aria-label="Ver medicamentos dispensados a ${escapeHtml(item.paciente)}">
                    <i class="fas fa-eye"></i>
                </button>
            </td>
        </tr>
    `).join('');

    tbody.querySelectorAll('.ver-detalle-paciente').forEach((boton) => {
        boton.addEventListener('click', () => mostrarDetallePaciente(boton.dataset.pacienteId));
    });
}

function escapeHtml(valor) {
    const nodo = document.createElement('div');
    nodo.textContent = valor ?? '';
    return nodo.innerHTML;
}

function mostrarDetallePaciente(pacienteId) {
    const paciente = pacientesFrecuentesData.find(
        item => String(item.paciente_id) === String(pacienteId)
    );
    if (!paciente) return;

    const titulo = document.getElementById('titulo-detalle-paciente');
    const descripcion = document.getElementById('descripcion-detalle-paciente');
    const cuerpo = document.getElementById('detallePacienteBody');
    titulo.textContent = `Medicamentos dispensados a ${paciente.paciente}`;
    descripcion.textContent = 'Concentrado de recetas surtidas dentro del periodo seleccionado.';

    const detalle = paciente.detalle_medicamentos || [];
    cuerpo.innerHTML = detalle.length
        ? detalle.map(item => `
            <tr>
                <td>${escapeHtml(item.clave || 'Sin clave')}</td>
                <td>${escapeHtml(item.medicamento)}</td>
                <td>${Number(item.cantidad || 0).toLocaleString()} unidades</td>
            </tr>
        `).join('')
        : '<tr><td colspan="3" class="empty-table-message">No hay medicamentos dispensados en este periodo.</td></tr>';

    document.getElementById('modal-overlay-detalle-paciente').style.display = 'block';
    document.getElementById('modal-detalle-paciente').style.display = 'flex';
}

function cerrarDetallePaciente() {
    document.getElementById('modal-overlay-detalle-paciente').style.display = 'none';
    document.getElementById('modal-detalle-paciente').style.display = 'none';
}

// ===== TAB 4: TENDENCIAS TEMPORALES =====
async function loadTendenciasCharts() {
    const selectorAnio = document.getElementById('yearSelector');
    const anioActual = new Date().getFullYear();
    const anioSeleccionado = Number(selectorAnio?.value || anioActual);
    const parametros = new URLSearchParams({anio: anioSeleccionado});
    const respuesta = await fetch(`/api/reportes/tendencias/?${parametros.toString()}`);
    const resultado = await respuesta.json();
    if (!respuesta.ok || !resultado.success) {
        throw new Error(resultado.error || 'No fue posible cargar las tendencias.');
    }
    tendenciasData = resultado;
    configurarSelectorTendencias(resultado);
    actualizarNotaTendencias(resultado);
    loadTendenciasMensuales(tendenciasData);
    loadDistribucionDias(tendenciasData);
    // La fecha de receta no almacena hora; no se infiere una distribución falsa.
    loadHorasPico({horas: []});
}

function configurarSelectorTendencias(datos) {
    const selector = document.getElementById('yearSelector');
    if (!selector) return;

    const anioSeleccionado = String(datos.anio || new Date().getFullYear());
    const anioActual = String(new Date().getFullYear());
    selector.innerHTML = (datos.anios_disponibles || []).map(anio => {
        const enCurso = String(anio) === anioActual;
        return `<option value="${anio}"${String(anio) === anioSeleccionado ? ' selected' : ''}>${anio}${enCurso ? ' (en curso)' : ''}</option>`;
    }).join('');
}

function actualizarNotaTendencias(datos) {
    const nota = document.getElementById('tendenciasFechaCorte');
    if (!nota) return;
    const fecha = datos.fecha_corte ? new Date(`${datos.fecha_corte}T12:00:00`) : null;
    const formato = fecha
        ? fecha.toLocaleDateString('es-MX', {day: '2-digit', month: 'long', year: 'numeric'})
        : '';
    nota.textContent = datos.en_curso
        ? `Año en curso: información disponible hasta el ${formato}.`
        : `Periodo anual: del 01 de enero al 31 de diciembre de ${datos.anio}.`;
}

// ===== TENDENCIAS MENSUALES =====
function loadTendenciasMensuales(datos) {
    const mesesLabels = datos.meses || [];
    const mesesData = datos.totales || [];
    
    if (charts.tendencias) {
        charts.tendencias.destroy();
    }
    
    const ctx = document.getElementById('chartTendencias').getContext('2d');
    charts.tendencias = new Chart(ctx, {
        type: 'line',
        data: {
            labels: mesesLabels,
            datasets: [{
                label: 'Salidas de Medicamentos',
                data: mesesData,
                borderColor: '#10493E',
                backgroundColor: 'rgba(16, 73, 62, 0.1)',
                tension: 0.4,
                fill: true,
                borderWidth: 3,
                pointRadius: 6,
                pointBackgroundColor: '#10493E',
                pointBorderColor: 'white',
                pointBorderWidth: 2,
                pointHoverRadius: 8
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            devicePixelRatio: 3,
            plugins: {
                legend: {
                    display: true,
                    position: 'top'
                }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: {
                        font: {
                            size: 12,
                            weight: 'bold'
                        }
                    }
                }
            }
        }
    });
}

// ===== DISTRIBUCIÓN POR DÍAS =====
function loadDistribucionDias(datos) {
    const diasLabels = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];
    const diasData = datos.dias_semana || new Array(7).fill(0);
    
    if (charts.diasSemana) {
        charts.diasSemana.destroy();
    }
    
    const ctx = document.getElementById('chartDiasSemana').getContext('2d');
    charts.diasSemana = new Chart(ctx, {
        type: 'polarArea',
        data: {
            labels: diasLabels,
            datasets: [{
                data: diasData,
                backgroundColor: [
                    'rgba(102, 126, 234, 0.8)',
                    'rgba(118, 75, 162, 0.8)',
                    'rgba(240, 147, 251, 0.8)',
                    'rgba(245, 87, 108, 0.8)',
                    'rgba(79, 172, 254, 0.8)',
                    'rgba(0, 242, 254, 0.8)',
                    'rgba(250, 112, 154, 0.8)'
                ]
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            devicePixelRatio: 3,
            plugins: {
                legend: {
                    position: 'bottom'
                }
            }
        }
    });
}

// ===== HORAS PICO =====
function loadHorasPico(datos = {}) {
    const canvas = document.getElementById('chartHoras');
    const horasRegistradas = datos.horas || [];
    const avisoId = 'aviso-sin-horas';
    const avisoAnterior = document.getElementById(avisoId);
    if (!horasRegistradas.length) {
        if (charts.horas) charts.horas.destroy();
        canvas.hidden = true;
        if (!avisoAnterior) {
            const aviso = document.createElement('p');
            aviso.id = avisoId;
            aviso.className = 'empty-table-message';
            aviso.textContent = 'No hay hora de dispensación registrada para este periodo.';
            canvas.parentElement.appendChild(aviso);
        }
        return;
    }
    canvas.hidden = false;
    if (avisoAnterior) avisoAnterior.remove();
    const horasData = new Array(12).fill(0); // 8 AM a 8 PM
    const horasLabels = [];
    
    for (let i = 8; i <= 19; i++) {
        horasLabels.push(`${i}:00`);
    }
    
    (datos.horas || []).forEach(({hora, total}) => {
        if (hora >= 8 && hora <= 19) horasData[hora - 8] = total;
    });
    
    if (charts.horas) {
        charts.horas.destroy();
    }
    
    const ctx = canvas.getContext('2d');
    charts.horas = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: horasLabels,
            datasets: [{
                label: 'Dispensaciones por Hora',
                data: horasData,
                backgroundColor: 'rgba(79, 172, 254, 0.8)',
                borderColor: 'rgba(79, 172, 254, 1)',
                borderWidth: 2,
                borderRadius: 8
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            devicePixelRatio: 3,
            scales: {
                y: {
                    beginAtZero: true
                }
            }
        }
    });
}

// ===== TAB 5: MEDICAMENTOS DE LENTO MOVIMIENTO =====
async function loadLentoMovimientoTable() {
    try {
        const fechaInicio = document.getElementById('fechaInicio')?.value || '';
        const fechaFin = document.getElementById('fechaFin')?.value || '';

        const params = new URLSearchParams();
        if (fechaInicio) params.append('fecha_inicio', fechaInicio);
        if (fechaFin) params.append('fecha_fin', fechaFin);

        const query = params.toString() ? `?${params.toString()}` : '';
        const response = await fetch(`/api/medicamentos-lento-movimiento/${query}`);
        const data = await response.json();

        const tbody = document.getElementById('tableLentoMovimientoBody');
        const totalEl = document.getElementById('totalLentoMovimiento');

        if (data.success && data.data.length > 0) {
            tbody.innerHTML = data.data.map(item => `
                <tr>
                    <td>${item.clave}</td>
                    <td>${item.descripcion}</td>
                    <td>${item.lote}</td>
                    <td>${item.caducidad}</td>
                    <td>${item.salidas}</td>
                    <td>${item.existencia_actual}</td>
                </tr>
            `).join('');
            totalEl.textContent = `${data.total} lotes`;
        } else {
            tbody.innerHTML = `
                <tr>
                    <td colspan="6" style="text-align:center;">
                        No se encontraron medicamentos de lento movimiento en el periodo.
                    </td>
                </tr>
            `;
            totalEl.textContent = '0 lotes';
        }
    } catch (error) {
        console.error('Error cargando lento movimiento:', error);
        showNotification('Error al cargar medicamentos de lento movimiento', 'error');
    }
}

// ===== TAB 6: REGISTRO DE RECETAS =====
async function loadRegistroRecetasTable() {
    const tbody = document.getElementById('tableRegistroRecetasBody');
    const total = document.getElementById('totalRegistroRecetas');
    if (!tbody || !total) return;

    tbody.innerHTML = '<tr><td colspan="10" class="empty-table-message">Cargando recetas...</td></tr>';

    try {
        const params = new URLSearchParams();
        const fechaInicio = document.getElementById('fechaInicio')?.value || '';
        const fechaFin = document.getElementById('fechaFin')?.value || '';
        const estado = document.getElementById('filtroEstadoReceta')?.value || 'todos';
        if (fechaInicio) params.append('fecha_inicio', fechaInicio);
        if (fechaFin) params.append('fecha_fin', fechaFin);
        params.append('estado', estado);

        const response = await fetch(`/api/reportes/recetas/?${params.toString()}`);
        const resultado = await response.json();
        if (!response.ok || !resultado.success) {
            throw new Error(resultado.error || 'No fue posible cargar el registro de recetas.');
        }

        recetasData = resultado.data;
        renderRegistroRecetas(recetasData);
        total.textContent = `${resultado.total_recetas} receta${resultado.total_recetas === 1 ? '' : 's'} · ${resultado.total_renglones} medicamento${resultado.total_renglones === 1 ? '' : 's'}`;
    } catch (error) {
        console.error('Error cargando el registro de recetas:', error);
        tbody.innerHTML = '<tr><td colspan="10" class="empty-table-message">No fue posible cargar las recetas.</td></tr>';
        total.textContent = '0 recetas';
        showNotification(error.message, 'error');
    }
}

function crearCeldaReceta(texto, clase = '') {
    const celda = document.createElement('td');
    if (clase) celda.className = clase;
    celda.textContent = texto;
    return celda;
}

function renderRegistroRecetas(recetas) {
    const tbody = document.getElementById('tableRegistroRecetasBody');
    tbody.replaceChildren();

    if (!recetas.length) {
        const fila = document.createElement('tr');
        const celda = crearCeldaReceta('No se encontraron recetas con los filtros seleccionados.', 'empty-table-message');
        celda.colSpan = 10;
        fila.appendChild(celda);
        tbody.appendChild(fila);
        return;
    }

    recetas.forEach(receta => {
        receta.medicamentos.forEach((medicamento, indice) => {
            const fila = document.createElement('tr');
            if (indice === 0) fila.classList.add('receta-group-start');
            if (medicamento.tipo === 'no_surtido') fila.classList.add('receta-faltante-row');

            if (indice === 0) {
                const comunesInicio = [
                    crearCeldaReceta(formatDate(receta.fecha), 'receta-common-cell'),
                    crearCeldaReceta(receta.folio, 'receta-common-cell'),
                ];
                comunesInicio.forEach(celda => {
                    celda.rowSpan = receta.medicamentos.length;
                    fila.appendChild(celda);
                });
            }

            fila.appendChild(crearCeldaReceta(medicamento.clave));

            const descripcion = crearCeldaReceta('');
            const nombre = document.createElement('strong');
            nombre.textContent = medicamento.descripcion;
            descripcion.appendChild(nombre);
            if (medicamento.tipo === 'no_surtido') {
                const aviso = document.createElement('span');
                aviso.className = 'receta-faltante-label';
                aviso.textContent = `No surtido: ${medicamento.motivo}`;
                descripcion.appendChild(aviso);
            }
            fila.appendChild(descripcion);

            fila.appendChild(crearCeldaReceta(medicamento.lote));
            fila.appendChild(crearCeldaReceta(
                medicamento.caducidad !== 'N/A' ? formatDate(medicamento.caducidad) : 'N/A'
            ));

            const cantidad = crearCeldaReceta('');
            const cantidadBadge = document.createElement('span');
            cantidadBadge.className = `badge ${medicamento.tipo === 'no_surtido' ? 'badge-warning' : 'badge-success'}`;
            cantidadBadge.textContent = `${medicamento.cantidad} unidades`;
            cantidad.appendChild(cantidadBadge);
            fila.appendChild(cantidad);

            if (indice === 0) {
                const paciente = crearCeldaReceta(receta.paciente, 'receta-common-cell');
                const responsable = crearCeldaReceta(receta.responsable, 'receta-common-cell');
                paciente.rowSpan = receta.medicamentos.length;
                responsable.rowSpan = receta.medicamentos.length;
                fila.append(paciente, responsable);

                const estado = crearCeldaReceta('', 'receta-common-cell');
                estado.rowSpan = receta.medicamentos.length;
                const estadoBadge = document.createElement('span');
                estadoBadge.className = `badge receta-estado-${receta.estado}`;
                estadoBadge.textContent = receta.estado_display;
                estado.appendChild(estadoBadge);
                fila.appendChild(estado);
            }

            tbody.appendChild(fila);
        });
    });
}

// ===== PAGINACIÓN =====
function updatePagination(totalItems) {
    const totalPages = Math.max(1, Math.ceil(totalItems / itemsPerPage));
    document.getElementById('currentPage').textContent = currentPage;
    document.getElementById('totalPages').textContent = totalPages;
    
    document.getElementById('prevPage').disabled = currentPage === 1;
    document.getElementById('nextPage').disabled = currentPage === totalPages;
}

function getActiveTab() {
    const activeBtn = document.querySelector('.tab-btn.active');
    return activeBtn ? activeBtn.getAttribute('data-tab') : 'historial';
}

function safeGetCanvasImage(canvasId) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return null;
  if (canvas.width === 0 || canvas.height === 0) return null;

  try {
    // Chart.js v3/v4: obtener instancia y exportar directo (mejor calidad)
    const chart = (window.Chart && window.Chart.getChart) ? window.Chart.getChart(canvas) : null;
    if (chart && typeof chart.toBase64Image === 'function') {
      return chart.toBase64Image('image/png', 1.0);
    }

    // Fallback: lo que ya tenías (por si no encuentra el chart)
    return canvas.toDataURL('image/png', 1.0);
  } catch (e) {
    console.warn('No se pudo capturar canvas', canvasId, e);
    return null;
  }
}


function addCanvasToPDF(doc, canvasId, x, y, w, h) {
  const imgData = safeGetCanvasImage(canvasId);
  if (!imgData) return false;
  doc.addImage(imgData, 'PNG', x, y, w, h);
  return true;
}

function getJsPDF() {
  // jsPDF UMD expone: window.jspdf.jsPDF
  if (window.jspdf && window.jspdf.jsPDF) return window.jspdf.jsPDF;

  // fallback (por si algún día cambias el build)
  if (window.jsPDF) return window.jsPDF;

  throw new Error('jsPDF no está cargado (window.jspdf.jsPDF no existe).');
}

async function elementToPngBase64(elementId) {
  const element = document.getElementById(elementId);
  if (!element) return null;

  if (typeof html2canvas === 'undefined') {
    console.warn('html2canvas no está cargado. Agrega: <script src="https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js"></script>');
    return null;
  }

  try {
    const canvas = await html2canvas(element, {
      scale: 2,
      useCORS: true,
      allowTaint: true,
      backgroundColor: '#FFFFFF'
    });

    return canvas.toDataURL('image/png', 1.0);
  } catch (e) {
    console.warn('Error capturando tabla:', e);
    return null;
  }
}




// ===== EVENT LISTENERS =====
function initializeEventListeners() {
    // Paginación
    document.getElementById('prevPage').addEventListener('click', () => {
        if (currentPage > 1) {
            loadHistorialPage(currentPage - 1);
        }
    });
    
    document.getElementById('nextPage').addEventListener('click', () => {
        const totalPages = Math.ceil(totalSalidasHistorial / itemsPerPage);
        if (currentPage < totalPages) {
            loadHistorialPage(currentPage + 1);
        }
    });
    
    // Filtros
    document.getElementById('filtrarFechas').addEventListener('click', filtrarPorFechas);

    const filtroEstadoReceta = document.getElementById('filtroEstadoReceta');
    if (filtroEstadoReceta) {
        filtroEstadoReceta.addEventListener('change', loadRegistroRecetasTable);
    }

    const selectorAnio = document.getElementById('yearSelector');
    if (selectorAnio) {
        selectorAnio.addEventListener('change', async () => {
            reportesCargados.delete('tendencias');
            try {
                await loadTendenciasCharts();
                reportesCargados.add('tendencias');
            } catch (error) {
                console.error('Error cargando las tendencias:', error);
                showNotification(error.message || 'No fue posible cargar las tendencias.', 'error');
            }
        });
    }

    const btnExportarSinMovimiento = document.getElementById('btnExportarSinMovimiento');
    if (btnExportarSinMovimiento) {
        btnExportarSinMovimiento.addEventListener('click', abrirModalExportarSinMovimiento);
    }

    const btnExportarLentoMovimiento = document.getElementById('btnExportarLentoMovimiento');
    if (btnExportarLentoMovimiento) {
        btnExportarLentoMovimiento.addEventListener('click', abrirModalExportarLentoMovimiento);
    }
    
    // Botón Exportar PDF
    document.getElementById('exportPDF').addEventListener('click', async function() {
        const activeTab = getActiveTab();
        
        try {
            switch(activeTab) {
                case 'historial':
                    await exportarHistorialPDF();
                    break;
                case 'medicamentos':
                    await exportarMedicamentosPDF();
                    break;
                case 'pacientes':
                    await exportarPacientesPDF();
                    break;
                case 'tendencias':
                    await exportarTendenciasPDF();
                    break;
                case 'registro-recetas':
                    exportarRegistroRecetas('pdf');
                    break;
                default:
                    alert('Vista no disponible para exportar');
            }
        } catch (error) {
            console.error('Error al exportar PDF:', error);
            alert('Error al generar el PDF');
        }
    });


    // Botón Exportar Excel
    document.getElementById('exportExcel').addEventListener('click', async function() {
        const activeTab = getActiveTab();
        
        try {
            switch(activeTab) {
                case 'historial':
                    await exportarHistorialExcel();
                    break;
                case 'medicamentos':
                    await exportarMedicamentosExcel();
                    break;
                case 'pacientes':
                    await exportarPacientesExcel();
                    break;
                case 'tendencias':
                    await exportarTendenciasExcel();
                    break;
                case 'registro-recetas':
                    exportarRegistroRecetas('excel');
                    break;
                default:
                    alert('Vista no disponible para exportar');
            }
        } catch (error) {
            console.error('Error al exportar Excel:', error);
            alert('Error al generar el Excel');
        }
    });

    // Actualizar
    document.getElementById('refreshData').addEventListener('click', () => {
        location.reload();
    });
}

// ===== FILTRAR POR FECHAS =====
async function filtrarPorFechas() {
    const fechaInicio = document.getElementById('fechaInicio').value;
    const fechaFin = document.getElementById('fechaFin').value;

    if (!fechaInicio || !fechaFin) {
        showNotification('Por favor selecciona ambas fechas', 'warning');
        return;
    }
    if (fechaInicio > fechaFin) {
        showNotification('La fecha inicial no puede ser posterior a la fecha final.', 'warning');
        return;
    }

    const boton = document.getElementById('filtrarFechas');
    window.setEstadoCarga?.(boton, true, 'Aplicando…');
    try {
        const cargado = await loadData();
        if (cargado) showNotification('Reporte filtrado correctamente', 'success');
    } finally {
        window.setEstadoCarga?.(boton, false);
    }
}

// ===== EXPORTAR A PDF =====
function exportToPDF() {
    const { jsPDF } = window.jspdf;
    const doc = new jsPDF();
    
    // Título
    doc.setFontSize(18);
    doc.text('Reporte de Salidas - INVENTFARM', 14, 20);
    
    doc.setFontSize(11);
    doc.text(`Fecha de generación: ${new Date().toLocaleDateString()}`, 14, 28);
    
    // Tabla
    doc.autoTable({
        startY: 35,
        head: [['ID', 'Fecha', 'Medicamento', 'Cantidad', 'Paciente', 'Valor']],
        body: salidasData.map(item => [
            item.id,
            formatDate(item.fecha),
            item.medicamento,
            item.cantidad,
            item.paciente,
            `$${item.valor}`
        ]),
        theme: 'striped',
        headStyles: { fillColor: [16, 73, 62] }
    });
    
    doc.save('reporte-salidas.pdf');
    showNotification('PDF exportado correctamente', 'success');
}

// ===== EXPORTAR A EXCEL =====
function exportToExcel() {
    const ws = XLSX.utils.json_to_sheet(salidasData.map(item => ({
        'ID': item.id,
        'Fecha': item.fecha,
        'Hora': item.hora,
        'Medicamento': item.medicamento,
        'Cantidad': item.cantidad,
        'Paciente': item.paciente,
        'Responsable': item.responsable,
        'Valor': item.valor
    })));
    
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, 'Salidas');
    
    XLSX.writeFile(wb, 'reporte-salidas.xlsx');
    showNotification('Excel exportado correctamente', 'success');
}

// ===== MODAL EXPORTAR SIN MOVIMIENTO =====
function abrirModalExportarSinMovimiento() {
    document.getElementById('modal-overlay-sin-movimiento').style.display = 'block';
    document.getElementById('modal-exportar-sin-movimiento').style.display = 'flex';
}

function cerrarModalExportarSinMovimiento() {
    document.getElementById('modal-overlay-sin-movimiento').style.display = 'none';
    document.getElementById('modal-exportar-sin-movimiento').style.display = 'none';
}

function descargarSinMovimientoExcel() {
    const fechaInicio = document.getElementById('fechaInicio')?.value || '';
    const fechaFin = document.getElementById('fechaFin')?.value || '';

    const params = new URLSearchParams();
    if (fechaInicio) params.append('fecha_inicio', fechaInicio);
    if (fechaFin) params.append('fecha_fin', fechaFin);

    const url = `/reportes/medicamentos-sin-movimiento/excel/?${params.toString()}`;
    window.open(url, '_blank');
    cerrarModalExportarSinMovimiento();
}

function descargarSinMovimientoPDF() {
    const fechaInicio = document.getElementById('fechaInicio')?.value || '';
    const fechaFin = document.getElementById('fechaFin')?.value || '';

    const params = new URLSearchParams();
    if (fechaInicio) params.append('fecha_inicio', fechaInicio);
    if (fechaFin) params.append('fecha_fin', fechaFin);

    const url = `/reportes/medicamentos-sin-movimiento/pdf/?${params.toString()}`;
    window.open(url, '_blank');
    cerrarModalExportarSinMovimiento();
}

// ===== MODAL EXPORTAR LENTO MOVIMIENTO =====
function abrirModalExportarLentoMovimiento() {
    document.getElementById('modal-overlay-lento-movimiento').style.display = 'block';
    document.getElementById('modal-exportar-lento-movimiento').style.display = 'flex';
}

function cerrarModalExportarLentoMovimiento() {
    document.getElementById('modal-overlay-lento-movimiento').style.display = 'none';
    document.getElementById('modal-exportar-lento-movimiento').style.display = 'none';
}

function descargarLentoMovimientoExcel() {
    const fechaInicio = document.getElementById('fechaInicio')?.value || '';
    const fechaFin = document.getElementById('fechaFin')?.value || '';

    const params = new URLSearchParams();
    if (fechaInicio) params.append('fecha_inicio', fechaInicio);
    if (fechaFin) params.append('fecha_fin', fechaFin);

    const url = `/reportes/medicamentos-lento-movimiento/excel/?${params.toString()}`;
    window.open(url, '_blank');
    cerrarModalExportarLentoMovimiento();
}

function descargarLentoMovimientoPDF() {
    const fechaInicio = document.getElementById('fechaInicio')?.value || '';
    const fechaFin = document.getElementById('fechaFin')?.value || '';

    const params = new URLSearchParams();
    if (fechaInicio) params.append('fecha_inicio', fechaInicio);
    if (fechaFin) params.append('fecha_fin', fechaFin);

    const url = `/reportes/medicamentos-lento-movimiento/pdf/?${params.toString()}`;
    window.open(url, '_blank');
    cerrarModalExportarLentoMovimiento();
}

function exportarRegistroRecetas(formato) {
    const params = new URLSearchParams();
    const fechaInicio = document.getElementById('fechaInicio')?.value || '';
    const fechaFin = document.getElementById('fechaFin')?.value || '';
    const estado = document.getElementById('filtroEstadoReceta')?.value || 'todos';
    if (fechaInicio) params.append('fecha_inicio', fechaInicio);
    if (fechaFin) params.append('fecha_fin', fechaFin);
    params.append('estado', estado);

    window.open(`/reportes/recetas/${formato}/?${params.toString()}`, '_blank');
}

// ===== UTILIDADES =====
function formatDate(dateString) {
    const date = new Date(dateString);
    return date.toLocaleDateString('es-MX', { 
        year: 'numeric', 
        month: 'short', 
        day: 'numeric' 
    });
}

async function exportarHistorialPDF() {
      const { jsPDF } = window.jspdf;
      const doc = new jsPDF('p', 'mm', 'letter');
      // Fuentes Unicode
      doc.addFileToVFS('DejaVuSans.ttf', window.DEJAVU_SANS_TTF_BASE64);
      doc.addFont('DejaVuSans.ttf', 'DejaVuSans', 'normal');

      doc.addFileToVFS('DejaVuSans-Bold.ttf', window.DEJAVU_SANS_BOLD_TTF_BASE64);
      doc.addFont('DejaVuSans-Bold.ttf', 'DejaVuSans', 'bold');


      const pageWidth = 215.9;
      const pageHeight = 279.4;
      const margin = 10;
      const availableWidth = pageWidth - (2 * margin);

      // Logo ancho completo (similar al reporte de salida)
      const logoUrl = '/static/farmacia/img/logo.jpg';
      doc.addImage(logoUrl, 'JPEG', margin, 8, availableWidth, 25);

      // Título
      doc.setFontSize(18);
      doc.setFont('DejaVuSans', 'bold');
      doc.text('Historial de Salidas', pageWidth / 2, 40, { align: 'center' });

      // Fecha
      doc.setFontSize(10);
      doc.setFont('DejaVuSans', 'normal');
      doc.text(`Generado: ${new Date().toLocaleString('es-MX')}`, pageWidth / 2, 47, { align: 'center' });

      // Línea
      doc.setLineWidth(0.5);
      doc.line(margin, 50, pageWidth - margin, 50);

      // Helpers (tipo Paragraph)
      const cleanText = (v) => {
        if (v === null || v === undefined) return '';
        return String(v)
            .replace(/\u00A0/g, ' ') // NBSP -> espacio normal
            .replace(/\s+/g, ' ')
            .trim();
        };

      const formatFechaYMD = (dateString) => {
            if (!dateString) return '';
            const d = new Date(dateString);
            if (isNaN(d.getTime())) return cleanText(dateString);
            // dd/mm/yyyy
            return d.toLocaleDateString('es-MX', { year: 'numeric', month: '2-digit', day: '2-digit' });
      };

      // La exportación incluye todas las páginas del historial, no solo la visible.
    const historialCompleto = await obtenerTodasSalidasReporte();
    const rows = historialCompleto
        .map(item => [
            formatFechaYMD(item.fecha),
            cleanText(item.clave),
            cleanText(item.medicamento),
            cleanText(item.lote),
            item.caducidad && item.caducidad !== 'N/A' ? formatFechaYMD(item.caducidad) : 'N/A',
            cleanText(item.cantidad),
            cleanText(item.tipo === 'Transferencia' ? (item.destino || 'N/A') : item.paciente),
            cleanText(item.responsable),
            (item.valor !== undefined && item.valor !== null) ? `$${Number(item.valor).toLocaleString('es-MX')}` : '$0'
        ]);
        doc.autoTable({
            startY: 55,
            margin: { left: margin, right: margin, top: 10, bottom: 10 },
            head: [['Fecha', 'Clave', 'Medicamento', 'Lote', 'Caducidad', 'Cant.', 'Paciente/Destino', 'Responsable', 'Valor']],
            body: rows,
            theme: 'grid',
            styles: {
                font: 'DejaVuSans',
                fontSize: 7,
                cellPadding: 2,
                overflow: 'linebreak',
                valign: 'top',
                halign: 'left',
                lineWidth: 0.2
            },
            headStyles: {
                font: 'DejaVuSans',
                fillColor: [16, 73, 62],
                textColor: [255, 255, 255],
                fontStyle: 'bold',
                fontSize: 7,
                halign: 'center',
                valign: 'middle',
                cellPadding: 2
            },
            columnStyles: {
                0: { cellWidth: 20, halign: 'center' },   // Fecha
                1: { cellWidth: 16, halign: 'center' },   // Clave
                2: { cellWidth: 46, halign: 'left' },     // Medicamento
                3: { cellWidth: 18, halign: 'center' },   // Lote
                4: { cellWidth: 18, halign: 'center' },   // Caducidad
                5: { cellWidth: 12, halign: 'center' },   // Cant.
                6: { cellWidth: 28, halign: 'left' },     // Paciente/Destino
                7: { cellWidth: 22.9, halign: 'left' },   // Responsable
                8: { cellWidth: 15, halign: 'right' }     // Valor
            },
            didParseCell: function (data) {
                if (data.section === 'head' && data.column.index === 5) {
                    data.cell.text = ['Cant.'];
                }
                if (data.section === 'body' && data.column.index === 2) {
                    data.cell.styles.valign = 'top';
                    data.cell.styles.fontSize = 6.7;
                }
            },
            alternateRowStyles: { fillColor: [248, 249, 250] },
            didDrawPage: function (data) {
                const pageCount = doc.internal.getNumberOfPages();
                doc.setFontSize(8);
                doc.setFont('DejaVuSans', 'normal');
                doc.text(`Página ${data.pageNumber} de ${pageCount}`, pageWidth / 2, pageHeight - 8, { align: 'center' });
            }
        });

      doc.save('Historial_Salidas.pdf');
}



async function exportarMedicamentosPDF() {
  const jsPDF = getJsPDF();
  const doc = new jsPDF('p', 'mm', 'letter');

  doc.addFileToVFS('DejaVuSans.ttf', window.DEJAVU_SANS_TTF_BASE64);
  doc.addFont('DejaVuSans.ttf', 'DejaVuSans', 'normal');

  doc.addFileToVFS('DejaVuSans-Bold.ttf', window.DEJAVU_SANS_BOLD_TTF_BASE64);
  doc.addFont('DejaVuSans-Bold.ttf', 'DejaVuSans', 'bold');

  const margin = 10;

  const cleanText = (v) => (v ?? '')
    .toString()
    .replace(/\u00A0/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

  // Logo
  const logoUrl = window.STATIC_LOGO_URL;
  doc.addImage(logoUrl, 'JPEG', margin, 8, 195.9, 25);

  // Título
  doc.setFontSize(18);
  doc.setFont('DejaVuSans', 'bold');
  doc.text('Top 10 Medicamentos Más Dispensados', 105, 40, { align: 'center' });

  // Fecha
  doc.setFontSize(10);
  doc.setFont('DejaVuSans', 'normal');
  doc.text(`Generado: ${new Date().toLocaleString('es-MX')}`, 105, 47, { align: 'center' });

  // Línea
  doc.setLineWidth(0.5);
  doc.line(margin, 50, 200, 50);

  // Chart
  const okChart = addCanvasToPDF(doc, 'chartMedicamentos', margin, 55, 195.9, 80);

  if (!topMedicamentosData.length) await loadMedicamentosCharts();
  const rows = topMedicamentosData.map((item, indice) => [
    String(indice + 1), cleanText(item.medicamento), String(item.cantidad || 0)
  ]);

  const startY = okChart ? 55 + 80 + 8 : 55;

    const pageWidth = doc.internal.pageSize.getWidth();  // 215.9
    const marginX = 10;
    const usableWidth = pageWidth - (marginX * 2);  // 195.9

    doc.autoTable({
    startY,
    margin: { left: marginX, right: marginX },
    head: [['#', 'Medicamento', 'Cantidad Dispensada']],
    body: rows,
    theme: 'grid',  // ← VUELVE AL GRID
    styles: {
        font: 'DejaVuSans',
        fontSize: 10,
        overflow: 'linebreak',
        valign: 'top',
        cellPadding: 2,
        // lineWidth: 0  ← QUITA ESTA LÍNEA, déjalo por defecto
    },
    headStyles: {
        font: 'DejaVuSans',
        fillColor: [16, 73, 62],
        textColor: [255, 255, 255],
        fontStyle: 'bold'
    },
    columnStyles: {
        0: { cellWidth: 12, halign: 'center' },
        1: { cellWidth: 136, halign: 'left', fontSize: 9 },  // ← 2mm menos, font 9
        2: { cellWidth: 47, halign: 'right' }
        }
    });

  doc.save('TopMedicamentos.pdf');
}


async function exportarPacientesPDF() {
  const jsPDF = getJsPDF();
  const doc = new jsPDF('p', 'mm', 'letter');
  const margin = 10;
  const pageWidth = doc.internal.pageSize.getWidth();

  if (!pacientesFrecuentesData.length) {
    await loadPacientesCharts();
  }

  if (!pacientesFrecuentesData.length) {
    showNotification('No hay recetas surtidas a pacientes para exportar en este periodo.', 'warning');
    return;
  }

  doc.addFileToVFS('DejaVuSans.ttf', window.DEJAVU_SANS_TTF_BASE64);
  doc.addFont('DejaVuSans.ttf', 'DejaVuSans', 'normal');
  doc.addFileToVFS('DejaVuSans-Bold.ttf', window.DEJAVU_SANS_BOLD_TTF_BASE64);
  doc.addFont('DejaVuSans-Bold.ttf', 'DejaVuSans', 'bold');

  const agregarEncabezado = (titulo, subtitulo = '') => {
    doc.addImage(window.STATIC_LOGO_URL, 'JPEG', margin, 8, 195.9, 25);
    doc.setFont('DejaVuSans', 'bold');
    doc.setFontSize(17);
    doc.text(titulo, pageWidth / 2, 40, { align: 'center' });
    doc.setFont('DejaVuSans', 'normal');
    doc.setFontSize(9);
    doc.text(`Generado: ${new Date().toLocaleString('es-MX')}`, pageWidth / 2, 47, { align: 'center' });
    if (subtitulo) doc.text(subtitulo, pageWidth / 2, 52, { align: 'center' });
    doc.setLineWidth(0.5);
    doc.line(margin, subtitulo ? 56 : 52, pageWidth - margin, subtitulo ? 56 : 52);
  };

  const fechaInicio = document.getElementById('fechaInicio')?.value;
  const fechaFin = document.getElementById('fechaFin')?.value;
  const periodo = fechaInicio && fechaFin ? `Periodo: ${fechaInicio} a ${fechaFin}` : '';

  agregarEncabezado('Pacientes Frecuentes', periodo);
  const okChart = addCanvasToPDF(doc, 'chartPacientes', 14, periodo ? 60 : 56, 182, 80);
  const resumenRows = pacientesFrecuentesData.map((paciente, indice) => [
    String(indice + 1),
    paciente.paciente,
    `${paciente.visitas} visitas`,
    `${paciente.medicamentos} medicamentos`,
    formatDate(paciente.ultima_visita),
    `$${Number(paciente.gasto_total || 0).toLocaleString('es-MX')}`,
  ]);

  doc.autoTable({
    startY: okChart ? (periodo ? 148 : 144) : (periodo ? 62 : 58),
    margin: { left: margin, right: margin },
    head: [['#', 'Paciente', 'Visitas', 'Medicamentos', 'Última visita', 'Gasto']],
    body: resumenRows,
    theme: 'grid',
    styles: {
      font: 'DejaVuSans', fontSize: 7.5, cellPadding: 1.8,
      overflow: 'linebreak', valign: 'middle',
    },
    headStyles: {
      font: 'DejaVuSans', fillColor: [16, 73, 62], textColor: [255, 255, 255],
      fontStyle: 'bold', halign: 'center',
    },
    columnStyles: {
      0: { cellWidth: 9, halign: 'center' },
      1: { cellWidth: 56 },
      2: { cellWidth: 22, halign: 'center' },
      3: { cellWidth: 30, halign: 'center' },
      4: { cellWidth: 33, halign: 'center' },
      5: { cellWidth: 28, halign: 'right' },
    },
  });

  const detalleRows = pacientesFrecuentesData.flatMap((paciente) =>
    (paciente.detalle_medicamentos || []).map((detalle) => [
      paciente.paciente,
      detalle.clave || 'Sin clave',
      detalle.medicamento,
      `${Number(detalle.cantidad || 0).toLocaleString('es-MX')} unidades`,
    ])
  );

  if (detalleRows.length) {
    doc.addPage();
    agregarEncabezado('Trazabilidad de medicamentos por paciente', periodo);
    doc.setFont('DejaVuSans', 'normal');
    doc.setFontSize(9);
    doc.text('Concentrado general de medicamentos surtidos por receta en el periodo seleccionado.', margin, periodo ? 63 : 59);
    doc.autoTable({
      startY: periodo ? 68 : 64,
      margin: { left: margin, right: margin, bottom: 12 },
      head: [['Paciente', 'Clave', 'Medicamento dispensado', 'Cantidad total']],
      body: detalleRows,
      theme: 'grid',
      styles: {
        font: 'DejaVuSans', fontSize: 8, cellPadding: 2,
        overflow: 'linebreak', valign: 'top',
      },
      headStyles: {
        font: 'DejaVuSans', fillColor: [16, 73, 62], textColor: [255, 255, 255],
        fontStyle: 'bold',
      },
      columnStyles: {
        0: { cellWidth: 48 },
        1: { cellWidth: 28, halign: 'center' },
        2: { cellWidth: 83 },
        3: { cellWidth: 36, halign: 'right' },
      },
    });
  }

  doc.save('PacientesFrecuentes.pdf');
}


async function exportarTendenciasPDF() {
  if (!tendenciasData) await loadTendenciasCharts();
  const jsPDF = getJsPDF();
  const doc = new jsPDF('landscape', 'mm', 'letter');

  const margin = 10;

  // Medidas hoja
  const pageW = doc.internal.pageSize.getWidth();
  const pageH = doc.internal.pageSize.getHeight();
  const usableW = pageW - margin * 2;

  // Logo banner
  const logoUrl = window.STATIC_LOGO_URL;
  doc.addImage(logoUrl, 'JPEG', margin, 8, usableW, 25);

  // Título / fecha / línea
  doc.setFontSize(18);
  doc.text('Tendencias Temporales', margin, 40);

  doc.setFontSize(10);
  doc.text(`Generado: ${new Date().toLocaleString('es-MX')}`, margin, 47);

  // (Opcional) rango del filtro
  const fi = document.getElementById('fechaInicio')?.value;
  const ff = document.getElementById('fechaFin')?.value;
  if (fi && ff) doc.text(`Rango: ${fi} a ${ff}`, margin, 52);

  doc.setLineWidth(0.5);
  doc.line(margin, 56, pageW - margin, 56);

  // Helper wrap con límite de líneas
  const drawParagraphLimited = (text, x, y, maxW, maxLines, lineH = 4) => {
    const lines = doc.splitTextToSize(text, maxW).slice(0, maxLines);
    doc.text(lines, x, y);
    return y + (lines.length * lineH);
  };

  // ===== ANCLAS (no se mueven) =====
  const chartTopY = 66;                 // chart grande fijo
  const chartTopH = 78;                 // un poco menos alto para dejar espacio abajo
  const bottomChartsY = 162;            // charts de abajo fijo
  const bottomChartH = 45;              // más bajo para que no choque con el borde
  const gapX = 5;
  const leftW = (usableW - gapX) / 2;

  // Texto contextual arriba del chart grande (máximo 2 líneas)
  doc.setFontSize(10);
  drawParagraphLimited(
    'La gráfica superior muestra el total de salidas por mes (conteo de registros). Abajo se muestran patrones por día de la semana y por hora para identificar días y horarios con mayor carga.',
    margin, 60, usableW, 2
  );

  // Chart grande
  addCanvasToPDF(doc, 'chartTendencias', margin, chartTopY, usableW, chartTopH);

  // Títulos + texto arriba de los charts de abajo (sin mover los charts)
  const bottomTitleY = bottomChartsY - 10;  // texto siempre encima
  doc.setFontSize(11);
  doc.text('Patrones de operación', margin, bottomTitleY);

  doc.setFontSize(9);
  drawParagraphLimited(
    'Distribución de salidas por día (Lun–Dom). Útil para ver qué días se atiende más.',
    margin, bottomTitleY + 4, leftW, 2
  );

  const rightX = margin + leftW + gapX;
  drawParagraphLimited(
    'Salidas por hora (8:00–19:00). Útil para detectar horas pico y planear personal.',
    rightX, bottomTitleY + 4, leftW, 2
  );

  // Charts de abajo (ANCLADOS)
  addCanvasToPDF(doc, 'chartDiasSemana', margin, bottomChartsY, leftW, bottomChartH);
  addCanvasToPDF(doc, 'chartHoras', rightX, bottomChartsY, leftW, bottomChartH);

  // Una segunda página conserva los valores exactos que también se entregan en Excel.
  doc.addPage();
  doc.setFontSize(18);
  doc.text('Datos de Tendencias Temporales', margin, 20);
  doc.setFontSize(10);
  doc.text(`Generado: ${new Date().toLocaleString('es-MX')}`, margin, 27);
  if (fi && ff) doc.text(`Rango: ${fi} a ${ff}`, margin, 33);
  doc.line(margin, 37, pageW - margin, 37);

  const filasMensuales = (tendenciasData?.meses || []).map((mes, indice) => [
    mes, String((tendenciasData?.totales || [])[indice] || 0)
  ]);
  const dias = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];
  const filasDias = dias.map((dia, indice) => [
    dia, String((tendenciasData?.dias_semana || [])[indice] || 0)
  ]);
  const estiloTabla = {
    theme: 'grid',
    styles: { fontSize: 9, cellPadding: 2 },
    headStyles: { fillColor: [16, 73, 62], textColor: [255, 255, 255], fontStyle: 'bold' },
  };
  doc.autoTable({
    ...estiloTabla, startY: 44, margin: { left: margin, right: pageW / 2 + 4 },
    head: [['Mes', 'Salidas']], body: filasMensuales.length ? filasMensuales : [['Sin datos', '0']],
  });
  doc.autoTable({
    ...estiloTabla, startY: 44, margin: { left: pageW / 2 + 4, right: margin },
    head: [['Día', 'Salidas']], body: filasDias,
  });
  doc.setFontSize(9);
  doc.text('Horas pico: no disponible porque la receta no registra la hora de surtido.', margin, 125);

  doc.save('TendenciasTemporales.pdf');
}



// ===== FUNCIONES DE EXPORTACIÓN EXCEL =====

async function canvasToPngBase64(canvasId) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || canvas.width === 0 || canvas.height === 0) return null;

  // dataURL: "data:image/png;base64,...."
  return canvas.toDataURL('image/png', 1.0);
}

function downloadArrayBufferExcel(buffer, filename) {
  const blob = new Blob([buffer], {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
  });
  const url = URL.createObjectURL(blob);

  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();

  URL.revokeObjectURL(url);
}


async function exportarHistorialExcel() {
  const workbook = new ExcelJS.Workbook();

  // ===== HOJA 1: Tabla de datos (TODOS) =====
  const wsData = workbook.addWorksheet('Historial');

  const headerRow = wsData.addRow(['Fecha', 'Clave', 'Medicamento', 'Lote', 'Caducidad', 'Cantidad', 'Paciente/Destino', 'Responsable', 'Tipo de Salida', 'Precio']); 

  headerRow.font = { bold: true, color: { rgb: 'FFFFFF' }, size: 11 };
  headerRow.fill = { type: 'pattern', pattern: 'solid', fgColor: { rgb: '10493E' } };
  headerRow.alignment = { horizontal: 'center', vertical: 'center' };

    const historialCompleto = await obtenerTodasSalidasReporte();
    const allRows = historialCompleto
        .map(item => [
            String(item.fecha ?? ''),
            String(item.clave ?? 'N/A'),
            String(item.medicamento ?? ''),
            String(item.lote ?? 'N/A'),
            String(item.caducidad ?? 'N/A'),
            String(item.cantidad ?? ''),
            String(item.tipo === 'Transferencia' ? (item.destino ?? 'N/A') : (item.paciente ?? '')),
            String(item.responsable ?? ''),
            String(item.tipo ?? ''),
            String(item.valor ?? '')
        ]);

  allRows.forEach((r, idx) => {
    const newRow = wsData.addRow(r);

    if ((idx + 1) % 2 === 0) {
      newRow.fill = { type: 'pattern', pattern: 'solid', fgColor: { rgb: 'F8F9FA' } };
    }
    newRow.alignment = { horizontal: 'left', vertical: 'center' };
  });

    wsData.columns = [
        { width: 14 },  // Fecha
        { width: 12 },  // Clave
        { width: 40 },  // Medicamento
        { width: 14 },  // Lote
        { width: 14 },  // Caducidad
        { width: 10 },  // Cantidad
        { width: 26 },  // Paciente/Destino
        { width: 24 },  // Responsable
        { width: 16 },  // Tipo de Salida
        { width: 12 }   // Precio
    ];

  const buffer = await workbook.xlsx.writeBuffer();
  downloadArrayBufferExcel(buffer, 'Historial_Salidas.xlsx');
}




async function exportarMedicamentosExcel() {
  const workbook = new ExcelJS.Workbook();

  // ===== HOJA 1: Chart (Gráfica) =====
  const wsChart = workbook.addWorksheet('Chart');
  wsChart.getCell('A1').value = 'Top 10 Medicamentos - Gráfica';
  wsChart.getCell('A1').font = { bold: true, size: 14 };

  const imgBase64 = await canvasToPngBase64('chartMedicamentos');
  if (imgBase64) {
    const imageId = workbook.addImage({ base64: imgBase64, extension: 'png' });
    wsChart.addImage(imageId, {
      tl: { col: 0, row: 2 },
      ext: { width: 900, height: 420 }
    });
  } else {
    wsChart.getCell('A3').value = 'No se pudo capturar la gráfica (canvas vacío).';
  }

  // ===== HOJA 2: Datos (Ranking) =====
  const wsData = workbook.addWorksheet('Top Medicamentos');

  // Header
  const headerRow = wsData.addRow(['#', 'Medicamento', 'Cantidad Dispensada']);
  headerRow.font = { bold: true, color: { rgb: 'FFFFFF' }, size: 11 };
  headerRow.fill = { type: 'pattern', pattern: 'solid', fgColor: { rgb: '10493E' } };
  headerRow.alignment = { horizontal: 'center', vertical: 'center' };

  if (!topMedicamentosData.length) await loadMedicamentosCharts();

  // Agregar filas
  topMedicamentosData.forEach((med, idx) => {
    const newRow = wsData.addRow([idx + 1, med.medicamento, med.cantidad]);
    newRow.alignment = { horizontal: 'center', vertical: 'center' };
  });

  wsData.columns = [
    { width: 6 },
    { width: 70 },
    { width: 22 }
  ];

  const buffer = await workbook.xlsx.writeBuffer();
  downloadArrayBufferExcel(buffer, 'Top_Medicamentos.xlsx');
}



async function exportarPacientesExcel() {
  const workbook = new ExcelJS.Workbook();
  if (!pacientesFrecuentesData.length) await loadPacientesCharts();

  // ===== Hoja 1: Chart =====
  const wsChart = workbook.addWorksheet('Chart');
  wsChart.getCell('A1').value = 'Pacientes Frecuentes - Gráfica';
  wsChart.getCell('A1').font = { bold: true, size: 14 };

  const imgBase64 = await canvasToPngBase64('chartPacientes');
  if (imgBase64) {
    const imageId = workbook.addImage({ base64: imgBase64, extension: 'png' });
    wsChart.addImage(imageId, {
      tl: { col: 0, row: 2 },
      ext: { width: 900, height: 420 }
    });
  } else {
    wsChart.getCell('A3').value = 'No se pudo capturar la gráfica (canvas vacío).';
  }

  // ===== Hoja 2: Datos (TODOS) =====
  const wsData = workbook.addWorksheet('Pacientes');

  const headerRow = wsData.addRow([
    '#', 'Paciente', 'Total Visitas', 'Medicamentos', 'Última Visita', 'Gasto Total'
  ]);
  headerRow.font = { bold: true, color: { rgb: 'FFFFFF' }, size: 11 };
  headerRow.fill = { type: 'pattern', pattern: 'solid', fgColor: { rgb: '10493E' } };
  headerRow.alignment = { horizontal: 'center', vertical: 'center' };

  pacientesFrecuentesData.forEach((paciente, idx) => {
    wsData.addRow([
      idx + 1,
      paciente.paciente,
      paciente.visitas,
      paciente.medicamentos,
      paciente.ultima_visita,
      Number(paciente.gasto_total || 0)
    ]);
  });

  wsData.columns = [
    { width: 6 },
    { width: 40 },
    { width: 15 },
    { width: 15 },
    { width: 16 },
    { width: 16 }
  ];

  const wsDetalle = workbook.addWorksheet('Medicamentos por paciente');
  const detalleHeader = wsDetalle.addRow([
    'Paciente', 'Clave', 'Medicamento dispensado', 'Cantidad total'
  ]);
  detalleHeader.font = { bold: true, color: { rgb: 'FFFFFF' }, size: 11 };
  detalleHeader.fill = { type: 'pattern', pattern: 'solid', fgColor: { rgb: '10493E' } };
  detalleHeader.alignment = { horizontal: 'center', vertical: 'center' };
  pacientesFrecuentesData.forEach((paciente) => {
    (paciente.detalle_medicamentos || []).forEach((detalle) => {
      wsDetalle.addRow([
        paciente.paciente,
        detalle.clave || 'Sin clave',
        detalle.medicamento,
        Number(detalle.cantidad || 0),
      ]);
    });
  });
  wsDetalle.columns = [
    { width: 42 }, { width: 20 }, { width: 75 }, { width: 18 }
  ];

  const buffer = await workbook.xlsx.writeBuffer();
  downloadArrayBufferExcel(buffer, 'Pacientes_Frecuentes.xlsx');
}



async function exportarTendenciasExcel() {
  const workbook = new ExcelJS.Workbook();
  if (!tendenciasData) await loadTendenciasCharts();

  const headerStyle = (cell) => {
    cell.font = { bold: true, color: { rgb: 'FFFFFF' }, size: 11 };
    cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { rgb: '10493E' } };
    cell.alignment = { horizontal: 'center', vertical: 'center' };
  };

  // Las hojas usan exactamente los datos que alimentan las gráficas del periodo.
  const mesesLabels = tendenciasData?.meses || [];
  const mesesData = tendenciasData?.totales || [];

  // 2) Días semana (Lun..Dom), con domingo al final (igual que UI) [file:49]
  const diasLabels = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];
  const diasData = tendenciasData?.dias_semana || new Array(7).fill(0);

  // 3) Horas pico (8:00–19:00), 12 slots (igual que UI) [file:49]
  const horasLabels = ['Sin información disponible'];
  const horasData = ['Las recetas no registran hora de surtido.'];

  // Helper para crear hoja con imagen + tabla
  const buildSheet = async ({ sheetName, title, canvasId, labels, values }) => {
    const ws = workbook.addWorksheet(sheetName);

    ws.getCell('A1').value = title;
    ws.getCell('A1').font = { bold: true, size: 14 };
    ws.getCell('A2').value = `Generado: ${new Date().toLocaleString('es-MX')}`;

    // Imagen
    const img = await canvasToPngBase64(canvasId);
    if (img) {
      const imageId = workbook.addImage({ base64: img, extension: 'png' });
      ws.addImage(imageId, { tl: { col: 0, row: 3 }, ext: { width: 980, height: 380 } });
    } else {
      ws.getCell('A4').value = 'No se pudo capturar la gráfica (canvas vacío).';
    }

    // Tabla de datos (debajo)
    const startRow = 24;
    const headerRow = ws.getRow(startRow);
    headerRow.getCell(1).value = 'Etiqueta';
    headerRow.getCell(2).value = 'Total';
    headerStyle(headerRow.getCell(1));
    headerStyle(headerRow.getCell(2));

    labels.forEach((lab, i) => {
      ws.getCell(`A${startRow + 1 + i}`).value = lab;
      ws.getCell(`B${startRow + 1 + i}`).value = values[i];
    });

    ws.columns = [{ width: 20 }, { width: 12 }];
  };

  // ====== 3 hojas ======
  await buildSheet({
    sheetName: 'Mensual',
    title: 'Tendencias Mensuales (Salidas por mes)',
    canvasId: 'chartTendencias',
    labels: mesesLabels,
    values: mesesData
  });

  await buildSheet({
    sheetName: 'Días',
    title: 'Distribución por Día (Lun–Dom)',
    canvasId: 'chartDiasSemana',
    labels: diasLabels,
    values: diasData
  });

  await buildSheet({
    sheetName: 'Horas',
    title: 'Horas Pico (8:00–19:00)',
    canvasId: 'chartHoras',
    labels: horasLabels,
    values: horasData
  });

  const buffer = await workbook.xlsx.writeBuffer();
  downloadArrayBufferExcel(buffer, 'Tendencias_Temporales.xlsx');
}



function setDefaultDates() {
    const fechaLocal = (fecha) => {
        const anio = fecha.getFullYear();
        const mes = String(fecha.getMonth() + 1).padStart(2, '0');
        const dia = String(fecha.getDate()).padStart(2, '0');
        return `${anio}-${mes}-${dia}`;
    };
    const today = new Date();
    const firstDay = new Date(today.getFullYear(), today.getMonth(), 1);
    
    document.getElementById('fechaInicio').value = fechaLocal(firstDay);
    document.getElementById('fechaFin').value = fechaLocal(today);
}

function verDetalle(pdfUrl) {
    if (!pdfUrl) {
        alert('No hay comprobante disponible para esta salida.');
        return;
    }
    window.open(pdfUrl, '_blank');
}

function showNotification(message, type) {
    if (typeof window.mostrarNotificacion === 'function') {
        window.mostrarNotificacion(message, type);
    } else {
        console.log(`${type.toUpperCase()}: ${message}`);
    }
}


// ===== BOTONES DE ACCIÓN EN TABLA =====
const style = document.createElement('style');
style.textContent = `
    .btn-action {
        padding: 8px 12px;
        border: none;
        background: #10493E;
        color: white;
        border-radius: 6px;
        cursor: pointer;
        transition: all 0.3s ease;
        font-size: 0.9rem;
    }
    
    .btn-action:hover {
        background: #176b5a;
        transform: scale(1.1);
    }
`;
document.head.appendChild(style);
