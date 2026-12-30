# Документация платформы Hikari Secretary

[Главная страница платформы](../README.md) содержит информацию о клубе,
возможностях и версиях. Здесь собраны подробные руководства по устройству,
разработке и эксплуатации.

| Документ | Содержание |
| --- | --- |
| [История релизов](../CHANGELOG.md) | Выпуски backend, miniapp, бота и изменения платформы |
| [Структура репозитория](repository-layout.md) | Роли `bot/`, `backend/`, `miniapp/`, два Compose-стека и обновление сабмодулей |
| [Архитектура](architecture.md) | Границы модулей, адаптеров, доступа и перенос с SQLite на PostgreSQL |
| [Каталог use cases](use-cases.md) | Согласованные сценарии платформы, акторы, правила и приоритет переноса |
| [Miniapp](miniapp.md) | Режимы участника и администратора, навигация, настройки приватности, оформления и таблиц |
| [Roadmap платформы](roadmap.md) | Ближайшие работы, согласованные отложенные задачи и идеи для исследования |
| [Проверка «Тайного Санты»](santa-testing.md) | Отдельный локальный стенд, тестовые профили, жеребьёвка, исключение и проверка личных уведомлений |
| [Выборы маскота](mascot-election.md) | Правила конкурса и сценарий проверки на локальном стенде |
| [Локальный запуск Mini App и веб-панели](https://github.com/jpegMushrum/hikari-secretary-miniapp/blob/main/README.md) | Вход через Telegram на dev.hikari-club.com:5175 и тестовые профили на localhost:5173 |
| [Production и переход с SQLite](production.md) | Compose, домены, HTTPS, вход через Telegram, кнопка «Панель клуба», импорт и откат |
| [Архивирование production в S3](s3-archive.md) | Настройка таймеров на VPS, резервные копии PostgreSQL и медиа, выгрузка журналов, проверка восстановления |
| [Модель данных и перенос](domain-model.md) | Данные PostgreSQL, файлы медиа и состав ручного импорта из SQLite |
| [Документация бота](https://github.com/jpegMushrum/hikari-secretary-bot/blob/main/docs/README.md) | Настройка, эксплуатация, сценарии и архитектура текущего Python-бота |

Контракты Mini App доступны в [OpenAPI](https://github.com/jpegMushrum/hikari-secretary-backend/blob/main/openapi/openapi.yaml).
Сценарии описаны в руководствах по [Admin API](https://github.com/jpegMushrum/hikari-secretary-backend/blob/main/docs/admin-api.md)
и [Member API](https://github.com/jpegMushrum/hikari-secretary-backend/blob/main/docs/member-api.md).
