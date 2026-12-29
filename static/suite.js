'use strict';
const ops=(action,data={})=>api('/api/operations','POST',{action,...data});
const panel=(title,body)=>`<section class="ws-card ws-panel op-panel"><h2 class="ws-section-title">${title}</h2>${body}</section>`;
const actionBtn=(id,name)=>`<button class="ws-btn soft" id="${id}">${name}</button>`;
const opField=(name,label,type='text',extra='')=>`<label>${label}<input class="ws-input" required name="${name}" type="${type}" ${extra}></label>`;
const amountBox=label=>opField('amount',label,'text','inputmode="numeric" data-vnd');
const stampText=v=>v?v.slice(0,16).replace('T',' '):'Đang mở';
function opForm(title,action,fields,base={},done){
  showModal(title,`<form id="opForm">${fields}<div class="modal-actions"><button class="ws-btn" type="submit">Xác nhận</button></div></form>`,()=>{
    const form=$('#opForm');
    form.onsubmit=async e=>{
      e.preventDefault();
      const d=Object.fromEntries(new FormData(form));
      const btn=form.querySelector('button');
      btn.disabled=true;
      try{
        if('amount' in d){
          d.amount=parseCash(d.amount);
          if(!Number.isSafeInteger(d.amount))throw Error('Kiểm tra lại số tiền.');
        }
        if(d.file){
          if(d.file.size>4*1024*1024)throw Error('Tệp vượt 4 MB.');
          const file=d.file;
          d.file=await new Promise((resolve,reject)=>{
            const reader=new FileReader();
            reader.onload=()=>resolve(reader.result.split(',')[1]);
            reader.onerror=()=>reject(Error('Không đọc được tệp.'));
            reader.readAsDataURL(file);
          });
        }
        if(d.confirmed)d.confirmed=true;
        const result=await ops(action,{...base,...d});
        if(!form.isConnected)return;
        closeModal();
        if(done)return done(result);
        notify(result.count?'Đã thêm '+result.count+' sản phẩm.':'Đã ghi nhận.');
        changePage('operations');
      }catch(err){loadError(err)}finally{btn.disabled=false}
    };
  });
}
function refundForm(order){
  opForm('Hoàn toàn bộ đơn #'+order.id,'refund',`<p>${money(order.total)} · ${payLabels[order.payment]}</p>
    <p>Tách hàng trả khỏi kho bán. Giao dịch này ghi nhận tiền đã hoàn bên ngoài và điều chỉnh doanh thu kỳ bán ban đầu.</p>
    ${opField('reason','Lý do trả')}\n${opField('reference','Mã đối soát hoặc số phiếu chi')}
    <label class="ws-check"><input type="checkbox" name="confirmed" required>Đã nhận đủ hàng và hoàn đủ tiền theo phương thức gốc.</label>`,
    {id:order.id},()=>changePage('operations'));
}
async function operationsPage(){
  const version=S.renderVersion,d=await api('/api/operations'),s=d.shift;
  if(version!==S.renderVersion)return;
  const table=(cols,rows)=>rows.length?dataTable(cols,rows):'<p>Chưa có dữ liệu.</p>';
  const debts=d.debts||[],open=debts.filter(x=>x.paid<x.amount);
  const now=localDay(0);
  const settings=panel('Tài khoản và giao diện',`<p>Xác thực hai lớp · ${d.mfa?'Đã bật':'Đang tắt'}</p>
    <div class="ws-action-row">${actionBtn('factor',d.mfa?'Tắt xác thực':'Bật xác thực')}
    ${actionBtn('night','Đổi sáng / tối')}${installPrompt?actionBtn('installApp','Cài ứng dụng'):''}</div>
    <small>Để cài ứng dụng, dùng trình đơn trình duyệt hoặc Thêm vào màn hình chính. Bán hàng cần kết nối mạng.</small>`);
  const shiftPanel=panel('Ca của tôi',s.id?`<p>Ca #${s.id} · ${stampText(s.started)}</p>
    ${dataTable(['Khoản','Giá trị'],[['Tiền đầu ca',money(s.opening)],['Thu tiền mặt',money(s.cash)],['Hoàn tiền mặt',money(s.refund_cash)],['Dự kiến tại quầy',money(s.expected)]])}
    <small>Chỉ tính giao dịch bán và hoàn tiền mặt gắn với ca này.</small>${actionBtn('shift','Chốt ca')}`:
    `<p>Mở ca để theo dõi tiền mặt và chênh lệch khi bàn giao. Đơn bán ngoài ca vẫn được lưu riêng.</p>${actionBtn('shift','Mở ca')}`);
  const admin=isAdmin()?`<div class="op-grid">
    ${panel('Chương trình giảm giá',`<p>${d.campaign.percent?'Giảm '+d.campaign.percent+'% đến '+d.campaign.until_day:'Chưa áp dụng giảm giá'}</p>
    <p>Áp dụng cho hàng không kê đơn, làm tròn từng đơn vị. Mỗi 10.000 ₫ trong một đơn tích 1 điểm cho khách có hồ sơ.</p>${actionBtn('campaign','Thiết lập giảm giá')}`)}
    ${panel('Dữ liệu và thanh toán',`<p>VietQR · ${d.qr?'Đã cấu hình':'Chưa cấu hình'} · Nhà thuốc #${d.ph}</p>
    ${actionBtn('xls','Nhập danh mục Excel')}<p>Giao dịch đã nhận tiền chưa gắn đơn</p>${table(['Mã','Giao dịch','Tiền'],d.unmatched.map(x=>[x.code,x.txn,money(x.amount)]))}`)}
    </div>
    ${panel('Công nợ nhà cung cấp',`<p>Còn phải trả <strong>${money(open.reduce((sum,x)=>sum+x.amount-x.paid,0))}</strong> · ${open.filter(x=>x.due<now).length} hóa đơn quá hạn</p>
    <div class="ws-action-row">${actionBtn('newDebt','Ghi công nợ')}${open.length?actionBtn('settle','Ghi thanh toán'):''}</div>
    ${table(['Nhà cung cấp','Hóa đơn','Hạn trả','Tổng','Đã trả','Còn nợ'],debts.map(x=>[x.supplier,x.invoice,x.due,money(x.amount),money(x.paid),money(x.amount-x.paid)]))}
    <details><summary>50 lần thanh toán gần nhất</summary>${table(['Ngày','Nhà cung cấp','Hóa đơn','Thanh toán'],d.payments.map(x=>[stampText(x.stamp),x.supplier,x.invoice,money(x.amount)]))}</details>`)}
    ${panel('Trả hàng · 100 đơn gần nhất',table(['Đơn','Thời điểm','Hàng giữ riêng','Lý do','Đối soát','Đã hoàn'],d.refunds.map(x=>[x.sale,stampText(x.stamp),x.items,x.reason,x.reference,money(x.amount)])))}
    ${panel('50 ca gần nhất',table(['Ca','Nhân viên','Mở','Đóng','Dự kiến','Thực đếm','Chênh lệch'],d.shifts.map(x=>[x.id,x.full_name,stampText(x.started),stampText(x.ended),...(!x.ended?['—','—','—']:[money(x.expected),money(x.counted),money(x.counted-x.expected)])])))}`:'';
  pageMount(buttons('Vận hành','Quản lý ca, tài khoản và đối soát.')+`<div class="op-grid">${shiftPanel}${settings}</div>${admin}`);
  $('#shift').onclick=()=>opForm(s.id?'Chốt ca':'Mở ca',s.id?'close':'open',amountBox(s.id?'Tiền mặt thực đếm':'Tiền mặt đầu ca'),{id:s.id});
  $('#night').onclick=()=>{
    const dark=document.body.classList.toggle('night');
    try{localStorage.setItem('pv-theme',dark?'night':'day')}catch{}
  };
  if($('#installApp'))$('#installApp').onclick=()=>{installPrompt?.prompt();installPrompt=null;$('#installApp').remove()};
  const pw=opField('password','Mật khẩu hiện tại','password','autocomplete="current-password"');
  const otp=opField('otp','Mã xác thực','text','autocomplete="one-time-code"');
  $('#factor').onclick=()=>d.mfa?opForm('Tắt xác thực','disable',pw+otp):
    opForm('Xác nhận tài khoản','setup',pw,{},r=>opForm('Kết nối ứng dụng xác thực','enable',
      `<p>Thêm khóa theo thời gian vào Authenticator trong 10 phút. Không chia sẻ khóa.</p><strong>${esc(r.secret)}</strong>`+pw+otp,{},v=>{
        changePage('operations');
        showModal('Đã bật xác thực',`<p>Lưu mã dự phòng dùng một lần ở nơi riêng. Mã chỉ hiển thị lần này.</p><strong>${esc(v.recovery)}</strong>`);
      }));
  if(!isAdmin())return;
  $('#campaign').onclick=()=>opForm('Giảm giá toàn danh mục không kê đơn','campaign',
    opField('percent','Mức giảm % (nhập 0 để tắt)','number','min="0" max="90"')+opField('until_day','Ngày cuối áp dụng','date',`min="${now}" value="${now}"`));
  $('#newDebt').onclick=()=>opForm('Ghi công nợ','debt',opField('supplier','Nhà cung cấp')+opField('invoice','Số hóa đơn')+opField('due','Hạn trả','date')+amountBox('Số tiền phải trả'));
  if(open.length)$('#settle').onclick=()=>{
    showModal('Chọn hóa đơn',`<select id="debts" class="ws-select">${open.map((x,i)=>`<option value="${i}">${esc(x.supplier)} · ${esc(x.invoice)} · ${money(x.amount-x.paid)}</option>`).join('')}</select>${actionBtn('nextDebt','Tiếp tục')}`,()=>{
      $('#nextDebt').onclick=()=>{
        const x=open[$('#debts').value];
        opForm('Ghi tiền đã trả','pay',`<p>${esc(x.supplier)} · ${esc(x.invoice)} · Còn ${money(x.amount-x.paid)}</p>`+amountBox('Đã trả thêm'),{id:x.id,paid:x.paid});
      };
    });
  };
  $('#xls').onclick=()=>opForm('Nhập danh mục Excel','import',`<p>Trang tính đầu, tối đa 500 dòng. Nhập tiêu đề theo thứ tự dưới đây, SKU và mã vạch dạng văn bản. Cột cuối bằng 1 cho thuốc kê đơn, 0 cho hàng khác.</p>
    <p>sku · name · unit · price · barcode · reorder_point · requires_rx</p>
    <a href="/catalog.xlsx" download>Tải mẫu Excel</a>
    ${opField('file','Tệp .xlsx','file','accept=".xlsx"')}<small>Nếu trùng mã hoặc sai dữ liệu, toàn bộ lượt nhập sẽ bị hủy.</small>`);
}

const qrCarts=[null,null,null];
function qrControls(total){
  const index=cartIndex,box=$('#qrPanel');
  if(!box)return;
  box.hidden=$('#payMethod').value!=='qr';
  if(box.hidden)return;
  const existing=qrCarts[index];
  const items=[...S.cart].map(([product_id,qty])=>({product_id,qty}));
  const basket=JSON.stringify(items);
  if(!total){box.textContent='Thêm hàng để tạo mã.';return}
  if(!existing||existing.amount!==total||existing.basket!==basket){
    box.innerHTML=actionBtn('qrCreate','Tạo mã VietQR')+'<p>Chỉ gửi số tài khoản, ngân hàng, mã giao dịch và số tiền tới SePay.</p>';
    $('#qrCreate').onclick=async e=>{
      e.target.disabled=true;
      try{
        const result=await ops('qr',{amount:total,items});
        qrCarts[index]={...result,amount:total,basket};
        if(box.isConnected)qrControls(total);
      }catch(err){loadError(err);e.target.disabled=false}
    };
    return;
  }
  box.innerHTML=`<img style="max-width:100%" referrerpolicy="no-referrer" alt="Mã VietQR" src="${esc(existing.url)}"><strong>${esc(existing.code)} · ${money(total)}</strong><p role="status">Chờ xác nhận tiền vào…</p>`;
  const state=box.querySelector('p');
  const poll=async()=>{
    if(!state.isConnected||box.hidden)return;
    try{
      const r=await ops('check',{code:existing.code});
      if(r.paid){state.textContent='Đã nhận tiền. Kiểm tra và hoàn tất đơn.';return}
    }catch{state.textContent='Đang kết nối lại…'}
    setTimeout(poll,4000);
  };
  poll();
}

let installPrompt;
window.addEventListener('beforeinstallprompt',e=>{installPrompt=e});
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
try{if(localStorage.getItem('pv-theme')==='night')document.body.classList.add('night')}catch{}
