"""Optional browser checks using Playwright, a local server and a throwaway DB."""
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_app import ApiTests, Client
from playwright.sync_api import sync_playwright


def check(browser,width,client):
    errors=[]
    p=browser.new_page(viewport=dict(width=width,height=850))
    p.set_default_timeout(5500)
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('response',lambda r:errors.append(r.url) if r.status>=400 else None)
    p.goto(client.base+'/')
    p.click('[aria-controls="sampleSale"]')
    p.click('#plusDemo')
    assert '112' in p.inner_text('#demoSum')
    p.click('[aria-controls="sampleReport"]')
    p.goto(client.base+'/register')
    p.fill('#password','example-pass')
    p.fill('#password_confirm','example-miss')
    assert 'Chưa khớp' in p.inner_text('.pv-match')
    p.context.add_cookies([dict(name=c.name,value=c.value,url=client.base) for c in client.cookies])
    p.goto(client.base+'/app')
    p.wait_for_selector('#goSale')

    def nav(key,marker):
        p.evaluate('key=>changePage(key)',key)
        p.wait_for_selector(marker)
        assert p.evaluate('document.documentElement.scrollWidth')<=width,key
        if os.getenv('SCREEN_DIR'):
            p.screenshot(path=str(Path(os.environ['SCREEN_DIR'])/f'{width}-{key}.png'))

    if width>1000:
        p.click('#headerQuickSearch')
        p.fill('#pvCommandInput','PAR-0427')
        p.press('#pvCommandInput','Enter')
        p.wait_for_selector('#inventorySearch')
        assert p.locator('[data-detail]').count()==1
    nav('inventory','#inventorySearch')
    for button,name in [('#productOpen','price'),('#stockOpen','cost')]:
        p.click(button)
        field=p.locator(f'input[name={name}]')
        field.fill('')
        field.press_sequentially('1234567')
        assert field.input_value()=='1.234.567'
        field.press('Backspace')
        assert field.input_value()=='123.456'
        p.click('#modalClose')
    p.select_option('#stockScope','expired')
    assert p.locator('[data-detail]').count()==1
    p.select_option('#stockScope','')
    p.fill('#inventorySearch','PAR-0427')
    assert p.locator('[data-detail]').count()==1
    if os.getenv('TEST_OCR'):
        import base64
        p.click('#ocrOpen')
        images=[]
        for code in ('12345','67890'):
            png=p.evaluate("""code=>{
                const c=document.createElement('canvas');c.width=900;c.height=240;
                const ctx=c.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,900,240);
                ctx.fillStyle='black';ctx.font='56px sans-serif';ctx.fillText('LOT '+code,50,90);
                ctx.fillText('EXP 12/11/2030',50,180);return c.toDataURL().split(',')[1];
            }""",code)
            images.append(dict(name=code+'.png',mimeType='image/png',buffer=base64.b64decode(png)))
        p.set_input_files('#ocrFile',images)
        p.click('#ocrRun')
        p.wait_for_selector('#labels',timeout=30000)
        assert '12345' in p.inner_text('#ocrResult')
        p.select_option('#labels','1')
        assert '67890' in p.inner_text('#ocrResult')
        p.click('#clearLabels')
        p.click('#modalClose')
    nav('sales','#saleSearch')
    p.fill('#saleSearch','8936000000106')
    p.press('#saleSearch','Enter')
    p.locator('#cashGiven').press_sequentially('10000')
    assert p.input_value('#cashGiven')=='10.000'
    p.fill('#saleSearch','8936000000106')
    p.press('#saleSearch','Enter')
    assert p.input_value('#cashGiven')=='10.000'
    p.locator('[data-dec]').first.click()
    p.select_option('#payMethod','transfer')
    assert not p.is_visible('#cashGiven')
    p.click('[data-cart="1"]')
    assert p.input_value('#cashGiven')==''
    p.click('[data-cart="0"]')
    assert p.input_value('#payMethod')=='transfer'
    assert p.input_value('#cashGiven')=='10.000'
    p.select_option('#payMethod','cash')
    for value in ('10.000','10000','10,000','10 000'):
        p.fill('#cashGiven',value)
        assert p.inner_text('#cashChange')=='Tiền trả lại 3.500 ₫'
    p.fill('#cashGiven','5.000')
    assert p.inner_text('#cashChange')=='Còn thiếu 1.500 ₫'
    p.fill('#cashGiven','10.00')
    assert 'Nhập số tiền' in p.inner_text('#cashChange')
    p.click('#cashExact')
    assert p.input_value('#cashGiven')=='6.500'
    assert p.inner_text('#cashChange')=='Tiền trả lại 0 ₫'
    p.click('[data-dec]')
    p.fill('#saleSearch','8936000000101')
    p.press('#saleSearch','Enter')
    p.fill('#cashGiven','50.000')
    assert '18' in p.inner_text('#cashChange')
    p.check('#saleVerified')
    p.click('#checkoutButton')
    p.wait_for_selector('#printReceipt')
    assert 'PAR-0427' in p.inner_text('#printReceipt')
    p.emulate_media(media='print')
    assert not p.locator('#sidebar').is_visible()
    assert p.locator('#printReceipt').is_visible()
    p.emulate_media(media='screen')
    p.click('#finishReceipt')
    nav('history','[data-sale]')
    p.locator('[data-sale]').first.click()
    p.click('#finishReceipt')
    nav('reports','.pv-series progress')
    p.click('#addExpense')
    p.fill('#amount','25000')
    p.fill('#reason','Điện nước')
    p.click('#ledger button')
    p.wait_for_selector('.finance:has-text("Điện nước")')
    with p.expect_download() as result:p.click('#downloadReport')
    assert 'Paracetamol' in result.value.path().read_text(encoding='utf-8-sig')
    p.click('[data-days="1"]')
    p.wait_for_function("document.querySelector('#period').elements.start.value===localDay(0)")
    nav('movements','#moveNext')
    p.select_option('[name=kind]','sale')
    p.fill('[name=q]','PAR-0427')
    p.click('#period button[type=submit],#period button:not([type])')
    p.wait_for_function("document.querySelector('.ws-table tbody').innerText.includes('Đơn bán')&&!document.querySelector('.ws-table tbody').innerText.includes('Tồn đầu')")
    nav('history','[data-sale]')
    p.locator('[data-sale]').first.click()
    p.select_option('#paper','58')
    p.click('#voidOrder')
    p.check('#undelivered')
    p.fill('#reason','Đơn thử nghiệm')
    with p.expect_response('**/api/sales/void') as response:
        p.click('#ledger button')
    assert response.value.ok
    p.wait_for_selector('#ledger',state='detached')
    nav('operations','#shift')
    p.click('#night')
    assert p.evaluate("document.body.classList.contains('night')")
    p.click('#night')
    p.click('#shift')
    p.fill('#opForm [name=amount]','50000')
    p.click('#opForm button')
    p.wait_for_selector('#shift:has-text("Chốt ca")')
    p.click('#shift')
    p.fill('#opForm [name=amount]','50000')
    p.click('#opForm button')
    p.wait_for_selector('#shift:has-text("Mở ca")')
    p.click('#xls')
    p.wait_for_selector('input[type=file]')
    p.click('#modalClose')
    nav('settings','#ocrHealth')
    p.on('dialog',lambda dlg:dlg.accept())
    p.click('[data-enable=true], [data-enable=false]')
    p.wait_for_selector('[data-enable=true]')
    p.click('[data-enable=true]')
    p.wait_for_selector('[data-enable=false]')
    nav('copilot','#copilotText')
    p.fill('#copilotText','Công nợ nhà cung cấp?')
    p.click('#askCopilot')
    p.wait_for_selector('.msg.bot:has-text("hóa đơn")')
    p.evaluate("async()=>{await navigator.serviceWorker.ready}")
    p.reload()
    p.wait_for_selector('#copilotText')
    assert p.evaluate("async()=> (await caches.keys()).includes('pharmora-offline-v1')")
    assert not errors,errors
    p.close()
    print('PASS',width)


if __name__=='__main__':
    ApiTests.setUpClass()
    try:
        a=Client(ApiTests.base)
        a.register('browser@test.vn','Nhà thuốc An Bình',True)
        assert a.req('/api/users',dict(email='staff@test.vn',full_name='Nhân viên',password='demo-12345678'),'POST')[0]==201
        with sync_playwright() as pl:
            b=pl.chromium.launch(executable_path=os.getenv('CHROMIUM'))
            for width in (1366,390):check(b,width,a)
            b.close()
    finally:
        ApiTests.tearDownClass()
