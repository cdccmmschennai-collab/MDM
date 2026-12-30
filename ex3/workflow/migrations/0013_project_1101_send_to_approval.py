from django.db import migrations
from django.utils import timezone


def send(apps, schema_editor):
    """Materials of Project 1101 submitted before it had an approval: to the Team Leader of their discipline, now."""
    from workflow.project_materials import snapshot
    ProjectMaterial = apps.get_model('library', 'ProjectMaterial')
    User = apps.get_model('core', 'User')
    Team = apps.get_model('workflow', 'Team')
    Request = apps.get_model('workflow', 'MaterialChangeRequest')
    Event = apps.get_model('workflow', 'WorkflowEvent')
    for m in ProjectMaterial.objects.filter(material_code__isnull=False, change_requests__isnull=True).order_by('serial'):
        author = User.objects.filter(pk=m.submitted_by or m.created_by).first()
        team = Team.objects.filter(discipline_id=m.discipline_id, is_active=True, leader__isnull=False).first()
        if author is None or team is None:
            continue                # its page still offers Submit
        now, payload = timezone.now(), snapshot(m)
        req = Request.objects.create(project_material=m, author=author, team=team, status='SUBMITTED', revision=1,
                                     submitted_at=now, payload=payload)
        Event.objects.create(request=req, team=team, action='SUBMITTED', actor=author, actor_username=author.username,
                             to_status='SUBMITTED', payload=payload,
                             remarks='Submitted before the approval workflow was added; sent to the Team Leader.')


class Migration(migrations.Migration):

    dependencies = [
        ('workflow', '0012_project_1101_requests'),
        ('library', '0022_project_1101_po_text'),
    ]

    operations = [
        migrations.RunPython(send, migrations.RunPython.noop),
    ]
