# Бэкенд сервиса инклюзивных мероприятий

Django REST API для каталога и записи на мероприятия, специальных условий, задач волонтёров, паспортов площадок и доступной навигации. PostgreSQL используется на стенде. Локальный запуск поддерживает SQLite.

## Локальный запуск

Из этой папки в PowerShell с Python 3.12:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

В Linux и macOS замените `.\.venv\Scripts\python.exe` на `.venv/bin/python`. После запуска доступны [Swagger UI](http://127.0.0.1:8000/api/v1/docs/), [схема API](http://127.0.0.1:8000/api/v1/openapi/), [проверка соединения с БД](http://127.0.0.1:8000/api/v1/health/) и [администрирование](http://127.0.0.1:8000/admin/).

Параметры локального режима задаются переменными окружения. Файл `.env` читает Docker Compose. По умолчанию запрос восстановления выводит тестовое письмо в консоль Django. Для страницы восстановления на локальном фронтенде укажите его адрес в `FRONTEND_URL`, например `http://localhost:5173`.

### Демонстрационные данные

На чистой локальной базе задайте свой тестовый пароль длиной от 10 символов и запустите команду.

```powershell
$env:DEMO_PASSWORD = Read-Host "Демонстрационный пароль"
.\.venv\Scripts\python.exe manage.py seed_demo
Remove-Item Env:DEMO_PASSWORD
```

У всех демонстрационных аккаунтов домен `@demo.example`. Повторный запуск сохраняет существующие пароли и изменения записей.

| Роль | Имена до `@` |
| --- | --- |
| Участники | `participant-a`, `participant-b` |
| Организаторы | `organizer-a`, `organizer-b` |
| Волонтёры | `volunteer-a`, `volunteer-b` |
| Представитель площадки | `venue-rep` |

В каталоге будут событие на одно место, отдельное событие для заявок и событие второго организатора. На площадках есть планы для проверки пути от `entrance` до `hall` с рабочим и отключённым лифтом.

Команда `python manage.py createsuperuser` создаёт первый аккаунт администратора. В Django Admin администратор назначает сотрудникам роли и ведёт справочник условий. Публичная регистрация создаёт аккаунты участников.

## Для фронтенд-разработчика

[OpenAPI 3.0.3](openapi.yaml) генерируется из Django и содержит модели, параметры, коды ответов и типы ошибок. [Инструкция по интеграции](docs/frontend.md) описывает сессию, восстановление пароля, формы и формат карты.

```shell
python manage.py spectacular --file openapi.yaml --validate --fail-on-warn
```

## Стенд HTTPS и PostgreSQL

1. Скопируйте `.env.example` в `.env`. Заполните домен, секрет приложения, пароль БД и SMTP. Команда `python -c "import secrets; print(secrets.token_urlsafe(64))"` генерирует секрет Django. Укажите один HTTPS-домен в `PUBLIC_HOST`, `FRONTEND_URL` и `DJANGO_ALLOWED_HOSTS` с форматом из примера.
2. Поместите сертификат `fullchain.pem` и ключ `privkey.pem` в `deploy/certs/`.
3. Выполните `docker compose up -d --build` и `docker compose exec api python manage.py createsuperuser`. Nginx перенаправляет HTTP на HTTPS. Миграции выполняются перед запуском Gunicorn.
4. После подключения фронтенда обслуживайте его по тому же домену. Для статической сборки смонтируйте её каталог в контейнер Nginx, например в `/srv/frontend`, и замените `location /` на блок с `root /srv/frontend; try_files $uri $uri/ /index.html;`. Маршруты `/api/`, `/admin/` и `/static/` обслуживает бэкенд.

Ориентир учебного стенда из спецификации — Linux, 2 виртуальных ядра, 4 ГБ памяти и 20 ГБ SSD. Контейнеры приложения и базы доступны через внутреннюю сеть Compose. Проверьте конфигурацию Django командой `docker compose exec api python manage.py check --deploy`. Предупреждение W021 относится к предварительному включению домена в браузерные списки HSTS. Обычный HSTS уже активен.

## Проверки и резервное копирование

```shell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

Тест одновременной записи на последнее место выполняется на PostgreSQL. Чтобы запустить весь набор в Compose, используйте `docker compose exec api python manage.py test`. Django создаёт отдельную тестовую базу и удаляет её после прогона. Для внешней базы тестовая роль должна иметь право `CREATEDB`.

[Сценарии приёмки бэкенда](docs/verification.md) связывают испытания с тестами. [Резервное копирование и контрольное восстановление](docs/backup.md) описывают команды для PostgreSQL.

Уведомления об изменениях статусов и обезличенная аналитика отнесены спецификацией к дополнительным ФТ-14 и ФТ-15. В этом выпуске письмо отправляется для восстановления доступа.
