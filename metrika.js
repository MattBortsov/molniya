/* Yandex.Metrika counter — единственное место для ID счётчика. */
(function(m,e,t,r,i,k,a){
    m[i]=m[i]||function(){(m[i].a=m[i].a||[]).push(arguments)};
    m[i].l=1*new Date();
    for (var j = 0; j < document.scripts.length; j++) {if (document.scripts[j].src === r) { return; }}
    k=e.createElement(t),a=e.getElementsByTagName(t)[0],k.async=1,k.src=r,a.parentNode.insertBefore(k,a)
})(window, document,'script','https://mc.yandex.ru/metrika/tag.js?id=110503215', 'ym');

const paymentAnalytics = Boolean(document.querySelector("script[data-payment-analytics]"));
ym(110503215, 'init', {ssr:true, webvisor:!paymentAnalytics, clickmap:!paymentAnalytics, ecommerce:"dataLayer", referrer: document.referrer, url: location.href, accurateTrackBounce:true, trackLinks:true});

document.addEventListener('click', function (event) {
    const target = event.target;
    if (!(target instanceof Element)) return;
    const link = target.closest('a[href]');
    if (!link) return;

    const url = new URL(link.href, window.location.href);
    if (url.protocol === 'tel:') {
        ym(110503215, 'reachGoal', 'phone');
    } else if (url.protocol === 'mailto:') {
        ym(110503215, 'reachGoal', 'email');
    } else if (url.protocol === 'tg:' || url.hostname === 't.me' || url.hostname === 'telegram.me') {
        ym(110503215, 'reachGoal', 'telegram');
    }
}, true);
