// Loaded before the homepage headline. Only enroll tagged Direct landings.
(() => {
  if (document.documentElement.dataset.experiment !== 'direct-v1') return;
  const key = 'molniya:direct-v1';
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
    document.documentElement.dataset.offer = variant;
    if (!direct) return;
    document.addEventListener('DOMContentLoaded', () => {
      const record = () => {
        if (document.hidden) return;
        document.removeEventListener('visibilitychange', record);
        window.ym?.(110503215, 'params', {home_direct_v1:variant});
        window.ym?.(110503215, 'reachGoal', 'home_offer_view');
      };
      if (document.hidden) document.addEventListener('visibilitychange', record);
      else record();
    });
  } catch { /* Keep the default offer when storage is unavailable. */ }
})();
