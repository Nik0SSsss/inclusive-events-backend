from django.db import migrations

CONDITIONS = (
    ("step-free", "Маршрут без ступеней"),
    ("accessible-seat", "Доступное место в зале"),
    ("escort", "Сопровождение волонтёра"),
    ("sign-language", "Перевод на русский жестовый язык"),
)


def add_conditions(apps, schema_editor):
    condition = apps.get_model("events", "Condition")
    for code, name in CONDITIONS:
        condition.objects.using(schema_editor.connection.alias).get_or_create(code=code, defaults={"name": name})


class Migration(migrations.Migration):
    dependencies = [("events", "0001_initial")]
    operations = [migrations.RunPython(add_conditions, migrations.RunPython.noop)]
