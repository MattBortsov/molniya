"""Reuse the homepage calculator and common sections without copying changes by hand."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def build():
    home = (ROOT / 'index.html').read_text()
    top = home[:home.index('      <section class="mt-hero ')]
    top = re.sub(r' data-experiment="[^"]+"', '', top).replace('  <script src="/experiment.js?v=1"></script>\n', '')
    top = top.replace('Молния Тех — онлайн-запись 24/7 и CRM для бизнеса в сфере услуг',
                      'Калькулятор экономии на CRM — переход на «Молнию»')
    top = re.sub(r'((?:name="description"|(?:og|twitter):description") content=")[^"]+',
                 r'\1Сравните расходы на текущую CRM с годовым тарифом «Молнии». Рассчитайте разницу в рублях и узнайте, как перенести клиентскую базу и записи.', top)
    top = top.replace('href="https://molniya-tech.ru/"', 'href="https://molniya-tech.ru/economy"')
    top = top.replace('content="https://molniya-tech.ru/"', 'content="https://molniya-tech.ru/economy"')
    top = re.sub(r'  <script type="application/ld\+json">.*?</script>', '', top, flags=re.S)
    top = top.replace('</head>', """  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "WebPage",
    "name": "Калькулятор экономии на CRM — переход на «Молнию»",
    "url": "https://molniya-tech.ru/economy",
    "inLanguage": "ru"
  }
  </script>
</head>""")
    calc = home[home.index('      <section class="savings"'):home.index('        <p class="saving-more">')]
    calc = calc.replace('Калькулятор экономии', 'Калькулятор расходов на CRM')
    calc = calc.replace('<h2 id="saving-title">Сколько можно <em>сэкономить на CRM?</em></h2>',
                        '<h1 id="saving-title">Сколько вы <em>переплачиваете за CRM?</em></h1>')
    guide = """
      <section class="saving-guide">
        <h2>Что учесть при переходе на другую CRM</h2>
        <ol>
          <li><b>01</b><h3>Сравните расходы</h3><p>Возьмите сумму из последнего счёта. Включите платные модули, если они заменяются функциями «Молнии». Отдельно учтите расходы на переход.</p></li>
          <li><b>02</b><h3>Проверьте функции</h3><p>Создайте запись, откройте карточку клиента и рассчитайте зарплату сотрудника. За 14 бесплатных дней проверьте, подходит ли CRM вашей команде.</p></li>
          <li><b>03</b><h3>Спланируйте перенос</h3><p>Покажите нам пример выгрузки. Вместе определим, какие данные можно перенести, и выберем удобную дату перехода.</p></li>
        </ol>
      </section>
    </main>
"""
    migration = home[home.index('      <section id="migration"'):]
    migration = migration[:migration.index('</section>') + len('</section>')]
    footer = home[home.index('      <!-- FOOTER -->'):]
    page = top + '    <main class="saving-landing">\n' + calc + guide + migration + '\n' + footer
    (ROOT / 'economy.html').write_text(page)


if __name__ == '__main__':
    build()
