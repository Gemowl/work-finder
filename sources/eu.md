# Европа

Проверено 28.12.2026 из Грузии. Как читать таблицы - `sources/README.md`.

**Сначала право на работу и диплом.** Гражданам ЕС хватит признания квалификации, остальным нужен ещё вид на жительство для работы. Начни с
[портала Еврокомиссии о въезде](https://home-affairs.ec.europa.eu/policies/migration-and-asylum/eu-immigration-portal_en) и раздела
[о признании профессий](https://europa.eu/youreurope/citizens/work/professional-qualifications/index_en.htm).

Ищи на языке страны и по-английски. Одно и то же место называют по-разному: Softwaretester, Testingenieur, QA Engineer - пробуй каждое слово.

## Открыто для программ

| Страна | Сайт | Ссылка | Как искать |
|---|---|---|---|
| Германия | Служба занятости | `https://www.arbeitsagentur.de/jobsuche/suche?was={слово}` | Самая большая база страны; город: `&wo=Berlin` |
| Швеция | Служба занятости, API | `https://jobsearch.api.jobtechdev.se/search?q={слово}&limit=50` | Все места службы, по-шведски; сайт Platsbanken * |
| Норвегия | NAV | `https://arbeidsplassen.nav.no/stillinger?q={слово}` | По-норвежски |
| Финляндия | Work in Finland | `https://www.workinfinland.com/en/open-jobs/` | Места для иностранцев одной страницей: `--find` |
| Великобритания | Reed | `https://www.reed.co.uk/jobs/{слово}-jobs` | Слова через дефис: `software-tester-jobs` |
| Великобритания | Кто может пригласить по визе | `https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers` | Список обновляют каждый рабочий день |
| Германия и соседи | Arbeitnow, API | `https://www.arbeitnow.com/api/job-board-api` | По 300 мест, `?page=2`, отбор `--find`. Только с визой: `?visa_sponsorship=true`. |
| Сербия | Служба занятости | `https://www.nsz.gov.rs/` | |
| Румыния | Служба занятости | `https://www.anofm.ro/locuri-de-munca-vacante/` | Еженедельные списки файлами |
| Венгрия | Служба занятости | `https://vmp.munka.hu/` | |
| Эстония | CV Keskus | `https://www.cvkeskus.ee/toopakkumised` | |
| Турция | Kariyer | `https://www.kariyer.net/is-ilanlari?kw={слово}` | По-турецки |
| Весь ЕС | Учреждения ЕС | `https://eu-careers.europa.eu/en/job-opportunities/open-vacancies` | Нужно гражданство ЕС, кроме редких мест |

## Дипломы, визы, переезд

| Что | Ссылка |
|---|---|
| Кто признаёт дипломы в каждой стране | `https://www.enic-naric.net/` |
| Германия: в какое ведомство идти с этой профессией | `https://www.anerkennung-in-deutschland.de/en/interest/finder/profession` |
| Голубая карта ЕС | `https://home-affairs.ec.europa.eu/policies/migration-and-asylum/eu-immigration-portal/eu-blue-card_en` |
| Жизнь и работа в каждой стране, EURES | `https://eures.europa.eu/living-and-working_en` |
| Британские визы для работы | `https://www.gov.uk/browse/visas-immigration/work-visas` |
| Названия профессии на 27 языках, соседние профессии | `https://esco.ec.europa.eu/en/classification/occupation_main` |
| Курсы | `https://europass.europa.eu/en/courses` |

## Закрыто для программ: решает человек

| Страна | Сайт | Ссылка | Почему |
|---|---|---|---|
| Весь ЕС | EURES, миллионы мест | `https://europa.eu/eures/portal/jv-se/home` | *. Смотреть первым: собирает все службы занятости |
| Весь ЕС | LinkedIn | `https://www.linkedin.com/jobs/search/?keywords={слово}&location=Germany` | robots.txt |
| Весь ЕС | Indeed | `https://de.indeed.com/jobs?q={слово}` | robots.txt; буквы страны в начале адреса |
| Германия | StepStone | `https://www.stepstone.de/jobs/{слово}` | Отказывает программам |
| Австрия | AMS | `https://jobs.ams.at/public/emps/jobs?query={слово}` | robots.txt |
| Швейцария | Job-Room | `https://www.job-room.ch/` | * |
| Франция | France Travail | `https://candidat.francetravail.fr/offres/recherche?motsCles={слово}` | robots.txt |
| Нидерланды | Werk.nl | `https://www.werk.nl/` | Нужен вход |
| Бельгия | VDAB, Forem | `https://www.vdab.be/vindeenjob`, `https://www.leforem.be/` | *, robots.txt |
| Италия | inPA, госслужба | `https://www.inpa.gov.it/bandi-e-avvisi/` | * |
| Испания | Empléate | `https://www.empleate.gob.es/` | Не ответил |
| Польша | Pracuj, ePraca | `https://www.pracuj.pl/praca/{слово};kw`, `https://oferty.praca.gov.pl/` | robots.txt, * |
| Польша | Just Join IT | `https://justjoin.it/job-offers/all-locations?keyword={слово}` | Условия запрещают сбор программами. Главная доска для ИТ |
| Сербия | HelloWorld, Infostud | `https://www.helloworld.rs/oglasi-za-posao`, `https://poslovi.infostud.com/oglasi-za-posao-{слово}` | Условия запрещают автоматическое использование. У HelloWorld разделы для ИТ: `/programiranje`, `/kategorija-qa`. У Infostud слова через дефис |
| Армения | Staff.am, Job.am | `https://staff.am/en/jobs`, `https://job.am/` | Условия запрещают сбор программами. Раздел: `https://staff.am/en/jobs/software-development` |
| Чехия | Jobs.cz, служба занятости | `https://www.jobs.cz/prace/?q[]={слово}`, `https://up.gov.cz/volna-mista-v-cr` | Отказывает программам, * |
| Словакия | Profesia | `https://www.profesia.sk/praca/?search_anywhere={слово}` | Просит пройти проверку на человека |
| Финляндия | Служба занятости | `https://tyomarkkinatori.fi/en/henkiloasiakkaat/avoimet-tyopaikat` | * |
| Норвегия | Finn | `https://www.finn.no/job/search?q={слово}` | robots.txt |
| Эстония, Латвия, Литва | Службы занятости | `https://www.tootukassa.ee/`, `https://cvvp.nva.gov.lv/`, `https://uzt.lt/` | *, robots.txt, отказ |
| Великобритания | Find a job, Civil Service, Trac | `https://findajob.dwp.gov.uk/search?q={слово}`, `https://www.civilservicejobs.service.gov.uk/`, `https://www.healthjobsuk.com/` | Закрыты для программ |
