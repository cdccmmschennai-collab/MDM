from django.db import migrations


def sections(apps, schema_editor):
    """PO Text of the saved materials in its two sections, Classification Text and MPN Text."""
    from library.services.project_texts import Row, po_text, reference_details
    ProjectMaterial = apps.get_model('library', 'ProjectMaterial')
    for m in ProjectMaterial.objects.all():
        rows = [Row(a.attribute_id, a.attribute_name, a.value_text, a.value.item_value_abbreviation if a.value else '')
                for a in m.attributes.select_related('value').order_by('sequence_number')]
        details = [reference_details(r) for r in m.references.select_related('manufacturer').order_by('id')]
        ProjectMaterial.objects.filter(pk=m.pk).update(po_text=po_text(rows, details))


class Migration(migrations.Migration):

    dependencies = [
        ('library', '0021_project_1101_hers_numbers'),
    ]

    operations = [
        # nothing to undo: the text is generated again on every save
        migrations.RunPython(sections, migrations.RunPython.noop),
    ]
