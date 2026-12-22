from django.db import migrations

# User.team (User Management "Team") -> Team Management, for users whose Team was set without the sync
# (Django admin, or before it existed). Same rule as workflow/services.py assign_team_by_label:
# a user of the Team Leader role becomes the team's Team Leader (when the team has none), anyone else a member.
TEAM_CODES = {'Mechanical': 'MECH', 'Electrical': 'ELEC', 'Instrument': 'INST'}
TL_ROLE = 'team leader'
NOTE = 'from the Team set in User Management'


def forwards(apps, schema_editor):
    User = apps.get_model('core', 'User')
    Team = apps.get_model('workflow', 'Team')
    TeamMembership = apps.get_model('workflow', 'TeamMembership')
    WorkflowEvent = apps.get_model('workflow', 'WorkflowEvent')

    for user in User.objects.filter(is_active=True).exclude(team='').select_related('role').order_by('id'):
        team = Team.objects.filter(code=TEAM_CODES.get(user.team)).first()
        if team is None:
            continue
        if TeamMembership.objects.filter(user=user).exists() or Team.objects.filter(leader=user).exists():
            continue        # already in Team Management: left as it is
        if user.role and user.role.name.lower() == TL_ROLE:
            if team.leader_id is not None:
                continue    # the team already has a TL: the Admin decides in Team Management
            team.leader = user
            team.save(update_fields=['leader', 'updated_at'])
            WorkflowEvent.objects.create(team=team, subject_user=user, action='LEADER_CHANGED',
                                         remarks=f'none -> {user.username} ({NOTE})')
        else:
            TeamMembership.objects.create(user=user, team=team)
            WorkflowEvent.objects.create(team=team, subject_user=user, action='MEMBER_ADDED', remarks=NOTE)


class Migration(migrations.Migration):

    dependencies = [
        ('workflow', '0004_seed_team_material_classes'),
    ]

    operations = [
        # not undone on rollback: the Admin may have changed the teams since
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
