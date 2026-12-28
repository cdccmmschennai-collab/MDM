from django.db import migrations

TARGET = 50         # the target of every user until now


def forwards(apps, schema_editor):
    """Stores the target of the days worked so far, so that targets set from now on do not change past results.
    Users with a target: as workflow/daily_targets.py users_with_target."""
    User = apps.get_model('core', 'User')
    Team = apps.get_model('workflow', 'Team')
    UserDailyTarget = apps.get_model('workflow', 'UserDailyTarget')
    roles = (apps.get_model('core', 'RolePermission').objects
             .filter(page__route='my-work', can_view=True, role__is_admin=False)
             .exclude(role__name__iexact='Project Manager').values_list('role_id', flat=True))
    leaders = Team.objects.filter(is_active=True, leader__isnull=False).values_list('leader_id', flat=True)
    users = set(User.objects.filter(role_id__in=list(roles), is_superuser=False).exclude(pk__in=list(leaders))
                .values_list('pk', flat=True))
    days = {(u, at.date()) for u, at in apps.get_model('core', 'LoginHistory').objects
            .filter(status='success', user_id__in=users).values_list('user_id', 'login_at')}
    days |= {(u, at.date()) for u, at in apps.get_model('workflow', 'WorkflowEvent').objects
             .filter(actor_id__in=users).values_list('actor_id', 'at')}
    UserDailyTarget.objects.bulk_create(
        [UserDailyTarget(user_id=u, date=d, target=TARGET) for u, d in sorted(days)], ignore_conflicts=True)


class Migration(migrations.Migration):

    dependencies = [
        ('workflow', '0010_user_daily_target'),
        ('core', '0035_seed_user_history_page'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
