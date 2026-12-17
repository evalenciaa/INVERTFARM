document.addEventListener('DOMContentLoaded', function() {
document.addEventListener('DOMContentLoaded', function() {
    // Filtrado por medicamento - Versión mejorada
    const filtroMedicamento = document.getElementById('filtro-medicamento');
    if (filtroMedicamento) {
        filtroMedicamento.addEventListener('input', function() {
            const texto = this.value.trim().toLowerCase();
            const filas = document.querySelectorAll('#tabla-inventario-general tbody tr');
            
            // Si el campo está vacío, mostrar todas las filas
            if (texto === '') {
                filas.forEach(fila => fila.style.display = '');
                return;
            }
            
            // Filtrar por clave o descripción
            filas.forEach(fila => {
                const clave = fila.dataset.clave ? fila.dataset.clave.toLowerCase() : '';
                const descripcion = fila.dataset.descripcion ? fila.dataset.descripcion.toLowerCase() : '';
                const mostrar = clave.includes(texto) || descripcion.includes(texto);
                fila.style.display = mostrar ? '' : 'none';
            });
            
            // Opcional: Mostrar mensaje si no hay resultados
            const filasVisibles = document.querySelectorAll('#tabla-inventario-general tbody tr[style=""]');
            if (filasVisibles.length === 0) {
                mostrarMensajeSinResultados();
            } else {
                ocultarMensajeSinResultados();
            }
        });
    }

    // Botón exportar (manteniendo tu implementación actual)
    const btnExportar = document.getElementById('btn-exportar');
    if (btnExportar) {
        btnExportar.addEventListener('click', function() {
            mostrarMenuExportacion();
        });
    }
});

function mostrarMenuExportacion() {
    const menuHTML = `
        <div id="menu-exportacion" style="position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%); 
                background: white; padding: 20px; border-radius: 8px; box-shadow: 0 0 15px rgba(0,0,0,0.2); z-index: 1000;">
            <h3 style="margin-top: 0; color: #10493E;">Exportar Inventario</h3>
            <button id="btn-exportar-excel" class="btn-exportar-option">
                <i class="fas fa-file-excel"></i> Exportar a Excel
            </button>
            <button id="btn-exportar-pdf" class="btn-exportar-option">
                <i class="fas fa-file-pdf"></i> Exportar a PDF
            </button>
            <button id="btn-cancelar-export" class="btn-exportar-option" style="margin-top: 10px;">
                <i class="fas fa-times"></i> Cancelar
            </button>
        </div>
        <div id="overlay-export" style="position: fixed; top: 0; left: 0; width: 100%; height: 100%; 
                background: rgba(0,0,0,0.5); z-index: 999;"></div>
    `;
    
    document.body.insertAdjacentHTML('beforeend', menuHTML);
    
    // Event listeners para los botones del menú
    document.getElementById('btn-exportar-excel').addEventListener('click', () => {
        cerrarMenuExportacion();
        descargarExcelGeneral();
    });
    document.getElementById('btn-exportar-pdf').addEventListener('click', () => {
        cerrarMenuExportacion();
        descargarPDFGeneral();
    });
    document.getElementById('btn-cancelar-export').addEventListener('click', cerrarMenuExportacion);
    document.getElementById('overlay-export').addEventListener('click', cerrarMenuExportacion);
}

function cerrarMenuExportacion() {
    const menu = document.getElementById('menu-exportacion');
    const overlay = document.getElementById('overlay-export');
    if (menu) menu.remove();
    if (overlay) overlay.remove();
}

// Funciones auxiliares para mensajes de no resultados
function mostrarMensajeSinResultados() {
    let mensaje = document.getElementById('mensaje-sin-resultados');
    if (!mensaje) {
        mensaje = document.createElement('tr');
        mensaje.id = 'mensaje-sin-resultados';
        mensaje.innerHTML = `
            <td colspan="3" style="text-align: center; padding: 20px; color: #10493E;">
                No se encontraron medicamentos que coincidan con la búsqueda
            </td>
        `;
        document.querySelector('#tabla-inventario-general tbody').appendChild(mensaje);
    }
}

function ocultarMensajeSinResultados() {
    const mensaje = document.getElementById('mensaje-sin-resultados');
    if (mensaje) {
        mensaje.remove();
    }
}})

function exportarAExcel() {
    // Cargar la librería SheetJS (xlsx) dinámicamente
    const btnExcel = document.getElementById('btn-exportar-excel');
    btnExcel.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Generando...';
    btnExcel.disabled = true;

    const script = document.createElement('script');
    script.src = 'https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js';
    script.onload = function() {
        // Obtener los datos de la tabla
        const tabla = document.getElementById('tabla-inventario-general');
        const datos = [];
        
        // Encabezados
        const encabezados = [];
        tabla.querySelectorAll('thead th').forEach(th => {
            encabezados.push(th.textContent.trim());
        });
        datos.push(encabezados);
        
        // Filas de datos
        tabla.querySelectorAll('tbody tr').forEach(tr => {
            if (tr.style.display !== 'none') { // Solo filas visibles
                const fila = [];
                tr.querySelectorAll('td').forEach(td => {
                    fila.push(td.textContent.trim());
                });
                datos.push(fila);
            }
        });
        
        // Crear libro de Excel
        const wb = XLSX.utils.book_new();
        const ws = XLSX.utils.aoa_to_sheet(datos);
        XLSX.utils.book_append_sheet(wb, ws, "Inventario");
        
        btnExcel.innerHTML = '<i class="fas fa-file-excel"></i> Exportar a Excel';
        btnExcel.disabled = false;

        // Exportar
        XLSX.writeFile(wb, 'inventario_general.xlsx');
        cerrarMenuExportacion();
    };
    document.head.appendChild(script);
}

function exportarAPDF() {
  // Cargar la librera jsPDF dinmicamente
  const filasVisibles = document.querySelectorAll('tabla-inventario-general tbody tr:not([style*="display: none"])');
  if (filasVisibles.length === 0) {
    alert('No hay datos visibles para exportar');
    return;
  }

  const script = document.createElement('script');
  script.src = 'https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js';
  script.onload = function() {
    const scriptAutoTable = document.createElement('script');
    scriptAutoTable.src = 'https://cdnjs.cloudflare.com/ajax/libs/jspdf-autotable/3.5.28/jspdf.plugin.autotable.min.js';
    scriptAutoTable.onload = function() {
      const jsPDF = window.jspdf.jsPDF;
      const doc = new jsPDF({
        orientation: 'landscape', // 👈 Cambiar a landscape para más espacio
        unit: 'mm',
        format: 'letter'
      });

      // Título del documento
      doc.setFontSize(18);
      doc.setTextColor(16, 73, 62); // Color institucional
      doc.text('Inventario General de Farmacia', 14, 15);
      doc.setFontSize(12);
      doc.setTextColor(0, 0, 0);
      doc.text('Generado el ' + new Date().toLocaleDateString(), 14, 22);

      // Obtener datos de la tabla
      const tabla = document.getElementById('tabla-inventario-general');
      const encabezados = [];
      const datos = [];

      // Encabezados
      tabla.querySelectorAll('thead th').forEach(th => {
        encabezados.push({
          header: th.textContent.trim(),
          dataKey: th.textContent.trim().toLowerCase().replace(/\s+/g, '')
        });
      });

      // Datos - solo filas visibles
      tabla.querySelectorAll('tbody tr').forEach(tr => {
        if (tr.style.display !== 'none') {
          const fila = {};
          const celdas = tr.querySelectorAll('td');
          encabezados.forEach((col, index) => {
            fila[col.dataKey] = celdas[index]?.textContent.trim() || '';
          });
          datos.push(fila);
        }
      });

      // 🔥 SOLUCIÓN: Definir ancho de columnas y habilitar wrapText
      const columnWidths = {
        clave: 25,           // Clave: 25mm
        descripción: 100,    // Descripción: 100mm (la más ancha para que no se corte)
        existenciatotal: 25, // Existencia: 25mm
        cpm: 20,             // CPM: 20mm
        estado: 30,          // Estado: 30mm
        acciones: 20         // Acciones: 20mm
      };

      // Generar tabla en PDF
      doc.autoTable({
        head: encabezados.map(col => col.header),
        body: datos.map(row => encabezados.map(col => row[col.dataKey])),
        startY: 30,
        margin: { left: 10, right: 10 },
        
        // 🔥 Anchos de columna
        columnStyles: {
          0: { cellWidth: columnWidths.clave },       // Clave
          1: { cellWidth: columnWidths.descripción, halign: 'left', wrapText: true }, // Descripción con wrap
          2: { cellWidth: columnWidths.existenciatotal, halign: 'center' }, // Existencia
          3: { cellWidth: columnWidths.cpm, halign: 'center' },             // CPM
          4: { cellWidth: columnWidths.estado, halign: 'center' },          // Estado
          5: { cellWidth: columnWidths.acciones, halign: 'center' }         // Acciones
        },
        
        // Estilos globales
        styles: {
          cellPadding: 5,
          fontSize: 9,        // Reducir un poco el font
          valign: 'middle',
          overflow: 'linebreak' // Permitir saltos de línea
        },
        
        // Estilos del encabezado
        headStyles: {
          fillColor: [16, 73, 62], // Color institucional
          textColor: 255,
          fontStyle: 'bold',
          halign: 'center',
          valign: 'middle',
          cellPadding: 4
        },
        
        // Filas alternadas
        alternateRowStyles: {
          fillColor: [245, 245, 245] // Gris muy claro
        },
        
        // Altura mínima para las filas
        rowPageBreak: 'avoid',
        didDrawPage: function(data) {
          // Footer con número de página (opcional)
          const pageCount = doc.internal.pages.length - 1;
          doc.setFontSize(10);
          doc.text(
            'Página ' + data.pageNumber + ' de ' + pageCount,
            doc.internal.pageSize.getWidth() / 2,
            doc.internal.pageSize.getHeight() - 10,
            { align: 'center' }
          );
        }
      });

      // Guardar PDF
      doc.save('inventario_general.pdf');
      cerrarMenuExportacion();
    };
    document.head.appendChild(scriptAutoTable);
  };
  document.head.appendChild(script);
}



// ===== ELIMINAR MEDICAMENTO =====
function confirmarEliminacionMedicamento(medicamentoId, descripcion) {
    document.getElementById('eliminar-medicamento-id').value = medicamentoId;
    document.getElementById('eliminar-medicamento-nombre').textContent = descripcion;
    
    document.getElementById('modal-overlay-eliminar').style.display = 'block';
    document.getElementById('modal-eliminar').style.display = 'flex';
}

function cerrarModalEliminar() {
    document.getElementById('modal-overlay-eliminar').style.display = 'none';
    document.getElementById('modal-eliminar').style.display = 'none';
}

function eliminarMedicamento() {
    const medicamentoId = document.getElementById('eliminar-medicamento-id').value;
    
    fetch('/eliminar_medicamento/', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken')
        },
        body: JSON.stringify({
            medicamento_id: medicamentoId
        })
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            alert('Medicamento eliminado correctamente');
            cerrarModalEliminar();
            location.reload();
        } else {
            alert('Error: ' + data.error);
        }
    })
    .catch(error => {
        console.error('Error:', error);
        alert('Error al eliminar el medicamento');
    });
}

// Función auxiliar para obtener CSRF token
function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === (name + '=')) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
}

// ===== EXPORTAR INVENTARIO GENERAL =====

function exportarInventarioGeneral() {
    abrirModalExportar();
}

function abrirModalExportar() {
    document.getElementById('modal-overlay-exportar').style.display = 'block';
    document.getElementById('modal-exportar').style.display = 'flex';
}

function cerrarModalExportar() {
    document.getElementById('modal-overlay-exportar').style.display = 'none';
    document.getElementById('modal-exportar').style.display = 'none';
}

function descargarExportacionGeneral(atributoUrl) {
    const modal = document.getElementById('modal-exportar');
    const url = modal?.dataset[atributoUrl];
    if (url) {
        cerrarModalExportar();
        window.location.href = url;
    }
}

function descargarExcelGeneral() {
    descargarExportacionGeneral('excelUrl');
}

function descargarPDFGeneral() {
    descargarExportacionGeneral('pdfUrl');
}

function descargarPDFExcedentes() {
    descargarExportacionGeneral('excedentesUrl');
}

function aplicarFiltros() {
  const clave = (document.getElementById('filtro-clave')?.value || '').trim();
  const descripcion = (document.getElementById('filtro-descripcion')?.value || '').trim();
  const estado = (document.getElementById('filtro-estado')?.value || '').trim();
  const url = new URL(window.location.href);
  [['clave', clave], ['descripcion', descripcion], ['estado', estado]].forEach(([nombre, valor]) => {
    if (valor) url.searchParams.set(nombre, valor);
    else url.searchParams.delete(nombre);
  });
  url.searchParams.delete('page');
  window.location.assign(url.toString());
}

function limpiarFiltros() {
  const elClave = document.getElementById('filtro-clave');
  const elDesc = document.getElementById('filtro-descripcion');
  const elEstado = document.getElementById('filtro-estado');

  if (elClave) elClave.value = '';
  if (elDesc) elDesc.value = '';
  if (elEstado) elEstado.value = '';

  const url = new URL(window.location.href);
  ['clave', 'descripcion', 'estado', 'page'].forEach(nombre => url.searchParams.delete(nombre));
  window.location.assign(url.toString());
}

