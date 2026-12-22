(() => {
  const el = id => document.getElementById(id);
  const input = el('crm-fee');
  const comparison = el('sector-comparison');
  const fallback = comparison?.textContent;
  const exampleFee = Number(input.defaultValue.replace(/\s/g, ''));
  const presets = document.querySelectorAll('[data-fee]');
  const format = new Intl.NumberFormat('ru-RU');
  const money = value => format.format(value) + ' ₽';
  const goal = name => { try { window.ym?.(110503215, 'reachGoal', name); } catch (_) {} };
  const deadline = Date.parse('2027-01-01T00:00:00+03:00');
  let plan, interacted = false, counted = false;

  function render() {
    const raw = input.value.replace(/\s/g, '');
    const valid = /^\d{1,7}$/.test(raw);
    const fee = Number(raw);
    presets.forEach(btn => btn.setAttribute('aria-pressed', String(valid && fee === Number(btn.dataset.fee))));
    input.setAttribute('aria-invalid', String(!valid));
    el('saving-bars').hidden = !plan || !valid;
    el('saving-percent').hidden = true;
    if (!plan || !valid) {
      el('saving-label').textContent = !valid ? 'Введите сумму от 0 до 9 999 999 ₽ без копеек' : 'Сравнение расходов';
      el('saving-rub').textContent = '—';
      el('saving-note').textContent = plan ? 'Укажите стоимость подписки за один месяц.' : 'Уточняем стоимость годового тарифа…';
      return;
    }
    const months = plan.paid_months + plan.bonus_months;
    const cost = plan.amount_kopecks / 100;
    const total = fee * months;
    const delta = total - cost;
    const result = delta > 0 ? 'Ваша экономия' : delta < 0 ? 'Ваша CRM дешевле' : 'Стоимость одинакова';
    el('saving-label').textContent = result + ' за ' + months + ' месяцев';
    el('saving-rub').textContent = money(Math.abs(delta));
    if (delta > 0) {
      const pct = Math.min(99.9, Math.round(delta / total * 1000) / 10);
      el('saving-percent').textContent = pct ? '−' + format.format(pct) + '%' : '< 0,1%';
      el('saving-percent').hidden = false;
    }
    el('saving-current').textContent = money(total);
    el('saving-price').textContent = money(cost);
    const max = Math.max(cost, total);
    el('bar-current').style.width = 100 * total / max + '%';
    el('bar-price').style.width = 100 * cost / max + '%';
    el('saving-note').textContent = (plan.bonus_months ? 'До 31 декабря 2026 года — 12 месяцев + 3 в подарок. ' : '') +
      'Один платёж ' + money(cost) + ' за ' + months + ' месяцев. Это ≈ ' + money(Math.round(cost/months)) + ' в месяц.';
    if (interacted && !counted) { counted = true; goal('savings_calculated'); }
  }

  let loading = false, failed = false;
  async function load() {
    if (loading) return;
    loading = true;
    failed = false;
    plan = null;
    const heroPrice = el('hero-price');
    if (comparison) comparison.textContent = fallback;
    if (heroPrice) heroPrice.textContent = '';
    render();
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch('/api/payments/plans', {cache:'no-store', signal:controller.signal});
      if (!response.ok) throw Error();
      const annual = (await response.json()).plans.find(p => p.id === 'molniya_12');
      if (!Number.isSafeInteger(annual.amount_kopecks) || annual.amount_kopecks <= 0 ||
          annual.paid_months !== 12 || ![0,3].includes(annual.bonus_months)) throw Error();
      plan = annual;
      if (comparison) {
        const months = plan.paid_months + plan.bonus_months;
        const cost = plan.amount_kopecks / 100;
        const savings = exampleFee * months - cost;
        if (savings > 0) {
          comparison.textContent = 'Если вы платите за CRM ' + money(exampleFee) +
            ' в месяц, за ' + months + ' месяцев с «Молнией» вы сэкономите ' +
            money(savings) + ' на подписке. Один платёж за весь срок — ' + money(cost) + '.';
        }
      }
      if (heroPrice) heroPrice.textContent = ' Годовой тариф — ' + money(plan.amount_kopecks / 100) +
        ' за ' + (12 + plan.bonus_months) + ' месяцев (≈ ' +
        money(Math.round(plan.amount_kopecks / 100 / (12 + plan.bonus_months))) + ' в месяц).';
      render();
    } catch {
      failed = true;
      el('saving-note').textContent = 'Не удалось загрузить тариф. ';
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.textContent = 'Повторить';
      retry.onclick = load;
      el('saving-note').append(retry);
    } finally { clearTimeout(timeout); loading = false; }
  }
  function change() {
    interacted = true;
    if (failed) load(); else render();
  }
  input.oninput = change;
  input.onfocus = () => input.select();
  input.onblur = () => {
    const raw = input.value.replace(/\s/g, '');
    if (/^\d{1,7}$/.test(raw)) input.value = format.format(Number(raw));
  };
  presets.forEach(btn => btn.onclick = () => { input.value = format.format(Number(btn.dataset.fee)); change(); });
  document.querySelector('.saving-actions a').onclick = () => goal('savings_pricing');
  document.querySelector('.saving-actions a:last-child').onclick = () => goal('savings_consult');
  document.querySelector('.saving-hero-actions a:last-child')?.addEventListener('click', () => goal('savings_open'));
  load();
  const left = deadline - Date.now();
  if (left > 0 && left < 2147483647) setTimeout(load, left + 500);
  window.addEventListener('pageshow', e => { if (e.persisted) load(); });
})();
