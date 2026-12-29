"""Project opened in a login session (core/project_rules.py). Existing sessions: empty, they work as before."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('core', '0035_seed_user_history_page')]

    operations = [
        migrations.AddField('loginhistory', 'project_code', models.CharField(blank=True, max_length=8, null=True)),
    ]
