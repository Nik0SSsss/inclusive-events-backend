# Резервное копирование PostgreSQL

Ниже приведены команды для Linux с POSIX shell из корня проекта после запуска Compose. Подставьте имя роли и базы из `.env`, если они отличаются от `inclusive_events`. Архив содержит данные пользователей и сессий. Храните его в каталоге с ограниченным доступом и копируйте в защищённое хранилище отдельно от стенда.

## Создание копии

```sh
umask 077
mkdir -p backups
dump="backups/inclusive-events-$(date -u +%Y%m%dT%H%M%SZ).dump"
if docker compose exec -T db pg_dump -U inclusive_events -d inclusive_events -Fc > "$dump.partial"; then
  mv "$dump.partial" "$dump"
  sha256sum "$dump"
else
  rm -f "$dump.partial"
  exit 1
fi
```

## Контрольное восстановление

В той же shell-сессии задайте `dump` путём к проверенному архиву и используйте свободное имя отдельной базы.

```sh
restore_db=inclusive_events_restore_check
docker compose exec -T db createdb -U inclusive_events "$restore_db" &&
docker compose exec -T db pg_restore -U inclusive_events   -d "$restore_db" --no-owner --exit-on-error --single-transaction < "$dump"
```

В обеих базах выполните запрос и сверьте контрольные строки. На учебном стенде создайте контрольные записи заранее и не редактируйте их между созданием копии и сверкой.

```sql
SELECT r.id, r.event_id, r.status, q.id AS request_id, q.condition_id, q.status AS request_status
FROM events_registration AS r
LEFT JOIN events_supportrequest AS q ON q.registration_id = r.id
ORDER BY r.id, q.id;
```

Для запуска запроса на копии используйте `docker compose exec db psql -U inclusive_events -d "$restore_db"`. Для рабочей базы передайте её имя вместо `"$restore_db"`. Зафиксируйте дату, контрольную сумму архива и результат сверки.
