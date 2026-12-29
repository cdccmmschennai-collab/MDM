"""
Search screens in Project 1101: the same requests and answers as the Project 1100 searches (library/views.py), on the
submitted materials of Project 1101 only (a draft has no Material Code yet). The views hand over to these functions when the session's project is 1101, so their
Excel exports (which run the same post()) follow. Existing / Enriched shows the same materials: there is one version.
"""
from django.db.models import Exists, ExpressionWrapper, F, FloatField, OuterRef, Q, Value
from django.db.models.functions import Greatest, Length, Lower, Trim
from rest_framework.response import Response

from core.project_rules import AUTO_PROJECT
from library.models import ProjectMaterial, ProjectMaterialAttribute, ProjectMaterialReference
from library.project_serializers import MaterialSearchSerializer, ReferenceSerializer

ITEM_FIELDS = {
    'item_code': 'material_code',
    'short_desc': 'short_desc',
    'basic_text': 'basic_text',
    'internal_comments': 'internal_comments',
    'inspection_text': 'inspection_text',
    'po_text': 'po_text',
    'noun': 'class_master__noun__noun_name',
    'modifier1': 'class_master__modifier1__modifier_name',
    'modifier2': 'class_master__modifier2__modifier_name',
    'modifier3': 'class_master__modifier3__modifier_name',
    'uom': 'uom__uom_code',
    'discipline': 'discipline__discipline',
}
REFERENCE_FIELDS = {
    'material_number': 'material__material_code',
    'manufacturer_name': 'manufacturer_name',
    'manufacturer_code': 'manufacturer__manufacturer_code',
    'manufacturer_number': 'manufacturer__manufacturer_code',
    **{f: f for f in ('manufacturer_part_number', 'hers_number', 'oem_part_number', 'oem_model_number',
                      'oem_serial_number', 'drawing_number', 'position_number', 'tag_number', 'assembly_number',
                      'material_status')},
}


def materials():
    return (ProjectMaterial.objects.filter(project_code=AUTO_PROJECT, material_code__isnull=False)
            .select_related('class_master__noun', 'class_master__modifier1', 'class_master__modifier2',
                            'class_master__modifier3', 'uom', 'discipline', 'material_group')
            .order_by('material_code'))


def references():
    return (ProjectMaterialReference.objects
            .filter(material__project_code=AUTO_PROJECT, material__material_code__isnull=False)
            .select_related('manufacturer', 'material').order_by('material__material_code', 'id'))


def _search(view, request, qs, fields, serializer_class):
    filters = request.data.get('filters', [])
    if not isinstance(filters, list):
        return Response({'error': 'Filters must be a list'}, status=400)
    fuzzy = []
    for f in filters:
        name, value = fields.get(f.get('field')), f.get('value')
        operator = str(f.get('operator') or '=').lower()
        if not name or value is None:
            continue
        if operator == 'fuzzy':
            fuzzy.append((name, str(value)))
        else:
            qs = qs.filter(**{view.get_lookup(name, operator): value})

    from library.views import Levenshtein
    for name, value in fuzzy:
        qs = (qs.annotate(field_value=Lower(Trim(F(name))), search_val=Value(value.lower()))
              .annotate(dist=Levenshtein(F('field_value'), F('search_val')),
                        max_len=Greatest(Length(F('field_value')), Length(F('search_val'))))
              .annotate(match_percentage=ExpressionWrapper((1 - F('dist') * 1.0 / F('max_len')) * 100,
                                                           output_field=FloatField()))
              .filter(match_percentage__gte=30).order_by('-match_percentage'))
    return _page(view, request, qs, serializer_class, bool(fuzzy))


def _page(view, request, qs, serializer_class, is_fuzzy=False):
    paginator = view.StandardResultsSetPagination()
    page = paginator.paginate_queryset(qs, request, view=view)
    data = serializer_class(page, many=True).data
    for row, item in zip(page, data):
        item['match_percentage'] = round(getattr(row, 'match_percentage', 0) or 0, 2) if is_fuzzy else 100.00
    return paginator.get_paginated_response(data)


def search_items(view, request):
    return _search(view, request, materials(), ITEM_FIELDS, MaterialSearchSerializer)


def search_references(view, request):
    return _search(view, request, references(), REFERENCE_FIELDS, ReferenceSerializer)


def advanced_item_search(view, request):
    """Classification Value Search: noun / modifiers plus attribute values."""
    filters = request.data.get('filters', [])
    if not isinstance(filters, list):
        return Response({'error': 'Filters must be a list'}, status=400)
    qs = materials()
    for name in ('noun', 'modifier1', 'modifier2', 'modifier3'):
        if request.data.get(name):
            qs = qs.filter(**{f'class_master__{name}_id': request.data[name]})

    # as in Project 1100: the conditions of one attribute are alternatives, different attributes must all match
    per_attribute = {}
    for f in filters:
        value = f.get('value')
        values = [v.strip() for v in str('' if value is None else value).split(',') if v.strip()]
        if not str(f.get('field') or '').isdigit() or not values:
            continue
        per_attribute.setdefault(int(f['field']), []).append((f.get('operator', '='), values, f.get('match')))
    for attribute_id, conditions in per_attribute.items():
        match = Q()
        for operator, values, kind in conditions:
            for v in values:
                if operator == '=' and kind != 'text':       # picked from the list: a Value Master id or typed text
                    match |= (Q(value_id=int(v)) if v.isdigit() else Q(value_text__iexact=v.removeprefix('text:')))
                elif operator == '=':
                    match |= Q(value_text__iexact=v) | Q(value__item_value_abbreviation__iexact=v)
                else:
                    match |= Q(**{view.get_lookup('value_text', operator): v})
        qs = qs.filter(Exists(ProjectMaterialAttribute.objects.filter(
            match, material_id=OuterRef('pk'), attribute_id=attribute_id)))
    return _page(view, request, qs, MaterialSearchSerializer)


def attribute_values(template_id, attribute_id):
    """Values used in Project 1101 for one attribute of one class (value list of the Classification Value Search)."""
    from library.models import ClassificationMaster
    template = ClassificationMaster.objects.filter(template_id=template_id).first()
    if template is None:
        return []
    rows = (ProjectMaterialAttribute.objects
            .filter(material__project_code=AUTO_PROJECT, material__material_code__isnull=False,
                    attribute_id=attribute_id,
                    material__class_master__noun_id=template.noun_id,
                    material__class_master__modifier1_id=template.modifier1_id,
                    material__class_master__modifier2_id=template.modifier2_id,
                    material__class_master__modifier3_id=template.modifier3_id)
            .exclude(value_text='')
            .values_list('value_id', 'value_text', 'value__item_value_abbreviation')
            .distinct().order_by('value_text'))
    # typed text has no Value Master id: "text:<value>" is understood by advanced_item_search()
    return [{'id': value_id or f'text:{text}', 'abbreviation': abbreviation or text, 'description': text}
            for value_id, text, abbreviation in rows]
