// Enroll tagged Direct landings. Keep homepage and sector assignments independent.
(() => {
  const script = document.currentScript;
  const sector = script?.dataset.experiment === 'sector-direct-v1';
  if (!sector && document.documentElement.dataset.experiment !== 'direct-v1') return;
  const key = sector ? 'molniya:sector-direct-v1' : 'molniya:direct-v1';
  const query = new URLSearchParams(location.search);
  const direct = !!query.get('yclid') ||
    (/^(yandex|yandex_direct|ya_direct)$/i.test(query.get('utm_source')) &&
     /^(cpc|ppc|paidsearch)$/i.test(query.get('utm_medium')));
  try {
    let variant = localStorage.getItem(key);
    if (!['A','B'].includes(variant)) {
      if (!direct) return;
      variant = Math.random() < .5 ? 'A' : 'B';
      localStorage.setItem(key, variant);
    }
    if (sector && variant === 'B') {
      const copy = script.closest('.sector-copy');
      const title = copy.querySelector('h1');
      const intro = copy.querySelector('.mt-hero-sub');
      const accent = document.createElement('span');
      accent.className = 'mt-hero-accent';
      accent.textContent = 'Сколько вы сэкономите?';
      title.replaceChildren('CRM для ' + script.dataset.industry + ' ', document.createElement('br'), accent);
      intro.id = 'sector-comparison';
      intro.textContent = 'Сравните стоимость вашей CRM с годовым тарифом «Молнии». Укажите расходы за месяц в калькуляторе ниже.';
    }
    document.documentElement.dataset.offer = variant;
    if (!direct) return;
    document.addEventListener('DOMContentLoaded', () => {
      const record = () => {
        if (document.hidden) return;
        document.removeEventListener('visibilitychange', record);
        const params = sector
          ? {sector_direct_v1: variant, sector_page_v1: location.pathname}
          : {home_direct_v1: variant};
        window.ym?.(110503215, 'params', params);
        window.ym?.(110503215, 'reachGoal', sector ? 'sector_offer_view' : 'home_offer_view');
      };
      if (document.hidden) document.addEventListener('visibilitychange', record);
      else record();
    });
  } catch { /* Keep the default offer when storage is unavailable. */ }
})();
