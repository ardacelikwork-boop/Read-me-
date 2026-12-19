const { chromium } = require('/opt/node-tools/node_modules/playwright');
let ok = 0, bad = 0; const t = (n, c) => { c ? ok++ : (bad++, console.log('FAIL', n)); };
(async () => {
  const b = await chromium.launch();
  for (const w of [360, 1280]) {
    const ctx = await b.newContext({ viewport: { width: w, height: 860 } }); const p = await ctx.newPage(); const errs = [];
    p.on('pageerror', e => errs.push(String(e))); p.on('console', m => m.type() === 'error' && errs.push(m.text()));
    await p.goto('file:///home/user/v7/founders-preview.html'); await p.evaluate(() => localStorage.clear()); await p.reload();
    await p.click('#b-login'); await p.click('#b-send');
    const code = (await p.textContent('#m2')).match(/\d{6}/)[0]; await p.fill('#ccode', code); await p.click('#b-verify');
    await p.click('#b-order'); await p.waitForSelector('#earn.is-num', { timeout: 5000 });
    t(w + ' earn number', (await p.textContent('#earn-no')) === '001');
    if (w === 360) await p.screenshot({ path: 'shot-earn-360.jpg', type: 'jpeg', quality: 70 });
    await p.click('#b-earn'); t(w + ' thank-you', (await p.textContent('#t-no')).includes('001 / 100'));
    await p.click('[data-goto=kart]'); await p.waitForTimeout(1800);
    t(w + ' card name', (await p.textContent('#k-name')) === 'Elena Hart');
    await p.screenshot({ path: `shot-card-${w}.jpg`, type: 'jpeg', quality: 72, fullPage: true });
    await p.click('[data-flip]'); await p.waitForTimeout(900);
    t(w + ' qr drawn', (await p.$$eval('[data-qr-slot] svg', x => x.length)) === 1);
    if (w === 1280) await p.screenshot({ path: 'shot-qr-1280.jpg', type: 'jpeg', quality: 72 });
    // second order same customer
    await p.click('[data-v=akis]'); await p.click('#b-order'); t(w + ' no second card', (await p.textContent('#m3')).includes('already hold'));
    // lab
    await p.click('[data-v=lab]');
    for (const s of ['fill', 'burst', 'dupcust', 'dupphone', 'dupevent', 'cancel', 'refund', 'partial', 'shipped', 'final', 'guest']) await p.click(`[data-s=${s}]`);
    const lab = await p.textContent('#lablog'); 
    t(w + ' burst no dup', /tekrar eden numara: 0/.test(lab)); t(w + ' closed', /kayıt kapandı/.test(lab));
    t(w + ' dupphone', /reddedildi \(phone_in_use\)/.test(lab)); t(w + ' dupevent', /ikinci yok sayıldı/.test(lab));
    t(w + ' cancel', /removed_number_released\. Sıradaki müşteri: No\./.test(lab)); t(w + ' shipped final keeps card', /kart: shipped · USPS SIM-.*kept_final/.test(lab));
    t(w + ' final', /kept_final/.test(lab)); t(w + ' guest', /guest_checkout · Test siparişi: test_order/.test(lab));
    // V7 scenarios
    await p.click('[data-s=reset]');
    for (const s of ['early', 'cancelfirst', 'refundfirst', 'badfin', 'waitcancel', 'neworderevt', 'race', 'secondcard', 'lostcard', 'holderphone', 'wrongcode', 'ratelimit', 'nonus']) await p.click(`[data-s=${s}]`);
    const v7 = await p.textContent('#lablog');
    t(w + ' v7 no unexpected', !/BEKLENMEYEN/.test(v7));
    t(w + ' v7 early card refused', /reddedildi \(not_final\)/.test(v7));
    t(w + ' v7 cancel first', /İptal önce, ödeme sonra: numara verilmedi \(cancelled\)/.test(v7));
    t(w + ' v7 refund first', /Tam iade önce, ödeme sonra: numara verilmedi \(refunded_below_minimum\)/.test(v7));
    t(w + ' v7 bad financial', /refunded: financial_refunded · voided: financial_voided · pending: financial_pending/.test(v7));
    t(w + ' v7 wait cancel', /Telefon beklerken iptal, sonra doğrulama: numara verilmedi/.test(v7));
    t(w + ' v7 same order new event', /ikinci duplicate_order/.test(v7));
    t(w + ' v7 race', /kalıcı yeni üye 0 \(beklenen 0\)/.test(v7));
    t(w + ' v7 second card', /ikinci kart: reddedildi \((card_exists|card_already_issued)\)/.test(v7));
    t(w + ' v7 lost card', /QR iptal, yeni AWF-\d{3}-[0-9A-F]{6} QR geçerli\. İkinci yenileme: reddedildi \(replacement_limit\)/.test(v7));
    t(w + ' v7 holder phone', /yeniden açılan hesap\): reddedildi \(phone_in_use\)/.test(v7));
    t(w + ' v7 wrong code lock', /doğru kod: too_many_attempts\. 1 saat sonra: doğrulandı/.test(v7));
    t(w + ' v7 rate limit', /gönderildi · cooldown · gönderildi · gönderildi · rate_limited/.test(v7));
    t(w + ' v7 non-US', /phone_not_us.*phone_not_us/.test(v7));
    await p.click('[data-v=panel]');
    t(w + ' counter text', /numbers remaining|have been claimed/.test(await p.textContent('#ctr-text')));
    t(w + ' card history rows', (await p.$$eval('#cardlog tr', x => x.length)) >= 5);
    t(w + ' tracking shown', /USPS SIM-/.test(await p.textContent('#cardlog')));
    await p.selectOption('#role', 'viewer'); await p.click('#b-copy');
    t(w + ' viewer cannot export', /Reddedildi/.test(await p.textContent('#m-csv')));
    t(w + ' viewer no card buttons', (await p.$$('#rows [data-card]')).length === 0);
    t(w + ' audit logged refusal', /reddedildi/.test(await p.textContent('#audit')));
    await p.selectOption('#role', 'owner');
    const st = await p.$$eval('.pv-kpi', k => k.map(x => x.textContent));
    t(w + ' members<=100', +st[0].match(/\d+/)[0] <= 100);
    const nums = await p.$$eval('#rows tr td:first-child', x => x.map(y => y.textContent));
    t(w + ' unique numbers', new Set(nums).size === nums.length);
    await p.click('[data-v=dogrula]'); await p.click('#b-scan'); t(w + ' verify', (await p.textContent('#v-box')).includes('Founder '));
    const vtxt = await p.textContent('#v-box'); t(w + ' verify no name', !vtxt.includes('Elena') && !/\+1|415/.test(vtxt));
    await p.click('#b-forged'); t(w + ' forged', (await p.textContent('#v-box')).includes('Not recognised'));
    for (const v of ['akis', 'kart', 'tesekkur', 'dogrula', 'panel', 'lab', 'eposta']) {
      await p.click(`[data-v=${v}]`);
      const sw = await p.evaluate(() => document.documentElement.scrollWidth); t(w + ' ' + v + ' no overflow ' + sw, sw <= w);
    }
    if (w === 360) { await p.click('[data-v=panel]'); await p.screenshot({ path: 'shot-panel-360.jpg', type: 'jpeg', quality: 70 }); await p.click('[data-v=eposta]'); await p.screenshot({ path: 'shot-mail-360.jpg', type: 'jpeg', quality: 70, fullPage: true }); }
    t(w + ' no errors ' + errs.join('|'), errs.length === 0);
    await ctx.close();
  }
  await b.close(); console.log('preview:', ok + '/' + (ok + bad));
})();
