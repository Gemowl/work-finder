# Удалённо и весь мир

Проверено 28.12.2026 из Грузии. Как читать таблицы - `sources/README.md`.

**«Удалённо» не значит «откуда угодно».** Чаще всего берут только жителей одной страны. Смотри в самом объявлении: где жить, в какие часы работать,
договор или контракт, как придут деньги. Не сказано - `maybe` с этим вопросом в `terms`.

## Удалённая работа, открыто для программ

| Сайт | Ссылка | Как искать |
|---|---|---|
| Himalayas, API | `https://himalayas.app/jobs/api/search?q={слово}` | По 20 на странице, `&page=2`. Страны в `locationRestrictions`: пусто - без ограничений. Сам сайт для программ закрыт |
| Jobicy, API | `https://jobicy.com/api/jobs?count=100&tag={слово}` | Места за 7 дней. `tag` ищет широко, точнее вместо него `&industry=engineering` или `qa-testing`; список отраслей - `?get=industries`. Сам сайт закрыт, текст бери из ответа |
| We Work Remotely | `https://weworkremotely.com/remote-jobs/search?term={слово}` | Лента: `/remote-jobs.rss` |
| Remote OK, API | `https://remoteok.com/api` | Последние 100 мест, `--find`. Фильтр `?tag=` узок. В конце описаний бывает кодовое слово для отклика |
| Remotive, API | `https://remotive.com/api/remote-jobs` | Немного мест с задержкой в сутки. Не больше 4 обращений в день, поэтому бери всё сразу и отбирай `--find` |
| Working Nomads | `https://www.workingnomads.com/api/exposed_jobs/` | Всё одним ответом: `--find` |
| Remote First Jobs | `https://remotefirstjobs.com/jobs?q={слово}` | |
| Freehire | `https://freehire.me/api/v1/agent/jobs/search?q={слово}` | Собирает с многих сайтов: открой первоисточник |
| Hacker News | `https://hn.algolia.com/api/v1/search_by_date?query={слово}%20remote&tags=comment` | Ветки «Who is hiring?», первое число месяца |
| Dynamite Jobs, Jobspresso, JustRemote | `https://dynamitejobs.com/remote-jobs`, `https://jobspresso.co/remote-work/`, `https://justremote.co/remote-jobs` | Без фильтра в адресе |

Remote OK, Remotive, Jobicy и Arbeitnow просят ссылаться на них. Оставь их адрес в `url` или `origin`, и документ назовёт источник.

## Кадровые системы компаний

Вакансии компании часто лежат в её кадровой системе, и это первоисточник. Имя `<фирма>` видно в ссылке со страницы «Careers».
Проверено 29.12.2026.

| Система | Ссылка | Как искать |
|---|---|---|
| Greenhouse | `https://boards-api.greenhouse.io/v1/boards/<фирма>/jobs` | С текстом: `?content=true`. Свежесть смотри по `first_published` |
| Lever | `https://api.lever.co/v0/postings/<фирма>?mode=json&limit=100` | Дальше `&skip=100`. У компаний на `jobs.eu.lever.co` адрес `api.eu.lever.co` |
| Personio | `https://<фирма>.jobs.personio.de/xml?language=en` | Страница вакансии: `/job/<id>` на том же сайте |
| Recruitee | `https://<фирма>.recruitee.com/api/offers/` | С 10 февраля 2027 года без ключа компании перестанет отвечать |
| Breezy, Teamtailor | `https://<фирма>.breezy.hr/json`, `https://<фирма>.teamtailor.com/jobs.rss` | Описания этих адресов для программ не найдено, решает robots.txt |

Свой сайт вакансий у компании часто отдаёт список картой сайта, её адрес в `robots.txt`. Пример: `https://careers.softswiss.com/vacancy-sitemap.xml`
(компания делает программы для игорной отрасли). Отбирай по слову в адресе с `--find`.

## Разовые заказы

| Сайт | Ссылка | Как искать |
|---|---|---|
| PeoplePerHour | `https://www.peopleperhour.com/freelance-jobs` | Свежие заказы, фильтра в адресе нет |
| UNGM, закупки ООН | `https://www.ungm.org/Public/Notice` | Есть заказы частным консультантам |
| Fiverr | `https://www.fiverr.com/` | Не заказы, а цены соседей: за сколько продают то же самое |

Русскоязычные биржи - в `ru.md`.

## Подработка и программы

| Кому | Ссылка | Как искать |
|---|---|---|
| Специалисты проверяют и обучают ИИ: код, данные, тексты | `https://work.mercor.com/explore`, `https://www.alignerr.com/jobs`, `https://outlier.ai/`, `https://www.dataannotation.tech/`, `https://www.micro1.ai/jobs`, `https://toloka.ai/` | Проверь страну и способ выплаты до анкеты |
| Участники исследований | `https://www.prolific.com/participants` | Доплата, не заработок |
| Стипендии, конкурсы, программы | `https://opportunitydesk.org/` | |

## Профессии и умения

| Что | Ссылка |
|---|---|
| Профессия по словам: что делает, какие умения, кто рядом | `https://www.onetonline.org/find/result?s={слово}` |
| То же для Европы, на 27 языках | `https://ec.europa.eu/esco/api/search?text={слово}&type=occupation&language=en` |
| Цены на жизнь в городах, по отзывам жителей | `https://www.numbeo.com/cost-of-living/` |

## Закрыто для программ: решает человек

| Сайт | Ссылка | Почему |
|---|---|---|
| LinkedIn | `https://www.linkedin.com/jobs/search/?keywords={слово}&f_WT=2` | robots.txt. `f_WT=2` - удалённо. Смотреть первым |
| Indeed | `https://www.indeed.com/jobs?q={слово}&l=Remote` | robots.txt |
| Google Вакансии | `https://www.google.com/search?q={слово}+jobs&udm=8` | robots.txt. Собирает почти все доски |
| Glassdoor | `https://www.glassdoor.com/Job/jobs.htm?sc.keyword={слово}` | robots.txt |
| Upwork | `https://www.upwork.com/nx/search/jobs/?q={слово}` | Отказывает программам. Нужен профиль |
| Freelancer, Guru | `https://www.freelancer.com/jobs/?keyword={слово}`, `https://www.guru.com/d/jobs/q/{слово}/` | Закрыты для программ |
| Wellfound, Y Combinator | `https://wellfound.com/jobs`, `https://www.ycombinator.com/jobs` | Условия запрещают программы. Молодые компании |
| Remotive, NoDesk, FlexJobs, Remote.co | `https://remotive.com/`, `https://nodesk.co/remote-jobs/`, `https://www.flexjobs.com/`, `https://remote.co/remote-jobs/` | Закрыты для программ. FlexJobs платный |
| ООН, ЮНИСЕФ, ВОЗ, Всемирный банк | `https://careers.un.org/`, `https://jobs.unicef.org/`, `https://careers.who.int/` | *, robots.txt |
| Devex, Impactpool | `https://www.devex.com/jobs/search`, `https://www.impactpool.org/jobs` | Закрыты для программ. Международные организации |
| Ashby | `https://jobs.ashbyhq.com/<фирма>` | API кадровой системы отказывает программам |
| Reddit | `https://www.reddit.com/r/forhire/new/` | robots.txt. Мелкие заказы |
| Каналы Telegram | `https://t.me/s/<канал>` | Условия запрещают сбор программами |
