from django.db import migrations

# team code -> material classes (noun, modifier1); modifier1 None = every modifier of the noun
CLASSES = {
    'MECH': [('BEARING', None), ('PIPE', 'METALLIC')],
    'ELEC': [('BREAKER', 'CIRCUIT'), ('CONTACTOR', None)],
    'INST': [('SWITCH', 'PRESSURE'), ('TRANSMITTER', 'PRESSURE')],
}
# team code -> User.team (User Management "Team"); kept in step with team membership (workflow/services.py)
TEAM_LABELS = {'MECH': 'Mechanical', 'ELEC': 'Electrical', 'INST': 'Instrument'}


def forwards(apps, schema_editor):
    Team = apps.get_model('workflow', 'Team')
    TeamMaterialClass = apps.get_model('workflow', 'TeamMaterialClass')
    TeamMembership = apps.get_model('workflow', 'TeamMembership')
    NounMaster = apps.get_model('library', 'NounMaster')
    ModifierMaster = apps.get_model('library', 'ModifierMaster')

    for code, classes in CLASSES.items():
        team = Team.objects.filter(code=code).first()
        if team is None:
            continue
        for noun_name, modifier_name in classes:
            noun = NounMaster.objects.filter(noun_name=noun_name).first()
            modifier = ModifierMaster.objects.filter(modifier_name=modifier_name).first() if modifier_name else None
            if noun is None or (modifier_name and modifier is None):
                continue        # not in this database's masters: an admin can add it later (Django admin)
            if not TeamMaterialClass.objects.filter(noun=noun, modifier1=modifier).exists():
                TeamMaterialClass.objects.create(team=team, noun=noun, modifier1=modifier)

    # existing members: show their team in User Management
    for m in TeamMembership.objects.select_related('team', 'user'):
        label = TEAM_LABELS.get(m.team.code, '')
        if m.user.team != label:
            m.user.team = label
            m.user.save(update_fields=['team'])


def backwards(apps, schema_editor):
    apps.get_model('workflow', 'TeamMaterialClass').objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('workflow', '0003_pm_stage_and_material_classes'),
        ('core', '0031_user_team'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
