'use strict';

// Export plain text cells, including product names and externally supplied lot codes.
function saveCsv(name,rows){
  const cell=value=>{
    let text=String(value??'');
    if(typeof value==='string' && /^\s*[=+@-]/.test(text))text="'"+text;
    return '"'+text.replaceAll('"','""')+'"';
  };
  const csv=rows.map(row=>row.map(cell).join(',')).join('\r\n');
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'}));
  link.download=name+'.csv';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}

const moveTypes={initial:'Tồn đầu',import:'Nhập kho',sale:'Bán hàng',adjust:'Kiểm kê',void:'Hủy đơn'};
let reportVersion=0;
function timeFilter(d,moves){
  return `<form id="period" class="ws-card pv-period">
    <label>Từ ngày<input class="ws-input" type="date" name="start" value="${d.start}" required></label>
    <label>Đến ngày<input class="ws-input" type="date" name="end" value="${d.end}" required></label>
    ${moves?`<label>Giao dịch<select name="kind" class="ws-select"><option value="">Tất cả</option>
    ${Object.entries(moveTypes).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label>
    <label>Tìm kiếm<input name="q" class="ws-input" placeholder="Tên thuốc, lô, lý do" maxlength="100"></label>`:''}
    <button class="ws-btn">Áp dụng</button>
    <div class="pv-presets">${[1,7,30,90].map(n=>`<button class="ws-small-button" type="button" data-days="${n}">${n===1?'Hôm nay':n+' ngày'}</button>`).join('')}</div>
  </form>`;
}
function localDay(offset){
  const d=new Date();d.setDate(d.getDate()-offset);
  return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
}
function dataTable(headers,body){
  return `<div class="ws-table-wrap"><table class="ws-table"><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead>
    <tbody>${body.map(row=>`<tr>${row.map(v=>`<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
async function periodPage(moves=false,params={}){
  const version=++reportVersion,view=S.renderVersion;
  const d=await api((moves?'/api/movements?':'/api/reports?')+new URLSearchParams(params));
  if(version!==reportVersion||view!==S.renderVersion)return;
  const title=moves?'Nhật ký kho':'Báo cáo bán hàng';
  const description=moves?'Tra cứu từng lần thay đổi số lượng theo lô và người thao tác.':'Tổng hợp theo ngày bán và sản phẩm trong khoảng đã chọn.';
  const download=moves?'Xuất trang CSV':'Xuất CSV';
  const header=buttons(title,description,`<button class="ws-btn soft" id="crossPage">${moves?'Báo cáo bán hàng':'Nhật ký kho'}</button>
    <button class="ws-btn" id="downloadReport">↓ ${download}</button>`)+timeFilter(d,moves);
  const productColumns=['Sản phẩm','Đơn vị','Số đơn','Số lượng','Doanh thu (₫)'];
  const movementColumns=['Thời gian','Sản phẩm','Lô','Loại','Thay đổi','Người ghi','Lý do','Giá nhập (₫)'];
  const items=moves?d.rows.map(r=>[r.created_at.slice(0,16).replace('T',' '),r.name,r.lot,moveTypes[r.kind]||r.kind,
    (r.change_qty>0?'+':'')+r.change_qty+' '+r.unit,r.actor||'Hệ thống',r.reason,r.purchase_price||'—'])
    :d.products.map(r=>[r.name,r.unit,r.orders,r.qty,r.amount]);
  const empty=zeroState('Chưa có giao dịch phù hợp','Chọn khoảng thời gian khác hoặc kiểm tra lại bộ lọc.');
  if(moves){
    pageMount(header+`<section class="ws-card ws-table-card">
      <h2 class="ws-section-title">${d.count} giao dịch</h2>${items.length?dataTable(movementColumns,items):empty}
      <div class="pv-pager"><button class="ws-btn soft" id="movePrev" ${d.page===1?'disabled':''}>Trước</button>
      Trang ${d.page} / ${d.pages}<button class="ws-btn soft" id="moveNext" ${d.page>=d.pages?'disabled':''}>Sau</button></div></section>`);
    $('#period').elements.q.value=params.q||'';
    $('#period').elements.kind.value=params.kind||'';
    const go=page=>periodPage(true,{...params,start:d.start,end:d.end,page}).catch(loadError);
    $('#movePrev').onclick=()=>go(d.page-1);
    $('#moveNext').onclick=()=>go(d.page+1);
  }else{
    const delta=d.revenue-d.previous;
    const ceiling=Math.max(1,...d.days.map(x=>x.amount));
    pageMount(header+`<div class="ws-statgrid">
      ${metric('Doanh thu',money(d.revenue),'Tổng đơn đã lưu','↗')}
      ${metric('Đơn bán',d.orders,'Trong khoảng đã chọn','▤')}
      ${metric('Trung bình mỗi đơn',d.orders?money(Math.round(d.revenue/d.orders)):'—','Doanh thu / số đơn','▣')}
      ${metric('So với kỳ trước',(delta>0?'+':'')+money(delta),'Kỳ trước cùng độ dài','↗',delta<0)}</div>
      <div class="pv-analysis"><section class="ws-card ws-panel"><h2 class="ws-section-title">Doanh thu theo ngày</h2>
      <p class="pv-note">Chỉ hiện ngày có đơn bán</p><div class="pv-series">${d.days.map(x=>`<div>
        <div class="pv-pair"><span>${dateText(x.day)} · ${x.orders} đơn</span><b>${money(x.amount)}</b></div>
        <progress max="${ceiling}" value="${x.amount}" aria-label="${dateText(x.day)}"></progress></div>`).join('')||empty}</div></section>
      <section class="ws-card ws-table-card"><h2 class="ws-section-title">Doanh thu theo sản phẩm</h2>
      ${items.length?dataTable(productColumns,items.map(row=>[...row.slice(0,4),money(row[4])])):empty}</section></div>`);
  }
  if(d.finance)renderFinance(d,params);
  $('#crossPage').onclick=()=>changePage(moves?'reports':'movements');
  const form=$('#period');
  form.onsubmit=e=>{e.preventDefault();periodPage(moves,Object.fromEntries(new FormData(form))).catch(loadError)};
  $$('[data-days]').forEach(btn=>btn.onclick=()=>{
    form.elements.start.value=localDay(Number(btn.dataset.days)-1);
    form.elements.end.value=localDay(0);
    form.requestSubmit();
  });
  $('#downloadReport').disabled=!items.length;
  $('#downloadReport').onclick=()=>{
    const rows=moves?[movementColumns,...items]:[
      ['Từ ngày','Đến ngày','Số đơn','Doanh thu (₫)'],[d.start,d.end,d.orders,d.revenue],[],
      ['Ngày','Số đơn','Doanh thu (₫)'],...d.days.map(x=>[x.day,x.orders,x.amount]),[],productColumns,...items];
    saveCsv((moves?'kho-trang-'+d.page:'ban-hang')+'-'+d.start+'-'+d.end,rows);
  };
}

const payLabels={qr:'VietQR',cash:'Tiền mặt',transfer:'Chuyển khoản',card:'Thẻ',unknown:'Chưa ghi nhận'};
function renderFinance(d,params){
  const f=d.finance,expense=f.expenses.reduce((sum,e)=>sum+e.amount,0);
  const gross=d.revenue-(f.cost.total||0);
  const sections=[
    [['Thanh toán','Doanh thu'],f.payments.map(x=>[payLabels[x.payment],money(x.total)])],
    [['Người duyệt','Số đơn','Doanh thu'],f.staff.map(x=>[x.full_name,x.orders,money(x.total)])],
    [['Nhà cung cấp','Lần nhập','Giá trị đã biết'],f.suppliers.map(x=>[x.supplier||'Chưa ghi',x.entries,money(x.total)])],
    [['Ngày','Khoản chi','Số tiền'],f.expenses.map(x=>[x.created_at.slice(0,10),x.label,money(x.amount)])]
  ];
  $('.workspace-notice').insertAdjacentHTML('beforebegin',`
  <section class="ws-card finance">
    <h2 class="ws-section-title">Tài chính · ${d.start} – ${d.end}</h2>
    <p>Giá vốn bình quân từng lô, làm tròn đến đồng. Số liệu ước tính vì các lần nhập cũ có thể thiếu giá. Tồn hiện tại gồm cả hàng cách ly và hết hạn.</p>
    ${dataTable(['Chỉ tiêu','Giá trị'],[
      ['Giá vốn hàng bán',f.cost.missing?'Thiếu giá vốn':money(f.cost.total||0)],
      ['Lãi gộp',f.cost.missing?'—':money(gross)],
      ['Chi phí đã ghi',money(expense)],
      ['Lãi gộp trừ chi phí đã ghi',f.cost.missing?'—':money(gross-expense)],
      ['Tồn hiện tại có giá vốn',money(f.stock.total||0)+' · '+(f.stock.missing||0)+' lô thiếu giá']
    ])}
    <button class="ws-btn" id="addExpense">Ghi chi phí hôm nay</button>
    ${sections.filter(([,rows])=>rows.length).map(([cols,rows])=>dataTable(cols,rows)).join('')}
  </section>`);
  $('#addExpense').onclick=()=>ledgerModal(null,()=>periodPage(false,params));
}

function ledgerModal(id,after){
  showModal(id?'Hủy đơn #'+id:'Ghi chi phí hôm nay',`<form id="ledger">
    ${id?'<label class="ws-check"><input required type="checkbox" id="undelivered"> Hàng chưa giao và còn nguyên tại quầy. Hủy sẽ hoàn tồn đúng lô, không tự hoàn tiền.</label>':
      '<label for="amount">Số tiền (₫)</label><input class="ws-input" inputmode="numeric" required id="amount">'}
    <label for="reason">${id?'Lý do hủy':'Nội dung chi'}</label>
    <input class="ws-input" id="reason" minlength="4" maxlength="200" required>
    <div class="modal-actions"><button class="ws-btn" type="submit">${id?'Xác nhận hủy đơn':'Lưu khoản chi'}</button></div></form>`,()=>{
    if(!id)bindVndInput($('#amount'));
    $('#ledger').onsubmit=e=>{
      e.preventDefault();
      const reason=$('#reason').value;
      if(id)return runSave('/api/sales/void',{id,reason,not_delivered:$('#undelivered').checked},after);
      const amount=parseCash($('#amount').value);
      if(!(amount>0))return notify('Số tiền không hợp lệ.',true);
      return runSave('/api/finance/expense',{reason,amount},after);
    };
  });
}

async function openReceipt(id){
  const view=S.renderVersion;
  const order=await api('/api/receipt?id='+id);
  if(view!==S.renderVersion||$('#overlay'))return;
  const code='PV-'+String(order.id).padStart(5,'0');
  showModal('Phiếu bán hàng',`<div id="printReceipt"><h3>${esc(S.user.pharmacy_name)}</h3>
    <div class="pv-pair"><strong>${code}</strong><span>${esc(order.created_at.slice(0,16).replace('T',' '))}</span></div>
    <p>Khách hàng: ${esc(order.customer_name||'Khách lẻ')}<br>Người duyệt: ${esc(order.operator)}</p>
    ${order.lines.map(l=>`<div class="pv-pair pv-item"><div><b>${esc(l.product_name)}</b>
      <small>Lô ${esc(l.lot)} · HSD ${dateText(l.expires)}</small>
      <small>${l.qty} ${esc(l.unit)} × ${money(l.unit_price)}</small></div><b>${money(l.qty*l.unit_price)}</b></div>`).join('')}
    <div class="cart-total"><span>Tổng cộng</span>${money(order.total)}</div>
    ${order.prescription_code?`<p>Mã đơn do người bán nhập: ${esc(order.prescription_code)} (chưa xác minh điện tử)</p>`:''}
    ${order.discount?'<p>Đã giảm '+money(order.discount)+'</p>':''}<p>${payLabels[order.payment]}${order.cash!=null?' · Nhận '+money(order.cash)+' · Trả lại '+money(order.cash-order.total):''}</p>
    <small>Phiếu bán hàng nội bộ · Không thay thế hóa đơn điện tử.</small></div>
    <div class="modal-actions">${isAdmin()?'<button class="ws-btn danger" id="voidOrder">Hủy đơn chưa giao</button><button class="ws-btn soft" id="refundOrder">Trả hàng</button>':''}
    <select class="ws-select" id="paper" aria-label="Khổ in"><option value="">Mặc định</option><option value="58">K58</option><option value="80">K80</option></select>
    <button class="ws-btn soft" id="finishReceipt">Đóng</button>
    <button class="ws-btn" id="printSale">In phiếu / Lưu PDF</button></div>`,()=>{
      $('#paper').onchange=e=>$('#printReceipt').className='paper'+e.target.value;
      if($('#refundOrder'))$('#refundOrder').onclick=()=>refundForm(order);
      if($('#voidOrder'))$('#voidOrder').onclick=()=>{
        closeModal();
        ledgerModal(order.id,()=>changePage('history'));
      };
      $('#finishReceipt').onclick=closeModal;
      $('#printSale').onclick=()=>window.print();
    });
}

function parseCash(value){
  const text=value.trim();
  if(!text)return null;
  if(!/^(?:[0-9]+|[0-9]{1,3}([., ])[0-9]{3}(?:\1[0-9]{3})*)$/.test(text))return NaN;
  const amount=Number(text.replace(/[., ]/g,''));
  return Number.isSafeInteger(amount)?amount:NaN;
}

function bindVndInput(field){
  const digits=s=>s.replace(/\D/g,'');
  let editingGrouped=false;
  field.addEventListener('beforeinput',e=>{
    const text=field.value, pos=field.selectionStart;
    editingGrouped=text.includes('.') && Number.isSafeInteger(parseCash(text)) &&
      (e.inputType.startsWith('delete') || (e.inputType==='insertText' && /^\d+$/.test(e.data)));
    if(!editingGrouped || pos!==field.selectionEnd)return;
    // Delete the adjacent digit too when the caret is next to a grouping dot.
    if(e.inputType==='deleteContentBackward' && text[pos-1]==='.')field.setSelectionRange(pos-2,pos);
    if(e.inputType==='deleteContentForward' && text[pos]==='.')field.setSelectionRange(pos,pos+2);
  });
  function format(e){
    const raw=field.value;
    const regroup=editingGrouped && /^[\d.]+$/.test(raw);
    editingGrouped=false;
    if(e?.isComposing)return;
    const amount=parseCash(regroup?digits(raw):raw);
    field.setCustomValidity(Number.isNaN(amount)?'Nhập số tiền nguyên, ví dụ 10.000.':'');
    if(amount===null || Number.isNaN(amount))return;
    const formatted=amount.toLocaleString('vi-VN');
    if(raw===formatted)return;
    const right=digits(raw.slice(field.selectionStart)).length;
    field.value=formatted;
    let pos=formatted.length;
    for(let left=right;left>0 && pos>0;)if(formatted[--pos]!=='.')left--;
    field.setSelectionRange(pos,pos);
  }
  field.addEventListener('input',format);
  field.addEventListener('compositionend',()=>field.dispatchEvent(new Event('input')));
  format();
}

function bindCash(total){
  const cash=$('#cashGiven'),result=$('#cashChange');
  bindVndInput(cash);
  cash.oninput=()=>{
    const amount=parseCash(cash.value),diff=amount-total;
    result.textContent=amount===null?'':Number.isNaN(amount)?'Nhập số tiền như 10000 hoặc 10.000.':
      diff<0?'Còn thiếu '+money(-diff):'Tiền trả lại '+money(diff);
  };
  $('#cashExact').onclick=()=>{cash.value=total;cash.dispatchEvent(new Event('input'))};
}

function bindStaff(){
  $$('[data-staff-id]').forEach(btn=>btn.onclick=async()=>{
    const enabled=btn.dataset.enable==='true';
    if(!confirm(enabled?'Mở lại quyền đăng nhập cho nhân viên này?':'Khóa tài khoản và đăng xuất nhân viên trên mọi thiết bị?'))return;
    btn.disabled=true;
    try{
      await api('/api/users/status','POST',{id:Number(btn.dataset.staffId),enabled});
      if(S.page==='settings')await settingsPage();
    }catch(e){loadError(e)}finally{btn.disabled=false}
  });
}

function filteredStock(){
  const needle=normalizeSearch(S.search.trim()),filter=$('#stockScope')?.value;
  return S.products.filter(p=>{
    if(!normalizeSearch([p.name,p.active,p.barcode,p.sku,p.strength,...p.batches.flatMap(b=>[b.lot,b.supplier])].join(' ')).includes(needle))return false;
    if(filter==='low')return p.sellable<p.reorder_point;
    if(filter==='out')return !p.sellable;
    if(filter==='near')return p.batches.some(b=>b.qty>0&&daysUntil(b.expires)>=0&&daysUntil(b.expires)<=60);
    if(filter==='expired')return p.batches.some(b=>b.qty>0&&daysUntil(b.expires)<0);
    if(filter==='held')return p.batches.some(b=>b.qty>0&&b.status==='quarantine');
    return true;
  });
}
function exportRestock(){
  const rows=S.products.filter(p=>p.sellable<p.reorder_point).map(p=>[
    p.sku,p.name,p.strength,p.unit,p.sellable,p.reorder_point,p.reorder_point-p.sellable]);
  if(!rows.length)return notify('Không có sản phẩm dưới ngưỡng.');
  saveCsv('bo-sung-kho-'+localDay(0),[['Mã','Tên','Hàm lượng','Đơn vị','Có thể bán','Ngưỡng','Cần bổ sung để đạt ngưỡng'],...rows]);
}
