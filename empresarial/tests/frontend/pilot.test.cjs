const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const script = fs.readFileSync(path.join(__dirname,'../../static/js/app.js'),'utf8');

test('normal sale opens on search, quick sale keeps selection and tour uses the saved practice item', () => {
  const drawer = { classList: {contains: () => false, add() {}}, setAttribute() {} };
  let focused = false;
  const search = {focus() {focused = true;}};
  const ctx = vm.createContext({window:{location:{pathname:'/dashboard'}}, document:{
    addEventListener() {},
    getElementById: id => id === 'drawer-sale' ? drawer : id === 'sale-product-search' ? search : null
  }});
  const run = code => vm.runInContext(code, ctx);
  run(script);
  run(`
    renderCart = () => {};
    calculateCartTotals = () => {};
    updateCashChangeDisplay = () => {};
    dashboardData.products = [
      {id:1,sku:'A',stock_qty:6},
      {id:2,sku:'B',stock_qty:5,is_training_data:true},
      {id:3,sku:'C',stock_qty:3,is_training_data:true}
    ];
    openDrawer('drawer-sale');
  `);
  assert.equal(focused, true);
  assert.equal(run('cartLines.length'), 0);
  run('quickSaleProduct(1)');
  assert.equal(run('cartLines[0].product_id'), 1);
  run("window.__SPOTLIGHT_TRAINING_ACTIVE__ = true; openDrawer('drawer-sale', {focus:false, practiceProductId:3})");
  assert.equal(run('cartLines.length'), 1);
  assert.equal(run('cartLines[0].product_id'), 3);
  assert.equal(run('cartLines[0]._autoDefault'), false);
  run("openDrawer('drawer-sale', {focus:false})");
  assert.equal(run('cartLines[0].product_id'), 2);
  assert.equal(run('cartLines[0]._autoDefault'), true);
});

test('receipt treats imported product names and image attributes as data, not HTML',async()=>{
  const body={rows:[],appendChild(row){this.rows.push(row);}};
  const ctx=vm.createContext({Intl,window:{location:{pathname:'/dashboard'}},document:{addEventListener(){},getElementById:id=>id==='sale-detail-items-tbody'?body:null,createElement:()=>({innerHTML:''})}});
  vm.runInContext(script,ctx);
  vm.runInContext(`dashboardData={products:[],recent_sales:[{id:'s',items:[{product_name:'<img src=x onerror=alert(1)>',product_sku:'<script>x</script>',product_unit:'kg',product_image_url:'/x" onerror="alert(1)',quantity:'1',unit_price:'100',unit_cost_snapshot:'60',line_total:'100'}]}]}`,ctx);
  await vm.runInContext("openSaleDetailDrawer('s')",ctx);
  assert.doesNotMatch(body.rows[0].innerHTML,/<script>|<img src=x|" onerror="/);
  assert.match(body.rows[0].innerHTML,/&lt;img/);
});

test('opening a drawer exposes its content to assistive technology and closing hides it', () => {
  const attrs = new Map([['aria-hidden','true']]);
  const openClasses = new Set();
  const element = {
    inert: true,
    classList: {
      contains: (value) => openClasses.has(value),
      add: (value) => openClasses.add(value),
      remove: (value) => openClasses.delete(value),
    },
    querySelector() { return null; },
    setAttribute(key, value) { attrs.set(key, value); },
  };
  const ctx=vm.createContext({Intl,window:{location:{pathname:'/dashboard'}},document:{addEventListener(){},getElementById(){return element;}}});
  vm.runInContext(script,ctx);
  vm.runInContext("openDrawer('drawer-sale-detail')",ctx);
  assert.equal(attrs.get('aria-hidden'),'false');
  assert.equal(element.inert, false);
  vm.runInContext("closeDrawer('drawer-sale-detail')",ctx);
  assert.equal(attrs.get('aria-hidden'),'true');
  assert.equal(element.inert, true);
});

test('COP presentation preserves cents used in the persisted total', () => {
  const ctx = vm.createContext({Intl, window:{location:{pathname:'/dashboard'}},
    document:{addEventListener(){},getElementById(){return null;}}});
  vm.runInContext(script,ctx);
  assert.match(vm.runInContext('formatCOP(119.57)',ctx),/119,57/);
});

test('fractional quantity rounds the taxable base exactly like the server',()=>{
  const elements=new Map(['sale-subtotal-display','sale-vat-display','sale-total-display'].map(id=>[id,{textContent:''}]));
  const ctx=vm.createContext({Intl,window:{location:{pathname:'/dashboard'}},document:{addEventListener(){},getElementById:id=>elements.get(id),querySelectorAll:()=>[]}});
  vm.runInContext(script,ctx);
  vm.runInContext("dashboardData={company_tax:{status:'responsible'},products:[{id:'p',sale_price:'1.00',vat_rate:'19',stock_qty:'5'}]};cartLines=[{product_id:'p',quantity:1.005}];calculateCartTotals();",ctx);
  assert.match(elements.get('sale-subtotal-display').textContent,/1,01/);
  assert.equal(Number(elements.get('sale-total-display').textContent.replace(/[^\d,]/g,'').replace(',','.')),1.20);
});

test('the cart accepts a quarter kilogram instead of truncating it to one unit',()=>{
  const nodes=[];
  const create=()=>({children:[],style:{},setAttribute(){},appendChild(child){this.children.push(child);},addEventListener(type,fn){this[type]=fn;}});
  const container=create();
  const ctx=vm.createContext({Intl,window:{location:{pathname:'/dashboard'}},document:{addEventListener(){},getElementById:id=>id==='sale-cart-items'?container:null,querySelectorAll:()=>[],createElement(){const e=create();nodes.push(e);return e;}}});
  vm.runInContext(script,ctx);
  vm.runInContext("dashboardData={company_tax:{status:'not_responsible'},products:[{id:'p',sku:'KG',name:'Granel',sale_price:'100',vat_rate:'19',stock_qty:'5'}]};addCartLine();",ctx);
  const input=nodes.find(e=>e.className==='form-input cart-quantity-input');
  input.input({target:{value:'0.25'}});
  assert.equal(vm.runInContext('cartLines[0].quantity',ctx),0.25);
  assert.equal(input.step,'0.001');
});

test('privacy request sends authenticated JSON instead of a cookie-only form', async () => {
  let sent;
  const button={disabled:false}; const status={textContent:''};
  const ctx = vm.createContext({Intl, window:{location:{pathname:'/dashboard'}},
    document:{addEventListener(){},getElementById(id){return ({'deletion-reason':{value:'Solicitud sintética'},'btn-request-deletion':button,'deletion-status':status})[id]||null;}},
    fetch:async (url,options)=>{sent={url,...options};return {ok:false,json:async()=>({detail:'No se pudo registrar'})};},
    confirm:()=>true,
  });
  vm.runInContext(script,ctx);
  vm.runInContext("dashboardData={token:'synthetic-token'}",ctx);
  assert.equal(vm.runInContext('typeof submitDeletionRequest',ctx),'function');
  await vm.runInContext('submitDeletionRequest({preventDefault(){}})',ctx);
  assert.equal(sent.headers.Authorization,'Bearer synthetic-token');
  assert.equal(JSON.parse(sent.body).reason,'Solicitud sintética');
  assert.equal(status.textContent,'No se pudo registrar');
  assert.equal(button.disabled,false);
});


test('cart rejects the combined quantity of repeated products and sends a sale only once', async () => {
  const button = {disabled:false, textContent:''};
  const message = {textContent:''};
  const elements = new Map([
    ['btn-submit-sale', button],
    ['cart-stock-warning-text', message],
    ['sale-payment', {value:'cash'}],
    ['sale-customer', {value:''}],
  ]);
  let requestCount = 0;
  let resolveRequest;
  const request = new Promise(resolve => { resolveRequest = resolve; });
  const reloadTimers = [];
  const ctx = vm.createContext({
    Intl,
    window:{location:{pathname:'/dashboard'}},
    document:{addEventListener(){}, getElementById:id=>elements.get(id), querySelectorAll:()=>[]},
    fetch: () => { requestCount++; return request; },
    setTimeout: callback => reloadTimers.push(callback),
  });
  vm.runInContext(script, ctx);
  vm.runInContext(`
    dashboardData={company_tax:{status:'not_responsible'},products:[
      {id:'p',name:'Producto',sale_price:'100',vat_rate:'0',stock_qty:'1.000'},
    ]};
    cartLines=[{product_id:'p',quantity:0.501},{product_id:'p',quantity:0.5}];
    calculateCartTotals();
  `, ctx);
  assert.equal(button.disabled, true);
  assert.match(message.textContent, /cantidad total/);
  await vm.runInContext('handleSaleSubmit({preventDefault(){}})', ctx);
  assert.equal(requestCount, 0);

  vm.runInContext('cartLines[0].quantity = 0.5; calculateCartTotals();', ctx);
  assert.equal(button.disabled, false);
  const first = vm.runInContext('handleSaleSubmit({preventDefault(){}})', ctx);
  vm.runInContext('calculateCartTotals();', ctx);
  await vm.runInContext('handleSaleSubmit({preventDefault(){}})', ctx);
  assert.equal(button.disabled, true);
  assert.equal(requestCount, 1);

  resolveRequest({ok:true});
  await first;
  await vm.runInContext('handleSaleSubmit({preventDefault(){}})', ctx);
  assert.equal(requestCount, 1);
  assert.equal(reloadTimers.length, 1);
});

test('formatQtyValue never renders integers like 1.000 and computePresentationPricing balances cents', () => {
  const ctx = vm.createContext({
    Intl,
    window: { location: { pathname: '/dashboard' } },
    document: { addEventListener() {}, getElementById() { return null; } },
  });
  vm.runInContext(script, ctx);

  assert.equal(vm.runInContext("formatQtyValue('1.000')", ctx), '1');
  assert.equal(vm.runInContext("formatQtyValue('100.000')", ctx), '100');
  assert.equal(vm.runInContext("formatQtyValue('2.500')", ctx), '2,5');
  assert.equal(vm.runInContext("formatQtyValue('0.125')", ctx), '0,125');
  assert.equal(vm.runInContext("formatQtyValue('0.000')", ctx), '0');

  const exactDiv = vm.runInContext('computePresentationPricing(3, 15000)', ctx);
  assert.equal(exactDiv.unitPrice, 5000);
  assert.equal(exactDiv.discount, 0);

  const nonExact = vm.runInContext('computePresentationPricing(3, 10000)', ctx);
  assert.equal(nonExact.unitPrice, 3333.34);
  assert.equal(nonExact.discount, 0.02);
  assert.equal(Math.round((3 * nonExact.unitPrice - nonExact.discount) * 100), 1000000);
});

test('cash register reconciles company rates, pending status, fractional units and repeated stock', () => {
  const button = {};
  const ctx = vm.createContext({
    Intl, window: {location: {pathname: '/dashboard'}},
    document: {addEventListener() {}, getElementById: id => id === 'btn-submit-sale' ? button : null, querySelectorAll: () => []},
  });
  const run = code => vm.runInContext(code, ctx);
  run(script);
  run(`
    dashboardData = {products: [
      {id: 'a', sale_price:'10000', vat_rate:'19', stock_qty:'2'},
      {id: 'b', sale_price:'4000', vat_rate:'5', stock_qty:'10'},
      {id: 'c', sale_price:'1000', vat_rate:'0', stock_qty:'10'}
    ]};
    cartLines = [
      {product_id:'a', quantity:1.25, custom_line_total:12000},
      {product_id:'b', quantity:2, custom_line_total:7000},
      {product_id:'c', quantity:1}
    ];
  `);
  for (const [status, scope, rate, expected] of [
    ['pending','none',0,0], ['not_responsible','none',0,20000],
    ['responsible','all_products',5,21000], ['responsible','all_products',19,23800],
    ['responsible','per_product',19,22630]
  ]) {
    ctx.policy = {status,vat_scope:scope,default_vat_rate:rate};
    run('dashboardData.company_tax = policy; calculateCartTotals()');
    assert.equal(run('lastCartTotalCop'), expected);
    assert.equal(button.disabled, status === 'pending');
  }
  run("cartLines.push({product_id:'a',quantity:0.751}); calculateCartTotals()");
  assert.equal(button.disabled, true);
  run('cartLines[3].quantity=0.75; calculateCartTotals()');
  assert.equal(button.disabled, false);
  assert.equal(run('lastCartTotalCop'), 31555);
  assert.equal(run('lineAmounts(0.005, 1, 19).base'), 0.01);
});

test('cart custom presentation line total overrides base price and computes exact totals', () => {
  const elements = new Map([
    ['sale-subtotal-display', { textContent: '' }],
    ['sale-vat-display', { textContent: '' }],
    ['sale-total-display', { textContent: '' }],
    ['btn-submit-sale', { disabled: false }],
  ]);
  const ctx = vm.createContext({
    Intl,
    window: { location: { pathname: '/dashboard' } },
    document: { addEventListener() {}, getElementById: (id) => elements.get(id), querySelectorAll: () => [] },
  });
  vm.runInContext(script, ctx);
  vm.runInContext(`
    dashboardData = {
      company_tax: { status: 'not_responsible' },
      products: [{ id: 'perf', sku: 'P-1', name: 'Esencia', unit: 'ml', sale_price: '3500', vat_rate: '0', stock_qty: '100.000' }]
    };
    cartLines = [{ product_id: 'perf', quantity: 3, unit_price: 3500, discount: 0, custom_line_total: 15000, max_stock: 100 }];
    calculateCartTotals();
  `, ctx);
  assert.equal(elements.get('sale-subtotal-display').textContent.replace(/\D/g, ''), '15000');
  assert.equal(elements.get('sale-total-display').textContent.replace(/\D/g, ''), '15000');
  assert.equal(vm.runInContext('cartLines[0].unit_price', ctx), 5000);
  assert.equal(vm.runInContext('cartLines[0].discount', ctx), 0);
});

test('unified preview inputs allow exact COP multiples like 6950 or 50 and fractional stock', () => {
  const rows = [];
  const tbody = {
    innerHTML: '',
    appendChild(tr) {
      rows.push(tr);
    },
  };
  const elems = new Map([
    ['unified-import-summary-panel', { style: {} }],
    ['unified-analysis-banner', { innerHTML: '' }],
    ['unified-products-preview-wrap', { style: {} }],
    ['unified-products-tbody', tbody],
    ['unified-sales-preview-wrap', { style: {} }],
    ['unified-sales-tbody', { innerHTML: '', appendChild() {} }],
  ]);
  const ctx = vm.createContext({
    Intl,
    window: { location: { pathname: '/dashboard' } },
    document: {
      addEventListener() {},
      getElementById: (id) => elems.get(id) || null,
      createElement: () => ({ innerHTML: '' }),
    },
  });
  vm.runInContext(script, ctx);
  vm.runInContext(
    `renderUnifiedSummaryPanel({
      products: [{
        sku: 'GEN-01',
        name: 'Producto Prueba 50',
        units_sold: '0',
        sale_price: '6950.00',
        cost_price: '3250.00',
        initial_stock: '1.500'
      }],
      sales: [],
      total_sales_cop: '0'
    })`,
    ctx
  );
  assert.equal(rows.length, 1);
  assert.match(rows[0].innerHTML, /class="form-input unified-sale-price-input"/);
  assert.match(rows[0].innerHTML, /step="0\.01"[^>]*unified-sale-price-input/);
  assert.match(rows[0].innerHTML, /step="0\.01"[^>]*unified-cost-input/);
  assert.match(rows[0].innerHTML, /step="0\.001"[^>]*unified-stock-input/);
  assert.match(rows[0].innerHTML, /value="6950"/);
  assert.doesNotMatch(rows[0].innerHTML, /step="100"/);
});

test('initInventoryChart builds horizontal chart with real product names and renders hidden sheets checkboxes', () => {
  let chartConfig = null;
  class FakeChart {
    constructor(_ctx, cfg) {
      chartConfig = cfg;
    }
    destroy() {}
  }
  const hiddenList = {
    children: [],
    innerHTML: '',
    appendChild(node) {
      this.children.push(node);
    },
  };
  const hiddenBox = { style: { display: 'none' } };
  const hiddenMsg = { textContent: '' };
  const elems = new Map([
    ['inventoryStockChart', {}],
    ['inv-chart-subtitle', { textContent: '' }],
    ['unified-import-summary-panel', { style: {} }],
    ['unified-analysis-banner', { innerHTML: '' }],
    ['unified-hidden-sheets-box', hiddenBox],
    ['unified-hidden-sheets-msg', hiddenMsg],
    ['unified-hidden-sheets-list', hiddenList],
    ['unified-products-preview-wrap', { style: {} }],
    ['unified-products-tbody', { innerHTML: '', appendChild() {} }],
    ['unified-sales-preview-wrap', { style: {} }],
    ['unified-sales-tbody', { innerHTML: '', appendChild() {} }],
  ]);
  const makeNode = (tag) => ({
    tagName: tag,
    className: '',
    children: [],
    appendChild(c) {
      this.children.push(c);
    },
  });
  const ctx = vm.createContext({
    Intl,
    Chart: FakeChart,
    window: { location: { pathname: '/dashboard' }, Chart: FakeChart },
    document: {
      addEventListener() {},
      querySelectorAll: () => [],
      getElementById: (id) => elems.get(id) || null,
      createElement: (tag) => makeNode(tag),
    },
  });
  vm.runInContext(script, ctx);
  vm.runInContext(
    `dashboardData = {
      products: [
        { sku: 'TEC-001', name: 'Cargador Rapido Tipo C', category: 'Tecnología', stock_qty: '0.000', min_stock: '2.000', cost_price: '12000', unit: 'und' },
        { sku: 'MAQ-001', name: 'Labial Mate Largo', category: 'Maquillaje', stock_qty: '1.000', min_stock: '3.000', cost_price: '8000', unit: 'und' },
        { sku: 'PAP-001', name: 'Cuaderno Argollado', category: 'Papelería', stock_qty: '10.000', min_stock: '2.000', cost_price: '5000', unit: 'und' }
      ]
    };
    initInventoryChart();`,
    ctx
  );
  assert.equal(chartConfig.options.indexAxis, 'y');
  assert.deepEqual(Array.from(chartConfig.data.labels), ['Cargador Rapido Tipo C', 'Labial Mate Largo']);
  assert.deepEqual(Array.from(chartConfig.data.datasets[0].backgroundColor), ['#DC2626', '#D97706']);
  assert.equal(chartConfig.options.scales.x.ticks.precision, 0);

  vm.runInContext(
    `renderUnifiedSummaryPanel({
      products: [],
      sales: [],
      total_sales_cop: '0',
      hidden_sheets: ['Hoja Oculta A', 'Hoja Oculta B'],
      selected_hidden_sheets: ['Hoja Oculta A']
    });`,
    ctx
  );
  assert.equal(hiddenBox.style.display, 'block');
  assert.equal(hiddenList.children.length, 2);
  assert.equal(hiddenList.children[0].children[0].value, 'Hoja Oculta A');
  assert.equal(hiddenList.children[0].children[0].checked, true);
  assert.equal(hiddenList.children[1].children[0].checked, false);
});

test('getSaleCatalogSortedBySku, live search, selectProductIntoCart and optional cash change work together', () => {
  const mkNode = (tag) => ({
    tagName: tag,
    className: '',
    value: '',
    style: {},
    children: [],
    appendChild(c) {
      this.children.push(c);
    },
    setAttribute() {},
    addEventListener() {},
  });
  const searchResults = mkNode('div');
  const cashBox = mkNode('div');
  const cashDisplay = mkNode('div');
  const cashTendered = { value: '' };
  const paymentSel = { value: 'cash' };
  const cartBox = mkNode('div');
  const elems = new Map([
    ['sale-cart-items', cartBox],
    ['sale-search-results', searchResults],
    ['sale-cash-change-box', cashBox],
    ['sale-cash-change-display', cashDisplay],
    ['sale-cash-tendered', cashTendered],
    ['sale-payment', paymentSel],
  ]);
  let lastToast = null;
  const ctx = vm.createContext({
    Intl,
    window: { location: { pathname: '/dashboard' } },
    document: {
      addEventListener() {},
      querySelectorAll: () => [],
      getElementById: (id) => elems.get(id) || null,
      createElement: (tag) => mkNode(tag),
    },
    setTimeout,
  });
  vm.runInContext(script, ctx);
  vm.runInContext(
    `showToast = (msg, kind) => { globalThis.__lastToast = { msg, kind }; };
    dashboardData = {
      company_tax: { status: 'not_responsible' },
      products: [
        { id: 't1', sku: 'TEC-001', name: 'Cargador Rápido', category: 'Tecnología', sale_price: '20000', vat_rate: '0', stock_qty: '3.000', min_stock: '1.000' },
        { id: 'm10', sku: 'MAQ-010', name: 'Rubor Polvo', category: 'Maquillaje', sale_price: '12000', vat_rate: '0', stock_qty: '0.000', min_stock: '1.000' },
        { id: 'm2', sku: 'MAQ-002', name: 'Labial Mate', category: 'Maquillaje', sale_price: '15000', vat_rate: '0', stock_qty: '5.000', min_stock: '1.000' },
        { id: 'm1', sku: 'MAQ-001', name: 'Delineador Café', category: 'Maquillaje', sale_price: '10000', vat_rate: '0', stock_qty: '2.000', min_stock: '1.000' }
      ]
    };`,
    ctx
  );

  const sortedSkus = Array.from(
    vm.runInContext("getSaleCatalogSortedBySku().map((p) => p.sku)", ctx)
  );
  assert.deepEqual(sortedSkus, ['MAQ-001', 'MAQ-002', 'MAQ-010', 'TEC-001']);

  const inStockSkus = Array.from(
    vm.runInContext("getSaleCatalogSortedBySku({ onlyInStock: true }).map((p) => p.sku)", ctx)
  );
  assert.deepEqual(inStockSkus, ['MAQ-001', 'MAQ-002', 'TEC-001']);

  const accentMatches = Array.from(
    vm.runInContext("getMatchingSaleProducts('delineador cafe').map((p) => p.sku)", ctx)
  );
  assert.deepEqual(accentMatches, ['MAQ-001']);

  // Abrir drawer-sale en modo normal deja el carrito vacio listo para buscar
  const saleDrawerBackdrop = {
    inert: true,
    classList: {
      set: new Set(),
      contains(v) { return this.set.has(v); },
      add(v) { this.set.add(v); },
      remove(v) { this.set.delete(v); },
    },
    setAttribute() {},
    querySelector() { return null; },
  };
  elems.set('drawer-sale', saleDrawerBackdrop);
  elems.set('sale-product-search', { value: 'viejo', focus() {} });
  vm.runInContext("cartLines = []; openDrawer('drawer-sale');", ctx);
  assert.equal(vm.runInContext("cartLines.length", ctx), 0);
  assert.match(cartBox.innerHTML, /cart-empty-state/);

  // Al elegir desde buscador en carrito vacio se agrega el producto
  assert.equal(vm.runInContext("selectProductIntoCart('t1')", ctx), true);
  assert.equal(vm.runInContext("cartLines.length", ctx), 1);
  assert.equal(vm.runInContext("cartLines[0].product_id", ctx), 't1');
  assert.equal(vm.runInContext("selectProductIntoCart('t1')", ctx), true);
  assert.equal(vm.runInContext("cartLines[0].quantity", ctx), 2);
  // Agotado se rechaza
  assert.equal(vm.runInContext("selectProductIntoCart('m10')", ctx), false);
  lastToast = vm.runInContext("globalThis.__lastToast", ctx);
  assert.equal(lastToast.kind, 'error');

  // Calculadora de cambio 100% opcional: vacia cuando no se ingresa monto
  vm.runInContext("updateCashChangeDisplay(40000);", ctx);
  assert.equal(cashDisplay.textContent, '');
  cashTendered.value = '50000';
  vm.runInContext("updateCashChangeDisplay(40000);", ctx);
  assert.match(cashDisplay.textContent, /Vueltas a entregar:.*10\.000/);
  paymentSel.value = 'transfer';
  vm.runInContext("updateCashChangeDisplay(40000);", ctx);
  assert.equal(cashBox.style.display, 'none');
});
