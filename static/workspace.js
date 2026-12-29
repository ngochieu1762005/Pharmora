'use strict';
const $ = selector=>document.querySelector(selector);
const $$ = selector=>[...document.querySelectorAll(selector)];
const names={operations:'Vận hành',reports:'Báo cáo bán hàng',movements:'Nhật ký kho',references:'Cơ sở dữ liệu',overview:'Tổng quan',inventory:'Quản lý kho',sales:'Bán thuốc',copilot:'Trợ lý dược sĩ',forecast:'Dự báo nhu cầu',alerts:'Rủi ro & thu hồi',customers:'Khách hàng',history:'Lịch sử bán hàng',settings:'Cài đặt & tài khoản'};
const S={csrf:'',user:null,page:'overview',products:[],customers:[],cart:new Map(),search:'',alerts:[],messages:[],forecastDays:14,forecastLead:7,renderVersion:0,checkoutPending:false,checkoutRequest:null};
const money=n=>new Intl.NumberFormat('vi-VN').format(Number(n||0))+' ₫';
const dateText=x=>{try{return new Date((x||'').slice(0,10)+'T12:00:00').toLocaleDateString('vi-VN')}catch{return x||'—'}};
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const trunc=(s,n=35)=>String(s||'').length>n?String(s).slice(0,n)+'…':String(s||'');
const isAdmin=()=>S.user?.role==='admin';
const normalizeSearch=x=>String(x??'').toLocaleLowerCase('vi').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/g,'d');
const loadingMarkup=()=>'<div class="pv-loading" role="status" aria-label="Đang tải dữ liệu"><div class="pv-loading__head"></div><div class="pv-loading__line"></div><div class="pv-loading__stats"><div class="pv-loading__tile"></div><div class="pv-loading__tile"></div><div class="pv-loading__tile"></div><div class="pv-loading__tile"></div></div><div class="pv-loading__panels"><div class="pv-loading__panel"></div><div class="pv-loading__panel"></div></div></div>';
const zeroState=(t='Chưa có dữ liệu',sub='Dữ liệu sẽ xuất hiện khi bạn bắt đầu thao tác.')=>`<div class="ws-empty"><span>✳</span><b>${esc(t)}</b><small>${esc(sub)}</small></div>`;
async function api(path,method='GET',data){const h={'Accept':'application/json'};if(data!==undefined)h['Content-Type']='application/json';if(method!=='GET')h['X-CSRF-Token']=S.csrf;let r;try{r=await fetch(path,{method,credentials:'same-origin',headers:h,body:data===undefined?undefined:JSON.stringify(data)});}catch{throw new Error('Không kết nối được máy chủ. Vui lòng kiểm tra server.py.');}const v=await r.json().catch(()=>({}));if(!r.ok){if(r.status===401)location.href='/login';throw new Error(v.error||`Lỗi HTTP ${r.status}`);}return v;}
let toastTimer;function notify(text,error=false){clearTimeout(toastTimer);$('#toastHost').innerHTML=`<div role="status" class="ws-notification ${error?'error':''}">${esc(text)}</div>`;toastTimer=setTimeout(()=>$('#toastHost').innerHTML='',4400)}
let modalReturnFocus=null;
function showModal(title,html,onOpen){
  if(!$('#overlay')) modalReturnFocus=document.activeElement;
  $('#modalHost').innerHTML=`<div class="ws-overlay" id="overlay"><div class="ws-modal" role="dialog" aria-modal="true" aria-label="${esc(title)}" tabindex="-1"><div class="ws-modal-top"><h2>${esc(title)}</h2><button type="button" class="modal-close" id="modalClose" aria-label="Đóng">×</button></div>${html}</div></div>`;
  const overlay=$('#overlay'), dialog=overlay.querySelector('.ws-modal');
  document.body.classList.add('pv-dialog-open');
  $('#modalClose').addEventListener('click',closeModal);
  overlay.addEventListener('click',e=>{if(e.target===overlay)closeModal()});
  overlay.addEventListener('keydown',e=>{
    if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closeModal();return;}
    if(e.key!=='Tab')return;
    const controls=[...dialog.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')].filter(x=>x.getClientRects().length);
    if(!controls.length)return;
    const first=controls[0],last=controls[controls.length-1];
    if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
    else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
  });
  if(onOpen)onOpen();
  dialog.querySelectorAll('[data-vnd]').forEach(bindVndInput);
  requestAnimationFrame(()=>{if(document.contains(dialog)&&!dialog.contains(document.activeElement))$('#modalClose')?.focus({preventScroll:true})});
}
function closeModal(){
  $('#modalHost').innerHTML='';
  document.body.classList.remove('pv-dialog-open');
  if(window._scannerStop){window._scannerStop();window._scannerStop=null;}
  const focus=modalReturnFocus;modalReturnFocus=null;
  if(focus?.isConnected)focus.focus({preventScroll:true});
}
function loadError(e){notify(e.message,true)}
function buttons(t='',sub='',controls=''){return `<div class="ws-page-title"><div><h1>${esc(t)}</h1><p>${esc(sub)}</p></div><div class="ws-action-row">${controls}</div></div>`}
function metric(title,num,caption,icon='▣',warn=false){return `<article class="ws-card ws-stat"><div><small>${esc(title)}</small><span class="stat-symbol ${warn?'warn':''}">${icon}</span></div><strong>${esc(num)}</strong><span class="stat-caption">${esc(caption)}</span></article>`}
function badge(status){return status==='quarantine'?'<span class="pill red">Cách ly</span>':'<span class="pill green">Có thể bán</span>'}
function productOptions(selected){return S.products.map(p=>`<option value="${p.id}" ${p.id===Number(selected)?'selected':''}>${esc(p.name)} · ${esc(p.strength)}</option>`).join('')}
function pageMount(html){$('#workspaceContent').innerHTML=html+`<p class="workspace-notice">PharmaVision AI · Bản trình diễn. Không sử dụng dữ liệu sức khỏe thực hoặc thay thế quyết định chuyên môn của dược sĩ.</p>`}
function changePage(p,updateHistory=true){
  if(!Object.hasOwn(names,p))return;
  if($('#overlay'))closeModal();
  if(S.page==='sales')rememberCart();
  if(updateHistory&&S.page!==p)history.pushState({view:p},'',location.pathname+'?view='+encodeURIComponent(p));
  S.renderVersion++;
  S.page=p;document.title=names[p]+' | PharmaVision AI';S.search='';S.cart=S.cart||new Map();
  $('#breadcrumb').textContent=names[p];
  $$('[data-page]').forEach(el=>{
    const active=el.dataset.page===p;
    el.classList.toggle('active',active);
    if(active)el.setAttribute('aria-current','page');else el.removeAttribute('aria-current');
  });
  $('#sidebar').classList.remove('open');
  $('#mobileShade').classList.remove('open');
  window.scrollTo(0,0);
  pageMount(loadingMarkup());
  const current=S.renderVersion;
  renderPage().catch(error=>{
    if(current!==S.renderVersion)return;
    pageMount(`<div class="ws-card ws-panel" role="alert">${zeroState('Không tải được dữ liệu',error.message)}
      <button class="ws-btn" id="reloadView">Thử lại</button></div>`);
    $('#reloadView').onclick=()=>changePage(p,false);
  });
}
async function refreshProducts(){S.products=(await api('/api/products')).products}
async function refreshCustomers(){S.customers=(await api('/api/customers')).customers}
function alertMarkup(a){return `<div class="ws-alert-row"><span class="alert-symbol ${a.severity==='danger'?'danger':''}">${a.severity==='danger'?'!':'◷'}</span><div><b>${esc(a.title)}</b><small>${esc(a.detail)}</small></div></div>`}
async function renderPage(){switch(S.page){case 'operations':await operationsPage();break;case 'reports':await periodPage();break;case 'movements':await periodPage(true);break;case 'references':await referencesPage();break;case 'overview':await overview();break;case 'inventory':await inventory();break;case 'sales':await salesPage();break;case 'copilot':await copilotPage();break;case 'forecast':await forecastPage();break;case 'alerts':await alertPage();break;case 'customers':await customersPage();break;case 'history':await historyPage();break;case 'settings':await settingsPage();break}}
async function overview(){const viewVersion=S.renderVersion;const [d]=await Promise.all([api('/api/dashboard'),refreshProducts()]);S.alerts=d.alerts;const m=d.metrics;const daily=new Map(d.daily.map(x=>[x.day,Number(x.amount)]));const dates=[...Array(7)].map((_,i)=>{const x=new Date();x.setDate(x.getDate()-6+i);return x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0')+'-'+String(x.getDate()).padStart(2,'0')});const amounts=dates.map(x=>daily.get(x)||0),max=Math.max(...amounts,1);const points=amounts.map((n,i)=>`${22+i*75},${170-140*n/max}`).join(' ');if(viewVersion!==S.renderVersion)return;pageMount(`${buttons('Tổng quan hôm nay',S.user.pharmacy_name,`<button class="ws-btn soft" id="exportBtn">↓ Xuất CSV</button><button class="ws-btn" id="goSale">＋ Tạo đơn bán</button>`)}<div class="ws-statgrid">${metric('Doanh thu hôm nay',money(m.revenue_today),'Từ giao dịch đã ghi nhận','↗')}${metric('Đơn bán hôm nay',m.orders_today,'Đơn hàng hoàn tất','▤')}${metric('Số mã sản phẩm',m.products,'Tổng số đơn vị: '+m.stock_units,'▣')}${metric('Cảnh báo cần xử lý',d.alerts.length,'Tồn thấp, hạn dùng và cách ly','◷',true)}</div><div class="ws-grid-2"><section class="ws-card ws-graph"><div class="ws-card-top"><h2 class="ws-section-title">Doanh thu 7 ngày gần đây</h2><span class="pill green">${money(amounts.reduce((sum,n)=>sum+n,0))}</span></div>${amounts.some(Boolean)?`<svg viewBox="0 0 500 200" preserveAspectRatio="none" role="img" aria-label="Biểu đồ doanh thu 7 ngày"><path d="M20 30H480 M20 100H480 M20 170H480" stroke="#e6eee9" stroke-dasharray="5 5"/><defs><linearGradient id="weekly" x2="0" y2="1"><stop stop-color="#0bad89" stop-opacity=".25"/><stop offset="1" stop-color="#0bad89" stop-opacity=".02"/></linearGradient></defs><polygon points="22,170 ${points} 472,170" fill="url(#weekly)"/><polyline fill="none" stroke="#078373" stroke-width="4" stroke-linecap="round" stroke-linejoin="round" points="${points}"/>${amounts.map((v,i)=>`<circle cx="${22+i*75}" cy="${170-140*v/max}" r="4" fill="#17a989"><title>${money(v)}</title></circle>`).join('')}<text x="22" y="194" font-size="10" fill="#95a69b">${dateText(dates[0])}</text><text x="420" y="194" font-size="10" fill="#95a69b">${dateText(dates[6])}</text></svg>`:`<div class="pv-empty"><svg width="76" height="50" viewBox="0 0 76 50" aria-hidden="true"><path d="M4 46h68" stroke="#9ebfb9" stroke-width="2"/><path d="M15 37V26M30 37V14M45 37V22M60 37V7" stroke="#46b49d" stroke-width="9" stroke-linecap="round"/></svg><b>Chưa có doanh thu trong 7 ngày qua</b><span>Doanh thu sẽ hiển thị khi bạn hoàn tất đơn bán.</span><button class="ws-btn soft" id="emptySale">Tạo đơn bán</button></div>`}</section><section class="ws-card ws-alerts"><div class="ws-card-top"><h2 class="ws-section-title">Việc cần chú ý</h2><button id="goAlerts" class="ws-small-button">Xem tất cả ↗</button></div>${d.alerts.length?d.alerts.slice(0,5).map(alertMarkup).join(''):zeroState('Không có cảnh báo','Chưa phát hiện sự cố từ dữ liệu hiện có.')}</section></div><section class="ws-card ws-table-card"><div class="ws-card-top"><h2 class="ws-section-title">Hoạt động gần đây</h2><span class="ws-count-info">Nhật ký thay đổi được lưu phía máy chủ</span></div><div class="ws-table-wrap"><table class="ws-table"><thead><tr><th>THỜI GIAN</th><th>SỰ KIỆN</th><th>CHI TIẾT</th></tr></thead><tbody>${d.recent_activity.map(a=>`<tr><td>${esc(a.created_at.slice(0,16).replace('T',' '))}</td><td>${esc(a.action)}</td><td>${esc(trunc(a.detail,110))}</td></tr>`).join('')||'<tr><td colspan="3">Chưa có sự kiện.</td></tr>'}</tbody></table></div></section>`);
const destinations=['reports','history','inventory','alerts'];
$$('.ws-statgrid .ws-stat').forEach((card,i)=>{
  const jump=document.createElement('button');
  jump.type='button';
  jump.className='pv-jump';
  jump.setAttribute('aria-label',card.querySelector('small').textContent+' — '+names[destinations[i]]);
  jump.onclick=()=>changePage(destinations[i]);
  card.append(jump);
});
$('#emptySale')?.addEventListener('click',()=>changePage('sales'));
$('#goSale').onclick=()=>changePage('sales');$('#goAlerts').onclick=()=>changePage('alerts');$('#exportBtn').onclick=downloadProducts;
}
function downloadProducts(){
  const products=S.page==='inventory'?filteredStock():S.products;
  saveCsv('ton-kho-'+localDay(0),[['Sản phẩm','Hoạt chất','Hàm lượng','Số lượng tồn','Có thể bán','Đơn vị','Giá bán','Mã vạch'],...products.map(p=>[p.name,p.active,p.strength,p.stock,p.sellable,p.unit,p.price,p.barcode])]);
}
function inventoryHtml(){const result=filteredStock();return `<div class="ws-table-wrap"><table class="ws-table"><thead><tr><th>SẢN PHẨM / HOẠT CHẤT</th><th>MÃ SẢN PHẨM / MÃ VẠCH</th><th>TỒN</th><th>CÓ THỂ BÁN</th><th>LÔ / HẠN DÙNG</th><th>TRẠNG THÁI</th><th></th></tr></thead><tbody>${result.map(p=>{const near=p.batches.some(b=>b.qty>0&&daysUntil(b.expires)<=60);return `<tr><td><b style="white-space:pre-line">${esc(p.name)}
${esc(p.strength)}</b><span class="subline">${esc(p.active)} · ${esc(p.form)}</span></td><td>${esc(p.sku||'—')}<span class="subline">${esc(p.barcode)}</span></td><td><b>${p.stock}</b> ${esc(p.unit)}</td><td>${p.sellable}</td><td>${p.batches.length} lô ${near?'<span class="pill orange">Cần theo dõi</span>':''}</td><td>${p.sellable===0?'<span class="pill red">Không đủ hàng</span>':p.sellable<p.reorder_point?'<span class="pill orange">Tồn thấp</span>':'<span class="pill green">Ổn định</span>'}</td><td><button class="ws-small-button" data-detail="${p.id}">Chi tiết ↗</button></td></tr>`}).join('')||'<tr><td colspan="7">Không tìm thấy sản phẩm.</td></tr>'}</tbody></table></div>`}
function daysUntil(s){return Math.floor((new Date(s+'T12:00:00').getTime()-new Date(new Date().toDateString()).getTime())/86400000)}
async function inventory(){const viewVersion=S.renderVersion;await refreshProducts();if(viewVersion!==S.renderVersion)return;pageMount(`${buttons('Quản lý kho','Kiểm soát nhập – xuất – tồn, số lô và hạn dùng trong một giao diện.',`<button class="ws-btn soft" id="ocrOpen">◉ Nhập bằng ảnh OCR</button><button class="ws-btn soft" id="barcodeOpen">▦ Quét barcode</button><button class="ws-btn soft" id="stockOpen">↓ Nhập kho</button><button class="ws-btn" id="productOpen">＋ Thêm thuốc</button>`)}<div class="ws-statgrid">${metric('Danh mục thuốc',S.products.length,'Số mã sản phẩm','▣')}${metric('Tổng tồn kho',S.products.reduce((s,p)=>s+p.stock,0),'Đơn vị trong các lô','◎')}${metric('Lô gần hết hạn',S.products.reduce((s,p)=>s+p.batches.filter(b=>b.qty>0&&daysUntil(b.expires)>=0&&daysUntil(b.expires)<=60).length,0),'Trong vòng 60 ngày','◷',true)}${metric('Sản phẩm tồn thấp',S.products.filter(p=>p.sellable<p.reorder_point).length,'So với ngưỡng tối thiểu','↓',true)}</div><section class="ws-card ws-table-card"><div class="ws-filterbar"><h2 class="ws-section-title">Danh sách sản phẩm</h2><input class="ws-input" id="inventorySearch" aria-label="Tìm thuốc" placeholder="Tên, mã, lô, nhà cung cấp…">
<select id="stockScope" class="ws-select" aria-label="Lọc tồn kho"><option value="">Tất cả</option><option value="low">Dưới ngưỡng</option><option value="out">Hết hàng bán</option><option value="near">Sắp hết hạn</option><option value="expired">Đã hết hạn</option><option value="held">Đang cách ly</option></select>
<button class="ws-small-button" id="filteredExport">Xuất kết quả</button><button class="ws-small-button" id="orderFile">CSV cần nhập · toàn kho</button></div><div id="inventoryTable">${inventoryHtml()}</div></section><div class="ws-banner">Dược sĩ phải xác minh mã thuốc, hoạt chất, hàm lượng, số lô và hạn dùng từ nguồn đáng tin cậy trước khi lưu. OCR hoặc barcode không thay thế bước kiểm duyệt.</div>`);$('#stockScope').onchange=()=>{$('#inventoryTable').innerHTML=inventoryHtml();bindDetails()};
$('#filteredExport').onclick=downloadProducts;$('#orderFile').onclick=exportRestock;
$('#inventorySearch').value=S.search;$('#inventorySearch').oninput=e=>{S.search=e.target.value;$('#inventoryTable').innerHTML=inventoryHtml();bindDetails()};$('#productOpen').onclick=()=>newProductModal();$('#stockOpen').onclick=importModal;$('#ocrOpen').onclick=ocrModal;$('#barcodeOpen').onclick=scannerModal;bindDetails();}
function bindDetails(){$$('[data-detail]').forEach(b=>b.onclick=()=>productDetail(Number(b.dataset.detail)))}
function newProductModal(product = {}){
  showModal(product.id ? 'Chỉnh sửa thông tin thuốc' : 'Thêm thuốc vào danh mục',`<p>Nhập thông tin bao bì và danh mục đã được dược sĩ xác nhận.</p><form id="productForm"><label for="productLabel">Tên thuốc và hàm lượng *</label><textarea class="ws-textarea" id="productLabel" rows="3" required placeholder="Dòng đầu: tên thuốc. Các dòng tiếp: hàm lượng."></textarea><label>Mã sản phẩm<input class="ws-input" name="sku" maxlength="65"></label><label>Liều dùng khuyến nghị theo tài liệu sản phẩm<textarea class="ws-textarea" name="dosage" maxlength="4000"></textarea></label><label>Tác dụng phụ theo tài liệu sản phẩm<textarea class="ws-textarea" name="side_effects" maxlength="4000"></textarea></label><div class="ws-form-columns"><div><label>Hoạt chất</label><input class="ws-input" name="active"></div><div><label>Dạng bào chế</label><input class="ws-input" name="form" placeholder="Viên, dung dịch..."></div><div><label>Đơn vị</label><input class="ws-input" name="unit" value="hộp"></div><div><label>Mã vạch</label><input class="ws-input" name="barcode" placeholder="Mã trên bao bì"></div><div><label>Giá bán (VND)</label><input class="ws-input" name="price" type="text" inputmode="numeric" data-vnd value="0" required></div><div><label>Ngưỡng cảnh báo tồn</label><input class="ws-input" name="reorder_point" type="number" min="0" value="20"></div><div><label>Phân loại</label><select class="ws-select" name="requires_rx"><option value="false">Không kê đơn</option><option value="true">Thuốc kê đơn (Rx)</option></select></div></div><div class="modal-actions"><button type="button" class="ws-btn soft" id="cancelForm">Hủy</button><button class="ws-btn">Lưu sản phẩm</button></div></form>`,()=>{$('#cancelForm').onclick=closeModal;const form=$('#productForm');
$('#productLabel').value=[product.name,product.strength].filter(Boolean).join('\n');
for(const field of form.elements){
  if(field.name && product[field.name]!=null)field.value=field.name==='requires_rx'?String(Boolean(product.requires_rx)):product[field.name];
}
form.onsubmit=async ev=>{ev.preventDefault();const data=Object.fromEntries(new FormData(ev.target));const [name,...strength]=$('#productLabel').value.split('\n');data.name=name.trim();data.strength=strength.join('\n').trim();if(product.id)data.id=product.id;data.requires_rx=data.requires_rx==='true';data.price=parseCash(data.price);data.reorder_point=Number(data.reorder_point);await runSave(product.id?'/api/products/edit':'/api/products',data,()=>inventory())}})}
function importModal(init={}){if(!S.products.length)return notify('Vui lòng thêm sản phẩm trước khi nhập kho.',true);showModal('Nhập lô thuốc',`<p>Ghi nhận nguồn cung và hạn dùng. Cùng số lô phải có cùng ngày hết hạn.</p><form id="stockForm"><label>Sản phẩm</label><select class="ws-select" name="product_id" id="stockProduct" required>${init.ocr?'<option value="">Chọn đúng sản phẩm</option>':''}${productOptions(init.product_id)}</select><div class="ws-form-columns"><div><label>Số lô *</label><input class="ws-input" name="lot" value="${esc(init.lot||'')}" required maxlength="70" placeholder="LOT-2027-01"></div><div><label>Hạn sử dụng *</label><input class="ws-input" name="expires" type="date" value="${esc(init.expires||'')}" required></div><div><label>Số gói nhập *</label><input class="ws-input" name="qty" type="number" value="${init.ocr?'':init.qty||10}" min="1" required></div><div><label>Giá nhập / gói (₫)</label><input class="ws-input" name="cost" type="text" inputmode="numeric" data-vnd value="0"></div></div><label for="packSize">Số đơn vị bán trong mỗi gói (nhập lẻ để 1)</label>
<input class="ws-input" id="packSize" name="pack_size" type="number" min="1" max="100000" value="1" required>
<p id="packSummary" aria-live="polite"></p><label>Nhà cung cấp</label><input class="ws-input" name="supplier" value="${esc(init.supplier||'')}" placeholder="Tên nhà phân phối"><div class="ws-banner warn">Không tự động nhập từ OCR. Bạn phải xác nhận thông tin trên nhãn và hóa đơn trước khi lưu.</div><div class="modal-actions"><button type="button" class="ws-btn soft" id="cancelForm">Hủy</button><button class="ws-btn">Xác nhận nhập lô</button></div></form>`,()=>{$('#cancelForm').onclick=closeModal;const stockForm=$('#stockForm');
const selected=()=>S.products.find(p=>p.id===Number($('#stockProduct').value));
function previewPack(){
 const product=selected(),qty=Number(stockForm.elements.qty.value),size=Number($('#packSize').value);
 const price=parseCash(stockForm.elements.cost.value);
 $('#packSummary').textContent=product&&size>0&&qty>0?
   'Nhập '+qty*size+' '+product.unit+' · '+(price?'Tổng '+money(qty*price)+' · khoảng '+money(Math.round(price/size))+'/'+product.unit:'Chưa có giá nhập'):'Chọn sản phẩm và nhập quy cách.';
}
stockForm.oninput=previewPack;
$('#stockProduct').onchange=()=>{$('#packSize').value=1;stockForm.elements.cost.value='0';previewPack()};
previewPack();
stockForm.onsubmit=async ev=>{ev.preventDefault();const data=Object.fromEntries(new FormData(ev.target));data.expected_unit=selected().unit;data.cost=parseCash(data.cost)??0;for(const key of ['product_id','qty'])data[key]=Number(data[key]);await runSave('/api/stock/import',data,()=>inventory())}})}
function productDetail(id){const p=S.products.find(x=>x.id===id);if(!p)return;showModal('Chi tiết sản phẩm',`<div><b style="font-size:16px">${esc(p.name)} ${esc(p.strength)}</b><p>${esc(p.active)} · ${esc(p.form)} · ${p.requires_rx?'Rx: Kê đơn':'Không kê đơn'} · ${money(p.price)}</p><div class="ws-banner">Tổng tồn: <b>${p.stock} ${esc(p.unit)}</b>. Có thể bán: <b>${p.sellable} ${esc(p.unit)}</b>. Mã vạch: ${esc(p.barcode||'Chưa lưu')}</div></div><p>Mã sản phẩm: ${esc(p.sku||"Chưa nhập")}</p><p style="white-space:pre-line"><b>Liều dùng khuyến nghị</b><br>${esc(p.dosage||"Chưa nhập")}</p><p style="white-space:pre-line"><b>Tác dụng phụ</b><br>${esc(p.side_effects||"Chưa nhập")}</p>${isAdmin()?'<button class="ws-btn soft" id="editProduct">Chỉnh sửa thông tin thuốc</button>':''}<h3 class="ws-section-title">Các lô thuốc</h3><div class="ws-batch-list">${p.batches.map(b=>`<div class="ws-batch"><div><b>${esc(b.lot)} ${badge(b.status)}</b><small>HSD ${dateText(b.expires)} · ${esc(b.supplier||'Chưa có NCC')} · ${b.qty} ${esc(p.unit)}</small></div>${isAdmin()?`<div class="ws-action-row"><button class="ws-small-button" data-adjust="${b.id}">± Kiểm kê</button><button class="ws-small-button ${b.status==='active'?'red':''}" data-hold="${b.id}" data-held="${b.status==='quarantine'}">${b.status==='active'?'Cách ly':'Bỏ cách ly'}</button></div>`:''}</div>`).join('')||zeroState('Chưa nhập lô','Thêm lô từ chức năng nhập kho.')}</div><div class="modal-actions"><button class="ws-btn soft" id="detailClose">Đóng</button><button class="ws-btn" id="detailImport">＋ Nhập thêm lô</button></div>`,()=>{if($('#editProduct'))$('#editProduct').onclick=()=>newProductModal(p);$('#detailClose').onclick=closeModal;$('#detailImport').onclick=()=>importModal({product_id:p.id});$$('[data-adjust]').forEach(b=>b.onclick=()=>adjustModal(Number(b.dataset.adjust)));$$('[data-hold]').forEach(b=>b.onclick=()=>holdModal(Number(b.dataset.hold),b.dataset.held!=='true'))})}
function adjustModal(batchId){showModal('Kiểm kê và điều chỉnh',`<p>Điều chỉnh lượng tồn có nhật ký và yêu cầu quyền quản trị viên.</p><form id="adjustForm"><label>Chênh lệch (dương: cộng, âm: trừ)</label><input class="ws-input" type="number" name="delta" value="-1" required><label>Lý do điều chỉnh *</label><textarea class="ws-textarea" name="reason" required minlength="5" placeholder="Kiểm kê thực tế, hư hỏng, thiếu hụt...">Kiểm kê và đối soát thực tế</textarea><div class="modal-actions"><button class="ws-btn soft" type="button" id="cancelForm">Hủy</button><button class="ws-btn">Lưu kiểm kê</button></div></form>`,()=>{$('#cancelForm').onclick=closeModal;$('#adjustForm').onsubmit=ev=>{ev.preventDefault();const d=Object.fromEntries(new FormData(ev.target));runSave('/api/stock/adjust',{batch_id:batchId,delta:Number(d.delta),reason:d.reason},()=>inventory())}})}
function holdModal(batchId,hold){showModal(hold?'Cách ly lô thuốc':'Bỏ cách ly',`<p>Hệ thống ${hold?'sẽ chặn xuất bán lô này':'cho phép bán lại nếu không có cảnh báo thu hồi'}.</p><form id="holdForm"><label>Lý do thao tác</label><textarea class="ws-textarea" name="reason" required minlength="4" placeholder="Lý do cách ly/giải tỏa"></textarea><div class="modal-actions"><button class="ws-btn soft" type="button" id="cancelForm">Hủy</button><button class="ws-btn ${hold?'danger':''}">${hold?'Xác nhận cách ly':'Xác nhận giải tỏa'}</button></div></form>`,()=>{$('#cancelForm').onclick=closeModal;$('#holdForm').onsubmit=ev=>{ev.preventDefault();runSave('/api/stock/hold',{batch_id:batchId,hold,reason:new FormData(ev.target).get('reason')},()=>inventory())}})}
async function runSave(url,data,after){const btn=$('.ws-modal button[type=submit]')||$('.ws-modal form button:last-child');if(btn)btn.disabled=true;try{const res=await api(url,'POST',data);closeModal();notify(res.matched===0?'Đã lưu cảnh báo nhưng chưa tìm thấy lô trùng mã.':'Đã lưu thành công.',res.matched===0);await after()}catch(err){notify(err.message,true)}finally{if(btn&&document.contains(btn))btn.disabled=false}}
async function prepareLabel(file){
  if(!file || !['image/jpeg','image/png','image/webp'].includes(file.type))throw Error('Chọn ảnh JPEG, PNG hoặc WebP.');
  if(file.size>24*1024*1024)throw Error('Ảnh vượt 24 MB. Hãy cắt sát nhãn trước khi chọn.');
  const image=new Image(),url=URL.createObjectURL(file);
  try{
    image.src=url;
    await image.decode().catch(()=>{throw Error('Ảnh bị lỗi hoặc trình duyệt không hỗ trợ định dạng này.')});
    const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
    let scale=Math.min(1,2400/Math.max(image.naturalWidth,image.naturalHeight));
    for(let pass=0;pass<4;pass++){
      canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));
      canvas.height=Math.max(1,Math.round(image.naturalHeight*scale));
      ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);
      ctx.drawImage(image,0,0,canvas.width,canvas.height);
      const data=canvas.toDataURL('image/jpeg',pass===0?.94:.85);
      if(data.startsWith('data:image/jpeg;') && data.length<4*1024*1024)return data;
      scale*=.75;
    }
    throw Error('Không thể thu nhỏ ảnh. Hãy cắt sát phần nhãn.');
  }finally{URL.revokeObjectURL(url)}
}
let labelQueue=[];
function ocrModal(){
  showModal('Đọc nhãn thuốc từ ảnh',`
    <p id="ocrStatus" role="status">Đang kiểm tra máy chủ OCR…</p>
    <label for="ocrFile">Tối đa 6 ảnh JPEG, PNG, WebP · mỗi ảnh một nhãn, tối đa 24 MB, tự thu nhỏ trước khi gửi</label>
    <input class="ws-input" id="ocrFile" multiple type="file" accept="image/png,image/jpeg,image/webp">
    <select class="ws-select" aria-label="Kết quả từng ảnh" id="labels" hidden></select>
    <button class="ws-small-button" id="clearLabels" hidden>Xóa danh sách ảnh</button>
    <img id="ocrPreview" hidden alt="Nhãn gốc để đối chiếu" style="width:100%;max-height:220px;object-fit:contain">
    <div class="modal-actions"><button class="ws-btn" id="ocrRun" disabled>Nhận diện văn bản</button></div>
    <div id="ocrResult" class="ws-ocr-box" role="status">Chọn ảnh rõ chữ, mỗi lần một nhãn.</div>
    <div class="ws-banner warn">Đối chiếu với nhãn gốc. Nếu có nhiều kết quả hoặc thiếu ngày, hãy nhập thủ công.</div>
    <div class="modal-actions"><button class="ws-btn soft" id="ocrToProduct" disabled>Tạo thuốc từ nhãn</button>
    <button class="ws-btn" id="ocrToStock" disabled>Chuyển sang phiếu nhập →</button></div>`,async()=>{
    const file=$('#ocrFile'),run=$('#ocrRun'),product=$('#ocrToProduct'),stock=$('#ocrToStock'),
          result=$('#ocrResult'),preview=$('#ocrPreview'),status=$('#ocrStatus');
    let extracted=null,ready=false,version=0;
    const list=$('#labels'),clear=$('#clearLabels');
    function display(){
      const entry=labelQueue[list.selectedIndex];
      extracted=entry?.data;
      product.disabled=!extracted;stock.disabled=!extracted||!S.products.length;
      preview.hidden=!entry?.src;
      if(entry?.src)preview.src=entry.src;
      else preview.removeAttribute('src');
      result.textContent=extracted?[
        'Số lô: '+(extracted.lot_candidates.join(', ')||'Cần nhập tay'),
        'Hạn dùng: '+(extracted.date_candidates.join(', ')||'Cần nhập tay'),extracted.text
      ].join('\n'):entry?.error||'Chọn ảnh để nhận diện.';
    }
    function rebuild(){
      list.replaceChildren(...labelQueue.map((x,i)=>new Option((i+1)+'. '+x.name+(x.error?' · Lỗi':''),i)));
      list.hidden=clear.hidden=!labelQueue.length;
      display();
    }
    list.onchange=display;
    rebuild();
    clear.onclick=()=>{labelQueue=[];file.value='';run.disabled=true;rebuild()};
    file.onchange=()=>{
      ++version;
      run.disabled=!ready||!file.files.length||file.files.length>6;
      if(file.files.length>6){file.value='';return notify('Mỗi lần chọn tối đa 6 ảnh.',true)}
      if(file.files.length){
        labelQueue=[];rebuild();
        result.textContent='Đã chọn '+file.files.length+' ảnh. Bấm nhận diện để đọc lần lượt.';
      }
    };
    run.onclick=async()=>{
      const request=++version;
      const files=Array.from(file.files);
      labelQueue=[];rebuild();
      file.disabled=run.disabled=true;
      for(const [i,f] of files.entries()){
        if(!run.isConnected)return;
        result.textContent='Đang đọc ảnh '+(i+1)+' / '+files.length;
        const entry={name:f.name};
        try{
          entry.src=await prepareLabel(f);
          if(request!==version||!run.isConnected)return;
          const data=await api('/api/ocr','POST',{image_data:entry.src});
          if(!data.text?.trim())throw Error('Không đọc được chữ. Vui lòng chụp lại.');
          entry.data=data;
        }catch(e){entry.error=e.message}
        if(request!==version||!run.isConnected)return;
        labelQueue.push(entry);
      }
      file.disabled=run.disabled=false;
      rebuild();
    };
    product.onclick=()=>newProductModal({name:extracted.text.trim().split(/\r?\n/)[0].slice(0,120),barcode:extracted.text.match(/\b\d{8}(?:\d{4,6})?\b/)?.[0]||''});
    stock.onclick=()=>{
      const {lot_candidates:lots,date_candidates:dates}=extracted;
      importModal({ocr:true,lot:lots.length===1?lots[0]:'',expires:dates.length===1?dates[0]:''});
    };
    try{
      const info=await api('/api/ocr/status');
      status.textContent=info.message;ready=info.ready;run.disabled=!ready||!file.files.length;
    }catch(e){status.textContent=e.message}
  });
}
function scannerModal(){
 showModal('Tra cứu mã vạch',`<p>Dùng máy quét USB, nhập trực tiếp hoặc bật camera nếu trình duyệt hỗ trợ BarcodeDetector.</p><input class="ws-input" id="barcodeInput" placeholder="Nhập mã EAN / SKU" autocomplete="off"><div class="modal-actions" style="justify-content:space-between"><button class="ws-btn soft" id="scanCamera" type="button">▣ Mở camera</button><button class="ws-btn" id="barcodeFind" type="button">Tra cứu mã</button></div><video id="barcodeVideo" autoplay playsinline muted style="width:100%;max-height:240px;border-radius:9px;display:none;background:#123b30;margin-top:15px"></video><p id="scannerStatus" role="status">Bạn có thể nhập hoặc quét bằng thiết bị ngoài.</p>`,()=>{
  let stream=null,ended=false,frame=0,detecting=false;
  const video=$('#barcodeVideo'),input=$('#barcodeInput'),status=$('#scannerStatus'),camera=$('#scanCamera');
  const stop=()=>{ended=true;if(frame)cancelAnimationFrame(frame);if(stream)stream.getTracks().forEach(t=>t.stop());stream=null;video.srcObject=null;window._scannerStop=null};
  window._scannerStop=stop;
  const find=()=>{
   const code=input.value.trim();if(!code)return notify('Vui lòng nhập mã sản phẩm.',true);
   const matches=S.products.filter(p=>String(p.barcode||'').trim()===code||String(p.sku||'').trim().toLowerCase()===code.toLowerCase());
   if(matches.length>1)return notify('Mã trùng nhiều sản phẩm. Hãy kiểm tra danh mục.',true);
   const p=matches[0];
   if(p){
    stop();closeModal();
    if(S.page==='sales'){if(p.sellable>(S.cart.get(p.id)||0)){modifyCart(p.id,1);notify('Đã thêm '+p.name+' vào giỏ hàng.')}else notify('Thuốc đã hết hàng đủ điều kiện bán.',true)}
    else productDetail(p.id);
   }else if(S.page==='inventory'){stop();newProductModal({barcode:code})}
   else notify('Không tìm thấy sản phẩm trong danh mục. Hãy thêm thuốc vào kho trước.',true);
  };
  $('#barcodeFind').onclick=find;input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();find()}};
  camera.onclick=async()=>{
   if(!('BarcodeDetector'in window)||!navigator.mediaDevices?.getUserMedia){status.textContent='Camera quét không khả dụng. Vui lòng dùng máy quét USB hoặc nhập tay.';return}
   camera.disabled=true;ended=false;
   try{
    const detector=new BarcodeDetector({formats:['ean_13','ean_8','code_128','qr_code']});
    stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}}});
    if(!video.isConnected||ended){stop();return}
    video.style.display='block';video.srcObject=stream;
    await video.play();
    if(!video.isConnected||ended){stop();return}
    status.textContent='Đưa mã vạch vào giữa khung hình, giữ máy ổn định.';
    const scan=async()=>{
     if(ended||!video.isConnected)return;
     if(!detecting&&video.readyState>=HTMLMediaElement.HAVE_CURRENT_DATA){
      detecting=true;
      try{const codes=await detector.detect(video);if(ended)return;if(codes.length&&codes[0].rawValue){input.value=codes[0].rawValue;stop();find();return}}catch{/* camera may not have a usable frame yet */}
      finally{detecting=false}
     }
     if(!ended)frame=requestAnimationFrame(scan);
    };
    frame=requestAnimationFrame(scan);
   }catch(e){stop();status.textContent='Không thể mở camera: '+(e.message||'Kiểm tra quyền truy cập và HTTPS.')}
   finally{if(camera.isConnected)camera.disabled=false}
  };
  input.focus();
 });
}
// Only in memory. Revisiting a cart always requires a fresh verification.
const carts=[S.cart,new Map(),new Map()],cartForms=[{},{},{}];
let cartIndex=0;
function rememberCart(){
  if(!$('#payMethod')||!S.cart.size)return;
  cartForms[cartIndex]=Object.fromEntries(['payMethod','cashGiven','saleCustomer','customerPhone','rxCode'].map(id=>[id,$('#'+id).value]));
}
function restoreCart(){
  for(const [id,value] of Object.entries(cartForms[cartIndex]))$('#'+id).value=value;
  $('#payMethod').onchange();
  $('#cashGiven').dispatchEvent(new Event('input'));
}
async function salesPage(){const viewVersion=S.renderVersion;const [info]=await Promise.all([api('/api/operations'),refreshProducts(),refreshCustomers()]);
if(viewVersion!==S.renderVersion)return;
S.offer=info.campaign;S.bank=info.qr;S.shift=info.shift;
salesRender();restoreCart()}
function salesRender(){const products=S.products;const orderItems=[...S.cart.entries()].map(([id,qty])=>({p:S.products.find(p=>p.id===id),qty})).filter(x=>x.p);pageMount(`${buttons('Bán thuốc tại quầy','Ghi nhận giao dịch, đối chiếu tồn kho và xác nhận trách nhiệm chuyên môn.',`<button class="ws-btn soft" id="scanSale">▦ Tra cứu barcode</button>`)}<div class="cart-tabs"><button class="ws-small-button" id="manageShift">${S.shift?.id?'Ca #'+S.shift.id:'Mở ca bán hàng'}</button>
${S.offer?.percent?'<span class="pill green">Giảm '+S.offer.percent+'% hàng không kê đơn · Đã trừ vào giá</span>':''}</div><div class="cart-tabs"  role="group" aria-label="Giỏ bán hàng">${carts.map((cart,i)=>`<button class="ws-btn ${i===cartIndex?'':'soft'}" aria-pressed="${i===cartIndex}" data-cart="${i}">Giỏ ${i+1} · ${cart.size}</button>`).join('')}<small>Giỏ tạm sẽ mất khi tải lại trang. Không giữ chỗ trong kho.</small></div><div class="ws-sale-grid"><section><div class="ws-filterbar"><input id="saleSearch" class="ws-input" type="search" autocomplete="off" aria-label="Tìm kiếm thuốc để bán" placeholder="Tìm theo tên thuốc, hoạt chất, mã vạch..."></div><div class="pv-sale-result" id="saleResultInfo" role="status" aria-live="polite"></div><div class="ws-product-grid">${products.map(p=>`<article class="ws-card sale-product" data-search="${esc(normalizeSearch(p.name+" "+p.active+" "+p.strength+" "+p.barcode+" "+p.sku))}"><div style="display:flex;justify-content:space-between;gap:8px"><b style="white-space:pre-line">${esc(p.name)}
${esc(p.strength)}</b>${p.requires_rx?'<span class="pill orange">Rx</span>':''}</div><small>${esc(p.active)} · Có thể bán: ${p.sellable} ${esc(p.unit)}</small><div style="display:flex;justify-content:space-between;align-items:center"><b>${money(p.sale_price)}</b><button class="ws-btn" data-add="${p.id}" ${!p.sellable?'disabled':''}>＋ Thêm</button></div></article>`).join('')||zeroState('Chưa có thuốc','Thêm sản phẩm trong Quản lý kho để bắt đầu bán hàng.')}</div><div id="saleNoResults" class="pv-sale-no-results" hidden>Không có sản phẩm phù hợp. Thử tìm bằng tên thuốc, hoạt chất hoặc mã vạch.</div></section><aside class="ws-card sale-cart"><h2 class="ws-section-title">Đơn bán mới <span class="pill green">Tại quầy</span></h2><label style="display:block;font-size:10px;margin:10px 0">Khách hàng (không bắt buộc)</label><select class="ws-select" id="saleCustomer" style="width:100%"><option value="">Khách lẻ</option>${S.customers.map(c=>`<option value="${c.id}">${esc(c.name)} · ${esc(c.phone||"Chưa có SĐT")}${c.purchases>=2?" · Khách thường xuyên":""}</option>`).join('')}</select><label>Số điện thoại khách<input class="ws-input" id="customerPhone" type="tel" placeholder="Nhập để tìm hồ sơ"></label><button type="button" class="ws-small-button" id="lookupPhone">Tìm khách</button><button type="button" class="ws-small-button" id="saleNewCustomer">Thêm khách theo số điện thoại</button><div id="cartLines">${orderItems.map(({p,qty})=>`<div class="cart-line"><div><b>${esc(p.name)}</b><small>${money(p.sale_price)} × ${qty}</small></div><div class="cart-qty"><button type="button" aria-label="Giảm ${esc(p.name)}" data-dec="${p.id}">−</button><b>${qty}</b><button type="button" aria-label="Tăng ${esc(p.name)}" data-add="${p.id}">＋</button></div></div>`).join('')||zeroState('Chưa có sản phẩm','Thêm thuốc ở danh sách bên trái.')}</div><div class="cart-total"><span>Tổng tiền</span><span>${money(orderItems.reduce((sum,x)=>sum+x.qty*x.p.sale_price,0))}</span></div><label for="payMethod">Thanh toán</label><select class="ws-select" id="payMethod"><option value="cash">Tiền mặt</option><option value="transfer">Chuyển khoản</option><option value="card">Thẻ</option>${S.bank?'<option value="qr">VietQR tự đối soát</option>':''}</select><div id="qrPanel" hidden></div>
<small id="manualPay" hidden>Chỉ lưu đơn khi đã xác nhận nhận tiền. Hệ thống không tự đối soát.</small><div class="pv-cash"><label for="cashGiven">Khách đưa (₫, tùy chọn)</label>
<div class="pv-pair"><input type="text" inputmode="numeric" class="ws-input" id="cashGiven" placeholder="Nhập tiền mặt"><button type="button" class="ws-small-button" id="cashExact">Đủ tiền</button></div>
<output id="cashChange" aria-live="polite"></output></div>
<div class="ws-banner warn">Thuốc kê đơn yêu cầu dược sĩ xác nhận có đơn hợp lệ và nhập mã đơn. Demo chưa tự xác thực đơn điện tử qua Bộ Y tế.</div><label class="ws-check"><input type="checkbox" id="saleVerified"> Tôi là người phụ trách và đã kiểm tra tình trạng thuốc, đơn kê và tư vấn phù hợp.</label><label class="ws-check"><input type="checkbox" id="rxVerified"> Đã kiểm tra đơn thuốc kê đơn hợp lệ (nếu có thuốc Rx).</label><label style="display:block;font-size:10px;margin:16px 0 7px">Mã đơn điện tử (bắt buộc nếu có thuốc Rx)</label><input class="ws-input" id="rxCode" placeholder="Mã đơn đã xác minh bên ngoài"><button class="ws-btn" style="width:100%;justify-content:center;margin-top:19px" id="checkoutButton" ${orderItems.length?'':'disabled'}>Hoàn tất đơn bán ↗</button></aside></div>`);const total=orderItems.reduce((total,x)=>total+x.qty*x.p.sale_price,0);
bindCash(total);
$('#manageShift').onclick=()=>changePage('operations');
$$('[data-cart]').forEach(b=>b.onclick=()=>{
 const index=Number(b.dataset.cart);
 if(S.checkoutPending||index===cartIndex)return;
 rememberCart();
 cartForms[cartIndex].request=S.checkoutRequest;
 cartIndex=index;S.cart=carts[index];S.search='';
 S.checkoutRequest=cartForms[index].request;
 delete cartForms[index].request;
 salesRender();restoreCart();
});
$('#payMethod').onchange=()=>{
 const cash=$('#payMethod').value==='cash';
 $('.pv-cash').hidden=!cash;$('#manualPay').hidden=cash||$('#payMethod').value==='qr';qrControls(total);
};
if(orderItems.length){
  const jump=document.createElement('button');
  jump.className='ws-btn pv-cart-jump';jump.textContent='Xem giỏ · '+money(total);
  const cart=$('.sale-cart');
  cart.before(jump);
  jump.onclick=()=>{cart.scrollIntoView();jump.hidden=true};
  if('IntersectionObserver' in window){
  const observer=new IntersectionObserver(()=>{
    if(!cart.isConnected){observer.disconnect();return}
    jump.hidden=cart.getBoundingClientRect().top<=innerHeight-100;
  },{rootMargin:'0px 0px -100px 0px'});
  observer.observe(cart);
  }
}
$('#saleSearch').onkeydown=e=>{
  if(e.key!=='Enter')return;
  const key=e.target.value.trim();
  const matches=products.filter(p=>key&&(p.sku===key||p.barcode===key));
  if(matches.length!==1)return notify('Cần một mã sản phẩm hoặc mã vạch chính xác.',true);
  if(matches[0].sellable<=(S.cart.get(matches[0].id)||0))return notify('Không đủ tồn để bán.',true);
  S.search=e.target.value='';modifyCart(matches[0].id,1);$('#saleSearch').focus();
};
$('#saleSearch').value=S.search;$('#saleSearch').oninput=e=>{S.search=e.target.value;filterSaleProducts()};$$('[data-add]').forEach(b=>b.onclick=()=>modifyCart(Number(b.dataset.add),1));$$('[data-dec]').forEach(b=>b.onclick=()=>modifyCart(Number(b.dataset.dec),-1));$('#lookupPhone').onclick=()=>{
 const phone=phoneKey($('#customerPhone').value);
 if(!phone)return notify('Nhập số điện thoại khách hàng.',true);
 const matches=S.customers.filter(c=>c.phone && phoneKey(c.phone)===phone);
 if(matches.length===1){$('#saleCustomer').value=matches[0].id;notify('Đã chọn '+matches[0].name);return}
 $('#saleCustomer').value='';
 if(matches.length>1)return notify('Có nhiều hồ sơ dùng số này. Vui lòng chọn theo tên.',true);
 newCustomerModal(true,$('#customerPhone').value)
};
$('#saleNewCustomer').onclick=()=>newCustomerModal(true);$('#scanSale').onclick=scannerModal;$('#checkoutButton').onclick=checkout;filterSaleProducts()}
function filterSaleProducts(){
  const query=normalizeSearch(S.search.trim());
  let shown=0;
  $$('.sale-product').forEach(card=>{
    const matches=card.dataset.search.includes(query);
    card.hidden=!matches;
    if(matches)shown++;
  });
  const status=$('#saleResultInfo');
  if(status)status.textContent='Hiển thị '+shown+' / '+S.products.length+' sản phẩm';
  const empty=$('#saleNoResults');
  if(empty)empty.hidden=shown>0||!S.products.length;
}
function modifyCart(pid,delta){if(S.checkoutPending)return;const p=S.products.find(x=>x.id===pid);if(!p)return;const next=Math.max(0,(S.cart.get(pid)||0)+delta);if(delta>0&&next>p.sellable)return notify('Số lượng vượt tồn kho có thể bán.',true);if(next)S.cart.set(pid,next);else S.cart.delete(pid);if(!S.cart.size)cartForms[cartIndex]={};const selected=$('#saleCustomer')?.value||'';const rxCode=$('#rxCode')?.value||'';const customerPhone=$('#customerPhone')?.value||'';const search=$('#saleSearch')?.value||'';const tender=$('#cashGiven').value,method=$('#payMethod').value;
S.checkoutRequest=null;salesRender();
if(S.cart.size){
 $('#payMethod').value=method;$('#payMethod').onchange();
 $('#cashGiven').value=tender;$('#cashGiven').dispatchEvent(new Event('input'));
}
if(S.cart.size){$('#saleCustomer').value=selected;$('#rxCode').value=rxCode;$('#customerPhone').value=customerPhone;}$('#saleSearch').value=search;S.search=search;filterSaleProducts();}
async function checkout(){
 if(S.checkoutPending||!S.cart.size)return;
 const checkoutBtn=$('#checkoutButton');if(!checkoutBtn||checkoutBtn.disabled)return;
 const items=[...S.cart.entries()].map(([product_id,qty])=>({product_id,qty,expected_price:S.products.find(p=>p.id===product_id).sale_price}));
 const payment=$('#payMethod').value,cash=payment==='cash'?parseCash($('#cashGiven').value):null;
 if(Number.isNaN(cash) || (cash!==null && cash<items.reduce((n,x)=>n+x.qty*x.expected_price,0)))return notify('Kiểm tra lại số tiền khách đưa.',true);
 const data={items,payment,cash,customer_id:$('#saleCustomer').value||null,pharmacist_verified:$('#saleVerified').checked,rx_verified:$('#rxVerified').checked,prescription_code:$('#rxCode').value.trim()};
 if(!data.pharmacist_verified)return notify('Cần xác nhận kiểm tra đơn bán.',true);
 if(payment==='qr'){
   data.qr=qrCarts[cartIndex]?.code;
   if(!data.qr)return notify('Tạo mã VietQR trước khi hoàn tất.',true);
 }
 const signature=JSON.stringify(data);
 if(!S.checkoutRequest||S.checkoutRequest.signature!==signature)S.checkoutRequest={signature,key:globalThis.crypto?.randomUUID?.()||('sale_'+Date.now()+'_'+Math.random().toString(36).slice(2))};
 data.request_id=S.checkoutRequest.key;
 S.checkoutPending=true;if(checkoutBtn){checkoutBtn.disabled=true;checkoutBtn.textContent='Đang lưu đơn bán…'}
 try{
  const result=await api('/api/sales','POST',data);
  S.checkoutRequest=null;S.cart.clear();qrCarts[cartIndex]=null;cartForms[cartIndex]={};
  notify(`Đã lưu đơn bán #${result.id} · ${money(result.total)}`);
  if(S.page==='sales'){
    try{await salesPage();if(S.page==='sales')await openReceipt(result.id)}
    catch{notify('Đơn đã lưu. Mở Lịch sử bán hàng để in lại phiếu.')}
  }
 }catch(e){
  // Preserve the request key on network uncertainty; a retry will not double-charge inventory.
  if(e.message.startsWith('Giá bán đã thay đổi')&&S.page==='sales'){
    S.checkoutRequest=null;
    await salesPage().catch(loadError);
  }
  notify(e.message,true);
 }finally{S.checkoutPending=false;if(checkoutBtn?.isConnected){checkoutBtn.disabled=false;checkoutBtn.textContent='Hoàn tất đơn bán ↗'}}
}
function copilotReply(d){
  const lines=[];
  if(d.notice)lines.push('AI tạm thời chưa khả dụng. Đang dùng kết quả tìm kiếm tại nhà thuốc.');
  if(d.answer)lines.push(d.answer);
  for(const p of d.matches){
    lines.push([p.name,p.strength,p.active].filter(Boolean).join(' · ')+(p.requires_rx?' · Rx':'')+
      '\nCó thể bán: '+p.sellable+' '+p.unit+' · '+money(p.price)+'/'+p.unit+
      p.lots.map(b=>'\n• '+b.lot+' · '+b.qty+' '+p.unit+' · HSD '+dateText(b.expires)+
        (b.expired?' · hết hạn':'')+(b.status==='quarantine'?' · cách ly':'')).join(''));
  }
  for(const [i,x] of d.sources.entries())lines.push('['+(i+1)+'] '+x.title+' · trang '+x.page+'\n'+x.excerpt);
  if(!d.matches.length&&!d.sources.length&&!d.answer)lines.push('Không thấy kết quả. Hãy thử tên thuốc, mã vạch hoặc từ khóa trong tài liệu.');
  if(d.message)lines.push(d.message);
  return lines.join('\n\n');
}

async function copilotPage(){
  const version=S.renderVersion;
  const info=await api('/api/copilot/status').catch(()=>({configured:false}));
  if(S.renderVersion!==version)return;
  pageMount(`${buttons('Trợ lý dược sĩ','Tìm thuốc, đối chiếu tồn kho và tra cứu tài liệu.',
    '<button class="ws-btn soft" id="clearChat">Xóa hội thoại</button>')}
  <div class="ws-copilot-layout"><section class="ws-card ws-panel copilot-chat">
    <div class="ws-card-top"><h2 class="ws-section-title">✳ Copilot</h2>
</div>
    <div class="copilot-msgs" id="chatMessages" role="log" aria-live="polite"></div>
    <form id="copilotForm" class="copilot-compose"><input class="ws-input" id="copilotText" aria-label="Câu hỏi" autocomplete="off" maxlength="300" required>
    <button class="ws-btn" id="askCopilot">Gửi ↗</button></form>
  </section><aside class="ws-card ws-panel">
    <h2 class="ws-section-title">Thử hỏi</h2><div class="pv-presets" id="askExamples"></div>
    <div class="ws-banner warn">${info.configured?'Câu hỏi được gửi đến dịch vụ AI bên ngoài. ':''}Không nhập thông tin bệnh nhân hoặc dữ liệu nhạy cảm. Copilot không tư vấn điều trị.</div>
  </aside></div>`);
  const input=$('#copilotText'),log=$('#chatMessages'),clear=$('#clearChat');
  const render=()=>{
    if(!log.isConnected)return;
    log.innerHTML=S.messages.length?S.messages.map(m=>`<div style="white-space:pre-wrap;overflow-wrap:anywhere" class="msg ${m.role==='user'?'user':'bot'}">${esc(m.text)}</div>`).join(''):
      '<div class="msg bot">Nhập tên thuốc, mã sản phẩm hoặc số lô để kiểm tra dữ liệu của nhà thuốc.</div>';
    log.scrollTop=log.scrollHeight;
    $('#askCopilot').disabled=input.disabled=clear.disabled=Boolean(S.asking);
  };
  const examples=()=>{
    const ai=info.configured;
    input.placeholder=ai?'Hỏi về kho hoặc doanh thu…':'Tên thuốc, số lô, từ khóa…';
    const choices=ai?['Paracetamol còn bao nhiêu?','Lô nào hết hạn trong 30 ngày tới?','Thuốc nào dưới ngưỡng tồn?','Doanh thu 7 ngày qua?']:['Paracetamol','PAR-0427','Lô nào hết hạn trong 30 ngày tới?','Thuốc nào dưới ngưỡng tồn?','Doanh thu 7 ngày qua?'];
    choices.push('Dự báo nhập hàng 30 ngày?');
    if(isAdmin())choices.push('Công nợ nhà cung cấp?');
    if(S.context)choices.push('Giá bán?', 'Tài liệu?');
    const box=$('#askExamples');
    box.replaceChildren();
    for(const choice of choices){
      const b=document.createElement('button');
      b.className='ws-small-button';b.textContent=choice;
      b.onclick=()=>{if(!S.asking){input.value=choice;input.focus()}};
      box.append(b);
    }
  };
  examples();render();
  clear.onclick=()=>{S.messages=[];S.context='';examples();render()};
  $('#copilotForm').onsubmit=async event=>{
    event.preventDefault();
    const question=input.value.trim();
    if(!question||S.asking)return;
    const use_ai=Boolean(info.configured);
    S.asking=true;input.value='';
    const reply={role:'bot',text:use_ai?'Đang phân tích câu hỏi…':'Đang tra cứu…'};
    S.messages.push({role:'user',text:question},reply);
    S.messages=S.messages.slice(-30);
    render();
    try{
      const result=await api('/api/copilot','POST',{question,use_ai,context:S.context||''});
      if(result.matches.length===1)S.context=result.matches[0].name;
      else if(result.matches.length>1)S.context='';
      reply.text=copilotReply(result);if(log.isConnected)examples();
    }
    catch(err){reply.text='Chưa thể tra cứu. Vui lòng thử lại.'}
    finally{
      S.asking=false;
      if(log.isConnected)render();
      else if(S.page==='copilot'&&S.refreshChat)S.refreshChat();
    }
  };
  S.refreshChat=render;
}
async function forecastPage(){const viewVersion=S.renderVersion;const d=await api('/api/forecast?days='+S.forecastDays+'&lead='+S.forecastLead);if(viewVersion!==S.renderVersion)return;pageMount(`${buttons('Phân tích & dự báo nhu cầu','Gợi ý nhập bổ sung dựa trên lịch sử bán, cần được quản lý phê duyệt.',`<span class="pill orange">DỰ BÁO THEO LỊCH SỬ</span>`)}<div class="ws-card ws-panel" style="margin-bottom:18px"><div class="ws-card-top"><h2 class="ws-section-title">Thiết lập kế hoạch nhập hàng</h2></div><div class="ws-action-row"><label style="font-size:11px">Kỳ dự báo <select id="forecastDays" class="ws-select"><option value="7">7 ngày</option><option value="14">14 ngày</option><option value="30">30 ngày</option></select></label><label style="font-size:11px">Thời gian giao hàng <select id="forecastLead" class="ws-select"><option value="3">3 ngày</option><option value="7">7 ngày</option><option value="14">14 ngày</option><option value="30">30 ngày</option></select></label><button class="ws-btn" id="forecastApply">Cập nhật dự báo</button></div><div class="ws-banner warn">${esc(d.disclaimer)}</div></div><section class="ws-card ws-table-card"><h2 class="ws-section-title">Đề xuất bổ sung tồn kho</h2><div class="ws-table-wrap"><table class="ws-table"><thead><tr><th>SẢN PHẨM</th><th>CÓ THỂ BÁN</th><th>ĐÃ BÁN / 30 NGÀY</th><th>NHU CẦU DỰ KIẾN</th><th>ĐỀ XUẤT NHẬP</th><th>ĐỘ TIN CẬY</th></tr></thead><tbody>${d.rows.map(p=>`<tr><td><b>${esc(p.name)}</b><div class="ws-forecast-bar"><span style="width:${Math.min(100,p.sold_30d*2)}%"></span></div></td><td>${p.stock}</td><td>${p.sold_30d}</td><td>${p.demand}<br><small>${esc(p.method)}</small></td><td><b>${p.suggested}</b></td><td><span class="pill ${p.confidence==='Tham khảo'?'green':'orange'}">${esc(p.confidence)}</span></td></tr>`).join('')||'<tr><td colspan="6">Chưa có sản phẩm.</td></tr>'}</tbody></table></div></section>`);$('#forecastDays').value=String(S.forecastDays);$('#forecastLead').value=String(S.forecastLead);$('#forecastApply').onclick=()=>{S.forecastDays=Number($('#forecastDays').value);S.forecastLead=Number($('#forecastLead').value);forecastPage().catch(loadError)}}
async function alertPage(){const viewVersion=S.renderVersion;const [d,r]=await Promise.all([api('/api/dashboard'),api('/api/recalls')]);if(viewVersion!==S.renderVersion)return;pageMount(`${buttons('Rủi ro & kiểm soát chất lượng','Tự động nhận diện lô gần hạn, tồn kho thấp; cảnh báo thu hồi nhập thủ công.',isAdmin()?`<button class="ws-btn" id="newRecall">＋ Ghi nhận thu hồi</button>`:'')}<div class="ws-grid-2"><section class="ws-card ws-panel"><h2 class="ws-section-title">Cảnh báo đang hoạt động · ${d.alerts.length}</h2>${d.alerts.map(alertMarkup).join('')||zeroState('Không có cảnh báo','Tồn kho và hạn dùng đang trong mức cho phép.')}</section><section class="ws-card ws-panel"><h2 class="ws-section-title">Thông báo thu hồi nội bộ</h2>${r.recalls.map(x=>`<div class="ws-alert-row"><span class="alert-symbol danger">!</span><div><b>${esc(x.product_name||'Tất cả sản phẩm')} · Lô ${esc(x.lot)}</b><small>${esc(x.reason)} · Nguồn: ${esc(x.source)}</small></div></div>`).join('')||zeroState('Chưa có thông báo thu hồi','Chỉ ghi nhận thông báo đã được dược sĩ xác minh.')}</section></div><div class="ws-banner warn">PharmaVision AI chưa theo dõi cơ sở dữ liệu thu hồi thuốc theo thời gian thực. Không dựa vào bảng này làm nguồn cảnh báo duy nhất. Kiểm tra thông báo chính thức từ cơ quan quản lý và nhà cung cấp.</div>`);if($('#newRecall'))$('#newRecall').onclick=recallModal}
async function recallModal(){await refreshProducts();showModal('Ghi nhận thông báo thu hồi',`<p>Nhập thông tin từ nguồn đã xác minh. Các lô trùng mã sẽ tự chuyển sang cách ly và không được xuất bán.</p><form id="recallForm"><label>Phạm vi sản phẩm</label><select name="product_id" class="ws-select"><option value="">Mọi sản phẩm có số lô trùng</option>${productOptions()}</select><label>Số lô bị thu hồi *</label><input name="lot" class="ws-input" required><label>Lý do / nội dung thông báo *</label><textarea name="reason" class="ws-textarea" minlength="5" required></textarea><label>Nguồn thông báo đã xác minh *</label><input name="source" class="ws-input" placeholder="Cơ quan, văn bản, hoặc nhà cung cấp" required><div class="modal-actions"><button type="button" class="ws-btn soft" id="cancelForm">Hủy</button><button class="ws-btn danger">Ghi nhận & cách ly lô</button></div></form>`,()=>{$('#cancelForm').onclick=closeModal;$('#recallForm').onsubmit=e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));if(d.product_id)d.product_id=Number(d.product_id);else d.product_id=null;runSave('/api/recalls',d,()=>alertPage())}})}
async function customersPage(){const viewVersion=S.renderVersion;await refreshCustomers();if(viewVersion!==S.renderVersion)return;pageMount(`${buttons('Hồ sơ khách hàng','Quản lý thông tin khách hàng với sự đồng ý và mục đích sử dụng phù hợp.',`<button class="ws-btn" id="newCustomer">＋ Thêm khách hàng</button>`)}<section class="ws-card ws-table-card"><div class="ws-card-top"><h2 class="ws-section-title">Hồ sơ khách hàng · ${S.customers.length}</h2><input type="search" id="personSearch" class="ws-input" placeholder="Tên hoặc số điện thoại" aria-label="Tìm khách hàng"><label><input type="checkbox" id="regularOnly"> Khách thường xuyên (từ 2 đơn)</label></div><div class="ws-table-wrap"><table class="ws-table"><thead><tr><th>KHÁCH HÀNG</th><th>LIÊN HỆ</th><th>ĐỒNG Ý LƯU THÔNG TIN SỨC KHỎE</th><th>NGÀY TẠO</th><th></th></tr></thead><tbody>${S.customers.map(c=>`<tr data-orders="${c.purchases}"><td><b>${esc(c.name)}</b><br><small>${c.points||0} điểm</small></td><td>${esc(c.phone||'—')}</td><td><span class="pill ${c.consent?'green':'gray'}">${c.consent?'Đã ghi nhận':'Chưa đồng ý'}</span></td><td>${dateText(c.created_at)}</td><td><button class="ws-small-button" data-customer="${c.id}">Xem hồ sơ ↗</button></td></tr>`).join('')||'<tr><td colspan="5">Chưa có khách hàng.</td></tr>'}</tbody></table></div></section><div class="ws-banner warn">Không nhập dữ liệu sức khỏe thật trên môi trường demo. Chức năng đồng ý/xóa chỉ là một phần trong quy trình bảo vệ dữ liệu; chưa có mã hóa dữ liệu sức khỏe ở mức ứng dụng hoặc cơ chế quản lý vòng đời dữ liệu hoàn chỉnh.</div>`);$('#personSearch').oninput=$('#regularOnly').onchange=()=>{
  const term=normalizeSearch($('#personSearch').value.trim()).replace(/\s+/g,'');
  $$('[data-orders]').forEach(row=>{
    const text=normalizeSearch(row.cells[0].textContent+' '+row.cells[1].textContent).replace(/\s+/g,'');
    row.hidden=($('#regularOnly').checked&&Number(row.dataset.orders)<2)||!text.includes(term);
  });
};$('#newCustomer').onclick=()=>newCustomerModal();$$('[data-customer]').forEach(b=>b.onclick=()=>customerDetail(Number(b.dataset.customer)))}
function phoneKey(value){return value.replace(/\D/g,'').replace(/^84(?=\d{9}$)/,'0')}
function newCustomerModal(atSale=false,phone="",customer=null){showModal(customer?'Sửa hồ sơ':'Thêm khách hàng',`<p>Chỉ lưu thông tin cần thiết, theo đúng mục đích sử dụng mà khách hàng đồng ý.</p><form id="customerForm"><label>Họ tên *</label><input class="ws-input" name="name" required><label>Số điện thoại</label><input class="ws-input" name="phone" value="${esc(phone)}" type="tel" maxlength="30" ${atSale?"required":""}><label class="ws-check"><input type="checkbox" id="customerConsent"> Khách hàng đã đồng ý rõ ràng việc lưu thông tin sức khỏe dưới đây cho mục đích chăm sóc/tư vấn.</label><div id="healthFields" hidden><label>Dị ứng (được khách khai báo)</label><textarea class="ws-textarea" name="allergies" placeholder="Để trống nếu chưa xác minh"></textarea><label>Thuốc đang sử dụng (khách khai báo)</label><textarea class="ws-textarea" name="reported_meds"></textarea><label>Lưu ý đã xác nhận</label><textarea class="ws-textarea" name="care_notes"></textarea></div><div class="modal-actions"><button type="button" class="ws-btn soft" id="cancelForm">Hủy</button><button class="ws-btn">Lưu hồ sơ</button></div></form>`,()=>{$('#cancelForm').onclick=closeModal;
const consent=$('#customerConsent');
if(customer){
 for(const key of ['name','phone','allergies','reported_meds','care_notes'])$('#customerForm').elements.namedItem(key).value=customer[key]||'';
 consent.checked=!!customer.consent;
}
consent.onchange=()=>{
 $('#healthFields').hidden=!consent.checked;
 for(const field of $$('#healthFields textarea')){
   field.disabled=!consent.checked;
   if(field.disabled)field.value='';
 }
};
consent.onchange();
$('#customerForm').onsubmit=event=>{event.preventDefault();const d=Object.fromEntries(new FormData(event.target));d.consent=$('#customerConsent').checked;if(customer){
 if(customer.consent&&!d.consent&&!confirm('Lưu thay đổi sẽ xóa thông tin sức khỏe trong hồ sơ này. Tiếp tục?'))return;
 return runSave('/api/customers/edit',{...d,id:customer.id},()=>customersPage());
}
if(!atSale)return runSave('/api/customers',d,()=>customersPage());
const submit=event.target.querySelector('button:not([type="button"])');submit.disabled=true;
(async()=>{try{
 const found=S.customers.filter(c=>c.phone && phoneKey(c.phone)===phoneKey(d.phone));
 if(found.length){notify('Số điện thoại đã có trong danh sách khách hàng.',true);return}
 const saved=await api('/api/customers','POST',d);
 $('#saleCustomer').add(new Option(d.name+' · '+d.phone,saved.id));
 S.customers.unshift({...d,id:saved.id,purchases:0});$('#saleCustomer').value=saved.id;closeModal()
}catch(e){notify(e.message,true)}finally{submit.disabled=false}})()}})}
async function customerDetail(id){const c=S.customers.find(x=>x.id===id);if(!c)return;let history=[];try{history=(await api('/api/customers/'+id+'/history')).history}catch(e){return notify(e.message,true)}showModal('Hồ sơ khách hàng',`<h3>${esc(c.name)}</h3><p>Liên hệ: ${esc(c.phone||'Chưa có')}<br>Đồng ý lưu thông tin sức khỏe: ${c.consent?'Đã có ('+esc(c.consent_at||'')+')':'Chưa có'}</p>${c.consent?`<div class="ws-banner"><b>Dị ứng khai báo:</b> ${esc(c.allergies||'Chưa ghi nhận')}<br><b>Thuốc đang dùng khai báo:</b> ${esc(c.reported_meds||'Chưa ghi nhận')}<br><b>Ghi chú:</b> ${esc(c.care_notes||'Chưa ghi nhận')}</div>`:''}<h3 class="ws-section-title">Lịch sử mua hàng & đơn thuốc</h3><div class="ws-batch-list">${history.map(s=>`<div class="ws-batch"><div><b>Đơn PV-${String(s.id).padStart(5,'0')} · ${money(s.total)}</b><small>${esc(s.created_at.slice(0,16).replace('T',' '))} · ${esc(s.items)}${s.prescription_code?' · Mã đơn: '+esc(s.prescription_code):''}</small></div></div>`).join('')||zeroState('Chưa có lịch sử mua','Lịch sử sẽ hiển thị khi gắn khách hàng vào đơn bán.')}</div><div class="modal-actions">${isAdmin()?`<button class="ws-btn" id="editCustomer">Sửa hồ sơ</button><button class="ws-btn danger" id="deleteCustomer">Xóa hồ sơ</button>`:''}<button class="ws-btn soft" id="closeDetail">Đóng</button></div>`,()=>{$('#closeDetail').onclick=closeModal;if($('#editCustomer'))$('#editCustomer').onclick=()=>newCustomerModal(false,'',c);if($('#deleteCustomer'))$('#deleteCustomer').onclick=async()=>{if(!confirm('Xóa hồ sơ này? Dữ liệu khách hàng sẽ được bỏ khỏi các đơn hàng cũ.'))return;try{await api('/api/customers/'+id,'DELETE');closeModal();notify('Đã xóa hồ sơ khách hàng.');customersPage()}catch(e){notify(e.message,true)}}})}
let historyVersion=0;
async function historyPage(page=1,q=''){
  const version=++historyVersion, viewVersion=S.renderVersion;
  const d=await api('/api/sales?'+new URLSearchParams({page,size:25,q}));
  if(viewVersion!==S.renderVersion || version!==historyVersion)return;
  const pages=Math.max(1,Math.ceil(d.stats.orders/d.size));
  pageMount(`${buttons('Lịch sử bán hàng','Tìm đơn theo mã đơn bán, mã kê đơn, khách hàng, thuốc hoặc số lô.')}
  <form id="saleLookup" class="ws-card ws-panel" style="display:flex;flex-wrap:wrap;gap:10px;margin-bottom:16px">
    <input type="search" name="q" aria-label="Tìm đơn bán" maxlength="100" placeholder="Mã đơn, khách hàng, thuốc, số lô…" style="flex:1;min-width:0;padding:10px">
    <button class="ws-btn primary">Tìm đơn</button><button type="button" class="ws-btn soft" id="clearLookup">Tất cả</button>
  </form>
  <div class="ws-statgrid">${metric('Số đơn',d.stats.orders,q?'Theo kết quả tìm kiếm':'Toàn bộ lịch sử','▤')}${metric('Doanh thu',money(d.stats.revenue),'Tổng các đơn phù hợp','↗')}${metric('Đơn thuốc có mã kê đơn',d.stats.rx,'Chưa xác minh điện tử tự động','Rx')}${metric('Đơn có khách hàng',d.stats.linked,'Liên kết hồ sơ khách','♙')}</div><section class="ws-card ws-table-card"><h2 class="ws-section-title">Giao dịch đã ghi nhận</h2><div class="ws-table-wrap"><table class="ws-table"><thead><tr><th>MÃ ĐƠN</th><th>THỜI GIAN</th><th>KHÁCH HÀNG</th><th>GIÁ TRỊ</th><th>NGƯỜI DUYỆT</th><th></th></tr></thead><tbody>${d.sales.map(s=>`<tr><td><b>PV-${String(s.id).padStart(5,'0')}</b></td><td>${esc(s.created_at.slice(0,16).replace('T',' '))}</td><td>${esc(s.customer_name||'Khách lẻ')}</td><td><b>${money(s.total)}</b></td><td>${esc(s.operator||'—')}</td><td><button class="ws-small-button" data-sale="${s.id}">Chi tiết ↗</button></td></tr>`).join('')||'<tr><td colspan="6">Chưa có đơn bán.</td></tr>'}</tbody></table></div><div class="modal-actions" style="padding:14px;flex-wrap:wrap">
  <button id="prevSale" class="ws-btn soft" ${d.page===1?'disabled':''}>Trang trước</button>
  <span aria-live="polite">Trang ${d.page} / ${pages}</span>
  <button id="nextSale" class="ws-btn soft" ${d.page>=pages?'disabled':''}>Trang sau</button></div></section>`);
  const form=$('#saleLookup');
  form.elements.q.value=q;
  const go=(n,term=q)=>historyPage(n,term).catch(loadError);
  form.onsubmit=e=>{e.preventDefault();go(1,form.elements.q.value.trim())};
  $('#clearLookup').onclick=()=>go(1,'');
  $('#prevSale').onclick=()=>go(d.page-1);
  $('#nextSale').onclick=()=>go(d.page+1);
  $$('[data-sale]').forEach(b=>b.onclick=()=>openReceipt(Number(b.dataset.sale)).catch(loadError));
}
async function settingsPage(){const viewVersion=S.renderVersion;const users=isAdmin()?await api('/api/users'):null;const audit=isAdmin()?await api('/api/audit'):null;if(viewVersion!==S.renderVersion)return;pageMount(`${buttons('Cài đặt & tài khoản','Quản lý nhân sự, quyền thao tác và bảo mật tài khoản.',`<button class="ws-btn soft" id="changePwd">Đổi mật khẩu</button>${isAdmin()?`<button class="ws-btn" id="addStaff">＋ Thêm nhân viên</button>`:''}`)}<div class="ws-grid-2"><section class="ws-card ws-panel"><h2 class="ws-section-title">Thông tin nhà thuốc</h2><div class="ws-alert-row"><span class="alert-symbol">✳</span><div><b>${esc(S.user.pharmacy_name)}</b><small>Nhà thuốc được cô lập dữ liệu theo ID riêng</small></div></div><div class="ws-alert-row"><span class="alert-symbol">♙</span><div><b>${esc(S.user.full_name)}</b><small>${esc(S.user.email)} · ${S.user.role==='admin'?'Quản trị viên':'Nhân viên'}</small></div></div><div class="ws-banner">Mật khẩu được băm bằng scrypt; phiên xác thực lưu trên máy chủ, thao tác ghi sử dụng CSRF token. </div></section><section class="ws-card ws-panel"><h2 class="ws-section-title">Tình trạng tích hợp</h2>${[['OCR','Tesseract nếu máy chủ cài đặt'],['Barcode','Camera hỗ trợ API hoặc máy quét USB'],['AI lâm sàng','Chưa tích hợp nguồn thẩm định'],['Dược Quốc gia','Chưa kết nối API'],['Zalo OA','Chưa kết nối']].map(x=>`<div class="ws-alert-row"><span class="alert-symbol">◎</span><div><b>${x[0]}</b><small ${x[0]==='OCR'?'id="ocrHealth"':''}>${x[1]}</small></div></div>`).join('')}</section></div>${users?`<section class="ws-card ws-table-card" style="margin-bottom:18px"><h2 class="ws-section-title">Tài khoản trong nhà thuốc</h2><div class="ws-table-wrap"><table class="ws-table"><thead><tr><th>HỌ TÊN</th><th>EMAIL</th><th>VAI TRÒ</th><th>TẠO LÚC</th><th>TRUY CẬP</th></tr></thead><tbody>${users.users.map(u=>`<tr><td>${esc(u.full_name)}</td><td>${esc(u.email)}</td><td>${u.role==='admin'?'Quản trị':'Nhân viên'}</td><td>${dateText(u.created_at)}</td><td>${u.role==='staff'?`<span class="pill ${u.enabled?'green':'red'}">${u.enabled?'Đang mở':'Đã khóa'}</span> <button class="ws-small-button" data-staff-id="${u.id}" data-enable="${!u.enabled}">${u.enabled?'Khóa':'Mở lại'}</button>`:'—'}</td></tr>`).join('')}</tbody></table></div></section><section class="ws-card ws-table-card"><h2 class="ws-section-title">Nhật ký truy vết gần đây</h2><div class="ws-table-wrap"><table class="ws-table"><thead><tr><th>THỜI GIAN</th><th>TÀI KHOẢN</th><th>HÀNH ĐỘNG</th><th>CHI TIẾT</th></tr></thead><tbody>${audit.audit.slice(0,35).map(a=>`<tr><td>${esc(a.created_at.slice(0,19).replace('T',' '))}</td><td>${esc(a.actor||'Hệ thống')}</td><td>${esc(a.action)}</td><td>${esc(trunc(a.detail,80))}</td></tr>`).join('')}</tbody></table></div></section>`:''}`);bindStaff();
const health=$('#ocrHealth');
if(health)api('/api/ocr/status').then(d=>health.textContent=d.message).catch(()=>health.textContent='Không kiểm tra được');
$('#changePwd').onclick=passwordModal;if($('#addStaff'))$('#addStaff').onclick=staffModal}
function passwordModal(){showModal('Đổi mật khẩu tài khoản',`<form id="pwdForm"><label>Mật khẩu hiện tại</label><input class="ws-input" type="password" name="old_password" autocomplete="current-password" required><label>Mật khẩu mới (ít nhất 10 ký tự)</label><input class="ws-input" type="password" name="new_password" minlength="10" autocomplete="new-password" required><div class="modal-actions"><button type="button" class="ws-btn soft" id="cancelForm">Hủy</button><button class="ws-btn">Đổi mật khẩu</button></div></form>`,()=>{$('#cancelForm').onclick=closeModal;$('#pwdForm').onsubmit=e=>{e.preventDefault();runSave('/api/password',Object.fromEntries(new FormData(e.target)),()=>settingsPage())}})}
function staffModal(){showModal('Thêm tài khoản nhân viên',`<form id="staffForm"><label>Họ và tên *</label><input class="ws-input" name="full_name" required><label>Email đăng nhập *</label><input class="ws-input" name="email" type="email" required><label>Mật khẩu ban đầu (tối thiểu 10 ký tự)</label><input class="ws-input" name="password" type="password" autocomplete="new-password" minlength="10" required><label>Vai trò</label><select class="ws-select" name="role"><option value="staff">Nhân viên</option><option value="admin">Quản trị viên</option></select><div class="modal-actions"><button type="button" class="ws-btn soft" id="cancelForm">Hủy</button><button class="ws-btn">Tạo tài khoản</button></div></form>`,()=>{$('#cancelForm').onclick=closeModal;$('#staffForm').onsubmit=e=>{e.preventDefault();runSave('/api/users',Object.fromEntries(new FormData(e.target)),()=>settingsPage())}})}
async function boot(){try{const me=await api('/api/me');if(!me.authenticated){location.replace('/login');return}S.csrf=me.csrf;S.user=me.user;$('#pharmacyName').textContent=S.user.pharmacy_name;$('#userName').textContent=S.user.full_name;$('#userRole').textContent=S.user.role==='admin'?'Quản trị viên':'Nhân viên nhà thuốc';const av=S.user.full_name.trim().split(' ').slice(-2).map(x=>x[0]?.toUpperCase()).join('');$('#userAvatar').textContent=av;$('#headerAvatar').textContent=av;$('#demoBadge').hidden=!S.user.demo;const urlPage=new URLSearchParams(location.search).get('view');changePage(Object.hasOwn(names,urlPage)?urlPage:'overview',false)}catch(e){loadError(e)}}
$$('[data-page]').forEach(b=>b.addEventListener('click',()=>changePage(b.dataset.page)));
window.addEventListener('popstate',()=>{const p=new URLSearchParams(location.search).get('view');changePage(Object.hasOwn(names,p)?p:'overview',false)});
$('#logoutButton').onclick=async()=>{
  try{await api('/api/logout','POST');location.replace('/login')}
  catch(e){notify('Chưa đăng xuất được. Hãy kiểm tra kết nối và thử lại.',true)}
};
$('#menuToggle').onclick=()=>{$('#sidebar').classList.toggle('open');$('#mobileShade').classList.toggle('open')};$('#mobileShade').onclick=()=>{$('#sidebar').classList.remove('open');$('#mobileShade').classList.remove('open')};
boot();

async function referencesPage(){
  const version=S.renderVersion;
  const {documents}=await api('/api/references');
  if(version!==S.renderVersion)return;
  pageMount(buttons('Cơ sở dữ liệu','Nguồn tham khảo của Trợ lý dược sĩ')+
    (isAdmin()?`<form id="refForm" class="ws-card ws-panel">
      <label>Tên sách, chuyên luận hoặc ấn bản<input class="ws-input" name="title" minlength="2" maxlength="180" required></label>
      <label>Tệp TXT UTF-8 hoặc PDF có lớp văn bản (tối đa 3 MB)<input type="file" name="file" accept=".txt,.pdf"></label>
      <label>Hoặc dán nội dung<textarea class="ws-textarea" name="body"></textarea></label>
      <button class="ws-btn">Lưu nguồn tham khảo</button></form>`:'')+
    '<section class="ws-card ws-panel"><h2>Tài liệu đã lưu</h2>'+
    (documents.map(doc=>`<p><b>${esc(doc.title)}</b> · ${doc.size.toLocaleString('vi-VN')} ký tự</p>`).join('')||'Chưa có tài liệu.')+'</section>');
  const form=$('#refForm');
  if(!form)return;
  form.onsubmit=async event=>{
    event.preventDefault();
    const button=form.querySelector('button');button.disabled=true;
    try{
      const file=form.elements.file.files[0];
      const payload={title:form.elements.title.value,text:form.elements.body.value};
      if(file && payload.text.trim())throw Error('Chọn tệp hoặc dán nội dung cho từng nguồn.');
      if(file){
        if(file.size>3*1024*1024)throw Error('Tệp vượt quá 3 MB.');
        if(/\.pdf$/i.test(file.name)){
          const reader=new FileReader();
          payload.pdf=await new Promise((resolve,reject)=>{
            reader.onload=()=>resolve(reader.result.split(',')[1]);
            reader.onerror=()=>reject(Error('Không đọc được tệp.'));
            reader.readAsDataURL(file);
          });
        }else if(/\.txt$/i.test(file.name))payload.text=await file.text();
        else throw Error('Vui lòng chọn TXT hoặc PDF.');
      }
      await api('/api/references','POST',payload);
      if(S.page==='references')await referencesPage();
    }catch(error){notify(error.message,true)}finally{button.disabled=false}
  };
}
