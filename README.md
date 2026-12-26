# AutoIT

AutoIT помогает подобрать и сравнить автомобили, а также оценить расходы на владение. Это прототип с локальным каталогом PostgreSQL.

## Возможности

- Поиск по марке, модели, кузову, коробке передач и мощности.
- Сравнение до трёх модификаций и расчёт расходов по выбранному сценарию.
- Импорт CSV, обработка технических PDF и загрузка данных о расходе топлива из канадского каталога NRCan.

## Запуск

Для работы нужны Python 3.11 и PostgreSQL. В корне проекта в PowerShell создайте окружение и установите зависимости.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Схема базы и миграции находятся в `sql/`, заголовки таблицы импорта — в `docs/modifications_template.csv`. Для запуска API нужна настроенная база `autoit_dev` и роль `autoit_import`. Данные каталога и учётные данные в репозиторий не входят.

```powershell
.\.venv\Scripts\python.exe -m src.autoit.api
```

После запуска откройте [каталог](http://127.0.0.1:8000/) или [документацию API](http://127.0.0.1:8000/docs).

## Проверка без базы данных

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node tests/check_comparison.cjs
```

Вторая команда требует Node.js.
