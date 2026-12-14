/**
 * Datapyme Empresarial — Frontend Controller (Apple HIG + Impeccable + Shopify Polaris)
 * Vanilla JS optimizado, 100% libre de violaciones CSP (cero scripts inline).
 */

const ROOT_PATH = window.__ROOT_PATH__ || (window.location.pathname.startsWith('/empresarial') ? '/empresarial' : '');

function prefersReducedMotion() {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
}

// Formateador estándar de Pesos Colombianos
const copFormatter = new Intl.NumberFormat('es-CO', {
  style: 'currency',
  currency: 'COP',
  maximumFractionDigits: 2,
});

function formatCOP(amount) {
  return copFormatter.format(amount || 0);
}

// 1. Notificaciones Toast Elegantes (Máximo 1 a la vez, auto-descarte en 2s)
function showToast(message, type = 'info') {
  const container = document.getElementById('toast-container');
  if (!container) return;

  // Limpiar toasts anteriores para evitar acumulación de recuadros
  container.innerHTML = '';

  const toast = document.createElement('div');
  toast.className = 'toast';
  if (type === 'error') {
    toast.style.background = '#991B1B';
    toast.style.borderColor = '#FECACA';
  } else if (type === 'success') {
    toast.style.background = '#065F46';
    toast.style.borderColor = '#A7F3D0';
  }
  toast.textContent = message;
  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(8px)';
    setTimeout(() => toast.remove(), 200);
  }, 2000); // 2 segundos exactos
}
window.showToast = showToast;

// 2. Control de Slide-Over Drawers
const drawerTriggers = new WeakMap();

function openDrawer(drawerId, { focus = true, practiceProductId } = {}) {
  const backdrop = document.getElementById(drawerId);
  if (!backdrop || backdrop.classList.contains('open')) return;
  backdrop.inert = false;
  backdrop.classList.add('open');
  backdrop.setAttribute('aria-hidden', 'false');
  if (drawerId === 'drawer-sale') {
    const searchEl = document.getElementById('sale-product-search');
    const searchResEl = document.getElementById('sale-search-results');
    const tenderedEl = document.getElementById('sale-cash-tendered');
    const changeEl = document.getElementById('sale-cash-change-display');
    if (searchEl) searchEl.value = '';
    if (searchResEl) {
      searchResEl.innerHTML = '';
      searchResEl.style.display = 'none';
    }
    if (tenderedEl) tenderedEl.value = '';
    if (changeEl) {
      changeEl.textContent = '';
      changeEl.className = 'sale-cash-change-display';
    }
    const isTraining = Boolean(window.__SPOTLIGHT_TRAINING_ACTIVE__);
    if (isTraining && !focus) cartLines = [];
    if (!cartLines.length) {
      renderCart();
      if (isTraining) {
        addCartLine(practiceProductId, { autoDefault: practiceProductId == null });
      }
      if (!cartLines.length) calculateCartTotals();
    } else {
      updateCashChangeDisplay(lastCartTotalCop);
    }
  }
  if (drawerId === 'drawer-product') {
    ['prod-calc-pack-qty', 'prod-calc-pack-cost', 'prod-calc-sale-amount'].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
    const saleQtyEl = document.getElementById('prod-calc-sale-qty');
    if (saleQtyEl) saleQtyEl.value = '1';
    const calcDet = document.getElementById('prod-bulk-calc-details');
    if (calcDet) calcDet.open = false;
    syncProductVatUi('prod');
    syncProductUnitUi('prod');
  }
  if (focus) {
    drawerTriggers.set(backdrop, document.activeElement);
    const searchEl = drawerId === 'drawer-sale' ? document.getElementById('sale-product-search') : null;
    if (searchEl && !window.__SPOTLIGHT_TRAINING_ACTIVE__ && !cartLines.length) {
      searchEl.focus({ preventScroll: true });
    } else {
      const panel = backdrop.querySelector?.('.drawer-panel');
      if (panel) {
        panel.tabIndex = -1;
        panel.focus({ preventScroll: true });
      }
    }
  }
}
window.openDrawer = openDrawer;

function closeDrawer(drawerId) {
  const backdrop = document.getElementById(drawerId);
  if (!backdrop) return;
  if (document.activeElement && backdrop.contains(document.activeElement)) {
    document.activeElement.blur();
    drawerTriggers.get(backdrop)?.focus({ preventScroll: true });
  }
  drawerTriggers.delete(backdrop);
  backdrop.inert = true;
  backdrop.classList.remove('open');
  backdrop.setAttribute('aria-hidden', 'true');
}
window.closeDrawer = closeDrawer;

// 3. Variables de Gráficas Chart.js
let salesChart = null;
let inventoryChart = null;
let forecastChart = null;
let forecastModuleChart = null;
let paymentMethodChart = null;
let dashboardData = {};
const profitabilityCache = {};
let salesRangeRequest = 0;
let lastCartTotalCop = 0;

function escapeHtmlText(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function formatQtyValue(val) {
  const num = Number(val || 0);
  if (!Number.isFinite(num)) return '0';
  const rounded = Math.round(num * 1000) / 1000;
  if (Object.is(rounded, -0)) return '0';
  if (Number.isInteger(rounded)) return String(rounded);
  return rounded.toFixed(3).replace(/\.?0+$/, '').replace('.', ',');
}

function formatQtyInputValue(val) {
  const num = Number(val || 0);
  if (!Number.isFinite(num)) return '0';
  const rounded = Math.round(num * 1000) / 1000;
  if (Object.is(rounded, -0)) return '0';
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(3).replace(/\.?0+$/, '');
}

function computePresentationPricing(quantity, targetLineTotal) {
  const qtyMilli = scaledUnsigned(quantity, 3);
  const targetNum = Number(targetLineTotal || 0);
  if (qtyMilli <= 0n || !Number.isFinite(targetNum) || targetNum <= 0) {
    return { unitPrice: 0, discount: 0 };
  }
  const targetCents = scaledUnsigned(targetNum.toFixed(2), 2);
  const unitPriceCents = (targetCents * 1000n + qtyMilli - 1n) / qtyMilli;
  const grossCents = (qtyMilli * unitPriceCents + 500n) / 1000n;
  const discountCents = grossCents > targetCents ? grossCents - targetCents : 0n;
  return {
    unitPrice: Number(unitPriceCents) / 100,
    discount: Number(discountCents) / 100,
  };
}

function getQuickQuantitiesForUnit(unit) {
  const u = String(unit || 'und').toLowerCase();
  if (u === 'ml') return [1, 3, 5, 10];
  if (u === 'g') return [50, 100, 250, 500];
  if (u === 'kg' || u === 'l') return [0.5, 1, 2, 5];
  if (u === 'galon') return [0.25, 0.5, 1, 2];
  return [1, 2, 3, 5];
}

// 4. Estado del Carrito Multi-Producto y Seguridad de Sesión por Inactividad
let cartLines = [];
let submittingSale = false;
let submittingProduct = false;
window.hasPendingCommercialWrite = () => submittingSale || submittingProduct;

const INACTIVITY_TIMEOUT_MS = 10 * 60 * 1000;
let inactivityTimerId = null;
let lastActivityResetMs = 0;

async function handleInactivityExpiration() {
  try {
    await fetch(`${ROOT_PATH}/logout`, {
      method: 'POST',
      credentials: 'same-origin',
    });
  } catch (_) {
    // Continuar con redirección segura ante cualquier fallo de red
  }
  window.location.replace(`${ROOT_PATH}/login?motivo=inactividad`);
}

function resetInactivityTimer(force = false) {
  const now = Date.now();
  if (!force && now - lastActivityResetMs < 1000) return;
  lastActivityResetMs = now;
  if (inactivityTimerId) clearTimeout(inactivityTimerId);
  inactivityTimerId = setTimeout(handleInactivityExpiration, INACTIVITY_TIMEOUT_MS);
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('pageshow', (event) => {
    const navEntries =
      window.performance && window.performance.getEntriesByType
        ? window.performance.getEntriesByType('navigation')
        : [];
    const isBackForward = navEntries.length > 0 && navEntries[0].type === 'back_forward';
    if (event.persisted) {
      window.location.reload();
      return;
    }
    if (isBackForward) {
      fetch(`${ROOT_PATH}/api/auth/session-check`, {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
      })
        .then((resp) => {
          if (!resp.ok) {
            window.location.replace(`${ROOT_PATH}/login`);
          }
        })
        .catch(() => {
          window.location.reload();
        });
    }
  });
}

function initMetricHelp() {
  const triggers = document.querySelectorAll('.kpi-help-tooltip');
  if (!triggers.length) return;
  const bubble = document.createElement('div');
  bubble.className = 'metric-help-bubble';
  bubble.id = 'metric-help-description';
  bubble.setAttribute('role', 'tooltip');
  bubble.hidden = true;
  document.body.appendChild(bubble);
  let active;
  let pinned = false;

  function hide() {
    active?.removeAttribute('aria-describedby');
    active?.setAttribute('aria-expanded', 'false');
    active = null;
    pinned = false;
    bubble.hidden = true;
  }

  function show(trigger, pin = false) {
    hide();
    active = trigger;
    pinned = pin;
    bubble.textContent = trigger.querySelector('.tooltip-text').textContent;
    bubble.hidden = false;
    trigger.setAttribute('aria-describedby', bubble.id);
    trigger.setAttribute('aria-expanded', 'true');
    const rect = trigger.getBoundingClientRect();
    const left = rect.left + rect.width / 2 - bubble.offsetWidth / 2;
    bubble.style.left = Math.max(8, Math.min(left, window.innerWidth - bubble.offsetWidth - 8)) + 'px';
    const above = rect.top - bubble.offsetHeight - 8;
    bubble.style.top = (above >= 8 ? above : rect.bottom + 8) + 'px';
  }

  triggers.forEach(trigger => {
    trigger.removeAttribute('title');
    trigger.setAttribute('role', 'button');
    trigger.tabIndex = 0;
    trigger.setAttribute('aria-expanded', 'false');
    const label = trigger.parentElement.innerText.split('?')[0].trim();
    trigger.setAttribute('aria-label', 'Ayuda sobre ' + label);
    trigger.addEventListener('pointerenter', event => {
      if (event.pointerType === 'mouse' && !pinned) show(trigger);
    });
    trigger.addEventListener('pointerleave', () => {
      if (active === trigger && !pinned) hide();
    });
    trigger.addEventListener('click', () => {
      if (active === trigger && pinned) hide();
      else show(trigger, true);
    });
    trigger.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        trigger.click();
      }
    });
    trigger.addEventListener('blur', hide);
  });
  document.addEventListener('click', event => {
    if (active && !active.contains(event.target)) hide();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') hide();
  });
  window.addEventListener('resize', hide);
  window.addEventListener('scroll', hide, true);
}

document.addEventListener('DOMContentLoaded', () => {
  initMetricHelp();
  ['mousemove', 'mousedown', 'keydown', 'touchstart', 'scroll'].forEach((evName) => {
    document.addEventListener(evName, () => resetInactivityTimer(false), { passive: true });
  });
  resetInactivityTimer(true);
  // Inicializar Iconos Lucide
  if (window.lucide) {
    lucide.createIcons();
  }

  // Leer datos del Dashboard
  const dataEl = document.getElementById('dashboard-data');
  if (dataEl) {
    try {
      dashboardData = JSON.parse(dataEl.textContent);
      if (dashboardData.profitability) {
        profitabilityCache[30] = dashboardData.profitability;
      }
    } catch (e) {
      console.error('Error parseando dashboard-data:', e);
    }
  }

  if (window.Chart && prefersReducedMotion()) {
    window.Chart.defaults.animation = false;
  }

  // Inicializar Gráficas
  initSalesChart('30D');
  initInventoryChart();
  initForecastChart();
  initForecastModuleChart();
  initPaymentMethodChart();

  // Conectar pestañas del Hero Chart
  document.querySelectorAll('.tab-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const tabName = btn.getAttribute('data-tab');
      if (tabName) switchHeroTab(tabName);
    });
  });

  // Conectar filtros temporales 7D, 30D, 90D, 12M (solo del Hero Header)
  document.querySelectorAll('.hero-header .horizon-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const range = btn.textContent.trim();
      updateChartRange(range, btn);
    });
  });

  // Conectar Simulador de Liberación de Efectivo (10%, 15%, 20%)
  document.querySelectorAll('#cash-discount-pills .cash-disc-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#cash-discount-pills .cash-disc-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      const pct = btn.getAttribute('data-discount') || '15';
      const scenarios = dashboardData.action_plan?.cash_release_simulator?.scenarios || {};
      const sc = scenarios[pct];
      if (sc) {
        const amtEl = document.getElementById('cash-released-amount');
        const noteEl = document.getElementById('cash-retained-note');
        if (amtEl) amtEl.textContent = formatCOP(Number(sc.cash_released_cop || 0));
        if (noteEl) {
          noteEl.innerHTML = `Efectivo recuperable manteniendo ganancia de <strong class="price-cell">${formatCOP(Number(sc.retained_profit_cop || 0))}</strong> (protegido sobre costo).`;
        }
      }
    });
  });

  // Conectar activación de Verificación en Dos Pasos (2FA) desde Mis Datos
  const dashMfaBtn = document.getElementById('btn-dash-setup-mfa');
  const dashMfaConfirm = document.getElementById('btn-dash-confirm-mfa');
  if (dashMfaBtn) {
    dashMfaBtn.addEventListener('click', async () => {
      dashMfaBtn.disabled = true;
      try {
        const res = await fetch(`${ROOT_PATH}/api/auth/mfa/setup`, {
          method: 'POST',
          headers: getAuthHeaders(),
          credentials: 'same-origin',
        });
        const data = await res.json();
        if (res.ok) {
          const panel = document.getElementById('dash-mfa-setup-panel');
          const qr = document.getElementById('dash-mfa-qr');
          const back = document.getElementById('dash-mfa-backups');
          if (qr) qr.innerHTML = data.qr_svg || '';
          if (back) back.textContent = 'Códigos de respaldo (guárdalos): ' + (data.backup_codes || []).join('  |  ');
          if (panel) panel.style.display = 'block';
        }
      } finally {
        dashMfaBtn.disabled = false;
      }
    });
  }
  if (dashMfaConfirm) {
    dashMfaConfirm.addEventListener('click', async () => {
      const code = (document.getElementById('dash-mfa-code')?.value || '').trim();
      const statusEl = document.getElementById('dash-mfa-status');
      const res = await fetch(`${ROOT_PATH}/api/auth/mfa/confirm`, {
        method: 'POST',
        headers: getAuthHeaders({ 'Content-Type': 'application/json' }),
        credentials: 'same-origin',
        body: JSON.stringify({ code }),
      });
      const data = await res.json();
      if (res.ok) {
        const badge = document.getElementById('dash-mfa-badge');
        if (badge) {
          badge.className = 'badge-success';
          badge.textContent = '2FA Activo';
        }
        if (statusEl) {
          statusEl.style.color = '#059669';
          statusEl.textContent = 'Verificación 2FA activada correctamente.';
        }
        showToast('Verificación en dos pasos activada', 'success');
      } else if (statusEl) {
        statusEl.style.color = '#E11D48';
        statusEl.textContent = data.detail || 'Código inválido.';
      }
    });
  }

  // Conectar pestañas de Tablas Inferiores
  document.querySelectorAll('.table-tab-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const viewName = btn.getAttribute('data-table-view');
      if (viewName) switchTableTab(viewName, btn);
    });
  });

  // Conectar Control Segmentado de Rentabilidad (Qué se vende más vs Qué se vende menos)
  document.querySelectorAll('#ranking-segmented-control .segmented-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const view = btn.getAttribute('data-ranking-view');
      if (view) switchRankingView(view, btn);
    });
  });

  // Conectar Navegación del Menú Lateral
  document.querySelectorAll('.sidebar-nav-link').forEach((link) => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      const targetId = link.getAttribute('data-section');
      if (targetId) switchModuleSection(targetId);
    });
  });

  // Conectar Navegación de Barra Inferior Móvil (Bottom Tab Bar)
  document.querySelectorAll('.mobile-tab-item').forEach((tab) => {
    tab.addEventListener('click', (e) => {
      e.preventDefault();
      const targetId = tab.getAttribute('data-section');
      if (targetId) switchModuleSection(targetId);
    });
  });

  if (dashboardData.initial_section && dashboardData.initial_section !== 'section-home') {
    switchModuleSection(dashboardData.initial_section, { animate: false });
  }

  document.querySelectorAll('[data-jump-section]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const targetId = btn.getAttribute('data-jump-section');
      if (targetId) switchModuleSection(targetId);
    });
  });

  document.querySelectorAll('.inv-chart-mode-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const mode = btn.getAttribute('data-inv-chart-mode') || 'alerts';
      initInventoryChart(mode);
    });
  });

  // Conectar botones que abren drawers
  document.querySelectorAll('[data-open-drawer]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const drawerId = btn.getAttribute('data-open-drawer');
      if (drawerId) openDrawer(drawerId);
    });
  });

  // Conectar botones que cierran drawers
  document.querySelectorAll('[data-close-drawer]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const drawerId = btn.getAttribute('data-close-drawer');
      if (drawerId) closeDrawer(drawerId);
    });
  });

  // Cerrar al hacer click fuera del drawer (en el backdrop), bloqueado durante tour activo
  document.querySelectorAll('.drawer-backdrop').forEach((backdrop) => {
    backdrop.addEventListener('click', (e) => {
      if (window.__SPOTLIGHT_TRAINING_ACTIVE__ && document.querySelector('.dp-spotlight-layer')) {
        return;
      }
      if (e.target === backdrop) {
        closeDrawer(backdrop.id);
      }
    });
  });

  // Cerrar al pulsar Escape, bloqueado durante tour activo
  document.addEventListener('keydown', (e) => {
    if (window.__SPOTLIGHT_TRAINING_ACTIVE__ && document.querySelector('.dp-spotlight-layer')) {
      return;
    }
    if (e.key === 'Escape') {
      document.querySelectorAll('.drawer-backdrop.open').forEach((el) => closeDrawer(el.id));
    }
  });

  // Conectar botones de venta rápida en la tabla (+ Vender)
  document.querySelectorAll('.btn-quick-sale').forEach((btn) => {
    btn.addEventListener('click', () => {
      const prodId = btn.getAttribute('data-prod-id');
      const price = btn.getAttribute('data-prod-price');
      quickSaleProduct(prodId, price);
    });
  });

  // Conectar botón para agregar líneas al carrito en el Drawer de Venta
  const btnAddCartLine = document.getElementById('btn-add-cart-line');
  if (btnAddCartLine) {
    btnAddCartLine.addEventListener('click', () => addCartLine());
  }

  // Buscador en tiempo real, filtro de stock y calculadora opcional de cambio en Venta
  const saleSearchInput = document.getElementById('sale-product-search');
  const saleSearchResults = document.getElementById('sale-search-results');
  const saleSearchBox = document.getElementById('sale-search-box');
  const saleOnlyStockCb = document.getElementById('sale-only-in-stock');
  if (saleSearchInput) {
    saleSearchInput.addEventListener('input', () => renderSaleSearchResults(saleSearchInput.value));
    saleSearchInput.addEventListener('focus', () => {
      if (saleSearchInput.value.trim()) renderSaleSearchResults(saleSearchInput.value);
    });
    saleSearchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        if (saleSearchResults) saleSearchResults.style.display = 'none';
        e.stopPropagation();
        return;
      }
      if (e.key === 'Enter') {
        e.preventDefault();
        const matches = getMatchingSaleProducts(saleSearchInput.value);
        const firstAvailable = matches.find((p) => (parseFloat(p.stock_qty) || 0) > 0);
        if (firstAvailable && selectProductIntoCart(firstAvailable.id)) {
          saleSearchInput.value = '';
          if (saleSearchResults) {
            saleSearchResults.innerHTML = '';
            saleSearchResults.style.display = 'none';
          }
          saleSearchInput.focus();
        } else if (matches.length && !firstAvailable) {
          showToast('Los productos encontrados están agotados.', 'error');
        }
      }
    });
  }
  if (saleOnlyStockCb) {
    saleOnlyStockCb.addEventListener('change', () => {
      renderCart();
      calculateCartTotals();
      if (saleSearchInput && saleSearchInput.value.trim()) {
        renderSaleSearchResults(saleSearchInput.value);
      }
    });
  }
  document.addEventListener('click', (e) => {
    if (saleSearchResults && saleSearchBox && !saleSearchBox.contains(e.target)) {
      saleSearchResults.style.display = 'none';
    }
  });
  const salePaymentSel = document.getElementById('sale-payment');
  const saleCashTendered = document.getElementById('sale-cash-tendered');
  if (salePaymentSel) {
    salePaymentSel.addEventListener('change', () => updateCashChangeDisplay(lastCartTotalCop));
  }
  if (saleCashTendered) {
    saleCashTendered.addEventListener('input', () => updateCashChangeDisplay(lastCartTotalCop));
  }
  document.querySelectorAll('.sale-cash-quick-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (!saleCashTendered) return;
      const modeVal = btn.getAttribute('data-cash-quick');
      if (modeVal === 'exact') {
        saleCashTendered.value = String(Math.round(lastCartTotalCop * 100) / 100);
      } else {
        saleCashTendered.value = modeVal || '';
      }
      updateCashChangeDisplay(lastCartTotalCop);
    });
  });

  // Envíos de Formularios Asíncronos
  const formSale = document.getElementById('form-sale');
  if (formSale) formSale.addEventListener('submit', handleSaleSubmit);

  const formProduct = document.getElementById('form-product');
  if (formProduct) formProduct.addEventListener('submit', handleProductSubmit);

  const formImport = document.getElementById('form-import');
  const taxForm = document.getElementById('company-tax-form');
  if (taxForm) taxForm.addEventListener('submit', handleCompanyTaxChange);
  const taxModeSelect = document.getElementById('company-tax-status');
  if (taxModeSelect) {
    taxModeSelect.addEventListener('change', syncCompanyTaxFormVisibility);
    syncCompanyTaxFormVisibility();
  }
  if (formImport) formImport.addEventListener('submit', handleImportSubmit);

  // Subida con preview instantáneo de foto de producto
  const prodImgInput = document.getElementById('prod-image-file');
  if (prodImgInput) {
    prodImgInput.addEventListener('change', handleProductImageSelection);
  }
  ['prod', 'edit-prod'].forEach((prefix) => {
    document.getElementById(`${prefix}-unit`)?.addEventListener('change', () => syncProductUnitUi(prefix, { keepVat: true }));
    document.getElementById(`${prefix}-cost`)?.addEventListener('input', () => updateProductValuationPreview(prefix));
    document.getElementById(`${prefix}-price`)?.addEventListener('input', () => {
      updateProductVatPreview(prefix);
      updateProductValuationPreview(prefix);
    });
    document.getElementById(`${prefix}-initial-stock`)?.addEventListener('input', () => updateProductValuationPreview(prefix));
    document.getElementById(`${prefix}-vat-rate`)?.addEventListener('change', () => updateProductVatPreview(prefix));
    document.getElementById(`btn-${prefix}-extract-vat`)?.addEventListener('click', () => extractVatFromGrossPrice(prefix));
    ['pack-qty', 'pack-cost', 'sale-amount', 'sale-qty'].forEach((field) => {
      document.getElementById(`${prefix}-calc-${field}`)?.addEventListener('input', () => updateBulkCalculatorPreview(prefix));
    });
    document.getElementById(`btn-${prefix}-apply-calc`)?.addEventListener('click', () => applyBulkUnitCalculator(prefix));
  });
  syncProductVatUi('prod');
  syncProductUnitUi('prod');

  // Inspección interactiva de archivo Excel/CSV
  const importFileInput = document.getElementById('import-file');
  if (importFileInput) {
    importFileInput.addEventListener('change', handleImportFileInspection);
  }

  const importSheetSelect = document.getElementById('import-sheet-select');
  if (importSheetSelect) {
    importSheetSelect.addEventListener('change', () =>
      handleImportFileInspection(null, importSheetSelect.value)
    );
  }

  document.querySelectorAll('#product-mapper-grid .mapping-select, #sales-mapper-grid .mapping-select').forEach((sel) => {
    sel.addEventListener('change', () => renderActiveMapperPreview());
  });

  // Conectar botones de edición de producto (Editar) y eliminación (Eliminar)
  document.querySelectorAll('.btn-edit-product').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const prodId = btn.getAttribute('data-prod-id');
      if (prodId) openEditProductDrawer(prodId);
    });
  });
  document.querySelectorAll('.btn-delete-product').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const prodId = btn.getAttribute('data-prod-id');
      const prodName = btn.getAttribute('data-prod-name') || 'este producto';
      if (prodId) deleteProduct(prodId, prodName);
    });
  });

  // Conectar botones de ver detalle de venta y links de número de venta
  document.querySelectorAll('.btn-view-sale, .sale-number-link').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const saleId = btn.getAttribute('data-sale-id');
      if (saleId) openSaleDetailDrawer(saleId);
    });
  });

  // Formulario de edición de producto
  const formEditProd = document.getElementById('form-edit-product');
  if (formEditProd) formEditProd.addEventListener('submit', handleEditProductSubmit);

  // Margen en vivo en edición de producto
  const editCostInput = document.getElementById('edit-prod-cost');
  const editPriceInput = document.getElementById('edit-prod-price');
  if (editCostInput) editCostInput.addEventListener('input', calculateEditProductMargin);
  if (editPriceInput) editPriceInput.addEventListener('input', calculateEditProductMargin);

  // Imagen en edición de producto
  const editImgFile = document.getElementById('edit-prod-image-file');
  if (editImgFile) editImgFile.addEventListener('change', handleEditProductImageSelection);

  // Toggle y tipo de ajuste/corrección de stock en edición
  const editStockToggle = document.getElementById('edit-stock-toggle');
  if (editStockToggle) {
    editStockToggle.addEventListener('change', () => {
      const adjFields = document.getElementById('edit-stock-adjustment-fields');
      if (adjFields) adjFields.style.display = editStockToggle.checked ? 'block' : 'none';
      if (editStockToggle.checked) syncEditStockAdjustmentUi();
      updateProductValuationPreview('edit-prod');
    });
  }
  const editAdjType = document.getElementById('edit-adj-type');
  if (editAdjType) {
    editAdjType.addEventListener('change', () => {
      const adjQty = document.getElementById('edit-adj-qty');
      const disp = document.getElementById('edit-prod-stock-display');
      if (adjQty && disp) {
        if (editAdjType.value === 'stock_correction') {
          adjQty.value = formatQtyInputValue(disp.dataset.currentStock || 0);
        } else if (adjQty.value === formatQtyInputValue(disp.dataset.currentStock || 0)) {
          adjQty.value = '';
        }
      }
      syncEditStockAdjustmentUi();
      updateProductValuationPreview('edit-prod');
    });
  }
  document.getElementById('edit-adj-qty')?.addEventListener('input', () => {
    syncEditStockAdjustmentUi();
    updateProductValuationPreview('edit-prod');
  });
});

// --- LÓGICA DE NAVEGACIÓN ENTRE MÓDULOS (MENÚ LATERAL Y BARRA MÓVIL) ---
function showPanel(panel, visible, animate = true) {
  if (!panel) return;
  const wasHidden = panel.style.display === 'none';
  panel.style.display = visible ? 'block' : 'none';
  if (!visible) panel.classList.remove('panel-enter');
  if (visible && wasHidden && animate) panel.classList.add('panel-enter');
}

function switchModuleSection(sectionId, { animate = true } = {}) {
  const target = document.getElementById(sectionId);
  if (!target) return;

  document.querySelectorAll('.sidebar-nav-link, .mobile-tab-item').forEach((link) => {
    const active = link.getAttribute('data-section') === sectionId;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });

  const behavior = animate && !prefersReducedMotion() ? 'smooth' : 'instant';
  if (target.classList.contains('dashboard-module-section')) {
    document.querySelectorAll('.dashboard-module-section').forEach((panel) => {
      showPanel(panel, panel === target, animate);
    });
    window.scrollTo({ top: 0, behavior });
  } else {
    target.scrollIntoView({ behavior });
  }

  [salesChart, inventoryChart, forecastChart, forecastModuleChart, paymentMethodChart]
    .forEach((chart) => chart?.resize());
}

function switchHeroTab(tabName) {
  document.querySelectorAll('.tab-btn').forEach((button) => {
    button.classList.toggle('active', button.getAttribute('data-tab') === tabName);
  });

  const activePanel = document.getElementById('tab-content-' + tabName);
  document.querySelectorAll('.tab-panel').forEach((panel) => showPanel(panel, panel === activePanel));
  ({ sales: salesChart, inventory: inventoryChart, forecast: forecastChart })[tabName]?.resize();
}

function getRangeDays(rangeLabel) {
  if (rangeLabel === '7D') return 7;
  if (rangeLabel === '90D') return 90;
  if (rangeLabel === '12M') return 365;
  return 30;
}

function getSeriesFromPayload(payload) {
  const s = (payload && payload.series) || {};
  return {
    labels: Array.isArray(s.labels) ? s.labels.slice() : [],
    revenue: Array.isArray(s.revenue) ? s.revenue.map((v) => Number(v) || 0) : [],
    netProfit: Array.isArray(s.net_profit) ? s.net_profit.map((v) => Number(v) || 0) : [],
    lossesAndCosts: Array.isArray(s.losses_and_costs) ? s.losses_and_costs.map((v) => Number(v) || 0) : [],
  };
}

function switchRankingView(viewName, btn) {
  document.querySelectorAll('#ranking-segmented-control .segmented-btn').forEach((b) => {
    const active = b.getAttribute('data-ranking-view') === viewName;
    b.classList.toggle('active', active);
    b.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  if (btn) btn.classList.add('active');

  const topPanel = document.getElementById('ranking-panel-top');
  const leastPanel = document.getElementById('ranking-panel-least');
  showPanel(topPanel, viewName === 'top');
  showPanel(leastPanel, viewName === 'least');
}

function buildThumbnailHtml(item) {
  if (item.image_url) {
    return `<img src="${escapeHtmlText(item.image_url)}" alt="${escapeHtmlText(item.name)}" style="width: 34px; height: 34px; object-fit: cover; border-radius: 6px; border: 1px solid rgba(15, 23, 42, 0.08); flex-shrink: 0;">`;
  }
  const initials = escapeHtmlText(String(item.name || '').slice(0, 2).toUpperCase());
  return `<div style="width: 34px; height: 34px; border-radius: 6px; background: var(--surface-subtle); display: flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 600; color: var(--ink-muted); flex-shrink: 0;">${initials}</div>`;
}

function applyProfitabilityPayload(payload, rangeLabel) {
  if (!payload) return;
  const pnl = payload.pnl || {};
  const series = getSeriesFromPayload(payload);
  const hasSales = Number(payload.confirmed_sales_count) > 0;
  const status = document.getElementById('sales-period-status');
  if (status) {
    status.replaceChildren();
    if (!hasSales) {
      const history = document.createElement('a');
      const mode = dashboardData.view_mode === 'general' ? 'general' : 'personalized';
      history.href = ROOT_PATH + '/dashboard?view_mode=' + mode + '&sales_page=1';
      history.textContent = 'ver el historial completo de ventas';
      status.append('No hay ventas confirmadas en este periodo. Puedes cambiar el periodo o ', history, '.');
    }
  }

  const chartWrapper = document.getElementById('sales-chart-wrapper');
  if (chartWrapper) chartWrapper.hidden = !hasSales && !Number(pnl.shrinkage_movements_count);

  if (salesChart) {
    salesChart.data.labels = series.labels;
    salesChart.data.datasets[0].data = series.revenue;
    if (salesChart.data.datasets[1]) salesChart.data.datasets[1].data = series.netProfit;
    if (salesChart.data.datasets[2]) salesChart.data.datasets[2].data = series.lossesAndCosts;
    salesChart.update();
  }

  const netRevEl = document.getElementById('pnl-net-revenue');
  const cogsEl = document.getElementById('pnl-cogs');
  const netProfitEl = document.getElementById('pnl-net-profit');
  const netMarginEl = document.getElementById('pnl-net-margin');
  const lossesEl = document.getElementById('pnl-total-losses');
  const breakdownEl = document.getElementById('pnl-breakdown-note');
  const periodLabelEl = document.getElementById('pnl-period-label');
  const rankingBadgeEl = document.getElementById('ranking-period-badge');
  const immEl = document.getElementById('pnl-immobilized-note');

  if (netRevEl) netRevEl.textContent = formatCOP(Number(pnl.net_revenue || 0));
  if (cogsEl) cogsEl.textContent = formatCOP(Number(pnl.cogs_total || 0));
  if (netProfitEl) netProfitEl.textContent = formatCOP(Number(pnl.net_profit_after_losses_cop || 0));
  if (netMarginEl) netMarginEl.textContent = `Margen neto: ${pnl.net_margin_after_losses_pct || '0.00'}%`;
  if (lossesEl) lossesEl.textContent = formatCOP(Number(pnl.total_losses_cop || 0));
  if (breakdownEl) {
    breakdownEl.textContent = `Mermas: ${formatCOP(Number(pnl.shrinkage_loss_cop || 0))} · Bajo costo: ${formatCOP(Number(pnl.below_cost_loss_cop || 0))}`;
  }
  if (periodLabelEl) periodLabelEl.textContent = rangeLabel;
  if (rankingBadgeEl) rankingBadgeEl.textContent = rangeLabel;
  if (immEl) {
    immEl.innerHTML = `Capital sin rotación (30D): <strong style="color: var(--ink-primary); font-variant-numeric: tabular-nums;">${formatCOP(Number(pnl.immobilized_capital_30d_cop || 0))}</strong>`;
  }

  const topItems = payload.top_selling_products || [];
  const leastItems = payload.least_selling_and_loss_products || [];

  const topBtn = document.querySelector('#ranking-segmented-control [data-ranking-view="top"]');
  const leastBtn = document.querySelector('#ranking-segmented-control [data-ranking-view="least"]');
  if (topBtn) topBtn.textContent = `Qué se vende más (${topItems.length})`;
  if (leastBtn) leastBtn.textContent = `Qué se vende menos y Pérdidas (${leastItems.length})`;

  const topBody = document.getElementById('top-products-tbody');
  if (topBody) {
    topBody.innerHTML = topItems.length
      ? topItems
          .map((item) => {
            const profitNum = Number(item.profit_cop || 0);
            const marginNum = Number(item.margin_pct || 0);
            const profitColor = profitNum < 0 ? '#E11D48' : '#059669';
            const badgeCls = marginNum >= 20 ? 'badge-success' : marginNum > 0 ? 'badge-warning' : 'badge-danger';
            return `<tr>
              <td data-label="Producto"><div style="display: flex; align-items: center; gap: 10px;">${buildThumbnailHtml(item)}<div><div style="font-weight: 600; color: var(--ink-primary);">${escapeHtmlText(item.name)}</div><div style="font-size: 11px; color: var(--ink-muted); font-family: var(--font-mono);">${escapeHtmlText(item.sku)}</div></div></div></td>
              <td data-label="Unidades" class="price-cell" style="text-align: right; font-weight: 600;">${formatQtyValue(item.units_sold)} <span style="font-size: 11px; color: var(--ink-muted); font-weight: 400;">${escapeHtmlText(item.unit)}</span></td>
              <td data-label="Participación"><div style="display: flex; align-items: center; gap: 8px; min-width: 110px;"><div class="share-bar-track"><div class="share-bar-fill" style="width: ${Number(item.revenue_share_pct || 0)}%;"></div></div><span class="price-cell" style="font-size: 11px; color: var(--ink-secondary);">${escapeHtmlText(item.revenue_share_pct)}%</span></div></td>
              <td data-label="Ingresos Netos" class="price-cell" style="text-align: right;">${formatCOP(Number(item.net_revenue || 0))}</td>
              <td data-label="Costo (COGS)" class="price-cell" style="text-align: right; color: var(--ink-muted);">${formatCOP(Number(item.cogs_total || 0))}</td>
              <td data-label="Ganancia Real" class="price-cell" style="text-align: right; font-weight: 600; color: ${profitColor};">${formatCOP(profitNum)}</td>
              <td data-label="Margen" class="price-cell" style="text-align: right;"><span class="${badgeCls}">${escapeHtmlText(item.margin_pct)}%</span></td>
            </tr>`;
          })
          .join('')
      : `<tr><td colspan="7" style="text-align: center; color: var(--ink-muted); padding: 28px;">Aún no se registran ventas confirmadas en este horizonte de tiempo.</td></tr>`;
  }

  const leastBody = document.getElementById('least-products-tbody');
  if (leastBody) {
    leastBody.innerHTML = leastItems.length
      ? leastItems
          .map((item) => {
            const totalLoss = Number(item.shrinkage_loss_cop || 0) + Number(item.below_cost_loss_cop || 0);
            const lossColor = totalLoss > 0 ? '#E11D48' : 'var(--ink-muted)';
            const diagCls =
              item.diagnosis_severity === 'danger'
                ? 'badge-danger'
                : item.diagnosis_severity === 'warning'
                ? 'badge-warning'
                : 'badge-info';
            return `<tr>
              <td data-label="Producto"><div style="display: flex; align-items: center; gap: 10px;">${buildThumbnailHtml(item)}<div><div style="font-weight: 600; color: var(--ink-primary);">${escapeHtmlText(item.name)}</div><div style="font-size: 11px; color: var(--ink-muted); font-family: var(--font-mono);">${escapeHtmlText(item.sku)}</div></div></div></td>
              <td data-label="Vendidas" class="price-cell" style="text-align: right; font-weight: 600;">${formatQtyValue(item.units_sold)}</td>
              <td data-label="Stock Actual" class="price-cell" style="text-align: right;">${formatQtyValue(item.stock_qty)} ${escapeHtmlText(item.unit)}</td>
              <td data-label="Dinero Estancado" class="price-cell" style="text-align: right; font-weight: 600; color: var(--ink-primary);">${formatCOP(Number(item.stock_value_cop || 0))}</td>
              <td data-label="Última Venta" style="font-size: 12px; color: var(--ink-secondary);">${escapeHtmlText(item.last_sale_label)}</td>
              <td data-label="Merma / Pérdida" class="price-cell" style="text-align: right; font-weight: 600; color: ${lossColor};">${formatCOP(totalLoss)}</td>
              <td data-label="Diagnóstico Automático"><span class="${diagCls}">${escapeHtmlText(item.diagnosis)}</span></td>
            </tr>`;
          })
          .join('')
      : `<tr><td colspan="7" style="text-align: center; color: var(--ink-muted); padding: 28px;">Todos los productos del catálogo registran rotación saludable sin alertas de pérdida.</td></tr>`;
  }

  // Actualizar barras por categoría y gráfico donut de métodos de pago
  const catBox = document.getElementById('category-bars-container');
  const cats = (payload.category_distribution || []).slice(0, 5);
  if (catBox) {
    catBox.innerHTML = cats.length
      ? cats
          .map(
            (c) => `<div class="cat-bar-row">
              <div style="display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 4px;">
                <span style="font-weight: 600; color: var(--ink-primary);">${escapeHtmlText(c.category)}</span>
                <span class="price-cell" style="color: var(--ink-secondary);">${formatCOP(Number(c.net_revenue || 0))} (${escapeHtmlText(c.share_pct)}%)</span>
              </div>
              <div class="share-bar-track"><div class="share-bar-fill" style="width: ${Number(c.share_pct || 0)}%;"></div></div>
            </div>`
          )
          .join('')
      : `<p style="font-size: 12px; color: var(--ink-muted); margin: 12px 0 0;">Sin ventas por categoría registradas aún en el periodo.</p>`;
  }

  if (paymentMethodChart) {
    const pms = payload.payment_method_distribution || [];
    const hasData = pms.some((p) => Number(p.net_revenue || 0) > 0);
    paymentMethodChart.data.labels = hasData ? pms.map((p) => p.label) : ['Sin ventas'];
    paymentMethodChart.data.datasets[0].data = hasData ? pms.map((p) => Number(p.net_revenue || 0)) : [1];
    paymentMethodChart.data.datasets[0].backgroundColor = hasData
      ? ['#0D7A6F', '#059669', '#0284C7', '#D97706', '#64748B']
      : ['#E2E8F0'];
    paymentMethodChart.options.plugins.tooltip.enabled = hasData;
    paymentMethodChart.update();
  }
}

function initPaymentMethodChart() {
  const ctx = document.getElementById('paymentMethodChart');
  if (!ctx || !window.Chart) return;
  const pms = dashboardData.profitability?.payment_method_distribution || [];
  const hasData = pms.some((p) => Number(p.net_revenue || 0) > 0);
  const labels = hasData ? pms.map((p) => p.label) : ['Sin ventas'];
  const values = hasData ? pms.map((p) => Number(p.net_revenue || 0)) : [1];
  const palette = hasData
    ? ['#0D7A6F', '#059669', '#0284C7', '#D97706', '#64748B']
    : ['#E2E8F0'];

  paymentMethodChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels,
      datasets: [
        {
          data: values,
          backgroundColor: palette,
          borderWidth: 0,
          hoverOffset: 4,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: '66%',
      plugins: {
        legend: {
          position: 'right',
          labels: { boxWidth: 10, font: { family: 'Inter', size: 11 }, color: '#475569' },
        },
        tooltip: {
          enabled: hasData,
          callbacks: {
            label: (item) => ` ${item.label}: ${formatCOP(item.raw)}`,
          },
        },
      },
    },
  });
}

// --- FILTRADO TEMPORAL DINÁMICO REAL (7D, 30D, 90D, 12M) ---
async function updateChartRange(rangeLabel, btn) {
  const requestId = ++salesRangeRequest;
  const status = document.getElementById('sales-period-status');
  const days = getRangeDays(rangeLabel);

  try {
    let payload = profitabilityCache[days];
    if (!payload) {
      if (status) status.textContent = 'Cargando ventas del periodo…';
      const res = await fetch(`${ROOT_PATH}/api/analytics/profitability?period_days=${days}`, {
        headers: getAuthHeaders(),
        credentials: 'same-origin',
      });
      if (!res.ok) throw new Error('No se pudo consultar el periodo de ventas.');
      payload = await res.json();
      profitabilityCache[days] = payload;
    }

    if (requestId !== salesRangeRequest) return;
    document.querySelectorAll('.hero-header .horizon-btn').forEach((button) => {
      const active = button === btn;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    applyProfitabilityPayload(payload, rangeLabel);
  } catch (error) {
    if (requestId === salesRangeRequest && status) {
      status.textContent = 'No se pudo cargar el periodo. Los datos anteriores siguen visibles.';
    }
    console.error('Error actualizando horizonte de rentabilidad:', error);
  }
}

// --- PESTAÑAS DE TABLAS OPERATIVAS (SHOPIFY POLARIS) ---
function switchTableTab(viewName, btn) {
  document.querySelectorAll('.table-tab-btn').forEach((b) => b.classList.remove('active'));
  if (btn) btn.classList.add('active');

  const vInventory = document.getElementById('table-view-inventory');
  const vSales = document.getElementById('table-view-sales');
  const vPareto = document.getElementById('table-view-pareto');

  showPanel(vInventory, viewName === 'inventory');
  showPanel(vSales, viewName === 'sales');
  showPanel(vPareto, viewName === 'pareto');
}

// --- INICIALIZACIÓN DE GRÁFICAS (CHART.JS) ---
function initSalesChart(initialRange = '30D') {
  const ctx = document.getElementById('salesTrendChart');
  if (!ctx || !window.Chart) return;

  const days = getRangeDays(initialRange);
  const initialPayload = profitabilityCache[days] || dashboardData.profitability || {};
  const chartData = getSeriesFromPayload(initialPayload);

  salesChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels: chartData.labels,
      datasets: [
        {
          label: 'Ingresos Netos ($)',
          data: chartData.revenue,
          borderColor: '#0D7A6F',
          backgroundColor: 'rgba(13, 122, 111, 0.08)',
          fill: true,
          tension: 0.3,
          borderWidth: 2.2,
          pointRadius: 4,
          pointHoverRadius: 6,
          pointBackgroundColor: '#FFFFFF',
          pointBorderColor: '#0D7A6F',
          pointBorderWidth: 2,
        },
        {
          label: 'Ganancia Neta Real ($)',
          data: chartData.netProfit,
          borderColor: '#059669',
          backgroundColor: 'rgba(5, 150, 105, 0.04)',
          fill: false,
          tension: 0.3,
          borderWidth: 2,
          pointRadius: 3.5,
          pointHoverRadius: 5,
          pointBackgroundColor: '#FFFFFF',
          pointBorderColor: '#059669',
          pointBorderWidth: 2,
        },
        {
          label: 'Costos y Pérdidas ($)',
          data: chartData.lossesAndCosts,
          borderColor: '#E11D48',
          backgroundColor: 'rgba(225, 29, 72, 0.04)',
          borderDash: [5, 4],
          fill: false,
          tension: 0.3,
          borderWidth: 1.8,
          pointRadius: 3,
          pointHoverRadius: 5,
          pointBackgroundColor: '#FFFFFF',
          pointBorderColor: '#E11D48',
          pointBorderWidth: 1.8,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true,
          position: 'top',
          align: 'end',
          labels: {
            usePointStyle: true,
            boxWidth: 8,
            font: { family: 'Inter', size: 11, weight: '600' },
            color: '#475569',
          },
        },
        tooltip: {
          backgroundColor: '#0F172A',
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: (item) => ` ${item.dataset.label}: ${formatCOP(item.raw)}`,
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { font: { family: 'Inter', size: 11 }, color: '#64748B' },
        },
        y: {
          grid: { color: '#F1F5F9' },
          ticks: {
            font: { family: 'Inter', size: 11 },
            color: '#64748B',
            callback: (v) => formatCOP(v),
          },
        },
      },
    },
  });
}

function initInventoryChart(requestedMode = 'auto') {
  const ctx = document.getElementById('inventoryStockChart');
  if (!ctx || !window.Chart) return;

  const catalog = getProductsCatalog();
  const sourceProds = catalog.filter((p) => !p.is_training_data);

  const alertProds = sourceProds
    .filter((p) => (parseFloat(p.stock_qty) || 0) <= (parseFloat(p.min_stock) || 0))
    .sort((a, b) => {
      const sa = parseFloat(a.stock_qty) || 0;
      const sb = parseFloat(b.stock_qty) || 0;
      if (sa !== sb) return sa - sb;
      return ((parseFloat(b.min_stock) || 0) - sb) - ((parseFloat(a.min_stock) || 0) - sa);
    });

  const topStockProds = sourceProds
    .slice()
    .sort((a, b) => {
      const valA = (parseFloat(a.stock_qty) || 0) * (parseFloat(a.cost_price) || 0);
      const valB = (parseFloat(b.stock_qty) || 0) * (parseFloat(b.cost_price) || 0);
      if (valB !== valA) return valB - valA;
      return (parseFloat(b.stock_qty) || 0) - (parseFloat(a.stock_qty) || 0);
    });

  let activeMode = requestedMode === 'top_stock' ? 'top_stock' : 'alerts';
  if (requestedMode === 'auto' && !alertProds.length) {
    activeMode = 'top_stock';
  }
  const chosenProds = (activeMode === 'alerts' && alertProds.length ? alertProds : topStockProds).slice(0, 10);

  document.querySelectorAll?.('.inv-chart-mode-btn')?.forEach((btn) => {
    const isMatch = btn.getAttribute('data-inv-chart-mode') === activeMode;
    btn.classList.toggle('active', isMatch);
  });
  const subEl = document.getElementById('inv-chart-subtitle');
  if (subEl) {
    subEl.textContent =
      activeMode === 'alerts'
        ? (alertProds.length
            ? `Mostrando ${chosenProds.length} productos prioritarios por agotar o en alerta de mínimo.`
            : 'Sin alertas críticas de quiebre: mostrando productos con mayor capital en bodega.')
        : `Mostrando los ${chosenProds.length} productos con mayor capital o existencias disponibles.`;
  }

  if (inventoryChart && typeof inventoryChart.destroy === 'function') {
    inventoryChart.destroy();
  }

  const labels = chosenProds.map((p) => {
    const name = String(p.name || p.sku || 'Producto').trim();
    return name.length > 26 ? `${name.slice(0, 25)}...` : name;
  });
  const stockData = chosenProds.map((p) => parseFloat(p.stock_qty) || 0);
  const minData = chosenProds.map((p) => parseFloat(p.min_stock) || 0);
  const barColors = chosenProds.map((p) => {
    const s = parseFloat(p.stock_qty) || 0;
    const m = parseFloat(p.min_stock) || 0;
    if (s <= 0) return '#DC2626';
    if (s <= m) return '#D97706';
    return '#0D7A6F';
  });

  inventoryChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels,
      datasets: [
        {
          label: 'Stock Actual',
          data: stockData,
          backgroundColor: barColors,
          borderRadius: 6,
          barThickness: 14,
        },
        {
          label: 'Stock Mínimo',
          data: minData,
          backgroundColor: 'rgba(148, 163, 184, 0.35)',
          borderColor: '#94A3B8',
          borderWidth: 1,
          borderRadius: 6,
          barThickness: 10,
        },
      ],
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: 'top',
          labels: { boxWidth: 12, font: { family: 'Inter', size: 12 } },
        },
        tooltip: {
          backgroundColor: '#0F172A',
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            title: (items) => {
              const p = items?.[0] ? chosenProds[items[0].dataIndex] : null;
              return p ? `${p.name} (${p.sku})` : '';
            },
            afterTitle: (items) => {
              const p = items?.[0] ? chosenProds[items[0].dataIndex] : null;
              if (!p) return '';
              const s = parseFloat(p.stock_qty) || 0;
              const m = parseFloat(p.min_stock) || 0;
              const state = s <= 0 ? 'Agotado' : s <= m ? 'Stock bajo' : 'Disponible';
              return `${p.category || 'General'} · Estado: ${state}`;
            },
            label: (item) => {
              const prodUnit = chosenProds[item.dataIndex]?.unit || 'und';
              return ` ${item.dataset.label}: ${formatQtyValue(item.raw)} ${prodUnit}`;
            },
            footer: (items) => {
              const p = items?.[0] ? chosenProds[items[0].dataIndex] : null;
              if (!p) return '';
              const val = (parseFloat(p.stock_qty) || 0) * (parseFloat(p.cost_price) || 0);
              return `Capital en bodega: ${formatCOP(val)}`;
            },
          },
        },
      },
      scales: {
        x: {
          beginAtZero: true,
          grid: { color: '#F1F5F9' },
          ticks: { precision: 0, font: { family: 'Inter', size: 11 }, color: '#64748B' },
        },
        y: {
          grid: { display: false },
          ticks: { font: { family: 'Inter', size: 11 }, color: '#334155' },
        },
      },
    },
  });
}

function initForecastChart() {
  const ctx = document.getElementById('forecastOlsChart');
  if (!ctx || !window.Chart) return;

  const forecast = dashboardData.forecast || {};
  if (forecast.status !== 'ok') return;
  const audit = forecast.audit_table || [];
  let labels = [];
  let histData = [];

  if (audit.length >= 3) {
    labels = audit.map((r) => r.period_label || `P${r.period_index}`);
    histData = audit.map((r) => r.observed_y);
    labels.push('Proyección (t+1)');
    histData.push(forecast.next_period_ols ?? null);
  } else {
    return;
  }

  forecastChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels: labels,
      datasets: [
        {
          label: 'Ajuste OLS e Histórico',
          data: histData,
          borderColor: '#1E3A8A',
          backgroundColor: 'rgba(30, 58, 138, 0.05)',
          borderWidth: 2.2,
          pointRadius: 4,
          pointHoverRadius: 6,
          pointBackgroundColor: '#FFFFFF',
          pointBorderColor: '#1E3A8A',
          segment: {
            borderDash: (ctx) => (ctx.p1DataIndex === histData.length - 1 ? [6, 6] : undefined),
          },
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#0F172A',
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: (item) => ' ' + formatCOP(item.raw),
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { font: { family: 'Inter', size: 11 }, color: '#64748B' },
        },
        y: {
          grid: { color: '#F1F5F9', borderDash: [4, 4] },
          ticks: {
            font: { family: 'Inter', size: 11 },
            color: '#64748B',
            callback: (v) => formatCOP(v),
          },
        },
      },
    },
  });
}

function initForecastModuleChart() {
  const ctx = document.getElementById('forecastModuleChart');
  if (!ctx || !window.Chart) return;

  const forecast = dashboardData.forecast || {};
  if (forecast.status !== 'ok') return;
  const audit = forecast.audit_table || [];
  let labels = [];
  let histData = [];

  if (audit.length >= 3) {
    labels = audit.map((r) => r.period_label || `P${r.period_index}`);
    histData = audit.map((r) => r.observed_y);
    labels.push('Proyección (t+1)');
    histData.push(forecast.next_period_ols ?? null);
  } else {
    return;
  }

  forecastModuleChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels: structuredClone(labels),
      datasets: [
        {
          label: 'Ventas Reales y Proyección OLS',
          data: structuredClone(histData),
          borderColor: '#1E3A8A',
          backgroundColor: 'rgba(30, 58, 138, 0.05)',
          borderWidth: 2.4,
          pointRadius: 4,
          pointHoverRadius: 6,
          pointBackgroundColor: '#FFFFFF',
          pointBorderColor: '#1E3A8A',
          segment: {
            borderDash: (ctx) => (ctx.p1DataIndex === histData.length - 1 ? [6, 6] : undefined),
          },
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#0F172A',
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: (item) => ' ' + formatCOP(item.raw),
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { font: { family: 'Inter', size: 11 }, color: '#64748B' },
        },
        y: {
          grid: { color: '#F1F5F9', borderDash: [4, 4] },
          ticks: {
            font: { family: 'Inter', size: 11 },
            color: '#64748B',
            callback: (v) => formatCOP(v),
          },
        },
      },
    },
  });
}

// --- CARRITO MULTI-PRODUCTO EN "+ REGISTRAR VENTA" ---
function normalizeSearchText(text) {
  return String(text ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

function isOnlyInStockFilterActive() {
  return Boolean(document.getElementById('sale-only-in-stock')?.checked);
}

function getProductsCatalog() {
  const practice = Boolean(window.__SPOTLIGHT_TRAINING_ACTIVE__);
  return (dashboardData.products || []).filter((product) => Boolean(product.is_training_data) === practice);
}

function getSaleCatalogSortedBySku({ onlyInStock = false } = {}) {
  const catalog = getProductsCatalog()
    .slice()
    .sort((a, b) => {
      const skuCmp = String(a.sku || '').localeCompare(String(b.sku || ''), 'es', {
        numeric: true,
        sensitivity: 'base',
      });
      if (skuCmp !== 0) return skuCmp;
      return String(a.name || '').localeCompare(String(b.name || ''), 'es', { sensitivity: 'base' });
    });
  if (!onlyInStock) return catalog;
  return catalog.filter((p) => (parseFloat(p.stock_qty) || 0) > 0);
}

function getMatchingSaleProducts(rawQuery) {
  const normQ = normalizeSearchText(rawQuery);
  const catalog = getSaleCatalogSortedBySku({ onlyInStock: isOnlyInStockFilterActive() });
  if (!normQ) return catalog.slice(0, 12);
  const tokens = normQ.split(/\s+/).filter(Boolean);
  return catalog.filter((p) => {
    const haystack = normalizeSearchText(`${p.sku || ''} ${p.name || ''} ${p.category || ''}`);
    return tokens.every((tk) => haystack.includes(tk));
  });
}

function renderSaleSearchResults(rawQuery) {
  const box = document.getElementById('sale-search-results');
  if (!box) return;
  const trimmed = String(rawQuery ?? '').trim();
  if (!trimmed) {
    box.innerHTML = '';
    box.style.display = 'none';
    return;
  }
  const matches = getMatchingSaleProducts(trimmed).slice(0, 12);
  box.innerHTML = '';
  box.style.display = 'block';
  if (!matches.length) {
    const emptyDiv = document.createElement('div');
    emptyDiv.className = 'sale-search-empty';
    emptyDiv.textContent = 'No encontramos productos disponibles con ese criterio.';
    box.appendChild(emptyDiv);
    return;
  }
  matches.forEach((p) => {
    const stock = parseFloat(p.stock_qty) || 0;
    const minStock = parseFloat(p.min_stock) || 0;
    const isOut = stock <= 0;
    const itemBtn = document.createElement('button');
    itemBtn.type = 'button';
    itemBtn.className = `sale-search-item${isOut ? ' is-out' : ''}`;
    if (isOut) itemBtn.disabled = true;

    const leftDiv = document.createElement('div');
    const titleDiv = document.createElement('div');
    titleDiv.style.fontWeight = '600';
    titleDiv.style.color = 'var(--ink-primary)';
    titleDiv.textContent = `${p.sku || 'SKU'} · ${p.name || ''}`;
    const metaDiv = document.createElement('div');
    metaDiv.style.fontSize = '11px';
    metaDiv.style.color = 'var(--ink-muted)';
    metaDiv.textContent = `${p.category || 'General'} · Stock: ${formatQtyValue(stock)} ${p.unit || 'und'}`;
    leftDiv.appendChild(titleDiv);
    leftDiv.appendChild(metaDiv);

    const rightDiv = document.createElement('div');
    rightDiv.style.textAlign = 'right';
    rightDiv.style.flexShrink = '0';
    const priceDiv = document.createElement('div');
    priceDiv.className = 'price-cell';
    priceDiv.style.fontWeight = '700';
    priceDiv.textContent = p.final_price != null ? formatCOP(p.final_price) : formatCOP(p.sale_price || 0);
    const badgeSpan = document.createElement('span');
    badgeSpan.className = isOut ? 'badge-danger' : stock <= minStock ? 'badge-warning' : 'badge-success';
    badgeSpan.textContent = isOut ? 'Agotado' : stock <= minStock ? 'Bajo' : 'Disponible';
    rightDiv.appendChild(priceDiv);
    rightDiv.appendChild(badgeSpan);

    itemBtn.appendChild(leftDiv);
    itemBtn.appendChild(rightDiv);

    if (!isOut) {
      itemBtn.addEventListener('click', () => {
        if (selectProductIntoCart(p.id)) {
          const inp = document.getElementById('sale-product-search');
          if (inp) {
            inp.value = '';
            inp.focus();
          }
          box.innerHTML = '';
          box.style.display = 'none';
        }
      });
    }
    box.appendChild(itemBtn);
  });
}

function selectProductIntoCart(productId) {
  const prods = getProductsCatalog();
  const prod = prods.find((p) => p.id === productId);
  if (!prod) return false;
  const stock = parseFloat(prod.stock_qty) || 0;
  if (stock <= 0) {
    showToast(`'${prod.name || prod.sku}' está agotado en inventario.`, 'error');
    return false;
  }

  const existingIdx = cartLines.findIndex((cl) => cl.product_id === prod.id);
  if (existingIdx >= 0) {
    const nextQty = Math.round(((Number(cartLines[existingIdx].quantity) || 0) + 1) * 1000) / 1000;
    if (scaledUnsigned(nextQty, 3) > scaledUnsigned(stock, 3)) {
      showToast(`Stock máximo alcanzado para '${prod.name || prod.sku}' (${formatQtyValue(stock)}).`, 'error');
      return false;
    }
    cartLines[existingIdx].quantity = nextQty;
    cartLines[existingIdx].custom_line_total = null;
    cartLines[existingIdx]._autoDefault = false;
    renderCart();
    calculateCartTotals();
    return true;
  }

  if (cartLines.length === 1 && cartLines[0]._autoDefault) {
    cartLines[0] = {
      product_id: prod.id,
      quantity: 1,
      unit_price: parseFloat(prod.sale_price) || 0,
      discount: 0,
      custom_line_total: null,
      max_stock: stock,
      _autoDefault: false,
    };
    renderCart();
    calculateCartTotals();
    return true;
  }

  addCartLine(prod.id, { autoDefault: false });
  return true;
}

function updateCashChangeDisplay(totalAmount = lastCartTotalCop) {
  const box = document.getElementById('sale-cash-change-box');
  const paymentSel = document.getElementById('sale-payment');
  const tenderedInput = document.getElementById('sale-cash-tendered');
  const display = document.getElementById('sale-cash-change-display');
  if (!box || !display) return;

  const isCash = !paymentSel || paymentSel.value === 'cash';
  box.style.display = isCash ? 'block' : 'none';
  if (!isCash || !tenderedInput) {
    display.textContent = '';
    display.className = 'sale-cash-change-display';
    return;
  }

  const raw = String(tenderedInput.value ?? '').trim();
  if (!raw) {
    display.textContent = '';
    display.className = 'sale-cash-change-display';
    return;
  }
  const tendered = Number(raw);
  if (!Number.isFinite(tendered) || tendered < 0) {
    display.textContent = '';
    display.className = 'sale-cash-change-display';
    return;
  }
  const diff = Math.round((tendered - Number(totalAmount || 0)) * 100) / 100;
  if (diff >= 0) {
    display.textContent = `Vueltas a entregar: ${formatCOP(diff)}`;
    display.className = 'sale-cash-change-display sale-cash-change-display--ok';
  } else {
    display.textContent = `Faltan: ${formatCOP(Math.abs(diff))}`;
    display.className = 'sale-cash-change-display sale-cash-change-display--short';
  }
}

function renderCart() {
  const container = document.getElementById('sale-cart-items');
  if (!container) return;

  const allProds = getSaleCatalogSortedBySku({ onlyInStock: false });
  const visibleProds = getSaleCatalogSortedBySku({ onlyInStock: isOnlyInStockFilterActive() });
  container.innerHTML = '';

  if (!cartLines.length) {
    container.innerHTML =
      '<div class="cart-empty-state">Busca un producto arriba por nombre, SKU o categoría para agregarlo a la venta.</div>';
    return;
  }

  cartLines.forEach((line, index) => {
    const row = document.createElement('div');
    row.className = 'cart-item-row';

    // Miniatura visual del producto
    const selectedProd = allProds.find((p) => p.id === line.product_id) || visibleProds[0] || allProds[0];
    const rowProds = selectedProd && !visibleProds.some((p) => p.id === selectedProd.id)
      ? [selectedProd, ...visibleProds]
      : visibleProds;
    const unitName = selectedProd?.unit || 'und';
    const thumbWrap = document.createElement('div');
    thumbWrap.style.flexShrink = '0';
    function updateThumb(p) {
      if (p && p.image_url) {
        thumbWrap.innerHTML = `<img src="${escapeHtmlText(ROOT_PATH+p.image_url)}" class="product-avatar-img" style="width: 36px; height: 36px; border-radius: 6px;">`;
      } else {
        const init = (p ? p.name : 'PR').slice(0, 2).toUpperCase();
        thumbWrap.innerHTML = `<div class="product-avatar-fallback" style="width: 36px; height: 36px; font-size: 11px; border-radius: 6px;">${escapeHtmlText(init)}</div>`;
      }
    }
    updateThumb(selectedProd);

    // 1. Selector de Producto ordenado por SKU
    const select = document.createElement('select');
    select.className = 'form-input cart-product-select';
    select.required = true;
    select.setAttribute('data-index', index);

    rowProds.forEach((p) => {
      const opt = document.createElement('option');
      opt.value = p.id;
      const effVat = effectiveProductVatRate(p);
      const vatTxt = effVat > 0 ? ` | IVA ${effVat}%` : '';
      opt.textContent = `${p.sku} - ${p.name} (Stock: ${formatQtyValue(p.stock_qty)} ${p.unit || 'und'} | ${formatCOP(p.sale_price)}${vatTxt})`;
      opt.setAttribute('data-price', p.sale_price);
      opt.setAttribute('data-stock', p.stock_qty);
      if (p.id === line.product_id) {
        opt.selected = true;
      }
      select.appendChild(opt);
    });

    // Botón Quitar Línea
    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.className = 'cart-btn-remove';
    removeBtn.title = 'Quitar este producto de la venta';
    removeBtn.textContent = 'X';
    removeBtn.addEventListener('click', () => {
      cartLines.splice(index, 1);
      renderCart();
      calculateCartTotals();
    });

    const topRow = document.createElement('div');
    topRow.className = 'cart-row-top';
    topRow.appendChild(thumbWrap);
    topRow.appendChild(select);
    topRow.appendChild(removeBtn);

    // 2. Cantidad + Unidad + Chips Rápidos
    const qtyBox = document.createElement('div');
    const qtyLabel = document.createElement('div');
    qtyLabel.className = 'cart-field-label';
    qtyLabel.textContent = `Cantidad a vender (${unitName})`;

    const qtyInputGroup = document.createElement('div');
    qtyInputGroup.className = 'cart-qty-input-group';

    const qtyInput = document.createElement('input');
    qtyInput.type = 'number';
    qtyInput.min = '0.001';
    qtyInput.step = '0.001';
    qtyInput.className = 'form-input cart-quantity-input';
    qtyInput.value = line.quantity || 1;
    qtyInput.setAttribute('data-index', index);
    qtyInput.setAttribute('aria-label', `Cantidad en ${unitName}`);

    const unitBadge = document.createElement('span');
    unitBadge.className = 'cart-unit-badge';
    unitBadge.textContent = unitName;

    qtyInputGroup.appendChild(qtyInput);
    qtyInputGroup.appendChild(unitBadge);

    const chipsBox = document.createElement('div');
    chipsBox.className = 'cart-quick-chips';

    const deltaNote = document.createElement('div');
    deltaNote.className = 'cart-stock-delta-note';

    qtyBox.appendChild(qtyLabel);
    qtyBox.appendChild(qtyInputGroup);
    qtyBox.appendChild(chipsBox);
    qtyBox.appendChild(deltaNote);

    // 3. Total editable de la línea (para precios por presentación / combos)
    const priceBox = document.createElement('div');
    const priceLabel = document.createElement('div');
    priceLabel.className = 'cart-field-label';
    priceLabel.textContent =
      effectiveProductVatRate(selectedProd) > 0 ? 'Base línea sin IVA (COP)' : 'Total línea (COP)';

    const totalInput = document.createElement('input');
    totalInput.type = 'number';
    totalInput.min = '0';
    totalInput.step = '0.01';
    totalInput.className = 'form-input cart-line-total-input';
    totalInput.setAttribute('data-index', index);
    totalInput.setAttribute('aria-label', 'Valor total de esta línea');

    const unitRateHint = document.createElement('div');
    unitRateHint.className = 'price-cell';
    unitRateHint.style.fontSize = '11px';
    unitRateHint.style.color = 'var(--ink-muted)';
    unitRateHint.style.textAlign = 'right';
    unitRateHint.style.marginTop = '4px';

    const resetPriceBtn = document.createElement('button');
    resetPriceBtn.type = 'button';
    resetPriceBtn.className = 'cart-reset-price-btn';
    resetPriceBtn.textContent = 'Usar precio base';
    resetPriceBtn.style.display = line.custom_line_total != null ? 'inline-block' : 'none';

    const initialTotalVal =
      line.custom_line_total != null
        ? Number(line.custom_line_total)
        : lineAmounts(line.quantity, line.unit_price, 0).base;
    totalInput.value = String(Math.round(initialTotalVal * 100) / 100);
    unitRateHint.textContent = `${formatCOP(initialTotalVal)}`;

    function rebuildChipsForProduct(prodObj) {
      chipsBox.innerHTML = '';
      const u = prodObj?.unit || 'und';
      getQuickQuantitiesForUnit(u).forEach((q) => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'cart-quick-chip';
        if (Math.abs(Number(cartLines[index]?.quantity || 0) - q) < 0.0005) {
          chip.classList?.add('active');
        }
        chip.textContent = `${formatQtyValue(q)} ${u}`;
        chip.addEventListener('click', () => {
          cartLines[index].quantity = q;
          cartLines[index].custom_line_total = null;
          cartLines[index]._autoDefault = false;
          qtyInput.value = String(q);
          resetPriceBtn.style.display = 'none';
          chipsBox.querySelectorAll?.('.cart-quick-chip')?.forEach((c) => c.classList?.remove('active'));
          chip.classList?.add('active');
          calculateCartTotals();
        });
        chipsBox.appendChild(chip);
      });
    }
    rebuildChipsForProduct(selectedProd);

    select.addEventListener('change', (e) => {
      const newProd = allProds.find((p) => p.id === e.target.value);
      cartLines[index].product_id = e.target.value;
      cartLines[index].custom_line_total = null;
      cartLines[index]._autoDefault = false;
      if (newProd) {
        cartLines[index].unit_price = parseFloat(newProd.sale_price) || 0;
        cartLines[index].max_stock = parseFloat(newProd.stock_qty) || 0;
        const u = newProd.unit || 'und';
        unitBadge.textContent = u;
        qtyLabel.textContent = `Cantidad a vender (${u})`;
        priceLabel.textContent =
          effectiveProductVatRate(newProd) > 0 ? 'Base línea sin IVA (COP)' : 'Total línea (COP)';
      }
      resetPriceBtn.style.display = 'none';
      updateThumb(newProd);
      rebuildChipsForProduct(newProd);
      calculateCartTotals();
    });

    qtyInput.addEventListener('input', (e) => {
      const val = Number(e.target.value);
      cartLines[index].quantity = Number.isFinite(val) && val > 0 ? val : 0;
      cartLines[index].custom_line_total = null;
      cartLines[index]._autoDefault = false;
      resetPriceBtn.style.display = 'none';
      chipsBox.querySelectorAll?.('.cart-quick-chip')?.forEach((c) => {
        const chipVal = Number(String(c.textContent).split(' ')[0].replace(',', '.'));
        c.classList?.toggle('active', Math.abs(cartLines[index].quantity - chipVal) < 0.0005);
      });
      calculateCartTotals();
    });

    totalInput.addEventListener('input', (e) => {
      const raw = String(e.target.value ?? '').trim();
      const val = Number(raw);
      cartLines[index]._autoDefault = false;
      if (raw === '' || !Number.isFinite(val) || val < 0) {
        cartLines[index].custom_line_total = null;
        resetPriceBtn.style.display = 'none';
      } else {
        cartLines[index].custom_line_total = val;
        resetPriceBtn.style.display = 'inline-block';
      }
      calculateCartTotals();
    });

    resetPriceBtn.addEventListener('click', () => {
      cartLines[index].custom_line_total = null;
      cartLines[index]._autoDefault = false;
      resetPriceBtn.style.display = 'none';
      calculateCartTotals();
    });

    priceBox.appendChild(priceLabel);
    priceBox.appendChild(totalInput);
    priceBox.appendChild(unitRateHint);
    priceBox.appendChild(resetPriceBtn);

    const controlsRow = document.createElement('div');
    controlsRow.className = 'cart-row-controls';
    controlsRow.appendChild(qtyBox);
    controlsRow.appendChild(priceBox);

    row.appendChild(topRow);
    row.appendChild(controlsRow);
    container.appendChild(row);
  });
}

function addCartLine(defaultProdId = null, { autoDefault = false } = {}) {
  const prods = getSaleCatalogSortedBySku({ onlyInStock: false });
  if (!prods.length) return;

  const availableUnused = prods.find(
    (p) => (parseFloat(p.stock_qty) || 0) > 0 && !cartLines.some((cl) => cl.product_id === p.id)
  );
  const firstUnused = prods.find((p) => !cartLines.some((cl) => cl.product_id === p.id));
  const firstInStock = prods.find((p) => (parseFloat(p.stock_qty) || 0) > 0);
  const targetProd = defaultProdId
    ? prods.find((p) => p.id === defaultProdId) || prods[0]
    : availableUnused || firstUnused || firstInStock || prods[0];

  cartLines.push({
    product_id: targetProd.id,
    quantity: 1,
    unit_price: parseFloat(targetProd.sale_price) || 0,
    discount: 0,
    custom_line_total: null,
    max_stock: parseFloat(targetProd.stock_qty) || 0,
    _autoDefault: Boolean(autoDefault),
  });

  renderCart();
  calculateCartTotals();
}

function scaledUnsigned(value, places) {
  const text = String(value ?? 0);
  if (!/^\d+(?:\.\d+)?$/.test(text)) return 0n;
  const [whole,fraction=''] = text.split('.');
  return BigInt(whole) * 10n ** BigInt(places) + BigInt(fraction.slice(0,places).padEnd(places,'0') || '0');
}

function effectiveProductVatRate(prod) {
  const taxStatus = dashboardData.company_tax?.status;
  if (taxStatus !== 'responsible') return 0;
  const vatScope = dashboardData.company_tax?.vat_scope || (taxStatus === 'responsible' ? 'per_product' : 'none');
  if (taxStatus === 'responsible' && vatScope === 'all_products') {
    return Number(dashboardData.company_tax?.default_vat_rate || 19);
  }
  return prod ? Number(prod.vat_rate) || 0 : 0;
}

function lineAmounts(quantity, price, rate) {
  const baseCents=(scaledUnsigned(quantity,3)*scaledUnsigned(price,2)+500n)/1000n;
  const vatCents=(baseCents*scaledUnsigned(rate,2)+5000n)/10000n;
  return {base:Number(baseCents)/100,vat:Number(vatCents)/100};
}

function calculateCartTotals() {
  const prods = getProductsCatalog();
  let subtotalCents = 0n;
  let totalVatCents = 0n;
  const rawTaxStatus = dashboardData.company_tax?.status || 'pending';
  const taxStatus = rawTaxStatus === 'pending' && window.__SPOTLIGHT_TRAINING_ACTIVE__ ? 'not_responsible' : rawTaxStatus;
  const vatScope = dashboardData.company_tax?.vat_scope || (taxStatus === 'responsible' ? 'per_product' : 'none');
  let stockErrorMsg = taxStatus === 'pending' ? 'Confirma la condición de IVA de la empresa antes de vender.' : '';
  const quantitiesByProduct = new Map();

  cartLines.forEach((line) => {
    const prod = prods.find((p) => p.id === line.product_id);
    const basePrice = prod ? parseFloat(prod.sale_price) || 0 : line.unit_price || 0;
    const stock = prod ? parseFloat(prod.stock_qty) || 0 : line.max_stock || 0;
    const qty = line.quantity || 0;
    const unit = prod?.unit || 'und';

    line.max_stock = stock;

    const hasCustomTotal =
      line.custom_line_total !== null &&
      line.custom_line_total !== undefined &&
      Number.isFinite(Number(line.custom_line_total)) &&
      Number(line.custom_line_total) >= 0;

    if (hasCustomTotal && qty > 0) {
      const pricing = computePresentationPricing(qty, line.custom_line_total);
      line.unit_price = pricing.unitPrice;
      line.discount = pricing.discount;
    } else {
      line.unit_price = basePrice;
      line.discount = 0;
    }

    const requested = (quantitiesByProduct.get(line.product_id) ?? 0n) + scaledUnsigned(qty, 3);
    quantitiesByProduct.set(line.product_id, requested);
    if (!prod) {
      stockErrorMsg = 'Selecciona un producto disponible para cada línea.';
    } else if (requested > scaledUnsigned(stock, 3)) {
      stockErrorMsg = `La cantidad total de '${prod.name || prod.sku}' (${formatQtyValue(Number(requested) / 1000)} ${unit}) supera el stock disponible (${formatQtyValue(stock)} ${unit}).`;
    } else if (qty <= 0) {
      stockErrorMsg = 'Ingresa una cantidad mayor a cero (hasta tres decimales).';
    }

    const rate = effectiveProductVatRate(prod);
    const baseAfterDiscount = hasCustomTotal && qty > 0
      ? Math.max(0, Number(line.custom_line_total))
      : lineAmounts(qty, line.unit_price, rate).base;
    const baseCents = scaledUnsigned(baseAfterDiscount.toFixed(2), 2);
    const vatCents = (baseCents * scaledUnsigned(rate, 2) + 5000n) / 10000n;
    subtotalCents += baseCents;
    totalVatCents += vatCents;
  });

  // Base e IVA por artículo; el servidor confirma los importes definitivos.
  const subtotal = Number(subtotalCents) / 100;
  const vatTotal = Number(totalVatCents) / 100;
  const total = Number(subtotalCents + totalVatCents) / 100;

  const subtotalEl = document.getElementById('sale-subtotal-display');
  const vatEl = document.getElementById('sale-vat-display');
  const vatModeNoteEl = document.getElementById('sale-vat-mode-note');
  const totalEl = document.getElementById('sale-total-display');
  const warningEl = document.getElementById('cart-stock-warning');
  const warningText = document.getElementById('cart-stock-warning-text');
  const submitBtn = document.getElementById('btn-submit-sale');

  if (subtotalEl) subtotalEl.textContent = formatCOP(subtotal);
  if (vatEl) vatEl.textContent = taxStatus === 'pending' ? 'Por confirmar' : formatCOP(vatTotal);
  if (totalEl) totalEl.textContent = taxStatus === 'pending' ? 'Por confirmar' : formatCOP(total);
  if (vatModeNoteEl) {
    if (taxStatus === 'not_responsible') {
      vatModeNoteEl.textContent = 'Empresa configurada sin IVA (puedes activarlo en Mis Datos).';
    } else if (taxStatus === 'responsible' && vatScope === 'all_products') {
      const defRate = Number(dashboardData.company_tax?.default_vat_rate || 19);
      vatModeNoteEl.textContent = `IVA general ${defRate}% activo en todos los productos.`;
    } else if (taxStatus === 'responsible') {
      vatModeNoteEl.textContent = 'IVA calculado según la tarifa de cada producto.';
    } else {
      vatModeNoteEl.textContent = 'Confirma la condición de IVA en Mis Datos.';
    }
  }

  if (warningEl) warningEl.style.display = stockErrorMsg ? 'block' : 'none';
  if (warningText) warningText.textContent = stockErrorMsg;
  const canSubmit = cartLines.length > 0 && !stockErrorMsg && !submittingSale;
  if (submitBtn) submitBtn.disabled = !canSubmit;

  // Actualizar subtotales y vista previa de stock de cada línea
  const rows = document.querySelectorAll('#sale-cart-items .cart-item-row');
  rows.forEach((row, idx) => {
    const line = cartLines[idx];
    if (!line) return;
    const prod = prods.find((p) => p.id === line.product_id);
    const unit = prod?.unit || 'und';
    const hasCustom =
      line.custom_line_total !== null &&
      line.custom_line_total !== undefined &&
      Number.isFinite(Number(line.custom_line_total)) &&
      Number(line.custom_line_total) >= 0;
    const lineBase = hasCustom && line.quantity > 0
      ? Number(line.custom_line_total)
      : lineAmounts(line.quantity, line.unit_price, 0).base;

    const totalInput = row.querySelector?.('.cart-line-total-input');
    if (totalInput && !hasCustom && document.activeElement !== totalInput) {
      totalInput.value = String(Math.round(lineBase * 100) / 100);
    }

    const subtotalCol = row.querySelector?.('.price-cell');
    if (subtotalCol) {
      const perUnitEff = line.quantity > 0 ? lineBase / line.quantity : line.unit_price;
      subtotalCol.textContent = `${formatCOP(lineBase)} (${formatCOP(perUnitEff)} / ${unit})`;
    }

    const deltaNote = row.querySelector?.('.cart-stock-delta-note');
    if (deltaNote) {
      const remaining = Number(scaledUnsigned(prod?.stock_qty, 3) - (quantitiesByProduct.get(line.product_id) || 0n)) / 1000;
      const over = remaining < -0.0005;
      deltaNote.classList?.toggle('over-stock', over);
      if (line.quantity > 0 && prod) {
        deltaNote.textContent = over
          ? `Faltan ${formatQtyValue(Math.abs(remaining))} ${unit} (stock actual: ${formatQtyValue(prod.stock_qty)} ${unit})`
          : `Descontará ${formatQtyValue(line.quantity)} ${unit} (quedarán ${formatQtyValue(remaining)} ${unit})`;
      } else {
        deltaNote.textContent = '';
      }
    }
  });
  lastCartTotalCop = taxStatus === 'pending' ? 0 : total;
  updateCashChangeDisplay(lastCartTotalCop);
  return canSubmit;
}

function getAuthHeaders(extra = {}) {
  const h = { ...extra };
  if (dashboardData && dashboardData.token) {
    h['Authorization'] = `Bearer ${dashboardData.token}`;
  }
  return h;
}

function quickSaleProduct(prodId, price) {
  cartLines = [];
  addCartLine(prodId, { autoDefault: false });
  openDrawer('drawer-sale');
}

async function handleSaleSubmit(e) {
  e.preventDefault();
  if (submittingSale || !calculateCartTotals()) return;
  submittingSale = true;
  const btn = document.getElementById('btn-submit-sale');
  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Procesando venta...';
  }

  const customer = document.getElementById('sale-customer').value || 'Cliente Mostrador';
  const payment = document.getElementById('sale-payment').value || 'cash';

  const training = Boolean(window.__SPOTLIGHT_TRAINING_ACTIVE__);
  const itemsPayload = cartLines.map((it) => ({
    product_id: it.product_id,
    quantity: it.quantity,
    unit_price: Number(Number(it.unit_price || 0).toFixed(2)),
    discount: Number(Number(it.discount || 0).toFixed(2)),
  }));

  let reloading = false;
  let advanceTour = false;
  try {
    const resp = await fetch(`${ROOT_PATH}/api/sales`, {
      method: 'POST',
      headers: getAuthHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({
        tax_revision: dashboardData.company_tax?.revision,
        customer_label: customer,
        payment_method: payment,
        items: itemsPayload,
        is_training_data: training,
      }),
    });
    if (resp.ok) {
      if (training && window.advanceSpotlightTour) {
        const sale = await resp.json();
        for (const item of sale.items) {
          const product = getProductsCatalog().find((entry) => entry.id === item.product_id);
          if (product) product.stock_qty = Math.round((Number(product.stock_qty) - Number(item.quantity)) * 1000) / 1000;
        }
        showToast('Venta de práctica registrada.', 'success');
        cartLines = [];
        renderCart();
        advanceTour = true;
      } else {
        showToast('Venta registrada con éxito. Kardex actualizado.', 'success');
        reloading = true;
        closeDrawer('drawer-sale');
        setTimeout(() => location.reload(), 700);
      }
    } else {
      const err = await resp.json();
      showToast(typeof err.detail === 'string' ? err.detail : 'Revisa los datos del carrito antes de confirmar.', 'error');
    }
  } catch (err) {
    showToast('No se pudo confirmar el resultado. Revisa el historial antes de reenviar la venta.', 'error');
  } finally {
    if (!reloading) {
      submittingSale = false;
      if (btn) btn.textContent = 'Confirmar Venta';
      calculateCartTotals();
    }
  }
  if (advanceTour) window.advanceSpotlightTour('drawer-sale');
}

async function handleProductImageSelection(e) {
  const file = e.target.files[0];
  const previewBox = document.getElementById('prod-img-preview-box');
  const statusEl = document.getElementById('prod-img-upload-status');
  const urlHidden = document.getElementById('prod-image-url');

  if (!file) {
    if (previewBox) {
      previewBox.innerHTML = '<i data-lucide="image" style="width: 22px; height: 22px; color: var(--ink-muted);"></i>';
      if (window.lucide) window.lucide.createIcons();
    }
    if (urlHidden) urlHidden.value = '';
    return;
  }

  if (file.size > 2 * 1024 * 1024) {
    showToast('La imagen supera el límite de 2 MB', 'error');
    e.target.value = '';
    return;
  }

  // Previsualización instantánea local
  const reader = new FileReader();
  reader.onload = (evt) => {
    if (previewBox) {
      previewBox.innerHTML = `<img src="${evt.target.result}" style="width: 100%; height: 100%; object-fit: cover;">`;
    }
  };
  reader.readAsDataURL(file);

  // Subida asíncrona al backend para obtener URL segura
  if (statusEl) statusEl.textContent = 'Subiendo imagen...';
  const formData = new FormData();
  formData.append('file', file);

  try {
    const resp = await fetch(`${ROOT_PATH}/api/products/upload-image`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: formData,
    });
    if (resp.ok) {
      const data = await resp.json();
      if (urlHidden) urlHidden.value = data.image_url;
      if (statusEl) {
        statusEl.innerHTML = '<span style="color: #059669; font-weight: 500;">Foto cargada exitosamente.</span>';
      }
    } else {
      const err = await resp.json();
      if (statusEl) {
        statusEl.innerHTML = `<span style="color: #DC2626;">Error: ${err.detail || 'Archivo rechazado'}</span>`;
      }
      if (urlHidden) urlHidden.value = '';
    }
  } catch (err) {
    if (statusEl) {
      statusEl.innerHTML = '<span style="color: #DC2626;">Error al conectar con el servidor.</span>';
    }
  }
}

let currentImportInspection = null;
let currentUnifiedAnalysis = null;

function getSelectedHiddenSheets() {
  if (typeof document.querySelectorAll !== 'function') return [];
  return Array.from(
    document.querySelectorAll('#unified-hidden-sheets-list .unified-hidden-sheet-cb')
  )
    .filter((cb) => cb && cb.checked && cb.value)
    .map((cb) => cb.value);
}

async function refreshUnifiedPreviewWithHiddenSheets() {
  const fileInput = document.getElementById('import-file');
  if (!fileInput || !fileInput.files || !fileInput.files.length) return;
  const uForm = new FormData();
  uForm.append('file', fileInput.files[0]);
  uForm.append('selected_hidden_sheets', JSON.stringify(getSelectedHiddenSheets()));
  try {
    const uResp = await fetch(`${ROOT_PATH}/api/imports/unified?mode=preview`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: uForm,
    });
    if (uResp.ok) {
      const uData = await uResp.json();
      renderUnifiedSummaryPanel(uData);
    }
  } catch (_) {}
}

function renderUnifiedSummaryPanel(data) {
  const panel = document.getElementById('unified-import-summary-panel');
  const banner = document.getElementById('unified-analysis-banner');
  const hiddenBox = document.getElementById('unified-hidden-sheets-box');
  const hiddenMsg = document.getElementById('unified-hidden-sheets-msg');
  const hiddenList = document.getElementById('unified-hidden-sheets-list');
  const prodWrap = document.getElementById('unified-products-preview-wrap');
  const prodTbody = document.getElementById('unified-products-tbody');
  const saleWrap = document.getElementById('unified-sales-preview-wrap');
  const saleTbody = document.getElementById('unified-sales-tbody');
  if (!panel || !banner) return;

  currentUnifiedAnalysis = data;
  panel.style.display = 'block';
  const prods = Array.isArray(data.products) ? data.products : [];
  const sales = Array.isArray(data.sales) ? data.sales : [];
  const hiddenSheets = Array.isArray(data.hidden_sheets) ? data.hidden_sheets : [];
  const selectedHidden = new Set(Array.isArray(data.selected_hidden_sheets) ? data.selected_hidden_sheets : []);
  const totalSalesCop = Number(data.total_sales_cop || 0);
  const baseSummary =
    data.summary_text ||
    `Análisis de tu archivo completado: Se encontraron ${prods.length} productos y ${sales.length} ventas registradas`;
  banner.innerHTML = `
    <div>Encontramos <strong>${prods.length} productos únicos</strong> y <strong>${sales.length} ventas registradas</strong> (Total: <strong>${formatCOP(totalSalesCop)} COP</strong>)</div>
    <div style="font-size: 11px; font-weight: 500; color: #047857; margin-top: 2px;">${escapeHtmlText(baseSummary)}</div>
  `;

  if (hiddenBox && hiddenList) {
    hiddenList.innerHTML = '';
    if (hiddenSheets.length) {
      hiddenBox.style.display = 'block';
      if (hiddenMsg) {
        hiddenMsg.textContent = `Se detectaron ${hiddenSheets.length} pestaña(s) oculta(s) en Excel (omitidas por defecto). Marca cuáles deseas incluir:`;
      }
      hiddenSheets.forEach((shName) => {
        const labelEl = document.createElement('label');
        labelEl.className = 'unified-hidden-sheet-item';
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.className = 'unified-hidden-sheet-cb';
        cb.value = shName;
        cb.checked = selectedHidden.has(shName);
        if (typeof cb.addEventListener === 'function') {
          cb.addEventListener('change', () => refreshUnifiedPreviewWithHiddenSheets());
        }
        const span = document.createElement('span');
        span.textContent = shName;
        if (typeof labelEl.appendChild === 'function') {
          labelEl.appendChild(cb);
          labelEl.appendChild(span);
        }
        hiddenList.appendChild(labelEl);
      });
    } else {
      hiddenBox.style.display = 'none';
    }
  }

  if (prodWrap && prodTbody) {
    prodTbody.innerHTML = '';
    if (prods.length) {
      prodWrap.style.display = 'block';
      prods.slice(0, 200).forEach((p) => {
        const tr = document.createElement('tr');
        const saleVal = Number(p.sale_price || 0);
        const costVal = Number(p.cost_price || 0);
        const stockVal = Number(p.initial_stock || 0);
        const catMeta = p.category ? ` · ${escapeHtmlText(p.category)}` : '';
        tr.innerHTML = `
          <td>
            <div style="font-weight: 600; color: var(--ink-primary);">${escapeHtmlText(p.name)}</div>
            <div style="font-size: 10px; color: var(--ink-muted); font-family: var(--font-mono);">${escapeHtmlText(p.sku)}${catMeta}</div>
          </td>
          <td class="price-cell">${formatQtyValue(p.units_sold || 0)}</td>
          <td>
            <input type="number" min="0" step="0.01" class="form-input unified-sale-price-input" data-sku="${escapeHtmlText(p.sku)}" value="${escapeHtmlText(String(saleVal))}" aria-label="Precio de venta de ${escapeHtmlText(p.name)}" style="width: 110px; padding: 4px 8px; font-size: 12px;">
          </td>
          <td>
            <input type="number" min="0" step="0.01" class="form-input unified-cost-input" data-sku="${escapeHtmlText(p.sku)}" value="${escapeHtmlText(String(costVal))}" aria-label="Costo unitario de ${escapeHtmlText(p.name)}" style="width: 110px; padding: 4px 8px; font-size: 12px;">
          </td>
          <td>
            <input type="number" min="0" step="0.001" class="form-input unified-stock-input" data-sku="${escapeHtmlText(p.sku)}" data-orig-stock="${escapeHtmlText(String(stockVal))}" value="${escapeHtmlText(String(stockVal))}" aria-label="Stock actual de ${escapeHtmlText(p.name)}" style="width: 86px; padding: 4px 8px; font-size: 12px;">
          </td>
        `;
        prodTbody.appendChild(tr);
      });
      if (prods.length > 200) {
        const noticeTr = document.createElement('tr');
        noticeTr.innerHTML = `
          <td colspan="5" style="text-align: center; font-size: 12px; color: var(--ink-muted); padding: 8px;">
            Mostrando 200 de ${escapeHtmlText(String(prods.length))} productos detectados en la vista previa (todos se guardarán al confirmar).
          </td>
        `;
        prodTbody.appendChild(noticeTr);
      }
    } else {
      prodWrap.style.display = 'none';
    }
  }

  const payLabels = {
    cash: 'Efectivo',
    transfer: 'Transferencia',
    card: 'Tarjeta',
    credit: 'Crédito',
    other: 'Otro',
  };

  if (saleWrap && saleTbody) {
    saleTbody.innerHTML = '';
    if (sales.length) {
      saleWrap.style.display = 'block';
      sales.slice(0, 12).forEach((s) => {
        const tr = document.createElement('tr');
        const payLabel = payLabels[s.payment_method] || s.payment_method || 'Efectivo';
        tr.innerHTML = `
          <td>${escapeHtmlText(s.occurred_at || 'Actual')}</td>
          <td>${escapeHtmlText(s.products_summary || s.product_name)}</td>
          <td>${escapeHtmlText(payLabel)}</td>
          <td class="price-cell">${formatCOP(Number(s.line_total || 0))}</td>
        `;
        saleTbody.appendChild(tr);
      });
      if (sales.length > 12) {
        const extraTr = document.createElement('tr');
        extraTr.innerHTML = `<td colspan="4" style="text-align: center; font-size: 11px; color: var(--ink-muted); padding: 8px;">Mostrando las primeras 12 de ${sales.length} ventas válidas detectadas.</td>`;
        saleTbody.appendChild(extraTr);
      }
    } else {
      saleWrap.style.display = 'none';
    }
  }
}

function populateSelectWithColumnOptions(sel, columns, selectedCol) {
  if (!sel) return;
  sel.innerHTML = '<option value="">(Omitir / No aplica)</option>';
  columns.forEach((c) => {
    const opt = document.createElement('option');
    opt.value = c;
    opt.textContent = c;
    if (selectedCol === c) {
      opt.selected = true;
    }
    sel.appendChild(opt);
  });
}

function renderActiveMapperPreview() {
  if (!currentImportInspection) {
    renderMapperPreviewTable([], []);
    return;
  }
  const sampleRows = currentImportInspection.sample_rows || [];
  const rawColumns = currentImportInspection.columns || [];
  const isSalesSheet = currentImportInspection.sheet_kind === 'sales';
  const selectorCss = isSalesSheet
    ? '#sales-mapper-grid .sales-mapping-select'
    : '#product-mapper-grid .product-mapping-select';
  const activeMappings = [];
  document.querySelectorAll(selectorCss).forEach((sel) => {
    if (sel.value) {
      activeMappings.push({
        label: `${sel.getAttribute('data-label') || 'Campo'} (${sel.value})`,
        sourceCol: sel.value,
      });
    }
  });

  if (!activeMappings.length) {
    renderMapperPreviewTable(sampleRows, rawColumns.map((col) => ({ label: col, sourceCol: col })));
    return;
  }
  renderMapperPreviewTable(sampleRows, activeMappings);
}

async function handleImportFileInspection(e, targetSheet = null) {
  const fileInput = document.getElementById('import-file');
  const mapperAccordion = document.getElementById('advanced-mapper-accordion');
  const mapperPanel = document.getElementById('smart-mapper-panel');
  const unifiedPanel = document.getElementById('unified-import-summary-panel');
  if (!fileInput || !fileInput.files.length) {
    if (mapperAccordion) mapperAccordion.style.display = 'none';
    if (mapperPanel) mapperPanel.style.display = 'none';
    if (unifiedPanel) unifiedPanel.style.display = 'none';
    return;
  }

  const file = fileInput.files[0];
  const type = document.getElementById('import-type').value;

  showToast('Analizando estructura de tu archivo...', 'info');

  if (type === 'unified' || type === 'products') {
    const hiddenList = document.getElementById('unified-hidden-sheets-list');
    if (hiddenList && !targetSheet) {
      hiddenList.innerHTML = '';
    }
    const uForm = new FormData();
    uForm.append('file', file);
    const selectedHidden = getSelectedHiddenSheets();
    if (selectedHidden.length) {
      uForm.append('selected_hidden_sheets', JSON.stringify(selectedHidden));
    }
    try {
      const uResp = await fetch(`${ROOT_PATH}/api/imports/unified?mode=preview`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: uForm,
      });
      if (uResp.ok) {
        const uData = await uResp.json();
        renderUnifiedSummaryPanel(uData);
      } else if (unifiedPanel) {
        unifiedPanel.style.display = 'none';
      }
    } catch (_) {
      if (unifiedPanel) unifiedPanel.style.display = 'none';
    }
  } else if (unifiedPanel) {
    unifiedPanel.style.display = 'none';
  }

  if (type !== 'products' && type !== 'unified') {
    if (mapperAccordion) mapperAccordion.style.display = 'none';
    if (mapperPanel) mapperPanel.style.display = 'none';
    return;
  }

  const formData = new FormData();
  formData.append('file', file);
  const qSheet = targetSheet ? `?sheet=${encodeURIComponent(targetSheet)}` : '';

  try {
    const resp = await fetch(`${ROOT_PATH}/api/imports/inspect${qSheet}`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: formData,
    });
    if (!resp.ok) {
      const err = await resp.json();
      showToast(err.detail || 'No fue posible inspeccionar el archivo', 'error');
      if (mapperAccordion) mapperAccordion.style.display = 'none';
      if (mapperPanel) mapperPanel.style.display = 'none';
      return;
    }

    const data = await resp.json();
    currentImportInspection = data;

    if (mapperAccordion) {
      mapperAccordion.style.display = 'block';
      mapperAccordion.open = Boolean(targetSheet);
    }
    if (mapperPanel) mapperPanel.style.display = 'block';

    // Badge de hoja
    const badge = document.getElementById('mapper-sheet-badge');
    if (badge) badge.textContent = data.selected_sheet || 'Hoja 1';

    // Selector de hoja si hay más de una
    const sheetGroup = document.getElementById('sheet-selector-group');
    const sheetSelect = document.getElementById('import-sheet-select');
    if (data.sheets && data.sheets.length > 1 && sheetGroup && sheetSelect) {
      sheetGroup.style.display = 'block';
      sheetSelect.innerHTML = '';
      data.sheets.forEach((sName) => {
        const opt = document.createElement('option');
        opt.value = sName;
        opt.textContent = sName;
        if (sName === data.selected_sheet) opt.selected = true;
        sheetSelect.appendChild(opt);
      });
    } else if (sheetGroup) {
      sheetGroup.style.display = 'none';
    }

    // Mostrar solo el conjunto de campos correspondiente al tipo de hoja detectado
    const columns = data.columns || [];
    const suggested = data.suggested_mapping || {};
    const salesSuggested = data.sales_mapping || {};
    const isSalesSheet = data.sheet_kind === 'sales';

    const salesGrid = document.getElementById('sales-mapper-grid');
    const productGrid = document.getElementById('product-mapper-grid');
    if (salesGrid) salesGrid.style.display = isSalesSheet ? 'grid' : 'none';
    if (productGrid) productGrid.style.display = isSalesSheet ? 'none' : 'grid';

    ['occurred_at', 'product', 'payment_method', 'total'].forEach((sf) => {
      populateSelectWithColumnOptions(
        document.getElementById(`map-sales-${sf}`),
        columns,
        salesSuggested[sf]
      );
    });

    const mappingFields = ['sku', 'name', 'category', 'cost_price', 'sale_price', 'initial_stock', 'unit', 'min_stock', 'vat_rate'];
    mappingFields.forEach((f) => {
      populateSelectWithColumnOptions(
        document.getElementById(`map-col-${f}`),
        columns,
        suggested[f]
      );
    });

    // Renderizar previsualización refleja columnas mapeadas en vivo
    renderActiveMapperPreview();

    showToast(`Análisis completado (encabezados en fila ${data.header_row_index})`, 'success');
  } catch (err) {
    showToast('Error al inspeccionar columnas del archivo', 'error');
  }
}

function renderMapperPreviewTable(sampleRows, columnsSpec) {
  const thead = document.getElementById('mapper-preview-thead');
  const tbody = document.getElementById('mapper-preview-tbody');
  if (!thead || !tbody) return;

  thead.innerHTML = '';
  tbody.innerHTML = '';

  const normalizedCols = (columnsSpec || []).map((c) =>
    typeof c === 'string' ? { label: c, sourceCol: c } : c
  );

  if (!sampleRows.length || !normalizedCols.length) {
    tbody.innerHTML = '<tr><td style="color: var(--ink-muted); text-align: center; padding: 12px;">Sin filas de datos para mostrar</td></tr>';
    return;
  }

  const trHead = document.createElement('tr');
  normalizedCols.forEach((colObj) => {
    const th = document.createElement('th');
    th.textContent = colObj.label;
    trHead.appendChild(th);
  });
  thead.appendChild(trHead);

  sampleRows.forEach((row) => {
    const tr = document.createElement('tr');
    normalizedCols.forEach((colObj) => {
      const td = document.createElement('td');
      const val = row[colObj.sourceCol];
      td.textContent = val !== undefined && val !== '' ? val : '-';
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
}

async function handleProductSubmit(e) {
  e.preventDefault();
  if (submittingProduct) return;
  submittingProduct = true;
  const btn = document.getElementById('btn-submit-product');
  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Guardando...';
  }

  const payload = {
    sku: document.getElementById('prod-sku').value,
    name: document.getElementById('prod-name').value,
    category: document.getElementById('prod-category').value,
    unit: document.getElementById('prod-unit').value,
    cost_price: document.getElementById('prod-cost').value,
    sale_price: document.getElementById('prod-price').value,
    vat_rate: document.getElementById('prod-vat-rate').value,
    initial_stock: document.getElementById('prod-initial-stock').value,
    min_stock: document.getElementById('prod-min-stock').value,
    image_url: document.getElementById('prod-image-url')?.value || null,
    is_training_data: Boolean(window.__SPOTLIGHT_TRAINING_ACTIVE__),
  };

  let reloading = false;
  let savedPracticeProduct;
  try {
    const resp = await fetch(`${ROOT_PATH}/api/products`, {
      method: 'POST',
      headers: getAuthHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    });
    if (resp.ok) {
      if (payload.is_training_data && window.advanceSpotlightTour) {
        const product = await resp.json();
        (dashboardData.products ??= []).push(product);
        e.target.reset();
        showToast('Producto de práctica guardado.', 'success');
        savedPracticeProduct = product;
      } else {
        showToast('Producto agregado al catálogo exitosamente', 'success');
        reloading = true;
        closeDrawer('drawer-product');
        setTimeout(() => location.reload(), 700);
      }
    } else {
      const err = await resp.json();
      showToast(typeof err.detail === 'string' ? err.detail : 'Revisa los datos del producto antes de guardar.', 'error');
    }
  } catch (err) {
    showToast('No se pudo confirmar el resultado. Revisa el catálogo antes de guardar de nuevo.', 'error');
  } finally {
    if (!reloading) {
      submittingProduct = false;
      if (btn) {
        btn.disabled = false;
        btn.textContent = 'Guardar Producto';
      }
    }
  }
  if (savedPracticeProduct) {
    window.advanceSpotlightTour('drawer-product', savedPracticeProduct.sku, savedPracticeProduct.id);
  }
}

async function handleImportSubmit(e) {
  e.preventDefault();
  const btn = document.getElementById('btn-submit-import');
  const fileInput = document.getElementById('import-file');
  const type = document.getElementById('import-type').value;
  const mode = document.getElementById('import-mode').value;
  if (!fileInput.files.length) {
    showToast('Seleccione un archivo para importar', 'error');
    return;
  }

  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Procesando archivo...';
  }

  const formData = new FormData();
  formData.append('file', fileInput.files[0]);

  if (type === 'unified') {
    const selectedHidden = getSelectedHiddenSheets();
    if (selectedHidden.length) {
      formData.append('selected_hidden_sheets', JSON.stringify(selectedHidden));
    }
    const productOverrides = {};
    document.querySelectorAll('#unified-products-tbody .unified-sale-price-input').forEach((saleInput) => {
      const sku = saleInput.getAttribute('data-sku');
      if (!sku) return;
      if (!productOverrides[sku]) productOverrides[sku] = {};
      productOverrides[sku].sale_price = saleInput.value || '0';
    });
    document.querySelectorAll('#unified-products-tbody .unified-cost-input').forEach((costInput) => {
      const sku = costInput.getAttribute('data-sku');
      if (!sku) return;
      if (!productOverrides[sku]) productOverrides[sku] = {};
      productOverrides[sku].cost_price = costInput.value || '0';
    });
    document.querySelectorAll('#unified-products-tbody .unified-stock-input').forEach((stockInput) => {
      const sku = stockInput.getAttribute('data-sku');
      if (!sku) return;
      const origStock = stockInput.getAttribute('data-orig-stock') ?? '';
      if (stockInput.value !== origStock) {
        if (!productOverrides[sku]) productOverrides[sku] = {};
        productOverrides[sku].current_stock = stockInput.value || '0';
      }
    });
    if (Object.keys(productOverrides).length) {
      formData.append('product_overrides', JSON.stringify(productOverrides));
    }
  }

  if (type === 'products' && currentImportInspection) {
    const mapping = {
      sku: document.getElementById('map-col-sku')?.value || '',
      name: document.getElementById('map-col-name')?.value || '',
      category: document.getElementById('map-col-category')?.value || '',
      cost_price: document.getElementById('map-col-cost_price')?.value || '',
      sale_price: document.getElementById('map-col-sale_price')?.value || '',
      initial_stock: document.getElementById('map-col-initial_stock')?.value || '',
      unit: document.getElementById('map-col-unit')?.value || '',
      min_stock: document.getElementById('map-col-min_stock')?.value || '',
      vat_rate: document.getElementById('map-col-vat_rate')?.value || '',
    };
    formData.append('mapping', JSON.stringify(mapping));
    const sheetSel = document.getElementById('import-sheet-select');
    if (sheetSel && sheetSel.value) {
      formData.append('sheet_name', sheetSel.value);
    }
    formData.append('header_row', currentImportInspection.header_row_index || 1);
  }

  const endpoint =
    type === 'unified'
      ? `/api/imports/unified?mode=${mode}`
      : type === 'products'
      ? `/api/imports/products?mode=${mode}`
      : type === 'historical_sales'
      ? `/api/imports/historical-sales?mode=${mode}`
      : `/api/imports/sales?mode=${mode}`;

  try {
    const resp = await fetch(`${ROOT_PATH}${endpoint}`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: formData,
    });
    const data = await resp.json();
    const resDiv = document.getElementById('import-results');
    const detail = data.detail;
    const errorMessage = typeof detail === 'string' ? detail
      : Array.isArray(detail) ? detail.map((item) => item.msg || 'Dato inválido').join('; ')
      : 'Error en validación del archivo';
    if (resDiv) {
      resDiv.style.display = 'block';
      if (resp.ok && type === 'unified') {
        renderUnifiedSummaryPanel(data);
        resDiv.textContent =
          mode === 'preview'
            ? data.summary_text
            : `Guardado en tu cuenta: ${data.products_created} productos nuevos y ${data.sales_created} ventas registradas.`;
      } else {
        resDiv.textContent = resp.ok
          ? `Resultado: ${data.rows_ok} filas válidas, ${data.rows_rejected} rechazadas. ${mode === 'preview' ? 'Revisión sin guardar productos ni ventas.' : 'Importación guardada.'}`
          : errorMessage;
      }
      if (resp.ok && Array.isArray(data.errors)) {
        data.errors.forEach((item) => {
          const line = document.createElement('div');
          line.textContent = `Fila ${item.row}: ${item.message}`;
          resDiv.appendChild(line);
        });
      }
    }
    if (resp.ok) {
      showToast(mode === 'preview' ? 'Revisión completada sin guardar' : 'Importación completada', data.rows_rejected ? 'error' : 'success');
      if (mode === 'commit') {
        setTimeout(() => location.reload(), 900);
      }
    } else {
      showToast(errorMessage, 'error');
    }
  } catch (err) {
    showToast('Error de conexión al importar', 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = 'Confirmar y Guardar Todo en Mi Cuenta';
    }
  }
}

async function voidSale(saleId) {
  if (!confirm('¿Confirma la anulación? Una venta operativa devuelve stock; una venta histórica no modifica existencias.')) return;
  try {
    const resp = await fetch(`${ROOT_PATH}/api/sales/${saleId}/void`, {
      method: 'POST',
      headers: getAuthHeaders(),
    });
    if (resp.ok) {
      showToast('Venta anulada. Existencias conservadas según el tipo de venta.', 'success');
      setTimeout(() => location.reload(), 600);
    } else {
      const err = await resp.json();
      showToast(err.detail || 'Error al anular venta', 'error');
    }
  } catch (err) {
    showToast('Error de conexión', 'error');
  }
}
window.voidSale = voidSale;

// --- EDICIÓN DE PRODUCTOS EN CATÁLOGO Y KARDEX (F-DC-124) ---
function calculateEditProductMargin() {
  const cost = parseFloat(document.getElementById('edit-prod-cost')?.value) || 0;
  const price = parseFloat(document.getElementById('edit-prod-price')?.value) || 0;
  const profit = price - cost;
  const marginPct = price > 0 ? (profit / price) * 100 : 0;

  const profitEl = document.getElementById('edit-profit-display');
  const marginEl = document.getElementById('edit-margin-pct-display');
  const boxEl = document.getElementById('edit-margin-live-box');

  if (profitEl) profitEl.textContent = `Ganancia: ${formatCOP(profit)} COP`;
  if (marginEl) marginEl.textContent = `${marginPct.toFixed(1)} %`;

  if (boxEl) {
    if (profit < 0) {
      boxEl.style.background = '#FEF2F2';
      boxEl.style.borderColor = '#FECACA';
      if (profitEl) profitEl.style.color = '#B91C1C';
      if (marginEl) marginEl.style.color = '#B91C1C';
    } else {
      boxEl.style.background = '#F0FDF4';
      boxEl.style.borderColor = '#BBF7D0';
      if (profitEl) profitEl.style.color = '#15803D';
      if (marginEl) marginEl.style.color = '#15803D';
    }
  }
}
window.calculateEditProductMargin = calculateEditProductMargin;

function syncProductUnitUi(prefix, existingProd = null) {
  const unitEl = document.getElementById(`${prefix}-unit`);
  const unit = unitEl?.value || 'und';

  const costLabel = document.getElementById(`${prefix}-cost-label`);
  if (costLabel) costLabel.textContent = `Costo de compra por 1 ${unit} (COP) *`;

  const priceHint = document.getElementById(`${prefix}-price-unit-hint`);
  if (priceHint) priceHint.textContent = unit;

  const initLabel = document.getElementById(`${prefix}-initial-stock-label`);
  if (initLabel) initLabel.textContent = `Stock Inicial (en ${unit}) *`;

  const minLabel = document.getElementById(`${prefix}-min-stock-label`);
  if (minLabel) minLabel.textContent = `Stock Mínimo (Alerta en ${unit}) *`;

  ['calc-unit-inline', 'calc-pack-unit', 'calc-sale-unit', 'calc-btn-unit'].forEach((suffix) => {
    const el = document.getElementById(`${prefix}-${suffix}`);
    if (el) el.textContent = unit;
  });

  const calcBox = document.getElementById(`${prefix}-bulk-calc-details`);
  const isFractional = ['ml', 'g', 'kg', 'l', 'galon'].includes(unit);
  if (calcBox) {
    calcBox.classList?.toggle('highlighted', isFractional);
  }

  syncProductVatUi(prefix, existingProd);
  updateBulkCalculatorPreview(prefix);
  updateProductValuationPreview(prefix);
}

function updateBulkCalculatorPreview(prefix) {
  const unit = document.getElementById(`${prefix}-unit`)?.value || 'und';
  const packQty = parseFloat(document.getElementById(`${prefix}-calc-pack-qty`)?.value) || 0;
  const packCost = parseFloat(document.getElementById(`${prefix}-calc-pack-cost`)?.value) || 0;
  const saleAmt = parseFloat(document.getElementById(`${prefix}-calc-sale-amount`)?.value) || 0;
  const saleQty = parseFloat(document.getElementById(`${prefix}-calc-sale-qty`)?.value) || 0;
  const previewEl = document.getElementById(`${prefix}-calc-preview`);
  if (!previewEl) return;

  const parts = [];
  if (packQty > 0 && packCost >= 0) {
    const unitCost = packCost / packQty;
    parts.push(`Costo por 1 ${unit}: ${formatCOP(Math.round(unitCost * 100) / 100)}`);
  }
  if (saleQty > 0 && saleAmt > 0) {
    const unitPrice = saleAmt / saleQty;
    parts.push(`Precio por 1 ${unit}: ${formatCOP(Math.round(unitPrice * 100) / 100)}`);
  }
  previewEl.textContent = parts.join('  |  ');
}

function applyBulkUnitCalculator(prefix) {
  const unit = document.getElementById(`${prefix}-unit`)?.value || 'und';
  const packQty = parseFloat(document.getElementById(`${prefix}-calc-pack-qty`)?.value) || 0;
  const packCost = parseFloat(document.getElementById(`${prefix}-calc-pack-cost`)?.value);
  const saleAmt = parseFloat(document.getElementById(`${prefix}-calc-sale-amount`)?.value);
  const saleQty = parseFloat(document.getElementById(`${prefix}-calc-sale-qty`)?.value) || 1;
  const costInput = document.getElementById(`${prefix}-cost`);
  const priceInput = document.getElementById(`${prefix}-price`);
  const initStockInput = document.getElementById(`${prefix}-initial-stock`);
  const fillStockCheck = document.getElementById(`${prefix}-calc-fill-stock`);

  let applied = false;
  if (packQty > 0 && Number.isFinite(packCost) && packCost >= 0 && costInput) {
    costInput.value = String(Math.round((packCost / packQty) * 100) / 100);
    applied = true;
    if (fillStockCheck?.checked && initStockInput) {
      initStockInput.value = formatQtyInputValue(packQty);
    }
  }
  if (saleQty > 0 && Number.isFinite(saleAmt) && saleAmt > 0 && priceInput) {
    priceInput.value = String(Math.round((saleAmt / saleQty) * 100) / 100);
    applied = true;
  }

  if (!applied) {
    showToast('Ingresa el contenido del envase o el precio de venta para calcular.', 'error');
    return;
  }
  if (prefix === 'edit-prod') calculateEditProductMargin();
  updateProductVatPreview(prefix);
  updateProductValuationPreview(prefix);
  showToast(`Valores por 1 ${unit} aplicados.`, 'success');
}

function updateProductValuationPreview(prefix) {
  const unit = document.getElementById(`${prefix}-unit`)?.value || 'und';
  const cost = parseFloat(document.getElementById(`${prefix}-cost`)?.value) || 0;
  const price = parseFloat(document.getElementById(`${prefix}-price`)?.value) || 0;

  let stock = 0;
  if (prefix === 'prod') {
    stock = parseFloat(document.getElementById('prod-initial-stock')?.value) || 0;
  } else {
    const toggle = document.getElementById('edit-stock-toggle');
    const adjType = document.getElementById('edit-adj-type')?.value;
    const adjQty = parseFloat(document.getElementById('edit-adj-qty')?.value);
    const disp = document.getElementById('edit-prod-stock-display');
    const current = parseFloat(disp?.dataset?.currentStock || '0') || 0;
    stock = current;
    if (toggle?.checked && Number.isFinite(adjQty)) {
      if (adjType === 'stock_correction' && adjQty >= 0) stock = adjQty;
      else if ((adjType === 'purchase_in' || adjType === 'adjustment_in') && adjQty > 0) stock = current + adjQty;
      else if (adjType === 'adjustment_out' && adjQty > 0) stock = Math.max(0, current - adjQty);
    }
  }

  const valBox = document.getElementById(`${prefix}-valuation-preview`);
  if (valBox) {
    const totalCostVal = Math.round(stock * cost * 100) / 100;
    const totalSaleVal = Math.round(stock * price * 100) / 100;
    valBox.innerHTML = `Valor actual en bodega (${escapeHtmlText(formatQtyValue(stock))} ${escapeHtmlText(unit)} al costo): <strong class="price-cell">${escapeHtmlText(formatCOP(totalCostVal))}</strong> · A precio venta: <strong class="price-cell">${escapeHtmlText(formatCOP(totalSaleVal))}</strong>`;
  }

  const warnBox = document.getElementById(`${prefix}-unit-price-warning`);
  if (warnBox) {
    const isSmallUnit = unit === 'ml' || unit === 'g';
    const suspicious = isSmallUnit && (cost >= 50000 || price >= 50000);
    if (suspicious) {
      const sampleTotal = Math.round(Math.max(stock, 1) * cost * 100) / 100;
      warnBox.style.display = 'block';
      warnBox.textContent = `Atención: ingresaste un valor muy alto por cada 1 ${unit} (en inventario sumaría ${formatCOP(sampleTotal)}). Si ese es el precio del envase o paquete completo, usa la calculadora de arriba para dividirlo entre el contenido total.`;
    } else {
      warnBox.style.display = 'none';
      warnBox.textContent = '';
    }
  }
}

function syncEditStockAdjustmentUi() {
  const disp = document.getElementById('edit-prod-stock-display');
  const typeSel = document.getElementById('edit-adj-type');
  const qtyLabel = document.getElementById('edit-adj-qty-label');
  const qtyInput = document.getElementById('edit-adj-qty');
  const preview = document.getElementById('edit-adj-preview');
  const unit = disp?.dataset?.unit || document.getElementById('edit-prod-unit')?.value || 'und';
  const currentStock = parseFloat(disp?.dataset?.currentStock || '0') || 0;
  const type = typeSel?.value || 'stock_correction';

  if (qtyLabel && qtyInput) {
    if (type === 'stock_correction') {
      qtyLabel.textContent = `Nuevo stock real exacto (${unit})`;
      qtyInput.min = '0';
    } else {
      qtyLabel.textContent = `Cantidad a ajustar (${unit})`;
      qtyInput.min = '0.001';
    }
  }

  if (preview && qtyInput) {
    const raw = String(qtyInput.value ?? '').trim();
    const val = Number(raw);
    if (raw === '' || !Number.isFinite(val)) {
      preview.textContent = `Stock actual: ${formatQtyValue(currentStock)} ${unit}.`;
      return;
    }
    if (type === 'stock_correction') {
      const diff = Math.round((val - currentStock) * 1000) / 1000;
      if (val < 0) {
        preview.textContent = 'El stock exacto no puede ser negativo.';
      } else if (Math.abs(diff) < 0.0005) {
        preview.textContent = `Se mantendrá en ${formatQtyValue(currentStock)} ${unit} (sin cambios).`;
      } else {
        const sign = diff > 0 ? `+${formatQtyValue(diff)}` : `-${formatQtyValue(Math.abs(diff))}`;
        preview.textContent = `Cambiará de ${formatQtyValue(currentStock)} ${unit} a ${formatQtyValue(val)} ${unit} (${sign} ${unit} en Kardex).`;
      }
    } else if (type === 'adjustment_out') {
      const nextStock = Math.round((currentStock - val) * 1000) / 1000;
      preview.textContent =
        nextStock < 0
          ? `No puedes restar ${formatQtyValue(val)} ${unit} porque solo hay ${formatQtyValue(currentStock)} ${unit}.`
          : `Quedará en ${formatQtyValue(nextStock)} ${unit} (se registrará merma/salida en Kardex).`;
    } else {
      const nextStock = Math.round((currentStock + val) * 1000) / 1000;
      preview.textContent = `Quedará en ${formatQtyValue(nextStock)} ${unit} (entrada en Kardex).`;
    }
  }
}

async function deleteProduct(productId, productName = 'este producto') {
  if (
    !confirm(
      `¿Eliminar "${productName}" del catálogo activo? Desaparecerá de tu inventario, alertas y carrito. Si ya tuvo ventas, sus comprobantes históricos se conservarán intactos.`
    )
  ) {
    return;
  }
  try {
    const resp = await fetch(`${ROOT_PATH}/api/products/${productId}`, {
      method: 'DELETE',
      headers: getAuthHeaders(),
    });
    if (resp.ok) {
      showToast('Producto eliminado del catálogo activo.', 'success');
      closeDrawer('drawer-edit-product');
      setTimeout(() => location.reload(), 600);
    } else {
      const err = await resp.json();
      showToast(err.detail || 'No se pudo eliminar el producto.', 'error');
    }
  } catch (_) {
    showToast('Error de conexión al eliminar el producto.', 'error');
  }
}
window.deleteProduct = deleteProduct;

function openEditProductDrawer(productId) {
  const prod = (dashboardData.products || []).find((p) => p.id === productId);
  if (!prod) {
    showToast('Producto no encontrado en catálogo', 'error');
    return;
  }

  document.getElementById('edit-prod-id').value = prod.id;
  document.getElementById('edit-prod-sku').value = prod.sku || '';
  document.getElementById('edit-prod-name').value = prod.name || '';
  document.getElementById('edit-prod-category').value = prod.category || 'General';
  const editUnitSel = document.getElementById('edit-prod-unit');
  if (editUnitSel) {
    const unitVal = prod.unit || 'und';
    if (!Array.from(editUnitSel.options || []).some((o) => o.value === unitVal)) {
      const extraOpt = document.createElement('option');
      extraOpt.value = unitVal;
      extraOpt.textContent = unitVal;
      editUnitSel.appendChild(extraOpt);
    }
    editUnitSel.value = unitVal;
  }
  document.getElementById('edit-prod-cost').value = parseFloat(prod.cost_price) || 0;
  document.getElementById('edit-prod-price').value = parseFloat(prod.sale_price) || 0;
  const vatEl = document.getElementById('edit-prod-vat-rate');
  if (vatEl) {
    const normVat = String(Math.round(Number(prod.vat_rate) || 0));
    vatEl.value = ['0', '5', '19'].includes(normVat) ? normVat : '0';
  }
  const stockDisp = document.getElementById('edit-prod-stock-display');
  if (stockDisp) {
    stockDisp.value = `${formatQtyValue(prod.stock_qty)} ${prod.unit || 'und'}`;
    stockDisp.dataset.currentStock = String(parseFloat(prod.stock_qty) || 0);
    stockDisp.dataset.unit = prod.unit || 'und';
  }
  document.getElementById('edit-prod-min-stock').value = parseFloat(prod.min_stock) || 0;
  document.getElementById('edit-prod-image-url').value = prod.image_url || '';

  const fileInput = document.getElementById('edit-prod-image-file');
  if (fileInput) fileInput.value = '';
  const statusEl = document.getElementById('edit-prod-img-upload-status');
  if (statusEl) statusEl.textContent = prod.image_url ? 'Foto actual cargada. Selecciona otra para cambiarla.' : 'Sin imagen cargada.';

  const previewBox = document.getElementById('edit-prod-img-preview-box');
  if (previewBox) {
    if (prod.image_url) {
      previewBox.innerHTML = `<img src="${escapeHtmlText(ROOT_PATH+prod.image_url)}" alt="${escapeHtmlText(prod.name)}" style="width: 100%; height: 100%; object-fit: cover; border-radius: var(--radius-control);">`;
    } else {
      previewBox.innerHTML = `<i data-lucide="image" style="width: 22px; height: 22px; color: var(--ink-muted);"></i>`;
      if (window.lucide) lucide.createIcons();
    }
  }

  const toggle = document.getElementById('edit-stock-toggle');
  if (toggle) toggle.checked = false;
  const adjFields = document.getElementById('edit-stock-adjustment-fields');
  if (adjFields) adjFields.style.display = 'none';
  const adjType = document.getElementById('edit-adj-type');
  if (adjType) adjType.value = 'stock_correction';
  const adjQty = document.getElementById('edit-adj-qty');
  if (adjQty) adjQty.value = formatQtyInputValue(prod.stock_qty);
  const adjReason = document.getElementById('edit-adj-reason');
  if (adjReason) adjReason.value = '';
  ['edit-prod-calc-pack-qty', 'edit-prod-calc-pack-cost', 'edit-prod-calc-sale-amount'].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.value = '';
  });
  const editSaleQtyEl = document.getElementById('edit-prod-calc-sale-qty');
  if (editSaleQtyEl) editSaleQtyEl.value = '1';
  const editCalcDet = document.getElementById('edit-prod-bulk-calc-details');
  if (editCalcDet) editCalcDet.open = false;

  const delBtn = document.getElementById('btn-delete-edit-product');
  if (delBtn) {
    delBtn.onclick = () => deleteProduct(prod.id, prod.name || prod.sku || 'este producto');
  }

  syncProductUnitUi('edit-prod', prod);
  syncEditStockAdjustmentUi();
  calculateEditProductMargin();
  openDrawer('drawer-edit-product');
}
window.openEditProductDrawer = openEditProductDrawer;

async function handleEditProductImageSelection(e) {
  const file = e.target.files[0];
  if (!file) return;

  const statusEl = document.getElementById('edit-prod-img-upload-status');
  const previewBox = document.getElementById('edit-prod-img-preview-box');
  const urlHidden = document.getElementById('edit-prod-image-url');

  if (statusEl) statusEl.textContent = 'Subiendo imagen...';

  const formData = new FormData();
  formData.append('file', file);

  try {
    const resp = await fetch(`${ROOT_PATH}/api/products/upload-image`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: formData,
    });
    if (resp.ok) {
      const data = await resp.json();
      if (urlHidden) urlHidden.value = data.image_url;
      if (previewBox) {
        previewBox.innerHTML = `<img src="${ROOT_PATH}${data.image_url}" alt="Preview" style="width: 100%; height: 100%; object-fit: cover; border-radius: var(--radius-control);">`;
      }
      if (statusEl) statusEl.textContent = 'Foto subida correctamente.';
      showToast('Foto cargada exitosamente', 'success');
    } else {
      const err = await resp.json();
      if (statusEl) statusEl.textContent = 'Error al subir la imagen.';
      showToast(err.detail || 'Error al subir la imagen', 'error');
    }
  } catch (err) {
    if (statusEl) statusEl.textContent = 'Error de conexión.';
    showToast('Error de conexión al subir la imagen', 'error');
  }
}

async function handleEditProductSubmit(e) {
  e.preventDefault();
  const btn = document.getElementById('btn-submit-edit-product');
  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Guardando...';
  }

  const prodId = document.getElementById('edit-prod-id').value;
  const payload = {
    sku: document.getElementById('edit-prod-sku').value,
    name: document.getElementById('edit-prod-name').value,
    category: document.getElementById('edit-prod-category').value,
    unit: document.getElementById('edit-prod-unit').value,
    cost_price: document.getElementById('edit-prod-cost').value,
    sale_price: document.getElementById('edit-prod-price').value,
    vat_rate: document.getElementById('edit-prod-vat-rate').disabled
      ? undefined : document.getElementById('edit-prod-vat-rate').value,
    min_stock: document.getElementById('edit-prod-min-stock').value,
    image_url: document.getElementById('edit-prod-image-url')?.value || null,
  };

  try {
    const resp = await fetch(`${ROOT_PATH}/api/products/${prodId}`, {
      method: 'PUT',
      headers: getAuthHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    });

    if (!resp.ok) {
      const err = await resp.json();
      showToast(err.detail || 'Error al actualizar el producto', 'error');
      return;
    }

    const updatedProd = await resp.json();

    const adjustToggle = document.getElementById('edit-stock-toggle');
    const adjType = document.getElementById('edit-adj-type')?.value || 'stock_correction';
    const adjRaw = String(document.getElementById('edit-adj-qty')?.value ?? '').trim();
    const adjQtyVal = Number(adjRaw);
    const currentStock = parseFloat(document.getElementById('edit-prod-stock-display')?.dataset?.currentStock || '0') || 0;
    const adjReason = document.getElementById('edit-adj-reason')?.value || (adjType === 'stock_correction' ? 'Corrección directa de existencias' : 'Ajuste manual desde edición de producto');

    let movPayload = null;
    if (adjustToggle && adjustToggle.checked && adjRaw !== '' && Number.isFinite(adjQtyVal)) {
      if (adjType === 'stock_correction') {
        if (adjQtyVal < 0) {
          showToast('Datos del producto guardados. El stock exacto no puede ser negativo.', 'error');
          return;
        }
        if (Math.abs(adjQtyVal - currentStock) > 0.0005) {
          movPayload = {
            product_id: prodId,
            movement_type: 'stock_correction',
            target_stock: adjQtyVal,
            unit_cost: payload.cost_price,
            reason: adjReason,
          };
        }
      } else if (adjQtyVal > 0) {
        movPayload = {
          product_id: prodId,
          movement_type: adjType,
          quantity: adjQtyVal,
          unit_cost: payload.cost_price,
          reason: adjReason,
        };
      }
    }

    if (movPayload) {
      const movementResponse = await fetch(`${ROOT_PATH}/api/inventory/movements`, {
        method: 'POST',
        headers: getAuthHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(movPayload),
      });
      if (!movementResponse.ok) {
        const error = await movementResponse.json();
        showToast(`Datos del producto guardados. Ajuste de inventario NO aplicado: ${error.detail || 'Revise la cantidad y vuelva a intentar.'}`, 'error');
        return;
      }
    }

    showToast('Producto actualizado exitosamente', 'success');
    closeDrawer('drawer-edit-product');
    setTimeout(() => location.reload(), 700);
  } catch (err) {
    showToast('Error de conexión con el servidor', 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = 'Guardar Cambios';
    }
  }
}

// --- DETALLE Y COMPROBANTE DE VENTA (F-DC-124) ---
function formatPaymentLabel(method) {
  const map = {
    cash: 'Efectivo',
    card: 'Tarjeta Débito / Crédito',
    transfer: 'Transferencia Bancaria',
    credit: 'Crédito Comercial',
    other: 'Otro',
  };
  return map[method] || method || 'Efectivo';
}

async function openSaleDetailDrawer(saleId) {
  let sale = (dashboardData.recent_sales || []).find((s) => s.id === saleId);
  if (!sale || !sale.items) {
    try {
      const resp = await fetch(`${ROOT_PATH}/api/sales/${saleId}`, {
        headers: getAuthHeaders(),
      });
      if (resp.ok) {
        sale = await resp.json();
      }
    } catch (e) {
      console.error('Error fetching sale detail:', e);
    }
  }

  if (!sale) {
    showToast('No se encontró el detalle de la venta solicitada', 'error');
    return;
  }

  const numEl = document.getElementById('sale-detail-number');
  if (numEl) numEl.textContent = `#${sale.sale_number}`;

  const dateEl = document.getElementById('sale-detail-date');
  if (dateEl) dateEl.textContent = sale.occurred_at_display || '-';

  const custEl = document.getElementById('sale-detail-customer');
  if (custEl) custEl.textContent = sale.customer_label || 'Cliente Mostrador';

  const payEl = document.getElementById('sale-detail-payment');
  if (payEl) payEl.textContent = formatPaymentLabel(sale.payment_method);

  const badgeEl = document.getElementById('sale-detail-status-badge');
  if (badgeEl) {
    if (sale.status === 'voided') {
      badgeEl.className = 'badge-danger';
      badgeEl.textContent = 'Anulada';
    } else {
      badgeEl.className = 'badge-success';
      badgeEl.textContent = 'Confirmada';
    }
  }

  const itemsCountEl = document.getElementById('sale-detail-items-count');
  if (itemsCountEl) itemsCountEl.textContent = (sale.items || []).length;

  const tbody = document.getElementById('sale-detail-items-tbody');
  if (tbody) {
    tbody.innerHTML = '';
    (sale.items || []).forEach((item) => {
      const prod = (dashboardData.products || []).find((p) => p.id === item.product_id);
      const prodName = escapeHtmlText(item.product_name || (prod ? prod.name : 'Producto'));
      const prodSku = escapeHtmlText(item.product_sku || (prod ? prod.sku : '-'));
      const prodUnit = escapeHtmlText(item.product_unit || (prod ? prod.unit : 'und'));
      const imgUrl = item.product_image_url || (prod ? prod.image_url : null);

      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td>
          <div style="display: flex; align-items: center; gap: 10px;">
            ${
              imgUrl
                ? `<img src="${escapeHtmlText(ROOT_PATH+imgUrl)}" alt="${prodName}" class="product-avatar-img" style="width: 30px; height: 30px; border-radius: 6px; object-fit: cover;">`
                : `<div class="product-avatar-fallback" style="width: 30px; height: 30px; font-size: 11px; border-radius: 6px;" aria-hidden="true">${prodName.substring(0, 2).toUpperCase()}</div>`
            }
            <div>
              <div style="font-weight: 600; color: var(--ink-primary); line-height: 1.2;">${prodName}</div>
              <div style="font-size: 11px; color: var(--ink-muted); font-family: var(--font-mono);">${prodSku}</div>
            </div>
          </div>
        </td>
        <td style="text-align: center; font-weight: 600;">${formatQtyValue(item.quantity)} ${prodUnit}</td>
        <td class="price-cell" style="text-align: right;">${formatCOP(item.unit_price)}</td>
        <td class="price-cell" style="text-align: right; color: var(--ink-muted);">${formatCOP(item.unit_cost_snapshot)}</td>
        <td class="price-cell" style="text-align: right; font-weight: 600;">${formatCOP(item.line_total)}</td>
      `;
      tbody.appendChild(tr);
    });
  }

  const subtotalNum = parseFloat(sale.subtotal) || 0;
  const taxStatusEl = document.getElementById('sale-detail-tax-status');
  if (taxStatusEl) taxStatusEl.textContent = 'Condición al registrar: ' +
    ({responsible:'Responsable de IVA', not_responsible:'No responsable de IVA',
      historical:'Histórico importado: tarifa efectiva de origen',
      legacy:'Venta anterior a la configuración por empresa'}[sale.tax_status] || 'Sin registro histórico');
  const vatNum = parseFloat(sale.vat_total) || 0;
  const discountNum = parseFloat(sale.discount_total) || 0;
  const totalNum = parseFloat(sale.total) || 0;
  const cogsNum = parseFloat(sale.cogs_total) || 0;

  const subtotalEl = document.getElementById('sale-detail-subtotal');
  if (subtotalEl) subtotalEl.textContent = `${formatCOP(subtotalNum)} COP`;

  const discRow = document.getElementById('sale-detail-discount-row');
  const discEl = document.getElementById('sale-detail-discount');
  if (discRow && discEl) {
    if (discountNum > 0) {
      discRow.style.display = 'flex';
      discEl.textContent = `-${formatCOP(discountNum)} COP`;
    } else {
      discRow.style.display = 'none';
    }
  }

  const vatEl = document.getElementById('sale-detail-vat');
  if (vatEl) vatEl.textContent = `${formatCOP(vatNum)} COP`;

  const totalEl = document.getElementById('sale-detail-total');
  if (totalEl) totalEl.textContent = `${formatCOP(totalNum)} COP`;

  const netRevenue = subtotalNum - discountNum;
  const profitNum = netRevenue - cogsNum;
  const marginPct = netRevenue > 0 ? (profitNum / netRevenue) * 100 : 0;

  const profitEl = document.getElementById('sale-detail-profit');
  if (profitEl) profitEl.textContent = `${formatCOP(profitNum)} COP`;

  const marginEl = document.getElementById('sale-detail-margin-pct');
  if (marginEl) marginEl.textContent = `${marginPct.toFixed(1)} %`;

  const voidBtn = document.getElementById('btn-void-from-detail');
  if (voidBtn) {
    if (sale.status === 'voided') {
      voidBtn.style.display = 'none';
    } else {
      voidBtn.style.display = 'inline-flex';
      voidBtn.onclick = () => {
        closeDrawer('drawer-sale-detail');
        voidSale(sale.id);
      };
    }
  }

  openDrawer('drawer-sale-detail');
}
window.openSaleDetailDrawer = openSaleDetailDrawer;

function syncProductVatUi(prefix, existingProd = null) {
  const ct = dashboardData.company_tax || {};
  const taxStatus = ct.status || 'pending';
  const vatScope = ct.vat_scope || (taxStatus === 'responsible' ? 'per_product' : 'none');
  const defaultRate = String(Math.round(Number(ct.default_vat_rate || 19)));
  const priceLabel = document.getElementById(`${prefix}-price-label`);
  const vatEl = document.getElementById(`${prefix}-vat-rate`);
  const noticeEl = document.getElementById(`${prefix}-vat-company-notice`);

  const unit = document.getElementById(`${prefix}-unit`)?.value || 'und';
  if (priceLabel) {
    priceLabel.textContent =
      taxStatus === 'responsible'
        ? `Precio base sin IVA por 1 ${unit} (COP) *`
        : `Precio de venta por 1 ${unit} (COP) *`;
  }
  if (vatEl) {
    if (taxStatus === 'not_responsible') {
      vatEl.value = '0';
      vatEl.disabled = true;
    } else if (taxStatus === 'responsible' && vatScope === 'all_products') {
      vatEl.value = ['5', '19'].includes(defaultRate) ? defaultRate : '19';
      vatEl.disabled = true;
    } else {
      vatEl.disabled = false;
      if (!existingProd && taxStatus === 'responsible' && ['5', '19'].includes(defaultRate)) {
        vatEl.value = defaultRate;
      }
    }
  }
  if (noticeEl) {
    if (taxStatus === 'not_responsible') {
      noticeEl.style.color = '#92400E';
      noticeEl.textContent =
        'Tu empresa está configurada como No responsable de IVA (ventas al 0%). Si cobras IVA, actívalo en Mis Datos.';
    } else if (taxStatus === 'responsible' && vatScope === 'all_products') {
      const rTxt = ['5', '19'].includes(defaultRate) ? defaultRate : '19';
      noticeEl.style.color = '#065F46';
      noticeEl.textContent = `IVA general activo: ${rTxt}% en todos los productos (puedes cambiar a mixto en Mis Datos).`;
    } else if (taxStatus === 'responsible') {
      noticeEl.style.color = 'var(--ink-secondary)';
      noticeEl.textContent = 'Modo mixto activo: define 0%, 5% o 19% según este producto.';
    } else {
      noticeEl.style.color = '#92400E';
      noticeEl.textContent = 'Confirma primero la condición de IVA de tu empresa en Mis Datos.';
    }
  }
  updateProductVatPreview(prefix);
}

function updateProductVatPreview(prefix) {
  const ct = dashboardData.company_tax || {};
  const taxStatus = ct.status || 'pending';
  const vatScope = ct.vat_scope || (taxStatus === 'responsible' ? 'per_product' : 'none');
  const priceEl = document.getElementById(`${prefix}-price`);
  const vatEl = document.getElementById(`${prefix}-vat-rate`);
  const previewBox = document.getElementById(`${prefix}-price-preview`);
  const previewText = document.getElementById(`${prefix}-price-preview-text`);
  if (!previewBox || !previewText) return;

  const price = parseFloat(priceEl?.value) || 0;
  const rate =
    taxStatus === 'not_responsible'
      ? 0
      : taxStatus === 'responsible' && vatScope === 'all_products'
        ? Number(ct.default_vat_rate || 19)
        : Number(vatEl?.value || 0);

  if (taxStatus === 'responsible' && rate > 0 && price > 0) {
    const amt = lineAmounts(1, price, rate);
    previewText.textContent = `Base: ${formatCOP(amt.base)} · IVA (${rate}%): ${formatCOP(amt.vat)} · Total al cliente: ${formatCOP(amt.base + amt.vat)}`;
    previewBox.style.display = 'block';
  } else {
    previewBox.style.display = 'none';
  }
}

function extractVatFromGrossPrice(prefix) {
  const ct = dashboardData.company_tax || {};
  const taxStatus = ct.status || 'pending';
  const vatScope = ct.vat_scope || (taxStatus === 'responsible' ? 'per_product' : 'none');
  const priceEl = document.getElementById(`${prefix}-price`);
  const vatEl = document.getElementById(`${prefix}-vat-rate`);
  const gross = parseFloat(priceEl?.value) || 0;
  const rate =
    taxStatus === 'responsible' && vatScope === 'all_products'
      ? Number(ct.default_vat_rate || 19)
      : Number(vatEl?.value || 0);
  if (taxStatus === 'responsible' && gross > 0 && rate > 0 && priceEl) {
    priceEl.value = (Math.round((gross / (1 + rate / 100)) * 100) / 100).toFixed(2);
    updateProductVatPreview(prefix);
    if (prefix === 'edit-prod') calculateEditProductMargin();
  }
}

function syncCompanyTaxFormVisibility() {
  const modeSel = document.getElementById('company-tax-status');
  const rateGroup = document.getElementById('company-vat-rate-group');
  const applyWrap = document.getElementById('company-tax-apply-wrap');
  const mode = modeSel ? modeSel.value : 'pending';
  const isResp = mode === 'responsible_all' || mode === 'responsible_partial' || mode === 'responsible';
  if (rateGroup) rateGroup.style.display = isResp ? 'block' : 'none';
  if (applyWrap) {
    applyWrap.style.display = mode === 'responsible_all' || mode === 'not_responsible' ? 'block' : 'none';
  }
}

async function handleCompanyTaxChange(event) {
  event.preventDefault();
  const button = document.getElementById('company-tax-save');
  const result = document.getElementById('company-tax-result');
  const mode = document.getElementById('company-tax-status')?.value || 'pending';
  const defaultRateEl = document.getElementById('company-default-vat-rate');
  const applyEl = document.getElementById('company-tax-apply-products');
  let status = mode;
  let vatScope = 'none';
  let defaultRate = '0';
  if (mode === 'responsible_all') {
    status = 'responsible';
    vatScope = 'all_products';
    defaultRate = defaultRateEl ? defaultRateEl.value : '19';
  } else if (mode === 'responsible_partial' || mode === 'responsible') {
    status = 'responsible';
    vatScope = 'per_product';
    defaultRate = defaultRateEl ? defaultRateEl.value : '19';
  }
  const applyToProducts = Boolean(
    applyEl && applyEl.checked && (mode === 'responsible_all' || mode === 'not_responsible')
  );
  button.disabled = true;
  try {
    const response = await fetch(`${ROOT_PATH}/api/company/tax`, {
      method: 'PUT', headers: getAuthHeaders({'Content-Type':'application/json'}),
      body: JSON.stringify({
        status,
        vat_scope: vatScope,
        default_vat_rate: defaultRate,
        apply_to_products: applyToProducts,
        reason: document.getElementById('company-tax-reason').value,
        expected_revision: dashboardData.company_tax.revision,
      }),
    });
    const data = await response.json();
    if (!response.ok) {
      result.textContent = typeof data.detail === 'string' ? data.detail : 'Revisa la condición y el motivo del cambio.';
      return;
    }
    const updTxt = data.updated_products_count
      ? ` Se actualizaron ${data.updated_products_count} producto(s) del catálogo.`
      : '';
    result.textContent = `Condición guardada.${updTxt} Los totales nuevos aplicarán esta tarifa.`;
    location.reload();
  } catch (error) {
    result.textContent = 'No se pudo confirmar el cambio. Recarga para verificar el estado antes de reintentar.';
  } finally { button.disabled = false; }
}
async function submitDeletionRequest(event) {
  event.preventDefault();
  const reason = document.getElementById('deletion-reason').value.trim();
  const status = document.getElementById('deletion-status');
  const button = document.getElementById('btn-request-deletion');
  if (reason.length < 5) { status.textContent = 'Describa el motivo (mínimo 5 caracteres).'; return; }
  if (!confirm('Esta solicitud suspende el acceso de su empresa. ¿Desea registrarla?')) return;
  button.disabled = true;
  try {
    const response = await fetch(`${ROOT_PATH}/api/me/deletion-request`, {
      method: 'POST', headers: getAuthHeaders({'Content-Type':'application/json'}),
      body: JSON.stringify({reason}),
    });
    const result = await response.json();
    if (!response.ok) { status.textContent = result.detail || 'No se pudo registrar la solicitud.'; return; }
    status.textContent = result.message;
    window.location.assign(`${ROOT_PATH}/login`);
  } catch (_) { status.textContent = 'No se pudo confirmar la solicitud. Recargue antes de volver a intentarlo.'; }
  finally { button.disabled = false; }
}
