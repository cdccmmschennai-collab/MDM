from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0033_seed_class_assignment_page'),
    ]

    operations = [
        migrations.AddField(
            model_name='loginhistory',
            name='last_seen_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
