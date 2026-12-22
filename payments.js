(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const api = "/api/payments";
  let csrf;
  async function request(route, data, key, signal) {
    const headers = {"Content-Type":"application/json", "X-CSRF-Token":csrf || ""};
    if (key) headers["Idempotency-Key"] = key;
    const response = await fetch(api + route, {method:"POST", headers, body:JSON.stringify(data), cache:"no-store", signal});
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      const failure = new Error(error.message || "Сервис временно недоступен. Попробуйте позже."); failure.status=response.status; failure.code=error.code; throw failure;
    }
    return route === "/invoice" ? response.blob() : response.json();
  }
  async function session() { csrf = (await request("/session", {})).csrf; }
  const rubles = kop => new Intl.NumberFormat("ru-RU", {maximumFractionDigits:0}).format(kop/100) + " ₽";
  const refKey = "molniya-payment-ref";
  const keyKey = "molniya-payment-idempotency";
  const random = () => Array.from(crypto.getRandomValues(new Uint8Array(24)), b => b.toString(16).padStart(2,"0")).join("");
  let locked = false;
  function goal(name, params = {}) {
    if (typeof window.ym === "function") {
      try { window.ym(110503215, "reachGoal", name, params); } catch (_) {}
    }
  }
  function goalOnce(name, ref, params) {
    const key = "molniya-goal-" + name + "-" + ref;
    if (sessionStorage.getItem(key)) return;
    if (typeof window.ym !== "function") return;
    goal(name, params);
    sessionStorage.setItem(key, "1");
  }

  if (document.querySelector("[data-payment-checkout]")) {
    let catalog, second = false, payerRef = null, payerInn = "", timer, sequence = 0;
    const selected = name => document.querySelector('input[name="' + name + '"]:checked').value;
    const isBusiness = () => selected("payer") === "business";
    function error(message = "") { $("payError").textContent = message; $("payError").hidden = !message; }
    function render() {
      if (!catalog) return;
      const plan = catalog.plans.find(p => p.id === "molniya_" + selected("term"));
      const method = selected("method");
      const allowed = catalog.methods[selected("payer")];
      const total = plan.paid_months + plan.bonus_months;
      $("duration").textContent = total + " месяцев";
      $("ticks").replaceChildren(...Array.from({length:total}, (_, i) => {
        const mark = document.createElement("i"); if (i >= plan.paid_months) mark.className = "extra"; return mark;
      }));
      $("extra").hidden = !plan.bonus_months;
      $("period").textContent = plan.paid_months === 12 ? "1 год" : "2 года";
      $("rowLabel").textContent = second ? "Способ оплаты" : "Плательщик";
      $("how").textContent = second ? (method === "card" ? "Банковская карта" : "По счёту") : (isBusiness() ? "Юрлицо или ИП" : "Физическое лицо");
      $("total").hidden = second;
      $("price").textContent = second ? "" : rubles(plan.amount_kopecks);
      $("action").textContent = second ? (method === "card" ? "Оплатить" : "Выставить счёт") : "Перейти к оформлению";
      $("business").hidden = !isBusiness();
      $("inn").disabled = !isBusiness();
      $("who").textContent = isBusiness() ? "Контактное лицо" : (method === "invoice" ? "ФИО плательщика" : "Имя");
      $("reason").textContent = method === "invoice" ? "Счёт можно скачать. Также отправим его на почту." : "После подтверждения оплаты менеджер свяжется с вами.";
      document.querySelectorAll('input[name="method"]').forEach(el => { el.disabled = !allowed[el.value]; });
      $("hint").textContent = second ? "Без автоматических списаний" : "Картой или по счёту · Без автоматических списаний";
      $("dock-price").textContent = rubles(plan.amount_kopecks);
      $("dock-term").textContent = total + " месяцев";
      $("pricing-recap").textContent = total + " месяцев за " + rubles(plan.amount_kopecks);
      $("go").disabled = locked || (!second ? !Object.values(allowed).some(Boolean) :
        !allowed[method] || (isBusiness() && !payerRef && !manual));
      $("dock-go").disabled = $("end-go").disabled = $("go").disabled;
      updateDock();
    }
    let payerRequest, manualTimer, manual = false;
    function clearPayer() {
      sequence++;
      payerRequest?.abort();
      clearTimeout(timer);
      clearTimeout(manualTimer);
      payerRef = null;
      payerInn = "";
      manual = false;
      $("manualFields").hidden = true;
      $("payerName").disabled = $("payerKpp").disabled = true;
      $("payerName").value = $("payerKpp").value = "";
      $("found").textContent = ""; $("reg").textContent = ""; $("lookup").hidden = true; $("retryInn").hidden = true;
    }
    function scheduleLookup(delay = 0) {
      clearPayer();
      error();
      render();
      const inn = $("inn").value.trim();
      if (!isBusiness() || !/^\d{10}(?:\d{2})?$/.test(inn)) return;
      const serial = sequence;
      payerInn = inn;
      manualTimer = setTimeout(() => showManualFields(serial), 5000);
      timer = setTimeout(() => lookup(inn, serial), delay);
    }
    async function lookup(inn, serial) {
      $("lookup").hidden = false;
      $("reg").textContent = "Проверяем ИНН…";
      const controller = new AbortController();
      payerRequest = controller;
      try {
        const result = await request("/payer", {inn}, undefined, controller.signal);
        if (serial !== sequence || $("inn").value.trim() !== inn || !isBusiness()) return;
        if (!result.payer_ref || result.inn !== inn) throw new Error();
        clearTimeout(manualTimer);
        $("retryInn").hidden = true;
        payerRef = result.payer_ref;
        $("found").textContent = result.name;
        $("reg").textContent = result.kpp ? "КПП " + result.kpp : "Индивидуальный предприниматель";
      } catch (err) {
        if (serial !== sequence) return;
        if (err.status >= 400 && err.status < 500 && ![408,429].includes(err.status) && err.code !== "incomplete_payer") {
          clearTimeout(manualTimer);
        }
        $("reg").textContent = err.status ? err.message : "Не удалось получить ответ. Проверьте подключение к сайту.";
        $("retryInn").hidden = false;
      } finally {
        if (payerRequest === controller) payerRequest = null;
      }
      render();
    }
    function showManualFields(serial) {
      if (serial !== sequence || payerRef || !isBusiness() || payerInn !== $("inn").value.trim()) return;
      sequence++;
      payerRequest?.abort();
      manual = true;
      const company = payerInn.length === 10;
      $("lookup").hidden = $("retryInn").hidden = false;
      $("manualFields").hidden = $("payerName").disabled = false;
      $("kppField").hidden = $("payerKpp").disabled = !company;
      $("payerNameLabel").textContent = company ? "Наименование организации" : "ФИО предпринимателя";
      $("payerName").placeholder = company ? "ООО «Название»" : "Иванов Иван Иванович";
      $("reg").textContent = company
        ? "Не удалось автоматически найти организацию. Проверьте ИНН. Если он верный, укажите название и КПП."
        : "Не удалось автоматически найти ИП. Проверьте ИНН. Если он верный, укажите ФИО предпринимателя.";
      render();
    }
    function payerData() {
      if (!isBusiness()) return {group:"person"};
      const payer = {group:"business", inn:payerInn};
      if (!manual) return {...payer, payer_ref:payerRef};
      payer.source = "manual";
      payer.name = $("payerName").value.trim();
      if (payerInn.length === 10) payer.kpp = $("payerKpp").value;
      return payer;
    }
    function step(details, push = true) {
      second = details; $("pricing").hidden = details; $("details").hidden = !details;
      for (const id of ["pricing-content", "pricing-faq", "pricing-end"]) $(id).hidden = details;
      document.querySelector("[data-payment-checkout]").classList.toggle("is-details", details);
      if (push) history.pushState(null,"",details ? "#details" : location.pathname);
      error(); render();
      document.querySelector(details ? "#details h2" : "#pricing h1")?.focus({preventScroll:true});
      window.scrollTo({top:0,behavior:"instant"});
    }
    function updateDock() {
      const show = !second && window.matchMedia("(max-width: 920px)").matches &&
        $("go").getBoundingClientRect().bottom < 0 &&
        $("pricing-end").getBoundingClientRect().top > window.innerHeight;
      $("pricing-dock").hidden = !show;
      document.body.classList.toggle("pricing-dock-visible", show);
    }
    let ticking = false;
    function scheduleDock() {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => { ticking = false; updateDock(); });
    }
    window.addEventListener("scroll", scheduleDock, {passive: true});
    window.addEventListener("resize", scheduleDock);
    for (const id of ["dock-go", "end-go"]) $(id).onclick = () => $("go").click();
    document.querySelectorAll("[data-preview]").forEach(button => {
      button.onclick = () => {
        document.querySelectorAll("[data-preview]").forEach(tab => {
          const active = tab === button;
          tab.setAttribute("aria-pressed", String(active));
          $("preview-" + tab.dataset.preview).hidden = !active;
        });
      };
    });
    document.querySelectorAll('a[href="#pricing"]').forEach(link => {
      link.addEventListener("click", event => {
        if (second) {
          event.preventDefault();
          step(false);
        }
      });
    });
    window.addEventListener("popstate", () => step(location.hash === "#details", false));
    $("back").onclick = () => step(false);
    $("inn").oninput = () => scheduleLookup(400);
    $("retryInn").onclick = () => scheduleLookup();
    document.querySelectorAll('input[name="term"],input[name="payer"],input[name="method"]').forEach(el => {
      el.onchange = () => {
        if (el.checked && (el.name === "term" || el.name === "method")) {
          goal(el.name === "term" ? "pricing_term_selected" : "pricing_method_selected", {value:el.value});
        }
        error(); if (!isBusiness()) { $("inn").value=""; clearPayer(); } render(); };
    });
    $("go").onclick = async () => {
      if (!second) { goal("pricing_checkout", {term:selected("term"), payer:selected("payer")}); step(true); return; }
      if (locked) return;
      if (isBusiness() && payerInn !== $("inn").value.trim()) { scheduleLookup(); return; }
      for (const id of ["name","phone","email","payerName","payerKpp","terms","privacy"]) {
        if (!$(id).reportValidity()) { $(id).focus(); return; }
      }
      if (isBusiness() && !payerRef && !manual) return;
      locked = true; error(); render();
      const data = {plan_id:"molniya_"+selected("term"),catalog_version:catalog.catalog_version,method:selected("method"),
        contact:{name:$("name").value,phone:$("phone").value,email:$("email").value},
        payer:payerData(),
        terms_version:catalog.terms_version,privacy_version:catalog.privacy_version,terms_accepted:true,privacy_accepted:true};
      try {
        let key = sessionStorage.getItem(keyKey);
        if (!key) { key = random(); sessionStorage.setItem(keyKey,key); }
        const order = await request("/orders",data,key);
        sessionStorage.setItem(refKey,order.ref);
        goalOnce("pricing_order_created", order.ref, {term:selected("term"), method:selected("method")});
        await proceed(order.ref);
      } catch (err) {
        if (sessionStorage.getItem(refKey)) location.assign("/payment/status");
        else { if ([400,403,409,422,429].includes(err.status)) sessionStorage.removeItem(keyKey); error(err.message); }
      } finally { locked=false; render(); }
    };
    async function proceed(ref) {
      const payment=await request("/pay",{ref},random());
      if (payment.action === "redirect") location.assign(payment.payment_url);
      else location.assign("/payment/status");
    }
    (async () => {
      try {
        catalog=await fetch(api+"/plans",{cache:"no-store"}).then(r => {if(!r.ok) throw new Error("Тарифы временно недоступны"); return r.json();});
        const annual = catalog.plans.find(p => p.id === "molniya_12");
        if (annual.bonus_months) {
          const input = document.querySelector('input[name="term"][value="12"]');
          const tile = input.closest(".tile");
          const months = annual.paid_months + annual.bonus_months;
          tile.querySelector(".head").append(document.querySelector('.tile .bonus').cloneNode(true));
          tile.querySelector(".muted").textContent = months + " месяцев доступа";
          tile.querySelector("small").textContent = "≈ " + rubles(annual.amount_kopecks / months) + " в месяц";
          document.querySelector(".plan-note").textContent = "До 31 декабря 2026 года включительно к году доступа дарим 3 месяца. Оплата сразу за весь срок.";
          input.checked = true;
        } else if (new URLSearchParams(location.search).get("plan") === "12") {
          document.querySelector('input[name="term"][value="12"]').checked = true;
          error("Акция завершилась. Проверьте срок доступа перед оплатой.");
        }
        await session();
        if (sessionStorage.getItem(refKey)) {
          const current=await request("/status",{ref:sessionStorage.getItem(refKey)}).catch(()=>null);
          if (current && ["created","pending","paid"].includes(current.state)) { location.assign("/payment/status"); return; }
        }
        if (sessionStorage.getItem(refKey)) { location.assign("/payment/status"); return; }
        history.replaceState(null,"",location.pathname); render(); goal("pricing_view");
        if (!Object.values(catalog.methods.person).some(Boolean) && !Object.values(catalog.methods.business).some(Boolean)) error("Онлайн-оплата пока недоступна. Оставьте заявку на подключение.");
      } catch (err) { error(err.message); }
    })();
  }

  if (document.querySelector("[data-payment-result]")) {
    const ref = sessionStorage.getItem(refKey);
    let polls = 0;
    function show(message, text) { $("heading").textContent=message; $("message").textContent=text; }
    async function check() {
      if (!ref) { show("Заказ не найден","Откройте страницу тарифов или свяжитесь с нами."); return; }
      try {
        const order=await request("/status",{ref});
        $("summary").textContent=order.total_months+" месяцев"+(order.bonus_months?" ("+order.paid_months+" + "+order.bonus_months+" в подарок)":"");
        $("sum").textContent=rubles(order.amount_kopecks);
        $("number").textContent=order.invoice_number || order.number;
        $("receipt").hidden=false;
        $("download").hidden=!order.invoice_ready;
        $("resume").hidden=!(order.can_resume || ["created","failed"].includes(order.state));
        if (order.state==="paid") {
          if (location.pathname!=="/payment/success") { location.replace("/payment/success"); return; }
          goalOnce("pricing_paid", ref, {order_price: order.amount_kopecks / 100, currency:"RUB", method:order.method});
          show("Оплата прошла успешно","Менеджер свяжется с вами и подключит вас к «Молнии».");
        } else if (order.state==="failed") show("Оплата не прошла","Можно попробовать ещё раз.");
        else if (order.state==="refunded" || order.state==="partially_refunded") show("Возврат оплаты","Свяжитесь с менеджером, если у вас есть вопросы.");
        else if(order.stale_link) show("Платёжная ссылка устарела","Если вы ещё не платили, нажмите «Вернуться к тарифам» и оформите новый заказ. Если уже оплатили, проверьте статус.");
        else if(order.invoice_ready) {
          goalOnce("pricing_invoice_issued", ref, {method:order.method});
          show("Счёт успешно сформирован", (order.email_sent?"Мы отправили счёт на вашу электронную почту. ":"Скачайте счёт для оплаты. ")+"После поступления денег менеджер свяжется с вами.");
        }
        else show("Ожидаем подтверждение","Если вы уже оплатили, дождитесь подтверждения банка. Повторно платить не нужно.");
        if (order.method==="card" && order.state==="pending" && polls++<6) setTimeout(check,10000);
      } catch (err) { show("Не удалось проверить заказ",err.message); }
    }
    $("check").onclick=check;
    $("download").onclick=async () => {
      try {
        const blob=await request("/invoice",{ref}); const url=URL.createObjectURL(blob);
        const a=document.createElement("a"); a.href=url; a.download="Счёт-Молния.pdf"; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
      } catch(err) { $("message").textContent=err.message; }
    };
    $("resume").onclick=async () => {
      $("resume").disabled=true;
      try { const r=await request("/pay",{ref},random()); if(r.action==="redirect") location.assign(r.payment_url); else check(); }
      catch(err) { $("message").textContent=err.message; }
      finally { $("resume").disabled=false; }
    };
    $("newOrder").onclick=()=>{ sessionStorage.removeItem(refKey); sessionStorage.removeItem(keyKey); location.assign("/pricing"); };
    session().then(check).catch(err=>show("Не удалось проверить заказ",err.message));
  }
})();
