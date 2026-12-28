# Удалённо и весь мир

Проверено 28.12.2026 из Грузии. Как читать таблицы - `sources/README.md`.

**«Удалённо» не значит «откуда угодно».** Чаще всего берут только жителей одной страны. Смотри в самом объявлении: где жить, в какие часы работать,
договор или контракт, как придут деньги. Не сказано - `maybe` с этим вопросом в `terms`.

## Удалённая работа, открыто для программ

| Сайт | Ссылка | Как искать |
|---|---|---|
| Himalayas, API | `https://himalayas.app/jobs/api/search?q={слово}` | По 20 на странице, `&page=2`. Страны в `locationRestrictions`: пусто - без ограничений. Сам сайт для программ закрыт |
| Jobicy, API | `https://jobicy.com/api/v2/remote-jobs?count=50&tag={слово}` | Условия сайта прямо разрешают чтение программами |
| We Work Remotely | `https://weworkremotely.com/remote-jobs/search?term={слово}` | Лента: `/remote-jobs.rss` |
| Remote OK, API | `https://remoteok.com/api?tag={слово}` | Просит ссылаться на Remote OK |
| Working Nomads | `https://www.workingnomads.com/api/exposed_jobs/` | Всё одним ответом: `--find` |
| Remote First Jobs | `https://remotefirstjobs.com/jobs?q={слово}` | |
| Freehire | `https://freehire.me/api/v1/agent/jobs/search?q={слово}` | Собирает с многих сайтов: открой первоисточник |
| Hacker News | `https://hn.algolia.com/api/v1/search_by_date?query={слово}%20remote&tags=comment` | Ветки «Who is hiring?», первое число месяца |
| Dynamite Jobs, Jobspresso, JustRemote | `https://dynamitejobs.com/remote-jobs`, `https://jobspresso.co/remote-work/`, `https://justremote.co/remote-jobs` | Без фильтра в адресе |

Вакансии фирмы часто лежат у её кадровой программы, и это первоисточник: `https://boards-api.greenhouse.io/v1/boards/<фирма>/jobs`,
`https://<фирма>.breezy.hr/json`, `https://<фирма>.teamtailor.com/jobs.rss`, `https://<фирма>.jobs.personio.de/`.

## Разовые заказы

| Сайт | Ссылка | Как искать |
|---|---|---|
| PeoplePerHour | `https://www.peopleperhour.com/freelance-jobs` | Свежие заказы, фильтра в адресе нет |
| UNGM, закупки ООН | `https://www.ungm.org/Public/Notice` | Есть заказы частным консультантам |
| Fiverr | `https://www.fiverr.com/` | Не заказы, а цены соседей: за сколько продают то же самое |

Русскоязычные биржи - в `ru.md`.

## По профессиям

| Кому | Ссылка | Как искать |
|---|---|---|
| Помощь другим странам: врачи, водители, снабжение, строители | `https://reliefweb.int/jobs?search={слово}` | «driver» 63, «surgeon» 2 |
| Красный Крест | `https://careers.icrc.org/search/?q={слово}` | |
| Врачи без границ | `https://www.msf.org/work-msf` | Список стран, где набирают |
| Учителя за границей | `https://www.tes.com/jobs/search?keywords={слово}`, `https://www.teachaway.com/teaching-jobs-abroad` | |
| Учителя английского | `https://www.eslcafe.com/postajob-detail/international-job-board` | |
| Репетиторы языков онлайн | `https://preply.com/en/teach`, `https://teach.italki.com/application`, `https://www.cambly.com/en/tutors` | Профиль, а не вакансия |
| Экипаж яхт | `https://www.crewbay.com/crew` | |
| Специалисты проверяют ИИ: врачи, юристы, инженеры, учителя | `https://work.mercor.com/explore`, `https://www.alignerr.com/jobs`, `https://outlier.ai/`, `https://www.dataannotation.tech/`, `https://www.micro1.ai/jobs`, `https://toloka.ai/` | Проверь страну и способ выплаты до анкеты |
| Участники исследований | `https://www.prolific.com/participants` | Доплата, не заработок |
| Стипендии, конкурсы, программы | `https://opportunitydesk.org/` | |

## Профессии и умения

| Что | Ссылка |
|---|---|
| Профессия по словам: что делает, какие умения, кто рядом | `https://www.onetonline.org/find/result?s={слово}` |
| То же для Европы, на 27 языках | `https://ec.europa.eu/esco/api/search?text={слово}&type=occupation&language=en` |
| Цены на жизнь в городах, по отзывам жителей | `https://www.numbeo.com/cost-of-living/` |

## Закрыто: откроет человек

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
| ProZ, TranslatorsCafe, Smartcat | `https://www.proz.com/`, `https://www.translatorscafe.com/`, `https://www.smartcat.com/marketplace/` | Закрыты для программ. Переводчики |
| ООН, ЮНИСЕФ, ВОЗ, Всемирный банк | `https://careers.un.org/`, `https://jobs.unicef.org/`, `https://careers.who.int/` | *, robots.txt |
| Devex, Impactpool | `https://www.devex.com/jobs/search`, `https://www.impactpool.org/jobs` | Закрыты для программ. Международные организации |
| Maritime Zone | `https://maritime-zone.com/en/vacancy` | Условия запрещают программы. Моряки |
| Superprof | `https://www.superprof.com/` | Отказывает программам. Репетиторы |
| Reddit | `https://www.reddit.com/r/forhire/new/` | robots.txt. Мелкие заказы |
