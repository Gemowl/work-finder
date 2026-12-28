# Россия

Проверено 28.12.2026 из Грузии. Как читать таблицы - `sources/README.md`.

## Открыто для программ

| Сайт | Ссылка | Что там и как искать |
|---|---|---|
| Работа России, открытые данные | `https://opendata.trudvsem.ru/api/v1/vacancies?text={слово}&limit=50&offset=0` | Государственная база, все профессии: «водитель мусоровоза» 92, «нейрохирург» 834. Отвечает 15-75 секунд. Один регион: `/vacancies/region/63?text=…`, номер из двух цифр. С жильём: `&accommodation=true`. `offset` - номер страницы с нуля. `salary_min` часто оклад без надбавок. Ссылка для человека в `vac_url` |
| ФарПост | `https://www.farpost.ru/rabota/vacansii/?query={слово}` | Дальний Восток и Сибирь, рабочие профессии; слева счётчики по точным названиям |
| SuperJob | `https://www.superjob.ru/vakansii/voditel-musorovoza.html` | Открыты страницы профессий, название латиницей через дефис; без города показывает Москву, город в начале адреса: `https://samara.superjob.ru/vakansii/…`. Поиск по словам закрыт |
| ВахтаФорум | `https://vahtaforum.ru/vakansii` | Вахта: производство, склады, стройка. Есть разделы `/professii` и `/goroda` |
| Хабр Карьера | `https://career.habr.com/vacancies?q={слово}&type=all` | ИТ, аналитика, дизайн, поддержка. То же лентой: `/vacancies/rss?q=…` |
| getmatch | `https://getmatch.ru/vacancies` | ИТ, зарплаты указаны. Фильтра в адресе нет |
| Geekjob | `https://geekjob.ru/vacancies` | ИТ и реклама. Фильтра в адресе нет |
| Freelance.ru | `https://freelance.ru/task?q={слово}` | Разовые заказы |
| FL.ru | `https://www.fl.ru/projects/` | Лента свежих заказов. Поиск и RSS закрыты |
| Яндекс Смена | `https://smena.yandex.ru/` | Смены в магазинах и на складах: условия и города, сами смены в приложении |
| MyGig | `https://mygig.ru/` | То же, выплата после смены. Сами смены в приложении |
| Layboard | `https://layboard.com/vakansii/germaniya` | Работа за границей по-русски, страна в адресе. Много посредников: проверяй лицензию и не плати за трудоустройство |

## Законы, документы, работодатели

| Что | Ссылка |
|---|---|
| Трудовой кодекс | `https://www.consultant.ru/document/cons_doc_LAW_34683/` |
| Категории прав, статья 25 | `https://www.consultant.ru/document/cons_doc_LAW_8585/` |
| Кто может работать врачом и медсестрой, статья 69 | `https://www.consultant.ru/document/cons_doc_LAW_121895/` |
| Аккредитация медиков | `https://fmza.ru/` |
| Иностранное медицинское образование | `https://roszdravnadzor.gov.ru/services/foreign` |
| Самозанятые | `https://npd.nalog.ru/` |
| Земский учитель, выплата за переезд | `https://zemteacher.prosvet.ru/` |
| Есть ли такая фирма, давно ли, чем занята | `https://www.rusprofile.ru/`, `https://pb.nalog.ru/` |
| Где учат профессии | `https://www.ucheba.ru/` |

## Закрыто: откроет человек

| Сайт | Ссылка | Почему |
|---|---|---|
| hh.ru | `https://hh.ru/search/vacancy?text={слово}&area=113` | Соглашение, пункт 8.8. Самая большая доска, смотреть первой; город выбрать справа |
| Авито Работа | `https://www.avito.ru/all/vakansii?q={слово}` | Отказывает программам. Много рабочих профессий и подработки |
| Работа.ру | `https://www.rabota.ru/vacancy/?query={слово}` | Закрыт для программ |
| Зарплата.ру | `https://www.zarplata.ru/search/vacancy?text={слово}` | Страницы вакансий закрыты для ИИ в robots.txt. Урал и Сибирь |
| ГородРабот | `https://gorodrabot.ru/{слово}` | robots.txt. Собирает вакансии с других досок |
| Карьерист.ру | `https://careerist.ru/search/?text={слово}&category=vacancy` | Соглашение, пункт 9.7 |
| Rabotunaidu | `https://rabotunaidu.ru/vacancies/search?position={слово}` | robots.txt закрывает поиск |
| YouDo | `https://youdo.com/tasks-all-opened-all` | Отказывает программам. Разовые дела в городе |
| Кворк | `https://kwork.ru/projects` | * |
| Госслужба | `https://gossluzhba.gov.ru/vacancy` | Отказывает программам |
| Конкурсы в вузах и НИИ | `https://ученые-исследователи.рф/` | robots.txt |
| Госзакупки | `https://zakupki.gov.ru/epz/order/extendedsearch/results.html?searchString={слово}` | Из-за границы не отвечает, из России проверь `read` |
| Моя работа, Москва | `https://czn.mos.ru/` | Из-за границы не отвечает, из России проверь `read` |
| Группы ВКонтакте и каналы Telegram | искать «работа», «вахта», «подработка» и город | Ищи внутри приложений |
